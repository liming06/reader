"""Finder-style file browser and non-editing Quick Look window."""
from margins import *
from margins import _Combo as MenuChoice
from editor import TextFile
from wordio import WordModel
import pymupdf

class PlainItem(QStyledItemDelegate):
    def paint(self,painter,opt,index):
        clean=QStyleOptionViewItem(opt)
        clean.state&=~(QStyle.State_Selected|QStyle.State_HasFocus)
        super().paint(painter,clean,index)

class Finder(Explorer):
    def __init__(self,win,sidebar=False):
        super().__init__(win)
        self.sidebar=sidebar
        self.setObjectName('tree' if sidebar else 'files')
        self.setIconSize(QSize(19,19) if sidebar else QSize(24,24))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setTextElideMode(Qt.ElideMiddle)
        self.setAllColumnsShowFocus(True)
        self.setItemDelegate(PlainItem(self))
        self.setAttribute(Qt.WA_MacShowFocusRect,False)
        self._hover=None
        self.setIndentation(15)
    def leaveEvent(self,e):
        self._hover=None
        self.viewport().update()
        super().leaveEvent(e)
    def mouseMoveEvent(self,e):
        item=self.itemAt(e.position().toPoint())
        if self._hover is not item:
            self._hover=item
            self.viewport().update()
        super().mouseMoveEvent(e)
    def clear(self):
        self._hover=None
        super().clear()
    def drawBranches(self,painter,rect,index):
        item=self.itemFromIndex(index)
        if not self.sidebar or not item or item.childIndicatorPolicy()!=QTreeWidgetItem.ShowIndicator:return
        painter.save();painter.setRenderHint(QPainter.Antialiasing)
        x=rect.right()-self.indentation()/2+1;y=rect.center().y()+1
        painter.setPen(QPen(QColor('#9d9ea6' if dark() else '#84878e'),1.6,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
        pts=((-3,-1.5),(0,1.5),(3,-1.5)) if item.isExpanded() else ((-1.5,-3),(1.5,0),(-1.5,3))
        painter.drawPolyline([QPointF(x+dx,y+dy) for dx,dy in pts])
        painter.restore()
    def drawRow(self,painter,opt,index):
        item=self.itemFromIndex(index)
        if item is None:return
        selected=item.isSelected()
        bg=None
        if selected:
            bg=('#3c4048' if dark() else '#dfe4ec') if self.sidebar else ('#284d78' if dark() else '#d9eaff')
        elif item is self._hover and item.flags()&Qt.ItemIsEnabled:
            bg='#34363c' if dark() else '#e9edf3'
        elif not self.sidebar and index.row()%2:
            bg='#292a2e' if dark() else '#f6f7f9'
        if bg:
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setBrush(QColor(bg));painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(QRectF(0,opt.rect.y()+1,self.viewport().width(),opt.rect.height()-2),8,8)
            painter.restore()
        clean=QStyleOptionViewItem(opt)
        clean.state&=~(QStyle.State_Selected|QStyle.State_HasFocus)
        super().drawRow(painter,clean,index)
    def keyPressEvent(self,e):
        i=self.currentItem()
        if i and e.modifiers()==Qt.NoModifier:
            if e.key()==Qt.Key_Space and getattr(i,'path',''):
                self.win.preview(self)
                return
            if e.key() in (Qt.Key_Return,Qt.Key_Enter):
                if self.sidebar:
                    if hasattr(i,'mode'):self.win.pick(i)
                    elif hasattr(i,'path'):self.win.open_file(i.path)
                else:self.win.activate(i)
                return
            if e.key()==Qt.Key_Backspace:
                self.win.go_up()
                return
        super().keyPressEvent(e)

class QuickLook(QDialog):
    def __init__(self,win,files,start):
        super().__init__(win)
        self.win=win;self.files=files;self.index=start
        self.setWindowTitle('快速查看')
        self.resize(min(900,win.width()-100),min(770,win.height()-54))
        l=box(self,True,10,(16,14,16,14))
        row=box(gap=5)
        self.symbol=label();row.addWidget(self.symbol)
        self.name=label('','title')
        self.name.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        row.addWidget(self.name,1)
        self.prev=btn('',lambda:self.move_file(-1),'left','上一个文件')
        self.next=btn('',lambda:self.move_file(1),'right','下一个文件')
        row.addWidget(self.prev);row.addWidget(self.next)
        row.addWidget(btn('打开',self.accept,style='primary'))
        row.addWidget(btn('',self.reject,'x','关闭  Space'))
        l.addLayout(row)
        self.content=QStackedWidget()
        self.text=QPlainTextEdit();self.text.setReadOnly(True)
        self.text.setFocusPolicy(Qt.NoFocus)
        self.image=QLabel();self.image.setAlignment(Qt.AlignCenter)
        self.image.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored)
        self.content.addWidget(self.text);self.content.addWidget(self.image)
        l.addWidget(self.content,1)
        self.info=label('','dim')
        l.addWidget(self.info)
        for b in self.findChildren(QPushButton):b.setFocusPolicy(Qt.NoFocus)
        self.picture=QImage()
        self.move_file(0)
    def move_file(self,delta):
        self.index=max(0,min(len(self.files)-1,self.index+delta))
        self.prev.setEnabled(self.index>0);self.next.setEnabled(self.index+1<len(self.files))
        p=self.files[self.index]
        self.path=p
        self.name.setText(short(p))
        self.symbol.setPixmap(fileicon(p).pixmap(25,25))
        self.picture=QImage()
        self.content.setCurrentIndex(0)
        self.text.clear()
        desc=self.win.lib.meta(p)['description'].strip()
        detail=kind(p)
        try:
            s=ext(p)
            if os.path.isdir(p):
                paths=entries(p)
                detail=f'文件夹   ·   {len(paths)} 项'
                self.text.setPlainText('\n'.join(x.name for x in paths[:600]))
            elif s=='.pdf':
                with pymupdf.open(p) as pdf:
                    detail=f'PDF   ·   第 1 页，共 {pdf.page_count} 页'
                    pg=pdf[0];scale=min(2.4,1800/max(pg.rect.width,pg.rect.height))
                    pix=pg.get_pixmap(matrix=pymupdf.Matrix(scale,scale),colorspace=pymupdf.csRGB,alpha=False)
                    self.picture=QImage(pix.samples_mv,pix.width,pix.height,pix.stride,QImage.Format_RGB888).copy()
            elif s in PAPER:
                r=QImageReader(p);r.setAutoTransform(True)
                self.picture=r.read()
                if self.picture.isNull():raise ValueError('无法读取图片')
            elif s=='.docx' and os.path.getsize(p)<64*1024*1024:
                self.text.setPlainText(WordModel(Path(p).read_bytes()).plain_text()[:120000])
            elif s in TEXT and os.path.getsize(p)<15*1024*1024:
                self.text.setPlainText(TextFile(Path(p).read_bytes()).text[:120000])
            else:self.text.setPlainText(desc or '这个文件暂不支持快速预览。')
            if not self.picture.isNull():
                self.content.setCurrentIndex(1);self.update_picture()
            elif os.path.isfile(p):detail+='   ·   '+size_str(os.path.getsize(p))
        except Exception:
            self.text.setPlainText('暂时无法预览，请打开文件查看。')
        self.info.setText(detail+'      '+(clip(desc.replace('\n',' '),36) if desc else '左右键切换文件，空格返回'))
    def keyPressEvent(self,e):
        if e.key() in (Qt.Key_Space,Qt.Key_Escape):self.reject()
        elif e.key() in (Qt.Key_Left,Qt.Key_Up):self.move_file(-1)
        elif e.key() in (Qt.Key_Right,Qt.Key_Down):self.move_file(1)
        elif e.key() in (Qt.Key_Enter,Qt.Key_Return):self.accept()
        else:super().keyPressEvent(e)
    def resizeEvent(self,e):
        super().resizeEvent(e)
        self.update_picture()
    def update_picture(self):
        if not self.picture.isNull():
            self.image.setPixmap(QPixmap.fromImage(self.picture).scaled(self.content.size(),Qt.KeepAspectRatio,Qt.SmoothTransformation))

class SearchField(QLineEdit):
    def focusInEvent(self,e):
        super().focusInEvent(e);self.refresh_border(True)
    def focusOutEvent(self,e):
        super().focusOutEvent(e);self.refresh_border(False)
    def refresh_border(self,on):
        parent=self.parentWidget()
        if parent:
            parent.setProperty('active',on)
            parent.style().unpolish(parent);parent.style().polish(parent)

class TabStrip(QTabBar):
    def tabInserted(self,index):
        super().tabInserted(index)
        if index:
            b=btn('',ico='x',tip='关闭标签页',style='closeTab')
            b.setFixedSize(19,19);b.setIconSize(QSize(13,13))
            self.setTabButton(index,QTabBar.RightSide,b)
            b.clicked.connect(lambda:self.close_button(b))
        self.setVisible(self.count()>1)
    def tabRemoved(self,index):
        super().tabRemoved(index)
        self.setVisible(self.count()>1)
    def close_button(self,b):
        for i in range(1,self.count()):
            if self.tabButton(i,QTabBar.RightSide)==b:self.tabCloseRequested.emit(i);break
    def mouseReleaseEvent(self,e):
        if e.button()==Qt.MiddleButton:
            i=self.tabAt(e.position().toPoint())
            if i>0:self.tabCloseRequested.emit(i)
        else:super().mouseReleaseEvent(e)
