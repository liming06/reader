"""Plain data model for notes. No HTML or external resources are loaded from storage."""
from __future__ import annotations
import hashlib
import re
from PySide6.QtCore import Qt,QUrl,QBuffer,QIODevice
from PySide6.QtGui import (QColor,QFont,QImage,QTextBlockFormat,QTextCharFormat,QTextCursor,
    QTextDocument,QTextFormat,QTextImageFormat,QTextListFormat)
from PySide6.QtWidgets import QApplication

ALIGN={'left':Qt.AlignLeft,'center':Qt.AlignHCenter,'right':Qt.AlignRight,'justify':Qt.AlignJustify}
LIST={'bullet':QTextListFormat.ListDisc,'number':QTextListFormat.ListDecimal}
PREFIX='yanji:'
URLS=re.compile(r'(?i)(?<![a-z0-9_])(?:https?://|www\.|mailto:)[^\s<>"“”‘’「」【】。，；！？、（）]+')

def safe_url(s:str)->str:
    """Accept web links and simple email links, never a path or command."""
    if not isinstance(s,str):return ''
    s=s.strip()
    if not s or len(s)>8192 or re.search(r'[\x00-\x20\x7f\\]|%0[ad]',s,re.I):return ''
    if s.lower().startswith('www.'):s='https://'+s
    url=QUrl(s,QUrl.StrictMode)
    if not url.isValid() or url.userInfo():return ''
    if url.scheme() in ('http','https') and url.host():return s
    if url.scheme()=='mailto' and re.fullmatch(r'[^?@/:]+@[^?@/:]+\.[^?@/:]+',url.path()) and not url.hasQuery():return s
    return ''

def links(s):
    for m in URLS.finditer(s):
        raw=m.group(0).rstrip('.,;!?\'')
        while raw and raw[-1] in ')]}' and raw.count(raw[-1])>raw.count({')':'(',']':'[','}':'{'}[raw[-1]]):raw=raw[:-1]
        url=safe_url(raw)
        if url:yield m.start(),m.start()+len(raw),url

def make_link(fmt,href):
    fmt.setAnchor(True);fmt.setAnchorHref(href)
    fmt.setForeground(QColor('#389bff' if QApplication.palette().window().color().lightness()<128 else '#006bdc'))
    fmt.setFontUnderline(True)
    return fmt

def png_data(image):
    if image.isNull():raise ValueError('无法读取此图片。请尝试 PNG 或 JPEG。')
    buf=QBuffer();buf.open(QIODevice.WriteOnly)
    if not image.save(buf,'PNG'):raise ValueError('无法保存图片。')
    data=bytes(buf.data())
    return hashlib.sha256(data).hexdigest(),data

def image_run(cursor,key,image,width):
    if image.isNull():
        cursor.insertText('〔图片缺失〕',QTextCharFormat());return
    fmt=QTextImageFormat()
    name=PREFIX+key
    cursor.document().addResource(QTextDocument.ImageResource,QUrl(name),image)
    fmt.setName(name)
    width=max(1,min(int(width or image.width()),4096))
    fmt.setWidth(width);fmt.setHeight(max(1,round(width*image.height()/image.width())))
    cursor.insertImage(fmt)

def font_for(r):
    fmt=QTextCharFormat()
    if r.get('bold'):fmt.setFontWeight(QFont.Bold)
    if r.get('italic'):fmt.setFontItalic(True)
    if r.get('underline'):fmt.setFontUnderline(True)
    if r.get('strike'):fmt.setFontStrikeOut(True)
    if r.get('size'):fmt.setFontPointSize(max(6,min(float(r['size']),96)))
    if r.get('font'):fmt.setFontFamilies([r['font'][:128]])
    for key,fn in [('color',fmt.setForeground),('background',fmt.setBackground)]:
        if r.get(key) and re.fullmatch('#[0-9a-fA-F]{6}',r[key]):fn(QColor(r[key]))
    url=safe_url(r.get('href'))
    if url:make_link(fmt,url)
    return fmt

def insert_content(c,rich,images,max_width=0):
    active=None;kind=None
    for i,b in enumerate(rich.get('blocks',[])):
        block=QTextBlockFormat()
        block.setAlignment(ALIGN.get(b.get('align'),Qt.AlignLeft))
        if i:c.insertBlock(block,QTextCharFormat())
        elif c.block().length()<=1:c.setBlockFormat(block)
        name=b.get('list','')
        if name in LIST:
            if name!=kind or active is None:
                style=QTextListFormat()
                style.setIndent(1);style.setStyle(LIST[name])
                active=c.createList(style)
            else:active.add(c.block())
        else:active=None
        kind=name
        for r in b.get('runs',[]):
            if r.get('image'):
                k=r['image']
                image=QImage.fromData(images.get(k,b''),'PNG')
                width=r.get('width') or image.width()
                if max_width:width=min(width,max_width)
                image_run(c,k,image,width)
            else:c.insertText(r.get('text',''),font_for(r))

def load_rich(edit,rich,images,max_width=0):
    edit.clear()
    c=edit.textCursor()
    c.beginEditBlock()
    insert_content(c,rich,images,max_width)
    c.endEditBlock()
    c.movePosition(QTextCursor.Start)
    edit.setTextCursor(c)
    edit.document().clearUndoRedoStacks()
    edit.document().setModified(False)

def auto_link(r):
    if r.get('href') or not r.get('text'):return [r]
    s=r['text'];last=0;parts=[]
    for a,b,url in links(s):
        if a>last:parts.append(dict(r,text=s[last:a]))
        parts.append(dict(r,text=s[a:b],href=url,underline=True))
        last=b
    if last<len(s):parts.append(dict(r,text=s[last:]))
    return parts

def encode_rich(doc,images,detect=True):
    blocks=[];used={};has_rich=False;plain=[]
    block=doc.begin()
    while block.isValid():
        runs=[];text=[]
        al=block.blockFormat().alignment()
        align=next((k for k,v in ALIGN.items() if al&v),'left')
        lst=block.textList();kind=''
        if lst:kind='number' if lst.format().style() in (QTextListFormat.ListDecimal,QTextListFormat.ListLowerAlpha,QTextListFormat.ListUpperAlpha) else 'bullet'
        if kind or align!='left':has_rich=True
        it=block.begin()
        while not it.atEnd():
            fragment=it.fragment()
            it+=1
            if not fragment.isValid():continue
            fmt=fragment.charFormat()
            if fmt.isImageFormat():
                f=fmt.toImageFormat()
                k=f.name().removeprefix(PREFIX)
                if k not in images:raise ValueError('图片数据缺失，请移除此图片后重新插入。')
                used[k]=images[k]
                for _ in range(fragment.length()):
                    runs.append(dict(image=k,width=int(f.width()),height=int(f.height())))
                    text.append('〔图片〕')
                has_rich=True
                continue
            s=fragment.text()
            if not s:continue
            text.append(s)
            r={'text':s}
            if fmt.fontWeight()>=QFont.DemiBold:r['bold']=True
            if fmt.fontItalic():r['italic']=True
            if fmt.fontUnderline():r['underline']=True
            if fmt.fontStrikeOut():r['strike']=True
            if fmt.fontPointSize()>0:r['size']=round(fmt.fontPointSize(),1)
            if fmt.fontFamilies():r['font']=fmt.fontFamilies()[0]
            if fmt.foreground().style()==Qt.SolidPattern:r['color']=fmt.foreground().color().name()
            if fmt.background().style()==Qt.SolidPattern:r['background']=fmt.background().color().name()
            url=safe_url(fmt.anchorHref())
            if url:r['href']=url
            pieces=auto_link(r) if detect else [r]
            if any(len(item)>1 for item in pieces):has_rich=True
            runs.extend(pieces)
        blocks.append(dict(align=align,list=kind,runs=runs))
        plain.append(''.join(text))
        block=block.next()
    return '\n'.join(plain).strip(),({'blocks':blocks} if has_rich else {}),used
