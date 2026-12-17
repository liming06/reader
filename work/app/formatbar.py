from look import *
from richnote import ALIGN,LIST,PREFIX
from functools import partial

class ToolChoice(QComboBox):
    def __init__(self,options,width,tip,fn):
        super().__init__()
        self.setFixedWidth(width)
        self.setAccessibleName(tip);self.setToolTip(tip)
        self.setStyleSheet('QComboBox{background:transparent;padding:3px 4px;font-size:13px;} QComboBox:hover {background:rgba(128,128,128,25);} QComboBox::down-arrow{image:none;width:0px;}')
        self.addItems(options)
        self.setCursor(Qt.PointingHandCursor)
        self.textActivated.connect(fn)
        self.view().setMinimumWidth(max(width,150 if width>80 else width+25))
        self.setFocusPolicy(Qt.NoFocus)
    def wheelEvent(self,e):e.ignore()
    def paintEvent(self,e):
        super().paintEvent(e)
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor('#999aa4'),1.5,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
        x=self.width()-11;y=self.height()/2
        p.drawPolyline([QPointF(x-3,y-1.5),QPointF(x,y+1.5),QPointF(x+3,y-1.5)])
        p.end()

def fragments(cursor):
    doc=cursor.document()
    first,last=cursor.selectionStart(),cursor.selectionEnd()
    block=doc.findBlock(first)
    spans=[]
    while block.isValid() and block.position()<last:
        it=block.begin()
        while not it.atEnd():
            f=it.fragment();it+=1
            if not f.isValid() or f.charFormat().isImageFormat():continue
            a=max(f.position(),first);b=min(last,f.position()+f.length())
            if b>a:spans.append((a,b,f.charFormat()))
        block=block.next()
    return spans

class FormatBar(QFrame):
    def __init__(self,edit):
        super().__init__()
        self.edit=edit
        self.setObjectName('formatbar')
        self.buttons={}
        self.setStyleSheet('QFrame#formatbar {background:'+('#303137' if dark() else '#f3f4f7')+'; border-radius:10px;} QPushButton {padding:4px 5px; min-height:19px;} QPushButton:checked {background:'+('#174c7f' if dark() else '#d8e8ff')+';color:'+('#7dc1ff' if dark() else '#0063ca')+';}')
        h=box(self,False,2,(6,5,6,5))
        self.fonts=ToolChoice(['默认字体','微软雅黑','宋体','黑体','楷体','仿宋','Arial','Times New Roman','Calibri','Cambria','Consolas','Segoe UI'],105,'字体',self.font_change)
        self.sizes=ToolChoice([str(k) for k in (8,9,10,10.5,11,12,14,16,18,20,22,24,28,32,36,48,60,72)],55,'字号（磅）',self.size_change)
        h.addWidget(self.fonts);h.addWidget(self.sizes);h.addWidget(line(True))
        for key,title,shortcut,method in [('B','加粗','Ctrl+B','bold'),('I','斜体','Ctrl+I','italic'),('U','下划线','Ctrl+U','underline'),('S','删除线','Ctrl+Shift+X','strike')]:
            fn=partial(self.toggle,method)
            b=self.tool(h,method,title+'   '+shortcut,fn,txt=key,check=True)
            f=QFont('Segoe UI');f.setPixelSize(16)
            f.setBold(key=='B');f.setItalic(key=='I');f.setUnderline(key=='U');f.setStrikeOut(key=='S')
            b.setFont(f)
            sc=QShortcut(QKeySequence(shortcut),edit)
            sc.setContext(Qt.WidgetShortcut);sc.activated.connect(fn)
        self.tool(h,'ink','文字颜色',lambda:self.choose_color(False))
        self.tool(h,'marker','文字底色',lambda:self.choose_color(True))
        self.tool(h,'clean','清除文字格式，保留链接和图片',self.clean)
        h.addWidget(line(True))
        self.tool(h,'bullet','项目符号',lambda:self.list_style('bullet'),check=True)
        self.tool(h,'number','编号列表',lambda:self.list_style('number'),check=True)
        self.align_button=self.tool(h,'alignL','段落对齐',None)
        menu=QMenu(self.align_button)
        for v,k,s in [('left','alignL','左对齐'),('center','alignC','居中'),('right','alignR','右对齐'),('justify','alignJ','两端对齐')]:
            menu.addAction(icon(k),s,partial(self.align,v))
        self.align_button.setMenu(menu)
        h.addStretch()
        for k,t,tip,fn in [('hyperlink','链接','插入或编辑链接   Ctrl+K',edit.link_dialog),('photo','图片','插入图片   Ctrl+Shift+I',edit.choose_photos)]:
            b=btn(t,fn,tip=tip,style='blue');b.setIcon(icon(k,'#55aeff' if dark() else '#007aff'))
            b.setMinimumWidth(61)
            b.setFocusPolicy(Qt.NoFocus);h.addWidget(b)
            self.buttons[k]=b
        self.edit.currentCharFormatChanged.connect(self.sync)
        self.edit.cursorPositionChanged.connect(self.sync)
        self.sync()
    def tool(self,h,key,tip,fn,txt='',check=False):
        b=btn(txt,fn,None if txt else key,tip)
        b.setFixedSize(28,28);b.setIconSize(QSize(17,17))
        b.setCheckable(check);b.setAccessibleName(tip)
        b.setFocusPolicy(Qt.NoFocus)
        self.buttons[key]=b;h.addWidget(b)
        return b
    def sync(self,*_):
        f=self.edit.currentCharFormat()
        for k,on in [('bold',f.fontWeight()>=QFont.DemiBold),('italic',f.fontItalic()),('underline',f.fontUnderline()),('strike',f.fontStrikeOut())]:
            self.buttons[k].setChecked(on)
        family=(f.fontFamilies() or ['默认字体'])[0]
        self.fonts.setCurrentIndex(max(0,self.fonts.findText(family)))
        size=f.fontPointSize()
        self.sizes.setCurrentText('%g'%(size if size else 11))
        ax=self.edit.alignment()
        k='alignC' if ax&Qt.AlignHCenter else 'alignR' if ax&Qt.AlignRight else 'alignJ' if ax&Qt.AlignJustify else 'alignL'
        self.align_button.setIcon(icon(k))
        lst=self.edit.textCursor().currentList()
        for name,val in LIST.items():self.buttons[name].setChecked(lst is not None and lst.format().style()==val)
        for key,brush in [('ink',f.foreground()),('marker',f.background())]:
            self.buttons[key].setIcon(icon(key,brush.color().name() if brush.style()==Qt.SolidPattern else None))
    def merge(self,f):
        self.edit.mergeCurrentCharFormat(f)
        self.edit.setFocus();self.sync()
    def toggle(self,name):
        old=self.edit.currentCharFormat();f=QTextCharFormat()
        if name=='bold':f.setFontWeight(QFont.Normal if old.fontWeight()>=QFont.DemiBold else QFont.Bold)
        elif name=='italic':f.setFontItalic(not old.fontItalic())
        elif name=='underline':f.setFontUnderline(not old.fontUnderline())
        elif name=='strike':f.setFontStrikeOut(not old.fontStrikeOut())
        self.merge(f)
    def font_change(self,s):
        f=QTextCharFormat()
        f.setFontFamilies([s if s!='默认字体' else 'Microsoft YaHei UI'])
        self.merge(f)
    def size_change(self,s):
        f=QTextCharFormat();f.setFontPointSize(float(s));self.merge(f)
    def choose_color(self,background):
        initial=self.edit.textBackgroundColor() if background else self.edit.textColor()
        if background and (not initial.isValid() or initial.name()=='#000000'):initial=QColor('#ffe397')
        c=QColorDialog.getColor(initial,self,'文字底色' if background else '文字颜色')
        if c.isValid():self.apply_color(c,background)
    def apply_color(self,c,bg=False):
        f=QTextCharFormat()
        (f.setBackground if bg else f.setForeground)(QColor(c));self.merge(f)
    def align(self,key):
        self.edit.setAlignment(ALIGN[key]);self.edit.setFocus();self.sync()
    def list_style(self,name):
        c=self.edit.textCursor()
        current=c.currentList()
        c.beginEditBlock()
        if current and current.format().style()==LIST[name]:
            start,end=c.selectionStart(),c.selectionEnd()
            b=c.document().findBlock(start)
            while b.isValid() and b.position()<=max(start,end-1):
                lst=b.textList()
                if lst:
                    lst.remove(b)
                    p=QTextCursor(b);fmt=b.blockFormat();fmt.setIndent(0);p.setBlockFormat(fmt)
                b=b.next()
        else:
            f=QTextListFormat();f.setIndent(1);f.setStyle(LIST[name]);c.createList(f)
        c.endEditBlock()
        self.edit.setTextCursor(c);self.edit.setFocus();self.sync()
    def clean(self):
        from richnote import make_link,safe_url
        c=self.edit.textCursor()
        if c.hasSelection():
            c.beginEditBlock()
            for a,b,old in fragments(c):
                p=QTextCursor(c.document());p.setPosition(a);p.setPosition(b,QTextCursor.KeepAnchor)
                url=safe_url(old.anchorHref());fmt=QTextCharFormat()
                p.setCharFormat(make_link(fmt,url) if url else fmt)
            c.endEditBlock()
        else:self.edit.setCurrentCharFormat(QTextCharFormat())
        self.edit.setFocus();self.sync()
