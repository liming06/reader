"""Text, code and DOCX editor. No filesystem writes are performed here."""
from __future__ import annotations

import codecs
import hashlib
import re
from bisect import bisect_left
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

from PySide6.QtCore import QEvent, QRect, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor, QFont, QPainter, QPalette, QSyntaxHighlighter, QTextCharFormat,
    QTextCursor, QTextDocument,
)
from PySide6.QtWidgets import (
    QCheckBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
    QSizePolicy, QTextEdit, QVBoxLayout, QWidget,
)


def _dark(widget):
    return widget.palette().color(QPalette.ColorRole.Base).lightness() < 125


def _raw_text(doc):
    # toPlainText converts non-breaking spaces to ordinary spaces.
    return doc.toRawText().replace("\u2029", "\n")


class TextFile:
    """Keep a reversible codec, BOM, final newline and line delimiters."""
    def __init__(self, raw):
        self.raw = raw
        self.bom = b""
        for bom, encoding in (
            (codecs.BOM_UTF8, "utf-8"), (codecs.BOM_UTF32_BE, "utf-32-be"),
            (codecs.BOM_UTF32_LE, "utf-32-le"), (codecs.BOM_UTF16_LE, "utf-16-le"),
            (codecs.BOM_UTF16_BE, "utf-16-be"),
        ):
            if raw.startswith(bom):
                self.bom = bom
                candidates = (encoding,)
                break
        else:
            candidates = ("utf-8", "gb18030")
        source = raw[len(self.bom):]
        for codec in candidates:
            try:
                data = source.decode(codec)
                if data.encode(codec) == source:
                    self.codec = codec
                    break
            except UnicodeError:
                pass
        else:
            raise ValueError("无法无损识别文件编码。请在原程序中转为 UTF-8 后再打开。")
        if re.search(r"[\x00-\x07\x0e-\x1a\x1c-\x1f]", data):
            raise ValueError("此文件含二进制数据，无法在文本编辑器中安全打开。")
        chunks = re.split(r"(\r\n|\r|\n|\u2029)", data)
        self.lines = chunks[0::2]
        self.eols = chunks[1::2]
        self.text = "\n".join(self.lines)
        endings = Counter(self.eols)
        self.eol = endings.most_common(1)[0][0] if endings else "\r\n"
        eol_name = {"\n": "LF", "\r": "CR", "\r\n": "CRLF", "\u2029": "PS"}[self.eol]
        if len(endings) > 1:
            eol_name = "混合换行"
        self.label = codec.upper() + (" BOM" if self.bom else "") + "  ·  " + eol_name

    def encode(self, text):
        if text == self.text:
            return self.raw
        if len(set(self.eols)) > 1:
            # Reuse original delimiters for unchanged lines even after insertion.
            lines = text.split("\n")
            ends = [self.eol] * (len(lines) - 1)
            for kind, i, stop, j, end in SequenceMatcher(None, self.lines, lines).get_opcodes():
                if kind in ("equal", "replace"):
                    for a, b in zip(range(i, min(stop, len(self.eols))), range(j, min(end, len(ends)))):
                        ends[b] = self.eols[a]
            text = "".join(a + b for a, b in zip(lines, ends)) + lines[-1]
        elif self.eol != "\n":
            text = text.replace("\n", self.eol)
        try:
            return self.bom + text.encode(self.codec)
        except UnicodeEncodeError as exc:
            raise ValueError(f"新增字符无法用原编码 {self.codec.upper()} 保存。请移除这些字符后重试。") from exc


class Snapshot:
    """An immutable view. Qt positions count UTF-16 units, Python counts code points."""
    def __init__(self, text):
        self.text = text
        self.hash = hashlib.blake2s(text.encode("utf-8"), digest_size=12).hexdigest()
        self.wide = [m.start() for m in re.finditer(r"[\U00010000-\U0010ffff]", text)]
        self.wide_qt = [p + i for i, p in enumerate(self.wide)]

    def qt(self, position):
        return position + bisect_left(self.wide, position)

    def py(self, position):
        return position - bisect_left(self.wide_qt, position)

    def locate(self, anchor):
        if not isinstance(anchor, dict) or anchor.get("kind") != "text":
            return None
        q = anchor.get("quote")
        if not q or not isinstance(q, str):
            return None
        old = anchor.get("start", -1)
        if self.hash == anchor.get("version") and isinstance(old, int) and old >= 0 and self.text.startswith(q, old):
            return self.qt(old), self.qt(old + len(q))
        # After edits, never choose an occurrence by its previous offset alone.
        before = anchor.get("before", "")
        after = anchor.get("after", "")
        if not isinstance(before, str) or not isinstance(after, str):
            return None
        context = before + q + after
        found = self.text.find(context)
        if found >= 0:
            if self.text.find(context, found + 1) != -1:
                return None
            at = found + len(before)
            return self.qt(at), self.qt(at + len(q))
        best, score, ties = -1, -1, 0
        at = self.text.find(q)
        count = 0
        while at >= 0:
            # A heavily repeated short token is not sufficient evidence.
            count += 1
            if count > 4096:
                return None
            end = at + len(q)
            left = right = 0
            while left < min(at, len(before)) and self.text[at - left - 1] == before[-left - 1]:
                left += 1
            while right < min(len(self.text) - end, len(after)) and self.text[end + right] == after[right]:
                right += 1
            rank = left + right
            if rank > score:
                best, score, ties = at, rank, 1
            elif rank == score:
                ties += 1
            at = self.text.find(q, at + 1)
        if ties != 1:
            return None
        if len(q.strip()) < 4 and (before or after) and not score:
            return None
        return self.qt(best), self.qt(best + len(q))


class Numbers(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor

    def paintEvent(self, event):
        edit = self.editor
        painter = QPainter(self)
        painter.setFont(edit.font())
        painter.fillRect(event.rect(), QColor("#252d3a" if _dark(edit) else "#f4f6fa"))
        block = edit.firstVisibleBlock()
        current = edit.textCursor().blockNumber()
        h = edit.fontMetrics().height()
        while block.isValid():
            top = round(edit.blockBoundingGeometry(block).translated(edit.contentOffset()).top())
            if top > event.rect().bottom():
                break
            if block.isVisible() and top + h >= event.rect().top():
                color = ("#9dbdff" if _dark(edit) else "#3665bc") if current == block.blockNumber() else (
                    "#99a8ba" if _dark(edit) else "#8490a1")
                painter.setPen(QColor(color))
                painter.drawText(0, top, self.width() - 9, h,
                                 Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                                 str(block.blockNumber() + 1))
            block = block.next()
        painter.end()


class CodeEdit(QPlainTextEdit):
    def __init__(self, code):
        super().__init__()
        self.code = code
        self.gutter = Numbers(self)
        if code:
            self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            self.setFont(QFont("Consolas", 12))
        self.document().setDocumentMargin(8)
        self.setCenterOnScroll(True)
        self.blockCountChanged.connect(self._size_gutter)
        self.updateRequest.connect(self._update_gutter)
        self.cursorPositionChanged.connect(self.gutter.update)
        self._size_gutter()

    def _size_gutter(self, *_):
        digit_width = self.fontMetrics().horizontalAdvance("0")
        width = 18 + digit_width * max(2, len(str(self.blockCount())))
        self.setTabStopDistance(4 * self.fontMetrics().horizontalAdvance(" "))
        if self.viewportMargins().left() != width:
            self.setViewportMargins(width, 0, 0, 0)
        bounds = self.contentsRect()
        self.gutter.setGeometry(QRect(bounds.left(), bounds.top(), width, bounds.height()))

    def _update_gutter(self, rect, dy):
        if dy:
            self.gutter.scroll(0, dy)
        else:
            self.gutter.update(0, rect.y(), self.gutter.width(), rect.height())

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange and hasattr(self, "gutter"):
            self._size_gutter()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._size_gutter()

    def keyPressEvent(self, event):
        if self.code and not self.isReadOnly() and event.modifiers() in (
                Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier):
            cursor = self.textCursor()
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not cursor.hasSelection():
                lead = re.match(r"[ \t]*", cursor.block().text()).group()
                cursor.beginEditBlock()
                cursor.insertText("\n" + lead[:cursor.positionInBlock()])
                cursor.endEditBlock()
                self.setTextCursor(cursor)
                return
            if event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                outdent = event.key() == Qt.Key.Key_Backtab or bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                if not cursor.hasSelection() and not outdent:
                    cursor.insertText(" " * (4 - cursor.positionInBlock() % 4))
                else:
                    first = self.document().findBlock(cursor.selectionStart())
                    last = self.document().findBlock(max(cursor.selectionStart(), cursor.selectionEnd() - 1))
                    line = first
                    work = QTextCursor(first)
                    work.beginEditBlock()
                    while line.isValid():
                        work.setPosition(line.position())
                        if outdent:
                            n = len(re.match(r"\t| {0,4}", line.text()).group())
                            work.setPosition(line.position() + n, QTextCursor.MoveMode.KeepAnchor)
                            work.removeSelectedText()
                        else:
                            work.insertText("    ")
                        if line == last:
                            break
                        line = line.next()
                    work.endEditBlock()
                    if cursor.hasSelection():
                        cursor.setPosition(first.position())
                        cursor.setPosition(last.position() + last.length() - 1, QTextCursor.MoveMode.KeepAnchor)
                self.setTextCursor(cursor)
                return
        super().keyPressEvent(event)


class Syntax(QSyntaxHighlighter):
    """Lex whole documents to respect multiline strings, HTML scripts and comments."""
    def __init__(self, editor, suffix):
        from pygments.lexers.html import HtmlLexer
        from pygments.lexers.matlab import MatlabLexer
        from pygments.lexers.python import PythonLexer
        from pygments.token import Comment, Keyword, Name, Number, Operator, String

        self.editor = editor
        self.styles = [
            (Comment, "#667a83", "#99aeb0"), (Keyword, "#7d3abb", "#d3a3ff"),
            (String, "#15734d", "#88d6ad"), (Number, "#af4c10", "#ffc88d"),
            (Name.Tag, "#8137ad", "#ceacff"), (Name.Attribute, "#9c4e18", "#ffc191"),
            (Name.Builtin, "#245bb4", "#8fbcff"), (Name.Function, "#235bb6", "#91baff"),
            (Name.Class, "#006975", "#5cd5cf"), (Operator, "#953357", "#ff96bc"),
        ]
        self.lexer = (MatlabLexer if suffix == ".m" else
                      HtmlLexer if suffix in (".html", ".htm") else PythonLexer)()
        self.spans = {}
        super().__init__(editor.document())
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(220)
        self.timer.timeout.connect(self.refresh)
        editor.document().contentsChange.connect(self._on_change)
        self.refresh()

    def _on_change(self, position, removed, added):
        if removed or added:
            self.timer.start()

    def refresh(self):
        text = _raw_text(self.editor.document())
        spans = {}
        # Bound parsing time for generated data files and single-line bundles.
        if len(text) <= 250_000 and all(len(line) <= 10_000 for line in text.split("\n")):
            dark = _dark(self.editor)
            color = {}
            for typ, light, night in self.styles:
                fmt = QTextCharFormat()
                fmt.setForeground(QColor(night if dark else light))
                color[typ] = fmt
            pos = Snapshot(text)
            line, start = 0, 0
            for offset, token, value in self.lexer.get_tokens_unprocessed(text):
                fmt = next((fmt for typ, fmt in color.items() if token in typ), None)
                for i, part in enumerate(value.split("\n")):
                    if i:
                        line += 1
                        offset += 1
                        start = pos.qt(offset)
                    if part and fmt:
                        first = pos.qt(offset)
                        spans.setdefault(line, []).append((first - start, pos.qt(offset + len(part)) - first, fmt))
                    offset += len(part)
        self.spans = spans
        self.rehighlight()

    def highlightBlock(self, text):
        for start, size, fmt in self.spans.get(self.currentBlock().blockNumber(), ()):
            self.setFormat(start, size, fmt)


def _button(row, text, callback, tip=""):
    btn = QPushButton(text)
    btn.setAutoDefault(False)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if tip:
        btn.setToolTip(tip)
    btn.clicked.connect(lambda checked=False: callback())
    row.addWidget(btn)
    return btn


class Editor(QWidget):
    annotate = Signal(dict)
    changed = Signal(bool)
    save_requested = Signal()
    clicked = Signal(int)
    save_as_requested = Signal()

    def __init__(self, path: str, raw: bytes):
        super().__init__()
        self.path = path
        self.dirty = False
        self.notes = []
        self._ranges = []
        self._snapshot = None
        self._press = None
        self.word = None
        self.format_bar = None
        self.syntax = None
        self.suffix = Path(path).suffix.lower()
        self.code = self.suffix not in {".txt", ".md", ".markdown", ".rst", ".docx"}
        if self.suffix == ".docx":
            from wordio import WordModel
            self.word = WordModel(raw) if raw else WordModel()
            self.edit = QTextEdit()
            # Preserve actual Word text colors on paper, including in dark UI mode.
            self.edit.setStyleSheet("QTextEdit { background: #ffffff; color: #242930; }")
            self.edit.setAcceptRichText(False)
            self.edit.document().setDocumentMargin(22)
            self.word.load(self.edit)
            self.format_bar = self.word.toolbar(self.edit)
            label = "Word  ·  DOCX"
        else:
            self.file = TextFile(raw)
            self.edit = CodeEdit(self.code)
            self.edit.setPlainText(self.file.text)
            if _raw_text(self.edit.document()) != self.file.text:
                raise ValueError("此文件含无法无损编辑的特殊符号，请在原程序中打开。")
            if self.suffix in (".py", ".pyw", ".html", ".htm", ".m"):
                self.syntax = Syntax(self.edit, self.suffix)
            label = self.file.label
        self.edit.setAcceptDrops(False)
        self.edit.installEventFilter(self)
        self.edit.viewport().installEventFilter(self)
        self.edit.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.edit.customContextMenuRequested.connect(self._context_menu)
        self.edit.document().setModified(False)
        self.setFocusProxy(self.edit)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        bar = QHBoxLayout()
        bar.setContentsMargins(8, 6, 8, 6)
        bar.setSpacing(5)
        self.mode = _button(bar, "编辑", lambda: self.set_editable(self.edit.isReadOnly()))
        self.save = _button(bar, "保存", self.save_requested.emit, "保存修改  Ctrl+S")
        self.save.setEnabled(False)
        _button(bar, "另存为", self.save_as_requested.emit, "保存到新文件")
        _button(bar, "查找", self.find, "查找  Ctrl+F  ·  编辑模式可替换")
        bar.addStretch(1)
        self.add = _button(bar, "记想法", self._annotate, "选择文字或代码后添加想法  Ctrl+M")
        self.add.setObjectName("primary")
        self.add.setEnabled(False)
        layout.addLayout(bar)
        if self.format_bar is not None:
            layout.addWidget(self.format_bar)
            self.notice = QLabel(self.word.reason or "表格、公式、图片、域和修订等仅供预览，请在 Word 中修改。")
            self.notice.setObjectName("small")
            self.notice.setWordWrap(True)
            self.notice.setContentsMargins(10, 0, 10, 6)
            layout.addWidget(self.notice)
        self._build_search()
        layout.addWidget(self.search)
        layout.addWidget(self.edit, 1)
        status = QHBoxLayout()
        status.setContentsMargins(10, 4, 10, 4)
        self.where = QLabel()
        self.where.setObjectName("small")
        self.where.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        status.addWidget(self.where, 1)
        self.info = QLabel(label)
        self.info.setObjectName("small")
        if self.word is not None:
            self.info.setToolTip(self.word.notice)
        status.addWidget(self.info)
        layout.addLayout(status)
        self.refresh = QTimer(self)
        self.refresh.setSingleShot(True)
        self.refresh.setInterval(280)
        self.refresh.timeout.connect(self._mark_notes)
        self.edit.document().contentsChange.connect(self._invalidate)
        self.edit.document().modificationChanged.connect(self._modified)
        self.edit.cursorPositionChanged.connect(self._status)
        self.edit.selectionChanged.connect(self._status)
        self.set_editable(False)

    def _invalidate(self, position, removed, added):
        if removed or added:
            self._snapshot = None
            self._ranges = []
            if self.notes:
                self.refresh.start()

    def _snap(self):
        if self._snapshot is None:
            self._snapshot = Snapshot(_raw_text(self.edit.document()))
        return self._snapshot

    def _status(self):
        c = self.edit.textCursor()
        mode = "阅读" if self.edit.isReadOnly() else "编辑"
        if self.dirty:
            mode += " · 未保存"
        unit = "段" if self.word is not None else "行"
        self.where.setText(f"{mode}    第 {c.blockNumber()+1} {unit}，第 {c.positionInBlock()+1} 列")
        self.add.setEnabled(c.hasSelection())

    def _modified(self, dirty):
        if dirty != self.dirty:
            self.dirty = dirty
            self.save.setEnabled(dirty)
            self._status()
            self.changed.emit(dirty)

    def saved(self):
        self.edit.document().setModified(False)
        self._modified(False)

    def dump(self) -> bytes:
        if self.word is not None:
            return self.word.dump(self.edit)
        return self.file.encode(_raw_text(self.edit.document()))

    def set_editable(self, enabled: bool):
        if self.word is not None and self.word.reason:
            enabled = False
            self.mode.setEnabled(False)
        self.edit.setReadOnly(not enabled)
        self.mode.setText("阅读" if enabled else "编辑")
        self.mode.setToolTip("切回阅读模式，保留未保存的修改" if enabled else "进入编辑模式，保存时才会修改文件")
        if self.format_bar is not None:
            self.format_bar.setVisible(enabled)
            self.notice.setVisible(enabled or bool(self.word.reason))
            self.mode.setToolTip(self.mode.toolTip() + "\n" + self.word.notice)
        self.replace_row.setVisible(enabled)
        self._status()
        self.edit.setFocus()

    def _annotate(self):
        anchor = self.selection()
        if anchor:
            self.annotate.emit(anchor)

    def _context_menu(self, point):
        menu = self.edit.createStandardContextMenu()
        menu.addSeparator()
        add = menu.addAction("记想法\tCtrl+M")
        add.setEnabled(self.edit.textCursor().hasSelection())
        add.triggered.connect(self._annotate)
        menu.addAction("查找\tCtrl+F").triggered.connect(self.find)
        menu.exec(self.edit.viewport().mapToGlobal(point))
        menu.deleteLater()

    def selection(self):
        cursor = self.edit.textCursor()
        if not cursor.hasSelection():
            return None
        snap = self._snap()
        start, end = snap.py(cursor.selectionStart()), snap.py(cursor.selectionEnd())
        quote = snap.text[start:end]
        if not quote:
            return None
        first = self.edit.document().findBlock(cursor.selectionStart()).blockNumber() + 1
        last = self.edit.document().findBlock(cursor.selectionEnd() - 1).blockNumber() + 1
        unit = "段" if self.word is not None else "行"
        lines = str(first) if first == last else f"{first}–{last}"
        return {"kind": "text", "quote": quote, "label": f"第 {lines} {unit}",
                "start": start, "end": end, "line": first, "version": snap.hash,
                "before": snap.text[max(0, start - 64):start], "after": snap.text[end:end + 64]}

    def jump(self, anchor: dict):
        pos = self._snap().locate(anchor)
        if not pos:
            return False
        cursor = QTextCursor(self.edit.document())
        cursor.setPosition(pos[0])
        cursor.setPosition(pos[1], QTextCursor.MoveMode.KeepAnchor)
        self.edit.setTextCursor(cursor)
        self.edit.setFocus()
        if isinstance(self.edit, QPlainTextEdit):
            self.edit.centerCursor()
        else:
            self.edit.ensureCursorVisible()
        return True

    def set_notes(self, notes):
        self.notes = list(notes)
        self._mark_notes()

    def _mark_notes(self):
        self._ranges = []
        marks = []
        dark = _dark(self.edit)
        for note in self.notes:
            position = self._snap().locate(note.get("anchor"))
            if not position:
                continue
            a, b = position
            self._ranges.append((a, b, note["id"]))
            mark = QTextEdit.ExtraSelection()
            mark.cursor = QTextCursor(self.edit.document())
            mark.cursor.setPosition(a)
            mark.cursor.setPosition(b, QTextCursor.MoveMode.KeepAnchor)
            color = QColor(note.get("color") or "#ffdb69")
            if not color.isValid():
                color = QColor("#ffdb69")
            mark.format.setUnderlineColor(color.darker(115) if not dark else color)
            mark.format.setUnderlineStyle(QTextCharFormat.UnderlineStyle.SingleUnderline)
            color.setAlpha(75 if dark else 105)
            mark.format.setBackground(color)
            marks.append(mark)
        self.edit.setExtraSelections(marks)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.MouseButtonPress and watched is self.edit.viewport():
            self._press = event.position().toPoint()
        if event.type() == QEvent.Type.MouseButtonRelease and watched is self.edit.viewport():
            pt = event.position().toPoint()
            press, self._press = self._press, None
            # A click inside a selection clears it only after Qt handles mouse release.
            if (event.button() == Qt.MouseButton.LeftButton and not event.modifiers()
                    and press is not None and (pt - press).manhattanLength() <= 3):
                cursor = self.edit.cursorForPosition(pt)
                rect = self.edit.cursorRect(cursor)
                if rect.top() <= pt.y() <= rect.bottom() and abs(rect.left() - pt.x()) < rect.height():
                    position = cursor.position() - int(pt.x() < rect.x())
                    for start, end, note_id in self._ranges:
                        if start <= position < end:
                            self.clicked.emit(note_id)
                            break
        if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            if self.search.isVisible():
                self._close_find()
                return True
        return super().eventFilter(watched, event)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "refresh"):
            if self.syntax:
                self.syntax.timer.start()
            self.refresh.start()

    def _build_search(self):
        self.search = QWidget()
        rows = QVBoxLayout(self.search)
        rows.setContentsMargins(8, 0, 8, 6)
        rows.setSpacing(5)
        first = QHBoxLayout()
        self.term = QLineEdit()
        self.term.setPlaceholderText("查找文字")
        self.term.returnPressed.connect(self._next)
        self.term.installEventFilter(self)
        first.addWidget(self.term, 1)
        self.match_case = QCheckBox("区分大小写")
        first.addWidget(self.match_case)
        self.message = QLabel()
        first.addWidget(self.message)
        _button(first, "↑", lambda: self._next(True), "上一处")
        _button(first, "↓", self._next, "下一处  Enter")
        _button(first, "×", self._close_find, "关闭  Esc")
        rows.addLayout(first)
        self.replace_row = QWidget()
        second = QHBoxLayout(self.replace_row)
        second.setContentsMargins(0, 0, 0, 0)
        self.replacement = QLineEdit()
        self.replacement.setPlaceholderText("替换为")
        self.replacement.returnPressed.connect(self._replace)
        self.replacement.installEventFilter(self)
        second.addWidget(self.replacement, 1)
        _button(second, "替换", self._replace)
        _button(second, "全部替换", self._replace_all)
        rows.addWidget(self.replace_row)
        self.search.hide()

    def find(self):
        self.search.show()
        self.message.clear()
        selected = self.edit.textCursor().selectedText()
        if selected and "\u2029" not in selected and len(selected) < 1000:
            self.term.setText(selected)
        self.term.setFocus()
        self.term.selectAll()

    def _close_find(self):
        self.search.hide()
        self.edit.setFocus()

    def _flags(self):
        return QTextDocument.FindFlag.FindCaseSensitively if self.match_case.isChecked() else QTextDocument.FindFlag(0)

    def _next(self, backwards=False):
        term = self.term.text()
        if not term:
            return
        flags = self._flags()
        if backwards:
            flags |= QTextDocument.FindFlag.FindBackward
        doc = self.edit.document()
        match = doc.find(term, self.edit.textCursor(), flags)
        if match.isNull():
            match = doc.find(term, doc.characterCount() - 1 if backwards else 0, flags)
        self.message.setText("未找到" if match.isNull() else "")
        if not match.isNull():
            self.edit.setTextCursor(match)
            self.edit.ensureCursorVisible()

    def _replace(self):
        if self.edit.isReadOnly() or not self.term.text():
            return
        cursor = self.edit.textCursor()
        a, b = cursor.selectedText(), self.term.text()
        if a == b or (not self.match_case.isChecked() and a.casefold() == b.casefold()):
            cursor.insertText(self.replacement.text())
            self.edit.setTextCursor(cursor)
        self._next()

    def _replace_all(self):
        if self.edit.isReadOnly() or not self.term.text():
            return
        doc = self.edit.document()
        flags = self._flags()
        term, new = self.term.text(), self.replacement.text()
        cursor = QTextCursor(doc)
        cursor.beginEditBlock()
        count = 0
        try:
            while True:
                match = doc.find(term, cursor, flags)
                if match.isNull():
                    break
                match.insertText(new)
                cursor.setPosition(match.position())
                count += 1
        finally:
            cursor.endEditBlock()
        self.message.setText(f"已替换 {count} 处")
