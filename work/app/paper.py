"""Read-only PDF and image viewer. Anchors live exclusively in the library.

Rectangles use fractions of the rotated page, so anchors survive changes
in zoom level, screen DPI or window size. No open file handles are kept.
"""
from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from pathlib import Path

from PySide6.QtCore import Qt, QPoint, QRectF, QTimer, Signal, QEvent
from PySide6.QtGui import (
    QColor, QImage, QImageReader, QPainter, QPen, QKeySequence, QShortcut,
    QIntValidator, QCursor, QPalette,
)
from PySide6.QtWidgets import (
    QApplication, QWidget, QLabel, QLineEdit, QVBoxLayout, QHBoxLayout, QMenu,
    QToolButton, QScrollArea, QFrame, QToolTip, QSizePolicy, QInputDialog, QBoxLayout,
    QButtonGroup, QGraphicsDropShadowEffect,
)
import pymupdf as pdf


def _box(coords):
    x0, y0, x1, y1 = coords
    return QRectF(x0, y0, x1 - x0, y1 - y0).normalized()


def _borders(box):
    return [round(v, 7) for v in box.getCoords()]


_COLORS = (("黄色", "#ffbe00"), ("绿色", "#30bd73"), ("蓝色", "#4296ff"),
           ("粉色", "#ff6283"), ("紫色", "#ac77ed"))


class _Swatch(QToolButton):
    """Large hit target with a smaller painted highlighter color."""

    def __init__(self, name, color):
        super().__init__()
        self.color = QColor(color)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedSize(23, 27)
        self.setToolTip("用" + name + "高亮")
        self.setAccessibleName(self.toolTip())

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(self.rect().center())
        if self.underMouse():
            p.setPen(QPen(self.color, 1.3))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(-10, -10, 20, 20)
        p.setBrush(self.color.darker(120) if self.isDown() else self.color)
        p.setPen(QPen(QColor(0, 0, 0, 25), 1))
        p.drawEllipse(-8, -8, 16, 16)
        p.end()


class _Popbar(QFrame):
    """Non-modal, viewport-local actions for a completed selection."""

    def __init__(self, view):
        super().__init__(view.scroller.viewport())
        self.view = view
        self.setObjectName("paperPop")
        box = QHBoxLayout(self)
        box.setContentsMargins(7, 4, 7, 4)
        box.setSpacing(1)
        self.highlighter = QLabel("高亮")
        self.highlighter.setObjectName("highlighter")
        box.addWidget(self.highlighter)
        self.colors = []
        for name, color in _COLORS:
            swatch = _Swatch(name, color)
            swatch.clicked.connect(lambda unused=False, c=color: view.highlight(c))
            box.addWidget(swatch)
            self.colors.append(swatch)
        sep = QFrame()
        sep.setObjectName("popline")
        sep.setFixedSize(1, 17)
        box.addSpacing(3)
        box.addWidget(sep)
        box.addSpacing(3)
        self.note = view._button(box, "写想法", "为选区添加想法  Ctrl+M", view.add_note)
        self.copy = view._button(box, "复制", "复制选中文字或区域  Ctrl+C", self._copy)
        for key, button in (("write", self.note), ("copy", self.copy)):
            button.setObjectName(key)
            button.setFocusPolicy(Qt.NoFocus)
        self.glow = QGraphicsDropShadowEffect(self)
        self.glow.setOffset(0, 3)
        self.glow.setBlurRadius(19)
        self.setGraphicsEffect(self.glow)
        self.set_theme()
        self.hide()

    def set_theme(self):
        dark = QApplication.palette().color(QPalette.Window).lightness() < 126
        bg, stroke, accent, ink, soft, hover = (
            ("#303136", "#51525a", "#64adff", "#f7f7fa", "#c1c3cb", "#46474e")
            if dark else ("#ffffff", "#e0e2e8", "#006be3", "#1b1c20", "#737580", "#eef3fa"))
        self.glow.setColor(QColor(0, 0, 0, 85 if dark else 46))
        self.setStyleSheet(f"""
            QFrame#paperPop {{ background:{bg}; border:1px solid {stroke}; border-radius:13px; }}
            QFrame#popline {{ background:{stroke}; border:none; }}
            QLabel#highlighter {{ font-size:12px; color:{soft}; padding:0 4px; }}
            QToolButton#write,QToolButton#copy {{ font-size:13px; color:{ink}; background:transparent;
                padding:3px 6px; border:0; border-radius:8px; }}
            QToolButton#write {{ color:{accent}; font-weight:600; }}
            QToolButton#write:hover,QToolButton#copy:hover {{ background:{hover}; }}
        """)

    def _copy(self):
        self.view.copy()
        self.hide()

    def reposition(self, *_):
        v = self.view
        if v._released or not v.picked or v.sheet.press is not None or not v._floating:
            self.hide()
            return
        vp = v.scroller.viewport()
        visible = QRectF(vp.rect())
        boxes = [v.sheet.scaled(_box(box)).translated(v.sheet.pos()).intersected(visible)
                 for box in v.picked["rects"]]
        boxes = [b for b in boxes if not b.isEmpty()]
        if not boxes:
            self.hide()
            return
        self.highlighter.setVisible(vp.width() >= 330)
        self.adjustSize()
        if self.width() > vp.width():
            self.hide()
            return
        first, last = boxes[0], boxes[-1]
        x = first.center().x()
        y = first.top() - self.height() - 9
        if y < 6:
            x = last.center().x()
            y = last.bottom() + 9
        x = min(vp.width() - self.width() - 6, max(6, round(x - self.width() / 2)))
        y = min(vp.height() - self.height() - 6, max(6, round(y)))
        self.move(max(0, x), max(0, y))
        self.show()
        self.raise_()


class _Sheet(QWidget):
    """Renders one page plus non-destructive mark overlays."""

    def __init__(self, view):
        super().__init__()
        self.view = view
        self.image = QImage()
        self.press = None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.auto = QTimer(self, interval=33)
        self.auto.timeout.connect(self._auto_scroll)

    def point(self, pos):
        return (min(1., max(0., pos.x() / self.width())),
                min(1., max(0., pos.y() / self.height())))

    def scaled(self, box):
        return QRectF(box.x() * self.width(), box.y() * self.height(),
                      box.width() * self.width(), box.height() * self.height())

    def hit(self, point):
        for note, boxes in self.view.marks:
            if any(b.contains(*point) for b in boxes):
                return note
        return None

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), Qt.white)
        if self.image.isNull():
            p.setPen(QColor("#687080"))
            p.drawText(self.rect(), Qt.AlignCenter, "此页暂时无法显示")
            p.end()
            return
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(self.rect(), self.image)

        def mark(boxes, color, opacity, linewidth=0):
            c = QColor(color)
            if not c.isValid():
                c = QColor("#efb838")
            p.setPen(QPen(c, linewidth) if linewidth else Qt.NoPen)
            c.setAlpha(opacity)
            p.setBrush(c)
            for b in boxes:
                p.drawRect(self.scaled(b))

        for note, boxes in self.view.marks:
            area = note["anchor"]["kind"] == "area"
            mark(boxes, note.get("color") or "#fad046", 41 if area else 80, 2 if area else 0)
        for i, b in enumerate(self.view.hits):
            if i == self.view.hit_index:
                mark([b], "#f2a033", 110, 1.2)
            else:
                mark([b], "#ffda5c", 90)
        if self.view.active:
            mark(self.view.active, "#3665bc", 28, 1.5)
        if self.view.picked:
            mark([_box(r) for r in self.view.picked["rects"]], "#097aff", 60,
                 1.5 if self.view.picked["kind"] == "area" else 0)
        p.end()

    def mousePressEvent(self, e):
        self.cancel_drag()
        if e.button() != Qt.LeftButton:
            return super().mousePressEvent(e)
        self.setFocus()
        self.press = self.point(e.position())
        self.down = e.position()
        self.drag = False
        self.box_mode = self.view.area.isChecked()
        self.start = None if self.box_mode else self.view.char_at(*self.press)
        self.last = None
        self.view.clear_selection()
        self.view.active.clear()
        QToolTip.hideText()
        self.update()

    def mouseDoubleClickEvent(self, e):
        self.cancel_drag()
        if e.button() != Qt.LeftButton or self.view.area.isChecked():
            return
        hit = self.view.char_at(*self.point(e.position()))
        if hit is not None:
            self.view.pick_word(*hit)
            self.view.show_actions()
        e.accept()

    def cancel_drag(self):
        self.auto.stop()
        self.press = None
        self.start = None
        self.drag = False

    def _moved(self, pos):
        return self.drag or (pos - self.down).manhattanLength() >= (3 if self.box_mode else 1)

    def mouseMoveEvent(self, e):
        if self.press is not None and not (e.buttons() & Qt.LeftButton):
            self.cancel_drag()
        if self.press is not None:
            if self._moved(e.position()):
                self.drag = True
                self._drag_to(e.position())
                self.auto.start()
            return
        xy = self.point(e.position())
        if self.hit(xy):
            self.setCursor(Qt.PointingHandCursor)
        elif self.view.area.isChecked():
            self.setCursor(Qt.CrossCursor)
        elif self.view.char_at(*xy) is not None:
            self.setCursor(Qt.IBeamCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

    def _auto_scroll(self):
        if self.press is None or not QApplication.mouseButtons() & Qt.LeftButton:
            self.cancel_drag()
            return
        vp = self.view.scroller.viewport()
        pt = vp.mapFromGlobal(QCursor.pos())
        if not vp.rect().contains(pt):
            for bar, n, size in (
                (self.view.scroller.verticalScrollBar(), pt.y(), vp.height()),
                (self.view.scroller.horizontalScrollBar(), pt.x(), vp.width()),
            ):
                bar.setValue(bar.value() + max(-30, min(30, min(n, 0) + max(n - size, 0))))
            self._drag_to(self.mapFromGlobal(QCursor.pos()))

    def _drag_to(self, pos):
        xy = self.point(pos)
        if self.box_mode:
            rect = _box((*self.press, *xy))
            if rect.width() * self.width() >= 3 and rect.height() * self.height() >= 3:
                self.view.pick([rect], "", "area")
            else:
                self.view.clear_selection()
            return
        if self.start is None:
            if self.view.char_at(*xy) is None:
                return
            self.start = self.view.char_at(*self.press, nearest=True)
        end = self.view.char_at(*xy, nearest=True)
        if self.start is None or end is None:
            return
        # A pointer landing on the boundary of two glyphs should include
        # the glyph inside the drag, not the neighboring letter.
        pair = self.view.inward(self.start, end, self.press, xy)
        if pair != self.last:
            self.last = pair
            self.view.pick_text(*pair)

    def mouseReleaseEvent(self, e):
        if self.press is None or e.button() != Qt.LeftButton:
            return super().mouseReleaseEvent(e)
        if self._moved(e.position()):
            self._drag_to(e.position())
            self.cancel_drag()
            self.view.show_actions()
        else:
            point = self.press
            self.cancel_drag()
            note = self.hit(point)
            if note:
                self.view.clicked.emit(note["id"])

    def event(self, e):
        if e.type() in (QEvent.Hide, QEvent.WindowDeactivate, QEvent.UngrabMouse) and self.press is not None:
            self.cancel_drag()
        if e.type() == QEvent.ToolTip:
            if self.press is not None:
                return True
            note = self.hit(self.point(e.pos()))
            if note:
                import html
                tip = html.escape(note.get("body") or note["anchor"].get("quote") or "查看标注")
                QToolTip.showText(e.globalPos(), "<p>" + tip[:240] + "</p>", self)
            else:
                QToolTip.hideText()
                e.ignore()
            return True
        return super().event(e)

    def contextMenuEvent(self, e):
        menu = QMenu(self)
        note = self.hit(self.point(e.pos()))
        if note:
            menu.addAction("查看已有标注", lambda: self.view.clicked.emit(note["id"]))
        quick = menu.addAction("高亮选区", self.view.highlight)
        quick.setEnabled(bool(self.view.picked))
        add = menu.addAction("写想法", self.view.add_note)
        add.setEnabled(bool(self.view.picked))
        copy = menu.addAction("复制选区", self.view.copy)
        copy.setEnabled(bool(self.view.picked))
        menu.addSeparator()
        button = self.view.text_mode if self.view.area.isChecked() else self.view.area
        menu.addAction("切换到" + button.text(), button.click).setEnabled(bool(self.view.lines))
        menu.exec(e.globalPos())


class PaperView(QWidget):
    annotate = Signal(dict)
    quick_mark = Signal(dict, str)
    clicked = Signal(int)

    def __init__(self, path: str, parent=None):
        super().__init__(parent)
        self.path = str(path)
        self.doc = None
        self.image = None
        if Path(path).suffix.lower() == ".pdf":
            data = Path(path).read_bytes()
            self.digest = hashlib.sha256(data).hexdigest()[:20]
            self.doc = pdf.open(stream=data, filetype="pdf")
            if self.doc.needs_pass:
                password, ok = QInputDialog.getText(
                    self, "加密文档", "请输入 PDF 密码", QLineEdit.Password)
                if not ok or not self.doc.authenticate(password):
                    self.doc.close()
                    raise ValueError("未能解锁此 PDF。")
            self.pages = self.doc.page_count
            if not self.pages:
                self.doc.close()
                raise ValueError("PDF 中没有可显示的页面。")
        else:
            reader = QImageReader(self.path)
            reader.setAutoTransform(True)
            self.image = reader.read()
            if self.image.isNull():
                raise ValueError("图片无法读取：" + reader.errorString())
            del reader
            with open(path, "rb") as f:
                self.digest = hashlib.file_digest(f, "sha256").hexdigest()[:20]
            self.pages = 1
        self.page = 1
        self.notes, self.marks, self.active, self.lines = [], [], [], []
        self.picked = None
        self._floating = False
        self._prefer_area = False
        self._ocr = {}
        self.ratio = 1.
        self.hits = []
        self.hit_index = -1
        self.term = ""
        self._released = False
        self._pending = []
        self._scan = QTimer(self, singleShot=True, interval=0)
        self._scan.timeout.connect(self._search_page)
        self._resize = QTimer(self, singleShot=True, interval=90)
        self._resize.timeout.connect(self._render)
        self._pulse = QTimer(self, singleShot=True, interval=2600)
        self._pulse.timeout.connect(self._unfocus)

        self.main = QVBoxLayout(self)
        self.main.setSpacing(0)
        self.main.setContentsMargins(0, 0, 0, 0)
        self._bar = self._row()
        self.toolbar = self._bar.parentWidget()
        if self.doc is not None:
            bar = QHBoxLayout()
            bar.setSpacing(3)
            self._bar.addLayout(bar)
            self.prev = self._button(bar, "‹", "上一页  Page Up", lambda: self._step(-1))
            self.number = QLineEdit()
            self.number.setValidator(QIntValidator(1, self.pages, self))
            self.number.setFixedWidth(35 + max(len(str(self.pages)) - 1, 0) * 8)
            self.number.setAlignment(Qt.AlignCenter)
            self.number.editingFinished.connect(self._goto_number)
            bar.addWidget(self.number)
            bar.addWidget(QLabel("/ " + str(self.pages)))
            self.next = self._button(bar, "›", "下一页  Page Down", lambda: self._step(1))
            bar.addStretch()
            self._button(bar, "查找", "在 PDF 中查找  Ctrl+F", self.find)
            self.ocr_layout = bar
        bar = QHBoxLayout()
        bar.setSpacing(3)
        self._bar.addLayout(bar, 1)
        self._button(bar, "−", "缩小  Ctrl+滚轮", self.zoom_out)
        self.fit = self._button(bar, "适宽", "自动适应宽度" if self.doc else "适应窗口",
                                self.fit_page)
        self._button(bar, "＋", "放大  Ctrl+滚轮", self.zoom_in)
        bar.addStretch()
        self.modes = QFrame()
        self.modes.setObjectName("selectModes")
        toggles = QHBoxLayout(self.modes)
        toggles.setSpacing(1)
        toggles.setContentsMargins(2, 2, 2, 2)
        self.text_mode = self._button(toggles, "选文", "逐字拖选，双击选择英文单词、数字或单个汉字",
                                     self._mode_change)
        self.area = self._button(toggles, "框选", "拖动框选图表、公式或扫描图像", self._mode_change)
        self.selector = QButtonGroup(self)
        for btn in (self.text_mode, self.area):
            btn.setCheckable(True)
            btn.setFocusPolicy(Qt.NoFocus)
            self.selector.addButton(btn)
        bar.addWidget(self.modes)
        self.modes.setVisible(self.doc is not None)
        self.add = self._button(bar, "写想法", "拖选文字或区域后添加标注  Ctrl+M", self.add_note)
        self.add.setEnabled(False)
        if self.doc is not None:
            findbar = self._row()
            self.searchbar = findbar.parentWidget()
            self.query = QLineEdit()
            self.query.setPlaceholderText("输入关键词，按回车查找")
            self.query.setClearButtonEnabled(True)
            self.query.returnPressed.connect(self.search)
            self.query.textChanged.connect(self._reset_search)
            findbar.addWidget(self.query, 1)
            self.result = QLabel("")
            findbar.addWidget(self.result)
            self._button(findbar, "↑", "上一个", lambda: self.search(-1))
            self._button(findbar, "↓", "下一个", self.search)
            self._button(findbar, "×", "关闭查找", self._hide_search)
            self.searchbar.hide()
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setContentsMargins(10, 4, 10, 5)
        self.hint.setTextFormat(Qt.PlainText)
        self.hint.hide()
        self.main.addWidget(self.hint)
        self.scroller = QScrollArea()
        self.scroller.setFrameShape(QFrame.NoFrame)
        self.scroller.setAlignment(Qt.AlignCenter)
        self.scroller.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.sheet = _Sheet(self)
        self.scroller.setWidget(self.sheet)
        self.pop = _Popbar(self)
        self._theme()
        self.scroller.horizontalScrollBar().valueChanged.connect(self.pop.reposition)
        self.scroller.verticalScrollBar().valueChanged.connect(self.pop.reposition)
        self.scroller.viewport().installEventFilter(self)
        self.main.addWidget(self.scroller, 1)
        self.setFocusProxy(self.sheet)
        for key, action in [("Ctrl+C", self.copy), ("Escape", self._escape),
                            ("PgDown", lambda: self._step(1)), ("PgUp", lambda: self._step(-1)),
                            ("Ctrl+A", self._select_page), ("Ctrl+H", self.highlight)]:
            shortcut = QShortcut(QKeySequence(key), self.sheet)
            shortcut.setContext(Qt.WidgetShortcut)
            shortcut.activated.connect(action)
        self._load(1)

    def _theme(self):
        dark = QApplication.palette().color(QPalette.Window).lightness() < 126
        bg, fg, selected, hover = (("#383a40", "#ececf2", "#0a78ed", "#474950") if dark
                                   else ("#e5e8ef", "#374052", "#0879eb", "#d9deea"))
        self.modes.setStyleSheet(f"""
            QFrame#selectModes {{ background:{bg}; border:none; border-radius:9px; }}
            QFrame#selectModes QToolButton {{
                background:transparent; border:none; color:{fg}; padding:2px 7px;
                border-radius:7px; font-size:13px; }}
            QFrame#selectModes QToolButton:hover {{ background:{hover}; }}
            QFrame#selectModes QToolButton:checked {{ background:{selected}; color:white; }}
            QFrame#selectModes QToolButton:disabled {{ color:#9296a2; }}
        """)
        self.pop.set_theme()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.PaletteChange and hasattr(self, "pop"):
            self._theme()

    def _mode_change(self):
        if self.lines:
            self._prefer_area = self.area.isChecked()
        self.sheet.cancel_drag()
        self.clear_selection()
        self.sheet.setCursor(Qt.CrossCursor if self.area.isChecked() else Qt.IBeamCursor)
        self.sheet.setFocus()

    def _sync_mode(self):
        self.text_mode.setEnabled(bool(self.lines))
        if self.lines and not self._prefer_area:
            self.text_mode.setChecked(True)
            self.sheet.setCursor(Qt.IBeamCursor)
        else:
            self.area.setChecked(True)
            self.sheet.setCursor(Qt.CrossCursor)

    def ocr_ready(self, lines):
        """Accept already normalized OCR lines for the current displayed page."""
        if self._released or not lines:
            return
        self.sheet.cancel_drag()
        self.clear_selection()
        self._ocr.pop(self.page, None)
        self._ocr[self.page] = lines
        if len(self._ocr) > 12:
            del self._ocr[next(iter(self._ocr))]
        self.lines = lines
        self._prefer_area = False
        self._organize()
        self._sync_mode()
        self._message("已识别本页。可拖选标注，保存前请核对摘录。")

    def _row(self):
        widget = QWidget()
        box = QHBoxLayout(widget)
        box.setContentsMargins(7, 5, 7, 5)
        box.setSpacing(3)
        widget.setMinimumHeight(40)
        self.main.addWidget(widget)
        return box

    def _button(self, box, text, tip, action):
        btn = QToolButton()
        btn.setText(text)
        btn.setToolTip(tip)
        btn.setMinimumSize(26, 27)
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(lambda checked=False: action())
        box.addWidget(btn)
        return btn

    def _goto_number(self):
        n = int(self.number.text() or self.page)
        if 1 <= n <= self.pages and self.page != n:
            self._load(n)
        self.number.setText(str(self.page))

    def _step(self, delta):
        if 1 <= self.page + delta <= self.pages:
            self._load(self.page + delta)
            if delta < 0:
                bar = self.scroller.verticalScrollBar()
                bar.setValue(bar.maximum())

    def _load(self, n, from_search=False):
        if self._released:
            return
        if not from_search:
            self._reset_search()
        self.clear_selection()
        self.active.clear()
        self.lines = []
        self.page = n
        self.pg = None
        self.hint.hide()
        self.sheet.cancel_drag()
        if self.doc is not None:
            self.number.setText(str(n))
            self.prev.setEnabled(n > 1)
            self.next.setEnabled(n < self.pages)
            try:
                pg = self.pg = self.doc[n - 1]
                self.width_, self.height_ = pg.rect.width, pg.rect.height
                if self.page in self._ocr:
                    self.lines = self._ocr.pop(self.page)
                    self._ocr[self.page] = self.lines
                    self._message("已识别本页。可拖选标注，保存前请核对摘录。")
                else:
                    self.lines = self._extract(pg)
                self._organize()
            except Exception:
                if self.pg is None:
                    self.width_, self.height_ = 600, 800
                self._message("无法提取本页文字。可使用框选记录想法。")
            if not self.lines:
                self._message("本页没有可选文字。点击「识别文字」或直接框选图像。")
        else:
            self.width_, self.height_ = self.image.width(), self.image.height()
        self._sync_mode()
        self._render(reset=True)
        self.scroller.verticalScrollBar().setValue(0)
        self.set_notes(self.notes)

    def _extract(self, pg):
        """Use per-glyph advances, not a whole-word search or a painted rectangle."""
        flags = pdf.TEXTFLAGS_RAWDICT & ~pdf.TEXT_PRESERVE_IMAGES
        blocks = pg.get_text("rawdict", flags=flags)["blocks"]
        rows, seen = [], set()
        a, b, c, d, e, f = tuple(pg.rotation_matrix)
        w, h = self.width_, self.height_
        page = QRectF(0., 0., 1., 1.)
        for block in blocks:
            for line in block.get("lines", ()):
                chars = []
                horizontal = line.get("dir", (1., 0.))[0] > .99
                rect = QRectF()
                prev = None
                for span in line["spans"]:
                    size = float(span.get("size", 0))
                    asc = span.get("ascender", .88)
                    desc = span.get("descender", -.22)
                    ratio = max(.65, min(.9, asc / max(.01, asc - desc)))
                    for ch in span["chars"]:
                        text = ch.get("c") or ""
                        if not text or text in ("\x00", "\u200b", "\u2060"):
                            continue
                        x0, y0, x1, y1 = ch["bbox"]
                        if horizontal and size > 0 and "origin" in ch:
                            # Some embedded fonts report an oversized line height,
                            # overlapping the next row. Limit it around the baseline.
                            if y1 - y0 > size * 1.12:
                                base = ch["origin"][1]
                                y0, y1 = base - ratio * size, base + (1 - ratio) * size
                            if prev is not None and x0 - prev > size * 1.75 and chars:
                                rows.append((rect, chars))
                                rect, chars = QRectF(), []
                            prev = x1
                        if not all(map(math.isfinite, (x0, y0, x1, y1))):
                            continue
                        if (chars and (unicodedata.combining(text[0]) or x1 <= x0 or y1 <= y0)):
                            old, box = chars[-1]
                            chars[-1] = (old + text, box)
                            continue
                        box = _box(((x0*a + y0*c + e) / w, (x0*b + y0*d + f) / h,
                                    (x1*a + y1*c + e) / w, (x1*b + y1*d + f) / h))
                        box = box.intersected(page)
                        if box.isEmpty():
                            continue
                        # Fonts with simulated bold and invisible OCR overlays can
                        # draw the exact same character twice at the same origin.
                        key = (text, round(x0, 1), round(y0, 1))
                        if key in seen:
                            continue
                        seen.add(key)
                        chars.append((text, box))
                        rect |= box
                if chars and any(not ch.isspace() for ch, _ in chars):
                    rows.append((rect, chars))
        return rows

    def _organize(self):
        """Recover a simple column flow even when a PDF interleaves left/right rows."""
        rot = self.pg.rotation if self.pg else 0
        axis = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}.get(rot, (1, 0))
        def reading_box(r):
            x0, y0, x1, y1 = r.getCoords()
            if rot == 90:
                return _box((y0, 1 - x1, y1, 1 - x0))
            if rot == 180:
                return _box((1 - x1, 1 - y1, 1 - x0, 1 - y0))
            if rot == 270:
                return _box((1 - y1, x0, 1 - y0, x1))
            return r

        data = [(reading_box(r), (r, chars)) for r, chars in self.lines if chars and not r.isEmpty()]
        data.sort(key=lambda row: (row[0].center().y(), row[0].left()))
        votes = [0] * 101
        for i, (r, _) in enumerate(data):
            for s, _ in data[i + 1:i + 7]:
                if s.center().y() - r.center().y() > min(r.height(), s.height()) * .63:
                    break
                l, right = (r, s) if r.left() <= s.left() else (s, r)
                if right.left() - l.right() > .022:
                    for col in range(math.ceil(l.right() * 100) + 1, int(right.left() * 100)):
                        if 0 <= col <= 100:
                            votes[col] += 1
        col = max(range(15, 86), key=lambda k: (votes[k], -abs(k - 50)))
        if votes[col] >= 2:
            cut = col / 100
            ordered, left, right = [], [], []
            for row in data:
                rect = row[0]
                if rect.right() <= cut:
                    left.append(row)
                elif rect.left() >= cut:
                    right.append(row)
                else:
                    ordered.extend(left)
                    ordered.extend(right)
                    ordered.append(row)
                    left, right = [], []
            data = ordered + left + right
        self.lines = [item for _, item in data]
        self.axes = []
        for rect, chars in self.lines:
            vector = chars[-1][1].center() - chars[0][1].center()
            if len(chars) == 1:
                direction = axis
            elif abs(vector.x()) > abs(vector.y()):
                direction = (1 if vector.x() > 0 else -1, 0)
            else:
                direction = (0, 1 if vector.y() > 0 else -1)
            self.axes.append(direction)

    def _normalized(self, bounds):
        r = pdf.Rect(bounds) * self.pg.rotation_matrix
        return _box((r.x0 / self.width_, r.y0 / self.height_,
                     r.x1 / self.width_, r.y1 / self.height_))

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Resize:
            self._resize.start()
        elif event.type() == QEvent.Wheel:
            dy = event.angleDelta().y()
            if event.modifiers() & Qt.ControlModifier and dy:
                self.zoom_in() if dy > 0 else self.zoom_out()
                return True
            v = self.scroller.verticalScrollBar()
            if self.sheet.press is None and not event.modifiers() and dy and ((dy < 0 and v.value() == v.maximum())
                                                 or (dy > 0 and v.value() == 0)):
                self._step(1 if dy < 0 else -1)
                return True
        return super().eventFilter(obj, event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.doc is not None:
            width = sum(self._bar.itemAt(i).sizeHint().width() for i in range(2))
            self._bar.setDirection(QBoxLayout.TopToBottom if self.width() < width + 17
                                   else QBoxLayout.LeftToRight)

    def _render(self, reset=False):
        if self._released:
            return
        vp = self.scroller.viewport()
        if min(vp.width(), vp.height()) < 10 and not reset:
            return
        # Reserve scrollbar space consistently to avoid toggling fit at the threshold.
        width = max(100, self.scroller.width() - 26) * self.ratio
        factor = width / max(1., self.width_)
        if self.doc is None:
            factor = min(factor, max(100, self.scroller.height() - 24) * self.ratio / self.height_)
        w = max(1, min(32768, round(self.width_ * factor)))
        h = max(1, min(65536, round(self.height_ * factor)))
        if not reset and self.sheet.width() == w and self.sheet.height() == h:
            self.pop.reposition()
            return
        bars = [self.scroller.horizontalScrollBar(), self.scroller.verticalScrollBar()]
        positions = [(b.value() + b.pageStep() / 2) / max(1, b.maximum() + b.pageStep())
                     for b in bars]
        # Preserve the top of the document when initializing or resizing.
        if bars[1].value() == 0:
            positions[1] = 0.
        self.fit.setText(("适宽" if self.doc else "适应") if self.ratio == 1 else
                         f"{self.ratio * 100:.0f}%")
        if self.doc is not None:
            img = QImage()
            if self.pg is not None:
                try:
                    dpi = max(1.25, self.devicePixelRatioF())
                    scale = min(factor * dpi, math.sqrt(16_000_000 /
                                max(1., self.width_ * self.height_)), 24000 / max(
                                    1., self.width_, self.height_))
                    pix = self.pg.get_pixmap(matrix=pdf.Matrix(scale, scale),
                                             colorspace=pdf.csRGB, alpha=False)
                    img = QImage(pix.samples_mv, pix.width, pix.height, pix.stride,
                                 QImage.Format_RGB888).copy()
                except Exception:
                    self._message("无法渲染此页。请尝试其他页。")
            self.sheet.image = img
        else:
            self.sheet.image = self.image
        self.sheet.setFixedSize(w, h)
        if not reset:
            for b, val in zip(bars, positions):
                b.setValue(round(val * (b.maximum() + b.pageStep()) - b.pageStep() / 2))
        self.sheet.update()
        self.pop.reposition()

    def fit_page(self):
        self.ratio = 1.
        self._render()

    def zoom_in(self):
        self.ratio = min(5., round(self.ratio * 1.2, 5))
        self._render()

    def zoom_out(self):
        self.ratio = max(.3, round(self.ratio / 1.2, 5))
        self._render()

    def char_at(self, x, y, nearest=False):
        if not self.lines:
            return None
        w, h = self.sheet.width(), self.sheet.height()
        def distances(r):
            return (max(0., r.left() - x, x - r.right()) * w,
                    max(0., r.top() - y, y - r.bottom()) * h)
        def score(i):
            rect = self.lines[i][0]
            dx, dy = distances(rect)
            if self.axes[i][0]:
                across, along, center = dy, dx, abs(y - rect.center().y()) * h
            else:
                across, along, center = dx, dy, abs(x - rect.center().x()) * w
            # Prefer the line under the pointer, including just beyond its ends.
            return (across * 3.5 + max(0., along - 15), center, along)
        line = min(range(len(self.lines)), key=score)
        rect, chars = self.lines[line]
        dx, dy = distances(rect)
        along, across = (dx, dy) if self.axes[line][0] else (dy, dx)
        if not nearest and (across > 8 or along > 22):
            return None
        def letter(i):
            r = chars[i][1]
            dx, dy = distances(r)
            return (dx * dx + dy * dy, abs(x - r.center().x()) * w + abs(y - r.center().y()) * h)
        idx = min(range(len(chars)), key=letter)
        return line, idx

    def inward(self, start, end, press, at):
        """Make character-boundary drags symmetric in both directions."""
        if start == end:
            return start, end
        def adjust(loc, point, direction):
            i, j = loc
            chars = self.lines[i][1]
            if not 0 <= j + direction < len(chars):
                return loc
            r = chars[j][1]
            x, y = point
            vx, vy = self.axes[i]
            frac = ((x - r.center().x()) * vx / max(1e-9, r.width())
                    + (y - r.center().y()) * vy / max(1e-9, r.height()))
            if .30 <= direction * frac < .59:
                return (i, j + direction)
            return loc
        sign = 1 if end > start else -1
        a = adjust(start, press, sign)
        b = adjust(end, at, -sign)
        if (a > b if sign == 1 else a < b):
            return start, end
        return a, b

    def pick_word(self, line, at):
        chars = self.lines[line][1]
        word = "".join(c for c, _ in chars)
        offsets = []
        for i, (ch, _) in enumerate(chars):
            offsets.extend([i] * len(ch))
        # Select an individual Han character or symbol. Treat Latin identifiers
        # and decimal/scientific numbers as one unit on double-click.
        for match in re.finditer(
                r"[a-zA-Z_\u00c0-\u024f][a-zA-Z_0-9\u00c0-\u024f]*"
                r"|[+−-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+−-]?\d+)?%?"
                r"|.", word, re.S):
            left, right = offsets[match.start()], offsets[match.end() - 1]
            if left <= at <= right:
                self.pick_text((line, left), (line, right))
                return

    def _select_page(self):
        if self.lines:
            self.pick_text((0, 0), (len(self.lines) - 1, len(self.lines[-1][1]) - 1))
            self.show_actions()

    def pick_text(self, start, end):
        (first, a), (last, b) = sorted((start, end))
        boxes, rows = [], []
        for i in range(first, last + 1):
            box, chars = self.lines[i]
            if i == first or i == last:
                chars = chars[a if i == first else 0:b + 1 if i == last else None]
                box = QRectF()
                for _, bounds in chars:
                    box |= bounds
            rows.append("".join(c for c, _ in chars))
            boxes.append(box)
        self.pick(boxes, "\n".join(rows), "pdf")

    def pick(self, boxes, text, kind):
        caption = f"第 {self.page} 页" if self.doc else "图片"
        if kind == "area":
            caption += " · 框选区域"
        self.picked = {"kind": kind, "page": self.page, "quote": text, "label": caption,
                       "rects": [_borders(box) for box in boxes], "source": self.digest}
        self.add.setEnabled(True)
        self.sheet.update()

    def selection(self):
        return self.picked

    def clear_selection(self):
        self._floating = False
        self.pop.hide()
        self.picked = None
        self.add.setEnabled(False)
        self.sheet.update()

    def add_note(self):
        if self.picked:
            self.annotate.emit(self.picked.copy())

    def show_actions(self):
        if self.picked:
            self._floating = True
            self.pop.reposition()

    def highlight(self, color=None):
        if self.picked:
            self.quick_mark.emit(self.picked.copy(), color or _COLORS[0][1])

    def copy(self):
        if self.picked:
            if self.picked["kind"] == "area":
                img = self.sheet.image
                box = _box(self.picked["rects"][0])
                rect = QRectF(box.x() * img.width(), box.y() * img.height(),
                              box.width() * img.width(), box.height() * img.height())
                QApplication.clipboard().setImage(img.copy(rect.toAlignedRect()))
            else:
                QApplication.clipboard().setText(self.picked["quote"])

    def _message(self, text):
        self.hint.setText(text)
        self.hint.show()

    def set_notes(self, notes):
        self.notes = notes
        self.marks.clear()
        for note in notes:
            a = note.get("anchor") or {}
            if a.get("kind") not in ("pdf", "area") or a.get("page") != self.page:
                continue
            if a.get("source", self.digest) != self.digest:
                self._message("文件版本已变化。原标注已保留，点击标注可核对旧位置。")
                continue
            boxes = [_box(r) for r in a.get("rects", ())]
            self.marks.append((note, boxes))
            if self.picked == a:
                self.clear_selection()
        self.sheet.update()

    def _unfocus(self):
        self.active.clear()
        self.sheet.update()

    def jump(self, anchor):
        if not anchor or anchor.get("kind") not in ("pdf", "area"):
            return False
        n = anchor.get("page", 1)
        if not 1 <= n <= self.pages:
            self._message("当前文件找不到原页码，标注仍保存在想法中心。")
            return False
        if n != self.page:
            self._load(n)
        self.clear_selection()
        self.active = [_box(r) for r in anchor.get("rects", ())]
        if anchor.get("source", self.digest) != self.digest:
            self._message("文件已变化，蓝框标出的是原位置，请核对原文。")
        if self.active:
            self._show_box(self.active[0])
            self._pulse.start()
            return True
        return False

    def _show_box(self, box):
        scaled = self.sheet.scaled(box)
        self.scroller.ensureVisible(round(scaled.center().x()), round(scaled.center().y()),
                                    self.scroller.width() // 3, self.scroller.height() // 3)
        self.sheet.update()

    def _escape(self):
        self.sheet.cancel_drag()
        self.clear_selection()
        self._hide_search()

    def _hide_search(self):
        if self.doc is not None:
            self._reset_search()
            self.searchbar.hide()
            self.sheet.setFocus()

    def find(self):
        if self.doc is not None:
            self.searchbar.show()
            self.query.setFocus()
            self.query.selectAll()

    def _reset_search(self):
        self._scan.stop()
        self.term = ""
        self.hits = []
        self.hit_index = -1
        self._pending = []
        if self.doc is not None:
            self.result.clear()
        self.sheet.update()

    def search(self, step=1):
        if not self.doc or self._released:
            return
        term = self.query.text().strip()
        if not term:
            return
        if self._scan.isActive():
            return
        self.clear_selection()
        self._dir = step
        nxt = self.hit_index + step
        if self.term == term and 0 <= nxt < len(self.hits):
            self._select_hit(nxt)
            return
        offset = 1 if self.term == term and self.hits else 0
        self.term = term
        self._pending = [((self.page - 1 + step * i) % self.pages + 1)
                         for i in reversed(range(offset, self.pages + offset))]
        self._search_page()

    def _search_page(self):
        if not self._pending or self._released:
            return
        n = self._pending.pop()
        self.result.setText(f"查找中 · {n}/{self.pages}")
        try:
            matches = self.doc[n - 1].search_for(self.term)
        except Exception:
            matches = []
        if matches:
            if n != self.page:
                self._load(n, from_search=True)
            self.hits = [self._normalized(m) for m in matches]
            self._select_hit(0 if self._dir > 0 else len(self.hits) - 1)
            self._pending.clear()
        elif self._pending:
            self._scan.start()
        else:
            self.result.setText("未找到")

    def _select_hit(self, i):
        self.hit_index = i
        self.result.setText(f"本页 {i + 1}/{len(self.hits)}")
        self._show_box(self.hits[i])

    def release(self):
        self._released = True
        self._scan.stop()
        self._resize.stop()
        self._pulse.stop()
        self.sheet.cancel_drag()
        self.clear_selection()
        self.lines = []
        self._ocr.clear()
        self.pg = None
        if self.doc is not None:
            self.doc.close()
            self.doc = None
        self.sheet.image = QImage()
        self.image = None
