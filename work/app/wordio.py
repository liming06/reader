"""DOCX body editor. Use the original package as the source of truth.

Simple paragraphs are editable. Structured objects are carried through as
protected spans, and unchanged paragraphs are copied intact. Never write to
the user's file here: the caller owns backups, conflict checks and atomic I/O.
"""
from __future__ import annotations

import io
import posixpath
import re
import zipfile
from copy import deepcopy
from dataclasses import dataclass
from urllib.parse import unquote

from lxml import etree as ET
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import (QColor, QFont, QImage, QTextBlockFormat, QTextCharFormat,
                           QTextCursor, QTextDocument, QTextFormat, QTextImageFormat)
from PySide6.QtWidgets import QWidget, QHBoxLayout, QToolButton, QMenu


W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
M = '{http://schemas.openxmlformats.org/officeDocument/2006/math}'
A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
XML_SPACE = '{http://www.w3.org/XML/1998/namespace}space'
BLOCK, RUN = int(QTextFormat.UserProperty) + 201, int(QTextFormat.UserProperty) + 202
ALIGNMENTS = {'left': Qt.AlignLeft, 'center': Qt.AlignHCenter,
              'right': Qt.AlignRight, 'both': Qt.AlignJustify}
SIMPLE = {W + t for t in ('t', 'rPr', 'tab', 'br', 'cr', 'noBreakHyphen', 'lastRenderedPageBreak')}
BODY = 'word/document.xml'
EMPTY_MARK = '\u2060'
IMAGE_MARK = '\ufffc'
BREAK = '\u2028'
_CONTROL = re.compile('[\\x00-\\x08\\x0b-\\x1f]')


def _xml(data):
    parser = ET.XMLParser(resolve_entities=False, load_dtd=False, no_network=True)
    root = ET.fromstring(data, parser)
    if root.getroottree().docinfo.doctype:
        raise ValueError('无法安全读取带 DTD 声明的文档。')
    return root


def _blank():
    """Small, valid, macro-free WordprocessingML package."""
    rel = 'http://schemas.openxmlformats.org/package/2006/relationships'
    kind = 'application/vnd.openxmlformats-officedocument.wordprocessingml.'
    target = io.BytesIO()
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', f"""
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
 <Default Extension="xml" ContentType="application/xml"/>
 <Override PartName="/word/document.xml" ContentType="{kind}document.main+xml"/>
 <Override PartName="/word/styles.xml" ContentType="{kind}styles+xml"/>
</Types>""")
        z.writestr('_rels/.rels', f'<Relationships xmlns="{rel}"><Relationship Id="rId1" Type="{R[1:-1]}/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr('word/_rels/document.xml.rels', f'<Relationships xmlns="{rel}"><Relationship Id="rId1" Type="{R[1:-1]}/styles" Target="styles.xml"/></Relationships>')
        z.writestr(BODY, f"""
<w:document xmlns:w="{W[1:-1]}"><w:body><w:p/><w:sectPr>
 <w:pgSz w:w="11906" w:h="16838"/>
 <w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="720" w:footer="720" w:gutter="0"/>
</w:sectPr></w:body></w:document>""")
        z.writestr('word/styles.xml', f"""
<w:styles xmlns:w="{W[1:-1]}">
 <w:style w:type="paragraph" w:default="1" w:styleId="Normal">
  <w:name w:val="Normal"/><w:qFormat/>
  <w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="宋体"/><w:sz w:val="24"/></w:rPr>
 </w:style>
</w:styles>""")
    return target.getvalue()


def _val(node, name, default=None):
    item = node.find(W + name) if node is not None else None
    return item.get(W + 'val', default) if item is not None else default


def _on(value):
    return str(value).lower() not in ('false', 'off', 'none', '0', 'no')


def _read_fmt(node):
    result = {}
    if node is not None:
        fonts = node.find(W + 'rFonts')
        if fonts is not None:
            face = fonts.get(W + 'eastAsia') or fonts.get(W + 'ascii') or fonts.get(W + 'hAnsi')
            if face:
                result['family'] = face
        for name in ('b', 'i', 'u', 'strike'):
            if node.find(W + name) is not None:
                result[name] = _on(_val(node, name, '1'))
        size = _val(node, 'sz', '')
        if size.isdigit() and 2 <= int(size) <= 600:
            result['sz'] = int(size)
        color = _val(node, 'color', '')
        if re.fullmatch('[0-9a-fA-F]{6}', color):
            result['color'] = color.upper()
        va = _val(node, 'vertAlign')
        if va:
            result['vertAlign'] = va
    return result


def _format(style, key):
    fmt = QTextCharFormat()
    fmt.setProperty(RUN, key)
    if style.get('family'):
        fmt.setFontFamilies([style['family']])
    fmt.setFontPointSize(style.get('sz', 24) / 2)
    fmt.setFontWeight(QFont.Bold if style.get('b') else QFont.Normal)
    fmt.setFontItalic(style.get('i', False))
    fmt.setFontUnderline(style.get('u', False))
    fmt.setFontStrikeOut(style.get('strike', False))
    if 'color' in style:
        fmt.setForeground(QColor('#' + style['color']))
    va = style.get('vertAlign')
    if va in ('superscript', 'subscript'):
        fmt.setVerticalAlignment(QTextCharFormat.AlignSuperScript if va == 'superscript'
                                 else QTextCharFormat.AlignSubScript)
    return fmt


def _appearance(fmt):
    color = fmt.foreground()
    return (fmt.fontWeight() >= QFont.DemiBold, fmt.fontItalic(), fmt.fontUnderline(),
            fmt.fontStrikeOut(), round((fmt.fontPointSize() or 12) * 2),
            'auto' if color.style() == Qt.NoBrush else color.color().name()[1:].upper(),
            {QTextCharFormat.AlignSuperScript: 'superscript',
             QTextCharFormat.AlignSubScript: 'subscript'}.get(fmt.verticalAlignment(), 'baseline'),
            (fmt.fontFamilies() or [''])[0])


def _run_text(node):
    codes = {W + 'br': BREAK, W + 'tab': '\t', W + 'cr': BREAK, W + 'noBreakHyphen': '\u2011'}
    return ''.join((x.text or '') if x.tag == W + 't' else codes.get(x.tag, '') for x in node).replace('\n', BREAK)


def _display(node):
    """Extract a local-only textual facsimile, without following references."""
    if node.tag == W + 'tbl':
        rows = ['   │   '.join(_display(c).strip() for c in tr.findall(W + 'tc'))
                for tr in node.findall(W + 'tr')]
        return '〔表格〕' + BREAK + BREAK.join(rows)
    if node.tag in (W + 't', M + 't', W + 'delText'):
        return node.text or ''
    if node.tag in (W + 'drawing', W + 'object', W + 'pict'):
        return '〔图形〕'
    if node.tag == W + 'tab':
        return '\t'
    if node.tag == W + 'br':
        return '〔分页〕' if node.get(W + 'type') == 'page' else BREAK
    if node.tag == W + 'footnoteReference':
        return '〔注' + node.get(W + 'id', '') + '〕'
    text = ''.join(_display(c) for c in node)
    if node.tag == W + 'p':
        return text + BREAK
    if node.tag == M + 'oMath':
        return '〔公式 ' + text + '〕'
    if node.tag == W + 'del':
        return '〔修订删除 ' + text + '〕'
    return text


def _field_delta(node):
    return sum({'begin': 1, 'end': -1}.get(e.get(W + 'fldCharType'), 0)
               for e in node.iter(W + 'fldChar'))


def _groups(nodes):
    """Keep complex fields (and citation result runs) inseparable."""
    level = 0
    group = []
    for node in nodes:
        group.append(node)
        level = max(0, level + _field_delta(node))
        if not level:
            yield group
            group = []
    if group:
        yield group


def _simple(node):
    return node.tag == W + 'r' and all(
        c.tag in SIMPLE and (c.tag != W + 'br' or c.get(W + 'type', 'textWrapping') == 'textWrapping')
        for c in node)


@dataclass
class _Span:
    text: str
    source: int
    style: dict
    image: bytes | None = None


@dataclass
class _Para:
    source: object
    style: dict
    align: str
    spans: list


def _snapshot(block):
    fmt = block.blockFormat()
    align = fmt.alignment()
    pieces = []
    it = block.begin()
    while not it.atEnd():
        frag = it.fragment()
        if frag.isValid():
            cf = frag.charFormat()
            pieces.append((cf.property(RUN) or 0, frag.text(), _appearance(cf)))
        it += 1
    return (fmt.property(BLOCK) or 0, next((k for k, v in ALIGNMENTS.items() if align & v), 'left'), pieces)


def _snapshots(editor):
    block = editor.document().begin()
    while block.isValid():
        yield _snapshot(block)
        block = block.next()


def _ordered(parent, tag, order):
    child = parent.find(W + tag)
    if child is None:
        later = set(order[order.index(tag)+1:])
        index = next((i for i, el in enumerate(parent)
                      if isinstance(el.tag, str) and el.tag.removeprefix(W) in later), len(parent))
        child = ET.Element(W + tag)
        parent.insert(index, child)
    return child


_RUN_ORDER = ('rStyle rFonts b bCs i iCs caps smallCaps strike dstrike outline shadow emboss imprint '
              'noProof snapToGrid vanish webHidden color spacing w kern position sz szCs highlight u '
              'effect bdr shd fitText vertAlign rtl cs em lang eastAsianLayout specVanish oMath rPrChange').split()
_PARA_ORDER = 'jc textDirection textAlignment textboxTightWrap outlineLvl divId cnfStyle rPr sectPr pPrChange'.split()


class WordModel:
    notice = '正文编辑 · 可修改文字及常用格式。表格、公式、图片、域和修订等仅预览，保留原件。'

    def __init__(self, raw=None):
        self.raw = _blank() if raw is None else bytes(raw)
        self.paras = []
        self.runs = {}
        self.locked = {}
        self.images = {}
        self.reason = ''
        self.baseline = None
        try:
            with zipfile.ZipFile(io.BytesIO(self.raw)) as z:
                self._read(z)
        except (zipfile.BadZipFile, KeyError, RuntimeError, ET.XMLSyntaxError) as exc:
            raise ValueError('无法读取此 Word 文件。请确认文件完整、未加密，并另存为标准 .docx 格式。') from exc

    def _read(self, z):
        entries = z.infolist()
        if len(entries) > 20000 or sum(e.file_size for e in entries) > 512 * 1024**2:
            raise ValueError('文档解压后过大，请先在 Word 中拆分。')
        names = z.namelist()
        if len(names) != len(set(names)):
            raise ValueError('文档中包含重复的打包文件，请先用 Word 另存为新的文档。')
        if z.getinfo(BODY).file_size > 32 * 1024**2:
            raise ValueError('文档正文过大，请先在 Word 中拆分。')
        self.root = _xml(z.read(BODY))
        body = self.root.find(W + 'body')
        if self.root.tag != W + 'document' or body is None:
            raise ValueError('暂不支持此文档格式，请另存为普通 Word 文档（.docx）。')
        if any(n.startswith('_xmlsignatures/') for n in names):
            self.reason = '此文档已签名，为保留签名仅支持阅读。'
        if 'word/settings.xml' in names:
            settings = _xml(z.read('word/settings.xml'))
            prot = settings.find(W + 'documentProtection')
            if prot is not None and _on(prot.get(W + 'enforcement', '0')):
                self.reason = '文档已设置编辑保护，仅支持阅读。'
            rev = settings.find(W + 'trackRevisions')
            if rev is not None and _on(rev.get(W + 'val', '1')):
                self.reason = '文档已开启修订跟踪，请在 Word 中修订或先关闭修订模式。'
        if self.reason:
            self.notice = self.reason
        self.default_style = {}
        self.stylemap = {}
        self.normal = 'Normal'
        if 'word/styles.xml' in names:
            styles = _xml(z.read('word/styles.xml'))
            self.default_style = _read_fmt(styles.find(W+'docDefaults/'+W+'rPrDefault/'+W+'rPr'))
            for style in styles.findall(W + 'style'):
                key = style.get(W + 'styleId')
                if key:
                    self.stylemap[key] = style
                    if style.get(W+'type') == 'paragraph' and _on(style.get(W+'default', '0')):
                        self.normal = key
        if 'word/_rels/document.xml.rels' in names:
            for rel in _xml(z.read('word/_rels/document.xml.rels')):
                if rel.get('TargetMode') == 'External' or not rel.get('Type', '').endswith('/image'):
                    continue
                path = posixpath.normpath(posixpath.join('word', unquote(rel.get('Target', '')))).lstrip('/')
                if path in names and z.getinfo(path).file_size <= 12 * 1024**2:
                    self.images[rel.get('Id')] = path
        self.end = []
        for group in _groups(list(body)):
            node = group[0]
            if node.tag == W + 'sectPr' and len(group) == 1:
                self.end.append(node)
            elif (len(group) != 1 or node.tag != W + 'p' or
                  node.find(W+'pPr/'+W+'sectPr') is not None):
                self.paras.append(_Para(None, {}, 'left', [self._lock(group, z, {}, True)]))
            else:
                self.paras.append(self._paragraph(node, z))
        if not self.paras:
            self.paras.append(_Para(None, {}, 'left', []))

    def _style(self, key):
        seen = set()
        attrs = {}
        while key in self.stylemap and key not in seen:
            seen.add(key)
            s = self.stylemap[key]
            attrs = _read_fmt(s.find(W + 'rPr')) | attrs
            key = _val(s, 'basedOn')
        return attrs

    def _lock(self, group, z, style, whole=False):
        key = -1 - len(self.locked)
        text = ''.join(_display(el) for el in group).rstrip(BREAK) or (
            '〔结构内容〕' if whole else EMPTY_MARK)
        image = None
        if text == '〔图形〕' and not whole:
            blip = next(group[0].iter(A + 'blip'), None)
            if blip is not None and blip.get(R + 'embed') in self.images:
                data = z.read(self.images[blip.get(R + 'embed')])
                if data.startswith((b'\x89PNG', b'\xff\xd8', b'GIF8', b'BM')):
                    image, text = data, IMAGE_MARK
        text = text.replace('\r\n', BREAK).replace('\r', BREAK).replace('\n', BREAK)
        self.locked[key] = group, text, whole
        return _Span(text, key, style, image)

    def _paragraph(self, node, z):
        prop = node.find(W + 'pPr')
        base = self.default_style | self._style(_val(prop, 'pStyle', self.normal))
        align = _val(prop, 'jc', 'left')
        spans = []
        for group in _groups(c for c in node if c.tag != W + 'pPr'):
            el = group[0]
            rp = el.find(W + 'rPr')
            style = base | self._style(_val(rp, 'rStyle')) | _read_fmt(rp)
            if len(group) == 1 and _simple(el):
                text = _run_text(el)
                if text:
                    key = 1 + len(self.runs)
                    self.runs[key] = el, _appearance(_format(style, key))
                    spans.append(_Span(text, key, style))
            else:
                spans.append(self._lock(group, z, style))
        return _Para(node, base, align, spans)

    def plain_text(self):
        return '\n'.join(''.join(s.text for s in p.spans) for p in self.paras).replace(
            BREAK, '\n').replace(EMPTY_MARK, '').replace(IMAGE_MARK, '〔图片〕')

    def load(self, editor):
        editor.setAcceptRichText(False)
        editor.clear()
        doc = editor.document()
        doc.setDocumentMargin(22)
        doc.setUndoRedoEnabled(False)
        cursor = QTextCursor(doc)
        for i, p in enumerate(self.paras, 1):
            bf = QTextBlockFormat()
            bf.setProperty(BLOCK, i)
            bf.setBottomMargin(7)
            bf.setLineHeight(138, QTextBlockFormat.ProportionalHeight.value)
            bf.setAlignment(ALIGNMENTS.get(p.align, Qt.AlignLeft))
            normal = _format(p.style, 0)
            if i == 1:
                cursor.setBlockFormat(bf)
                cursor.setBlockCharFormat(normal)
                cursor.setCharFormat(normal)
            else:
                cursor.insertBlock(bf, normal)
            for s in p.spans:
                if s.image:
                    image = QImage.fromData(s.image)
                    if not image.isNull():
                        url = QUrl('wordpreview://local/object' + str(-s.source))
                        doc.addResource(QTextDocument.ImageResource, url, image)
                        f = QTextImageFormat()
                        f.setName(url.toString())
                        scale = min(1.0, 380 / image.width(), 320 / image.height())
                        f.setWidth(image.width() * scale)
                        f.setHeight(image.height() * scale)
                        f.setProperty(RUN, s.source)
                        f.setToolTip('内嵌图片 · 原图保留')
                        cursor.insertImage(f)
                        continue
                cf = _format(s.style, s.source)
                if s.source < 0 and s.text != EMPTY_MARK:
                    cf.setBackground(QColor(96, 141, 180, 34))
                    cf.setToolTip('受保护的文档内容 · 可标注，请在 Word 中调整结构')
                cursor.insertText(s.text, cf)
        doc.setUndoRedoEnabled(True)
        doc.setModified(False)
        editor.setTextCursor(QTextCursor(doc))
        self.baseline = list(_snapshots(editor))

    def _make_run(self, key, text, look, base_style):
        if IMAGE_MARK in text or _CONTROL.search(text):
            raise ValueError('正文中有无法写入 Word 的对象或控制字符。请撤销相关改动。')
        run = ET.Element(W + 'r')
        baseline = _appearance(_format(base_style, 0))
        if key in self.runs:
            original, baseline = self.runs[key]
            if text == _run_text(original) and look == baseline:
                return deepcopy(original)
            run.attrib.update(original.attrib)
            if original.find(W + 'rPr') is not None:
                run.append(deepcopy(original.find(W + 'rPr')))
        for tag, old, new in zip(('b', 'i', 'u', 'strike', 'sz', 'color', 'vertAlign', 'rFonts'), baseline, look):
            if old == new:
                continue
            if tag == 'rFonts' and not new:
                continue
            rp = run.find(W + 'rPr')
            if rp is None:
                rp = ET.SubElement(run, W + 'rPr')
            item = _ordered(rp, tag, _RUN_ORDER)
            if tag == 'rFonts':
                for attr in ('eastAsia', 'ascii', 'hAnsi'):
                    item.attrib.pop(W + attr + 'Theme', None)
                    item.set(W + attr, new)
                continue
            if tag == 'color':
                item.attrib.clear()
            if tag == 'u':
                new = 'single' if new else 'none'
            elif isinstance(new, bool):
                new = '1' if new else '0'
            item.set(W + 'val', str(new))
        for part in re.split('(\t|\n|\u2028)', text):
            if part == '\t':
                ET.SubElement(run, W + 'tab')
            elif part in ('\n', BREAK):
                ET.SubElement(run, W + 'br')
            elif part:
                t = ET.SubElement(run, W + 't')
                if part[0].isspace() or part[-1].isspace():
                    t.set(XML_SPACE, 'preserve')
                t.text = part
        return run

    def _assemble(self, states):
        expected = list(self.locked)
        seen = []
        used = set()
        blocks = []
        protected = '请保留表格、图片、域、公式、书签及其他受保护内容。请撤销相关改动，或用 Word 修改这些内容。'
        for state in states:
            part, align, pieces = state
            src = self.paras[part-1] if 0 < part <= len(self.paras) else None
            unchanged = bool(src and state == self.baseline[part-1] and part not in used)
            para = ET.Element(W + 'p')
            if src and src.source is not None:
                if part not in used:
                    para.attrib.update(src.source.attrib)
                pr = src.source.find(W + 'pPr')
                if pr is not None:
                    para.append(deepcopy(pr))
            used.add(part)
            if align != (self.baseline[part-1][1] if src else 'left'):
                pr = para.find(W + 'pPr')
                if pr is None:
                    pr = ET.SubElement(para, W + 'pPr')
                _ordered(pr, 'jc', _PARA_ORDER).set(W+'val', align)
            base_style = src.style if src else self.default_style | self._style(self.normal)
            whole = False
            i = 0
            while i < len(pieces):
                key, text, look = pieces[i]
                i += 1
                if key >= 0:
                    if not unchanged:
                        para.append(self._make_run(key, text, look, base_style))
                    continue
                while i < len(pieces) and pieces[i][0] == key:
                    text += pieces[i][1]
                    i += 1
                if key not in self.locked:
                    raise ValueError(protected)
                content, original, whole = self.locked[key]
                seen.append(key)
                if whole:
                    if len(pieces) != 1 or text != original or not unchanged:
                        raise ValueError(protected)
                    blocks.extend(content)
                    break
                if text.count(original) != 1:
                    raise ValueError(protected)
                before, _, after = text.partition(original)
                if before:
                    para.append(self._make_run(0, before, look, base_style))
                if not unchanged:
                    for el in content:
                        para.append(deepcopy(el))
                if after:
                    para.append(self._make_run(0, after, look, base_style))
            if not whole:
                blocks.append(src.source if unchanged and src.source is not None else para)
        if seen != expected:
            raise ValueError(protected)
        return blocks

    def dump(self, editor):
        if self.baseline is None:
            raise ValueError('请先加载文档。')
        states = list(_snapshots(editor))
        if states == self.baseline:
            return self.raw
        if self.reason:
            raise ValueError(self.reason)
        blocks = self._assemble(states)
        doc = deepcopy(self.root)
        body = doc.find(W+'body')
        body[:] = [deepcopy(b) for b in blocks + self.end]
        payload = ET.tostring(doc, encoding='UTF-8', xml_declaration=True, standalone=True)
        dest = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(self.raw)) as old, zipfile.ZipFile(dest, 'w') as out:
            out.comment = old.comment
            for entry in old.infolist():
                data = payload if entry.filename == BODY else old.read(entry)
                out.writestr(deepcopy(entry), data)
        return dest.getvalue()

    def toolbar(self, editor):
        bar = QWidget()
        bar.setToolTip(self.notice)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(6, 2, 6, 2)
        layout.setSpacing(3)

        def button(label, tip, callback=None):
            b = QToolButton(bar)
            b.setText(label)
            b.setToolTip(tip)
            b.setAutoRaise(True)
            b.setFocusPolicy(Qt.NoFocus)
            if callback:
                b.clicked.connect(callback)
            layout.addWidget(b)
            return b

        def choose(label, hint, choices, handler):
            b = button(label, hint)
            m = QMenu(b)
            for name, value in choices:
                action = m.addAction(name)
                action.triggered.connect(lambda checked=False, v=value: handler(v))
            b.setMenu(m)
            b.setPopupMode(QToolButton.InstantPopup)

        def apply(name, value=None):
            if editor.isReadOnly() or self.reason:
                return
            old = editor.currentCharFormat()
            f = QTextCharFormat()
            if name == 'b':
                f.setFontWeight(QFont.Normal if old.fontWeight() >= QFont.DemiBold else QFont.Bold)
            elif name == 'i':
                f.setFontItalic(not old.fontItalic())
            elif name == 'u':
                f.setFontUnderline(not old.fontUnderline())
            elif name == 'size':
                f.setFontPointSize(value)
            elif name == 'family':
                f.setFontFamilies([value])
            elif name == 'color':
                f.setForeground(QColor(value))
            elif name == 'align':
                editor.setAlignment(value)
                editor.setFocus()
                return
            elif name == 'script':
                f.setVerticalAlignment(value)
            editor.mergeCurrentCharFormat(f)
            editor.setFocus()

        for letter, tip, code in [('B', '加粗', 'b'), ('I', '斜体', 'i'), ('U', '下划线', 'u')]:
            b = button(letter, tip, lambda checked=False, key=code: apply(key))
            font = b.font()
            font.setBold(code == 'b')
            font.setItalic(code == 'i')
            font.setUnderline(code == 'u')
            b.setFont(font)
        choose('字体', '设置中英文字体', [(name, name) for name in (
            '宋体', '黑体', '楷体', '仿宋', '微软雅黑', 'Times New Roman', 'Arial', 'Calibri', 'Consolas')],
            lambda v: apply('family', v))
        choose('字号', '文字大小', [(f'{v} 磅', v) for v in (8, 9, 10, 10.5, 11, 12, 14, 15, 16, 18, 20, 22, 24, 26, 28, 32, 36)],
               lambda v: apply('size', v))
        choose('字色', '文字颜色', [('黑色', '#000000'), ('灰色', '#66717e'), ('蓝色', '#1b60b8'),
                                  ('红色', '#bb3535'), ('绿色', '#157355'), ('紫色', '#6848ac')],
               lambda v: apply('color', v))
        choose('上下标', '设置上下标', [('普通', QTextCharFormat.AlignNormal), ('上标', QTextCharFormat.AlignSuperScript),
                                     ('下标', QTextCharFormat.AlignSubScript)], lambda v: apply('script', v))
        choose('对齐', '段落对齐', list(zip(('左对齐', '居中', '右对齐', '两端对齐'), ALIGNMENTS.values())),
               lambda v: apply('align', v))
        layout.addStretch(1)
        bar.setEnabled(not self.reason)
        return bar
