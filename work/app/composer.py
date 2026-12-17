"""Formatting controls for both standalone thoughts and anchored annotations."""
from look import *
from richnote import (ALIGN,LIST,PREFIX,links,safe_url,make_link,encode_rich,load_rich,
                      image_run,png_data,auto_link,font_for)
import re
from functools import partial
import base64

paths.update({
    'hyperlink':'M10 13a5 5 0 0 0 7 0l4-4a5 5 0 0 0-7-7l-3 3 M14 11a5 5 0 0 0-7 0l-4 4a5 5 0 0 0 7 7l3-3',
    'photo':'M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2zM3 17l5-5 5 5M11 15l5-6 5 6M10 8a1.5 1.5 0 1 1-3 0 1.5 1.5 0 1 1 3 0',
    'clean':'M5 5h15 M12 5l-3 14M4 19h8M15 14l6 6M15 20l6-6',
    'bullet':'M4 6h1M4 12h1M4 18h1M9 6h12M9 12h12M9 18h12',
    'number':'M3 4l2-1v6M3 9h4M3 15q2-4 4-1 1 2-4 6h5M11 6h10M11 12h10M11 18h10',
    'alignL':'M3 5h18M3 10h12M3 15h18M3 20h10','alignC':'M3 5h18M6 10h12M3 15h18M7 20h10',
    'alignR':'M3 5h18M9 10h12M3 15h18M11 20h10','alignJ':'M3 5h18M3 10h18M3 15h18M3 20h18',
    'marker':'M3 17l3-3 4 4-3 3H3zM5 12l10-10 7 7-10 10zM13 21h9',
    'ink':'M5 18L11 3h2l6 15M8 12h8M3 21h18',
    'undo':'M9 5L3 11l6 6M3 11h10q8 0 8 7','redo':'M15 5l6 6-6 6M21 11H11q-8 0-8 7',
})

def plain_format(fmt):
    fmt=QTextCharFormat(fmt) if not fmt.isImageFormat() else QTextCharFormat()
    if fmt.isAnchor():
        fmt.setAnchor(False);fmt.setAnchorHref('')
        fmt.setFontUnderline(False);fmt.clearForeground()
    return fmt

class LinkSheet(QDialog):
    def __init__(self,edit,title,url):
        super().__init__(edit)
        self.setWindowTitle('编辑链接' if url else '插入链接')
        self.setMinimumWidth(420)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint,False)
        l=box(self,True,10,(21,19,21,17))
        l.addWidget(label('显示文字','heading'))
        self.title=QLineEdit(title)
        self.title.setPlaceholderText('留空则显示网址')
        l.addWidget(self.title)
        l.addWidget(label('链接地址','heading'))
        self.url=QLineEdit(url)
        self.url.setClearButtonEnabled(True)
        self.url.setPlaceholderText('https://…')
        if not url:
            sample=title.strip()
            if not safe_url(sample):sample=QApplication.clipboard().text().strip()
            if safe_url(sample):self.url.setText(sample)
        l.addWidget(self.url)
        self.hint=label('支持网页和邮箱地址','small')
        l.addWidget(self.hint)
        h=box()
        if url:h.addWidget(btn('移除链接',lambda:self.done(2)))
        h.addStretch()
        h.addWidget(btn('取消',self.reject))
        ok=btn('确定',self.accept,style='primary')
        ok.setDefault(True);h.addWidget(ok)
        l.addLayout(h)
        self.url.setFocus();self.url.selectAll()
    def accept(self):
        value=self.url.text().strip()
        if '@' in value and ':' not in value:value='mailto:'+value
        elif ':' not in value and '.' in value:value='https://'+value
        if not safe_url(value):
            self.hint.setText('请输入有效的网页链接或邮箱地址')
            self.hint.setStyleSheet('color:#e66151')
            self.url.setFocus();return
        self.url.setText(value);super().accept()

def link_range(c):
    c=QTextCursor(c)
    if c.hasSelection():return c
    def at(k):
        if k<0 or k>=c.document().characterCount()-1:return ''
        x=QTextCursor(c.document());x.setPosition(k)
        x.movePosition(QTextCursor.NextCharacter,QTextCursor.KeepAnchor)
        return x.charFormat().anchorHref()
    a=c.position()
    url=at(a) or at(a-1)
    if not url:return c
    b=a
    while at(a-1)==url:a-=1
    while at(b)==url:b+=1
    c.setPosition(a);c.setPosition(b,QTextCursor.KeepAnchor)
    return c

class ThoughtEdit(QTextEdit):
    def __init__(self,n,images):
        super().__init__()
        self.setObjectName('thought')
        self.setAcceptRichText(True)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setTabChangesFocus(True)
        self.setMinimumHeight(118)
        self.setUndoRedoEnabled(True)
        self.setAutoFormatting(QTextEdit.AutoNone)
        self.document().setIndentWidth(23)
        self.document().setDocumentMargin(6)
        self.images=dict(images)
        if n.get('rich'):load_rich(self,n['rich'],self.images)
        else:self.setPlainText(n.get('body',''))
        self.moveCursor(QTextCursor.End)
        self.setCurrentCharFormat(plain_format(self.currentCharFormat()))
        self.document().setModified(False)
        for key,slot in [('Ctrl+K',self.link_dialog),('Ctrl+Shift+I',self.choose_photos)]:
            s=QShortcut(QKeySequence(key),self)
            s.setContext(Qt.WidgetShortcut)
            s.activated.connect(slot)
    def payload(self):
        return encode_rich(self.document(),self.images)
    def insert_link(self,title,url,c=None):
        url=safe_url(url)
        if not url:raise ValueError('链接格式不正确。')
        if c is None:c=self.textCursor()
        fmt=plain_format(c.charFormat())
        c.insertText(title or url,make_link(QTextCharFormat(fmt),url))
        self.setTextCursor(c);self.setCurrentCharFormat(fmt)
        self.setFocus()
    def link_dialog(self,c=None):
        c=link_range(c or self.textCursor())
        title=c.selectedText()
        if '\ufffc' in title or '\u2029' in title:
            QMessageBox.information(self,'插入链接','请选择同一段中的文字，或把光标放在插入位置。');return
        url=c.charFormat().anchorHref() if c.hasSelection() else ''
        d=LinkSheet(self,title,url)
        result=d.exec()
        if result==1:self.insert_link(d.title.text().strip(),d.url.text(),c)
        elif result==2:
            fmt=QTextCharFormat()
            fmt.setAnchor(False);fmt.setAnchorHref('');fmt.setFontUnderline(False)
            fmt.setForeground(self.palette().text())
            c.mergeCharFormat(fmt)
            self.setTextCursor(c);self.setFocus()
    def choose_photos(self):
        names=QFileDialog.getOpenFileNames(self,'插入图片','','图片 (*.jpg *.jpeg *.png *.bmp *.gif *.webp *.tif *.tiff)')[0]
        if names:self.add_photos(names)
    def add_photos(self,names):
        failed=[]
        for p in names:
            reader=QImageReader(p)
            reader.setAutoTransform(True)
            try:self.insert_photo(reader.read())
            except ValueError:failed.append(short(p))
        if failed:QMessageBox.information(self,'无法插入','以下图片无法读取，请检查文件或图片大小。\n'+'\n'.join(failed[:10]))
    def insert_photo(self,image,width=None):
        if isinstance(image,QPixmap):image=image.toImage()
        if not isinstance(image,QImage) or image.isNull():raise ValueError('没有可用的图片')
        key,data=png_data(image)
        self.images[key]=data
        c=self.textCursor()
        c.beginEditBlock()
        if c.hasSelection():c.removeSelectedText()
        if c.positionInBlock():c.insertBlock(QTextBlockFormat(),QTextCharFormat())
        image_run(c,key,image,width or min(460,image.width()))
        c.insertBlock(QTextBlockFormat(),QTextCharFormat())
        c.endEditBlock()
        self.setTextCursor(c);self.setFocus();self.ensureCursorVisible()
    def image_at(self,pos):
        c=self.cursorForPosition(pos)
        for index in (c.position(),c.position()-1):
            if not 0<=index<self.document().characterCount()-1:continue
            x=QTextCursor(self.document());x.setPosition(index)
            x.movePosition(QTextCursor.NextCharacter,QTextCursor.KeepAnchor)
            if x.charFormat().isImageFormat():
                first=self.cursorRect(QTextCursor(x)).x()
                fmt=x.charFormat().toImageFormat()
                if pos.x()<=first+4 and pos.x()>=first-fmt.width()-4:return x
        return None
    def image_data(self,c):
        return self.images.get(c.charFormat().toImageFormat().name().removeprefix(PREFIX),b'')
    def resize_photo(self,c,w):
        img=QImage.fromData(self.image_data(c),'PNG')
        if img.isNull():return
        f=c.charFormat().toImageFormat()
        f.setWidth(w);f.setHeight(max(1,round(img.height()*w/img.width())))
        c.setCharFormat(f)
    def see_photo(self,c):
        from notepreview import show_picture
        show_picture(self,self.image_data(c))
    def copy_photo(self,c):
        QApplication.clipboard().setImage(QImage.fromData(self.image_data(c),'PNG'))
    def mouseMoveEvent(self,e):
        super().mouseMoveEvent(e)
        pt=e.position().toPoint()
        if self.anchorAt(pt):
            self.viewport().setCursor(Qt.PointingHandCursor if e.modifiers()&Qt.ControlModifier else Qt.IBeamCursor)
        elif self.image_at(pt):self.viewport().setCursor(Qt.PointingHandCursor)
        else:self.viewport().setCursor(Qt.IBeamCursor)
    def mouseReleaseEvent(self,e):
        url=safe_url(self.anchorAt(e.position().toPoint()))
        super().mouseReleaseEvent(e)
        if e.button()==Qt.LeftButton and url and e.modifiers()&Qt.ControlModifier:
            QDesktopServices.openUrl(QUrl(url))
    def mouseDoubleClickEvent(self,e):
        c=self.image_at(e.position().toPoint())
        if c:self.see_photo(c);return
        super().mouseDoubleClickEvent(e)
    def viewportEvent(self,e):
        if e.type()==QEvent.ToolTip:
            url=safe_url(self.anchorAt(e.pos()))
            if url:
                QToolTip.showText(e.globalPos(),escape(url)+'<br>按住 Ctrl 单击打开链接',self.viewport());return True
            if self.image_at(e.pos()):
                QToolTip.showText(e.globalPos(),'双击查看大图，右键调整大小',self.viewport());return True
        return super().viewportEvent(e)
    def contextMenuEvent(self,e):
        c=self.image_at(e.pos())
        if c:
            m=QMenu(self)
            m.addAction('查看原图',lambda:self.see_photo(c))
            m.addAction('复制图片',lambda:self.copy_photo(c))
            m.addSeparator()
            for name,width in [('小图',160),('中图',320),('大图',460),('适合编辑区',max(90,self.viewport().width()-24))]:
                m.addAction(name,partial(self.resize_photo,c,width))
            m.addSeparator();m.addAction('移除图片',c.removeSelectedText)
        else:
            m=self.createStandardContextMenu()
            m.addSeparator()
            url=safe_url(self.anchorAt(e.pos()))
            if url:
                m.addAction('打开链接',lambda:QDesktopServices.openUrl(QUrl(url)))
                m.addAction('复制链接地址',lambda:QApplication.clipboard().setText(url))
                m.addAction('修改或移除链接',lambda:self.link_dialog(self.cursorForPosition(e.pos())))
            else:m.addAction('插入链接\tCtrl+K',self.link_dialog)
            m.addAction('插入图片…',self.choose_photos)
        m.exec(e.globalPos());m.deleteLater()
    def canInsertFromMimeData(self,s):
        return bool(s and (s.hasImage() or s.hasUrls() or s.hasText() or s.hasHtml()))
    def insertFromMimeData(self,s):
        if not s:return
        if s.hasUrls():
            photos=[u.toLocalFile() for u in s.urls() if u.isLocalFile() and not u.toLocalFile().startswith(('//','\\\\')) and ext(u.toLocalFile()) in PAPER-{'.pdf'}]
            if photos:self.add_photos(photos);return
        if s.hasImage():
            try:
                self.insert_photo(s.imageData());return
            except ValueError:pass
        if s.hasHtml() and self.insert_safe_html(s.html()):return
        text=s.text()
        if not text and s.hasUrls():text='\n'.join(u.toString() for u in s.urls() if safe_url(u.toString()))
        c=self.textCursor()
        fmt=plain_format(c.charFormat())
        c.beginEditBlock()
        for r in auto_link({'text':text}):
            f=QTextCharFormat(fmt)
            if r.get('href'):make_link(f,r['href'])
            c.insertText(r['text'],f)
        c.endEditBlock()
        self.setTextCursor(c);self.setCurrentCharFormat(fmt)
    def insert_safe_html(self,html):
        # Keep simple formatting from the clipboard. Do not fetch linked assets.
        if not html or len(html)>34000000:return False
        from lxml import html as dom
        try:root=dom.fragment_fromstring(html,create_parent='div')
        except Exception:return False
        for el in list(root.iterdescendants()):
            if not isinstance(el.tag,str):continue
            if el.tag in ('style','script','object','iframe','video','embed','head','link','svg','meta','base','source'):
                el.drop_tree();continue
            if el.tag=='img':
                name=el.get('src','')
                if name.startswith('data:image/png;base64,'):
                    try:
                        data=base64.b64decode(name.split(',',1)[1],validate=True)
                        image=QImage.fromData(data,'PNG')
                        if not image.isNull():
                            key,data=png_data(image)
                            self.images[key]=data
                            name=PREFIX+key
                            self.document().addResource(QTextDocument.ImageResource,QUrl(name),image)
                    except ValueError:pass
                if name.startswith(PREFIX) and name[len(PREFIX):] in self.images:
                    w=el.get('width','460')
                    w=max(1,min(1024,int(w))) if re.fullmatch(r'[0-9]{1,4}',w) else 460
                    img=QImage.fromData(self.images[name[len(PREFIX):]],'PNG')
                    h=max(1,round(w*img.height()/max(1,img.width())))
                    el.attrib.clear();el.set('src',name);el.set('width',str(w));el.set('height',str(h))
                else:el.drop_tree()
                continue
            href=safe_url(el.get('href'))
            rules=el.get('style','').split(';')
            el.attrib.clear()
            if href:el.set('href',href)
            keep=[rule for rule in rules if re.fullmatch(r'\s*(font-weight|font-style|font-size|font-family|color|background-color|text-decoration|text-align)\s*:\s*[\w,\- .#\u4e00-\u9fff]+',rule,re.I)]
            if keep:el.set('style',';'.join(keep))
            if el.tag not in ('p','div','span','em','i','strong','b','s','u','a','ol','ul','li','br','h1','h2','h3','code','pre','sub','sup','strike','blockquote'):
                el.tag='span'
        if not root.text_content().strip() and not root.xpath('.//img'):return False
        text=dom.tostring(root,encoding='unicode',method='html')
        c=self.textCursor();c.insertHtml(text)
        self.setTextCursor(c);self.setCurrentCharFormat(plain_format(c.charFormat()))
        return True
    def dropEvent(self,e):
        if e.source() is self:return super().dropEvent(e)
        if self.canInsertFromMimeData(e.mimeData()):
            self.setTextCursor(self.cursorForPosition(e.position().toPoint()))
            self.insertFromMimeData(e.mimeData())
            e.setDropAction(Qt.CopyAction);e.accept()
        else:e.ignore()
    def keyPressEvent(self,e):
        if (e.matches(QKeySequence.Copy) or e.matches(QKeySequence.Cut)) and self.textCursor().hasSelection():
            from notepreview import _copy_fragment
            _copy_fragment(self.textCursor(),self.images)
            if e.matches(QKeySequence.Cut):self.textCursor().removeSelectedText()
            return
        if e.key() in (Qt.Key_Return,Qt.Key_Enter,Qt.Key_Space) and not e.modifiers():
            c=self.textCursor()
            if not c.hasSelection():
                if c.currentList() and c.block().length()==1 and e.key()!=Qt.Key_Space:
                    c.currentList().remove(c.block());c.setBlockFormat(QTextBlockFormat());return
                if c.charFormat().isAnchor() and (c.atBlockEnd() or not self._next_is_link(c)):
                    self.setCurrentCharFormat(plain_format(c.charFormat()))
        super().keyPressEvent(e)
    def _next_is_link(self,c):
        x=QTextCursor(c);x.movePosition(QTextCursor.NextCharacter,QTextCursor.KeepAnchor)
        return x.charFormat().isAnchor()
