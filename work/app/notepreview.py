"""Local, read-only note previews. URLs are acted on only after a user click."""
from __future__ import annotations

import base64
from html import escape
import math
import re

from PySide6.QtCore import Qt, QEvent, QPoint, QSize, QMimeData, QUrl, Signal
from PySide6.QtGui import (QColor, QDesktopServices, QImage, QKeySequence, QPainter, QPixmap,
                           QShortcut, QTextCharFormat, QTextCursor, QTextOption)
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QGraphicsScene, QGraphicsView,
                               QMenu, QMessageBox, QSizePolicy, QTextEdit, QToolTip, QWidget)

from look import box, btn, dark, icon, label, line
from richnote import load_rich, safe_url


def _bounds(parent, width, height):
    screen = parent.screen() if parent is not None else QApplication.primaryScreen()
    area = screen.availableGeometry()
    return QSize(min(width, max(420, area.width() - 68)), min(height, max(340, area.height() - 76)))


def _copy_image(data):
    image = QImage.fromData(data, 'PNG')
    if not image.isNull():
        QApplication.clipboard().setImage(image)


def _open_url(value):
    url = safe_url(value)
    return bool(url and QDesktopServices.openUrl(QUrl(url, QUrl.StrictMode)))


class _Picture(QGraphicsView):
    """Zoom the native pixmap, keeping a pointer-centered pan/zoom transform."""
    zoomed = Signal(float)

    def __init__(self, image):
        super().__init__()
        scene = QGraphicsScene(self)
        self.setScene(scene)
        self.item = scene.addPixmap(QPixmap.fromImage(image))
        self.item.setTransformationMode(Qt.SmoothTransformation)
        self.setFrameShape(QFrame.NoFrame)
        self.setBackgroundBrush(QColor('#17181a' if dark() else '#f1f2f5'))
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.fitting = True

    def change(self, scale=None):
        self.fitting = scale is None
        if self.fitting:
            rect = self.item.boundingRect()
            scale = min((self.width() - 32) / rect.width(), (self.height() - 32) / rect.height(), 1.)
        scale = min(16., max(.001, scale))
        current = self.transform().m11()
        self.scale(scale / current, scale / current)
        self.zoomed.emit(scale)

    def zoom(self, factor):
        self.change(self.transform().m11() * factor)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.fitting:
            self.change()

    def wheelEvent(self, event):
        delta = event.angleDelta().y() or event.pixelDelta().y()
        if delta:
            self.zoom(1.22 ** max(-3., min(3., delta / 120.)))
            event.accept()
        else:
            super().wheelEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.change(1. if self.fitting else None)
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)


def show_picture(parent: QWidget, png: bytes):
    """Open an embedded note image without temporary files or external programs."""
    image = QImage.fromData(png, 'PNG')
    if image.isNull():
        QMessageBox.warning(parent, '查看图片', '图片数据不可用。')
        return
    dialog = QDialog(parent)
    dialog.setWindowTitle(f'查看图片    {image.width()} × {image.height()}')
    dialog.setWindowFlags(dialog.windowFlags() | Qt.WindowMaximizeButtonHint)
    dialog.resize(_bounds(parent, max(558, image.width() + 56), max(380, image.height() + 94)))
    pane = _Picture(image)
    pane.setAccessibleName('图片预览')
    pane.setToolTip('滚轮缩放，拖动平移，双击切换原始大小')
    outer = box(dialog, True, 0)
    bar = box(gap=5, pad=(13, 9, 13, 9))
    bar.addWidget(btn('−', lambda: pane.zoom(.8), tip='缩小'))
    percent = label('100%', 'small')
    percent.setFixedWidth(52)
    percent.setAlignment(Qt.AlignCenter)
    pane.zoomed.connect(lambda v: percent.setText(f'{v:.0%}' if v >= .01 else f'{v:.1%}'))
    bar.addWidget(percent)
    bar.addWidget(btn('+', lambda: pane.zoom(1.25), tip='放大'))
    bar.addWidget(btn('适合窗口', pane.change, tip='自动适应当前窗口'))
    bar.addWidget(btn('原始大小', lambda: pane.change(1.)))
    bar.addStretch()
    copy = btn('复制图片', style='blue')
    bar.addWidget(copy)
    bar.addWidget(btn('完成', dialog.accept, style='primary'))
    outer.addLayout(bar)
    outer.addWidget(line())
    outer.addWidget(pane, 1)

    def copy_now():
        QApplication.clipboard().setImage(image)
        copy.setText('已复制')

    copy.clicked.connect(copy_now)
    for key, callback in [('Ctrl+C', copy_now), ('+', lambda: pane.zoom(1.25)),
                          ('-', lambda: pane.zoom(.8)), ('0', pane.change),
                          ('1', lambda: pane.change(1.))]:
        QShortcut(QKeySequence(key), dialog, activated=callback)
    dialog.exec()
    dialog.deleteLater()


def _copy_fragment(cursor, images):
    """Keep selected formatting and portable image sources on the clipboard."""
    data = QMimeData()
    selection = cursor.selection()
    text = selection.toPlainText()
    data.setText(text.replace('\ufffc', '〔图片〕'))

    def embed(match):
        png = images.get(match[1])
        if not png:
            return 'src=""'
        if text.strip() == '\ufffc':
            data.setImageData(QImage.fromData(png, 'PNG'))
        return 'src="data:image/png;base64,' + base64.b64encode(png).decode('ascii') + '"'

    data.setHtml(re.sub(r'src="yanji:([0-9a-f]{64})"', embed, selection.toHtml()))
    QApplication.clipboard().setMimeData(data)


class _NoteText(QTextEdit):
    clipped = Signal(bool)
    limit = 288

    def __init__(self, win, note, images, compact):
        super().__init__()
        self.win = win
        self.note = note
        self.images = images
        self.compact = compact
        self.content = []
        self.press = None
        self.last_width = None
        self.ready = False
        self.setReadOnly(True)
        self.setAcceptDrops(False)
        self.setUndoRedoEnabled(False)
        self.setMouseTracking(True)
        self.setAccessibleName('想法正文')
        self.setFrameShape(QFrame.NoFrame)
        self.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setStyleSheet('QTextEdit,QTextEdit:focus {padding:0;border:0;background:transparent;border-radius:0;}')
        if compact:
            self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            self.setFixedHeight(20)
            self.verticalScrollBar().valueChanged.connect(self._stay_at_top)
        self.document().setDocumentMargin(0.)
        self.document().setIndentWidth(20.)
        try:
            load_rich(self, note['rich'], images)
            if self.document().isEmpty():
                self.setPlainText(note.get('body', ''))
        except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
            self.setPlainText(note.get('body', '') or '无法显示此想法')
        self.document().setDocumentMargin(0.)
        self.document().setIndentWidth(20.)
        self._collect_formats()
        self.ready = True

    def _stay_at_top(self, value):
        if value:
            self.verticalScrollBar().setValue(0)

    def _collect_formats(self):
        # Cache original dimensions, so resizing the pane never rescales an
        # already scaled thumbnail or decodes the same source on every drag.
        block = self.document().begin()
        changes = []
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                part = it.fragment()
                it += 1
                if not part.isValid():
                    continue
                fmt = part.charFormat()
                pos, end = part.position(), part.position() + part.length()
                if fmt.isImageFormat():
                    image = fmt.toImageFormat()
                    self.content.append((pos, end, image, bool(block.textList())))
                    continue
                # Explicit black or white text must stay legible in both themes.
                patch = QTextCharFormat()
                changed = False
                fg = (fmt.foreground().color() if fmt.foreground().style() == Qt.SolidPattern
                      else self.palette().text().color())
                bg = (fmt.background().color() if fmt.background().style() == Qt.SolidPattern
                      else QColor('#303136' if dark() else '#f6f6f8'))
                if abs(fg.lightness() - bg.lightness()) < 68:
                    patch.setForeground(QColor('#202125' if bg.lightness() >= 125 else '#f7f7f8'))
                    changed = True
                if self.compact and fmt.fontPointSize() > 20:
                    patch.setFontPointSize(20)
                    changed = True
                if changed:
                    changes.append((pos, end, patch))
            block = block.next()
        for start, end, patch in changes:
            self._range(start, end).mergeCharFormat(patch)

    def _range(self, start, end):
        cursor = QTextCursor(self.document())
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.KeepAnchor)
        return cursor

    def _reflow(self):
        if not self.ready:
            return
        width = self.viewport().width()
        if width < 10 or width == self.last_width:
            return
        self.last_width = width
        for start, end, original, listed in self.content:
            available = max(1, width - (23 if listed else 3))
            scale = min(1., available / max(1., original.width()))
            if self.compact:
                scale = min(scale, 158. / max(1., original.height()))
            fmt = original.toImageFormat()
            fmt.setWidth(max(1, round(scale * original.width())))
            fmt.setHeight(max(1, round(scale * original.height())))
            self._range(start, end).setCharFormat(fmt)
        doc = self.document()
        doc.setTextWidth(width)
        if not self.compact:
            return
        height = math.ceil(doc.size().height())
        folded = height > self.limit
        if folded:
            # Finish on a complete visual line. Do not cut an inline image in half.
            fit = 0
            block = doc.begin()
            while block.isValid():
                layout = block.layout()
                top = layout.position().y()
                if top > self.limit:
                    break
                for i in range(layout.lineCount()):
                    ln = layout.lineAt(i)
                    bottom = math.ceil(top + ln.y() + ln.height())
                    if bottom > self.limit:
                        break
                    fit = bottom
                block = block.next()
            height = fit or self.limit
        self.setFixedHeight(max(16, height))
        self.clipped.emit(folded)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._reflow()

    def showEvent(self, event):
        super().showEvent(event)
        self._reflow()

    def wheelEvent(self, event):
        if self.compact:
            event.ignore()
        else:
            super().wheelEvent(event)

    def _target(self, pos):
        span = self.document().documentLayout()
        point = pos + QPoint(self.horizontalScrollBar().value(), self.verticalScrollBar().value())
        key = span.imageAt(point)
        if key.startswith('yanji:') and key[6:] in self.images:
            return 'image', key[6:]
        url = safe_url(self.anchorAt(pos))
        if url:
            return 'link', url
        return 'text', ''

    def viewportEvent(self, event):
        if event.type() == QEvent.ToolTip and self.ready:
            kind, value = self._target(event.pos())
            if kind == 'image':
                text = '单击查看大图，右键复制图片'
            elif kind == 'link':
                text = '<p>' + escape(value[:380]) + '</p>'
            elif self.compact:
                text = '单击定位，拖选后可复制'
            else:
                text = ''
            if text:
                QToolTip.showText(event.globalPos(), text, self.viewport())
            else:
                QToolTip.hideText()
            return True
        return super().viewportEvent(event)

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        kind, _ = self._target(event.position().toPoint())
        self.viewport().setCursor(Qt.PointingHandCursor if kind != 'text' else Qt.IBeamCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.press = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        start, self.press = self.press, None
        super().mouseReleaseEvent(event)
        event.accept()
        if start is None or event.button() != Qt.LeftButton or self.textCursor().hasSelection():
            return
        pos = event.position().toPoint()
        if (pos - start).manhattanLength() >= QApplication.startDragDistance():
            return
        kind, value = self._target(pos)
        if (kind, value) != self._target(start):
            return
        if kind == 'image':
            show_picture(self, self.images[value])
        elif kind == 'link':
            _open_url(value)
        elif self.compact:
            self.win.follow(self.note)

    def copy_all(self):
        cursor = QTextCursor(self.document())
        cursor.select(QTextCursor.Document)
        _copy_fragment(cursor, self.images)

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Copy):
            if self.textCursor().hasSelection():
                _copy_fragment(self.textCursor(), self.images)
            else:
                self.copy_all()
            event.accept()
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        event.accept()
        menu = QMenu(self)
        kind, value = self._target(event.pos())
        pos = event.globalPos()
        if kind == 'image':
            menu.addAction('查看大图', lambda: show_picture(self, self.images[value]))
            menu.addAction('复制图片', lambda: _copy_image(self.images[value]))
        elif kind == 'link':
            menu.addAction('打开链接', lambda: _open_url(value))
            menu.addAction('复制链接', lambda: QApplication.clipboard().setText(value))
        if self.textCursor().hasSelection():
            menu.addAction('复制所选内容', lambda: _copy_fragment(self.textCursor(), self.images))
        if not menu.actions() and self.compact:
            menu.deleteLater()
            self.win.note_menu(self.note, pos)
            return
        menu.addAction('复制全文', self.copy_all)
        if self.compact:
            menu.addSeparator()
            menu.addAction('更多操作…', lambda: self.win.note_menu(self.note, pos))
        else:
            menu.addAction('全选', self.selectAll)
        menu.exec(pos)
        menu.deleteLater()


class NotePreview(QWidget):
    """An Inspector card body, with a full reading view for long entries."""
    def __init__(self, win, n):
        super().__init__()
        self.win, self.note = win, n
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        rich = n.get('rich') or {}
        try:
            attached = any(r.get('image') for b in rich.get('blocks', []) for r in b.get('runs', []))
            self.images = win.lib.images(n['id']) if attached else {}
        except (AttributeError, KeyError, TypeError):
            self.images = {}
        layout = box(self, True, 3)
        self.view = _NoteText(win, n, self.images, True)
        layout.addWidget(self.view)
        self.more = btn('查看全文', self.open_full, tip='展开完整想法', style='blue')
        self.more.setStyleSheet('QPushButton {padding:2px 1px;font-size:13px;}')
        self.more.hide()
        layout.addWidget(self.more, 0, Qt.AlignLeft)
        self.view.clipped.connect(self.more.setVisible)

    def open_full(self):
        dialog = QDialog(self)
        dialog.setWindowTitle('查看想法')
        dialog.setWindowFlags(dialog.windowFlags() | Qt.WindowMaximizeButtonHint)
        dialog.resize(_bounds(self, 704, 626))
        outer = box(dialog, True, 14, (20, 16, 20, 18))
        bar = box(gap=9)
        bar.addWidget(label(self.note.get('cat') or '想法', 'title'))
        bar.addWidget(label((self.note.get('anchor') or {}).get('label', ''), 'small'))
        bar.addStretch()
        view = _NoteText(self.win, self.note, self.images, False)
        copy = btn('复制全文', style='blue')

        def copy_now():
            view.copy_all()
            copy.setText('已复制')

        copy.clicked.connect(copy_now)
        bar.addWidget(copy)
        bar.addWidget(btn('完成', dialog.accept, style='primary'))
        outer.addLayout(bar)
        outer.addWidget(line())
        outer.addWidget(view, 1)
        dialog.exec()
        dialog.deleteLater()
