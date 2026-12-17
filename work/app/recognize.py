"""Local, opt-in text recognition for one PDF page. No input files or OCR sidecars."""
from __future__ import annotations

from threading import Event
from time import monotonic
from unicodedata import east_asian_width

import pymupdf
from PySide6.QtCore import QObject, QRunnable, QRectF, QThreadPool, Qt, Signal, Slot
from PySide6.QtWidgets import QToolButton, QApplication


def _wide(ch):
    return east_asian_width(ch) in ("W", "F")


def _advance(ch):
    if _wide(ch):
        return 1.8
    if ch in "ijlI!|:;.,'()":
        return 0.52
    if ch in "mwMW@%":
        return 1.52
    return 1.1 if ch.isupper() else 1.0


def _lines(result, width, height):
    """Use native word boxes. Interpolate glyph widths only inside a word."""
    rows = []
    for line in result.lines:
        chars = []
        bounds = QRectF()
        for word in line.words:
            text = word.text.strip()
            box = word.bounding_rect
            if not text or box.width <= 0 or box.height <= 0:
                continue
            left, y = box.x / width, box.y / height
            w, h = box.width / width, box.height / height
            if chars:
                last, prior = chars[-1]
                gap = left - prior.right()
                if gap * width > 1.8 * max(prior.height(), h) * height:
                    # A large blank between two columns isn't selectable text.
                    rows.append((bounds, chars))
                    chars, bounds = [], QRectF()
                elif (gap > 0 and not _wide(text[0]) and not _wide(last)
                      and text[0] not in ",.;:!?)]}" and last not in "([{"):
                    chars.append((" ", QRectF(prior.right(), y, gap, h)))
            weights = [_advance(ch) for ch in text]
            factor = w / sum(weights)
            for char, weight in zip(text, weights):
                cell = QRectF(left, y, weight * factor, h)
                chars.append((char, cell))
                bounds |= cell
                left += weight * factor
        if chars:
            rows.append((bounds, chars))
    return rows


def _engine_run(pixels, width, height, stop):
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter
    from winrt.windows.foundation import AsyncStatus

    engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        languages = OcrEngine.available_recognizer_languages
        if languages:
            engine = OcrEngine.try_create_from_language(languages[0])
    if engine is None:
        return [], "Windows 缺少文字识别语言包。可先框选区域并添加想法。"
    with DataWriter() as writer:
        writer.write_bytes(pixels)
        data = writer.detach_buffer()
    with SoftwareBitmap.create_copy_from_buffer(data, BitmapPixelFormat.GRAY8, width, height) as bitmap:
        operation = engine.recognize_async(bitmap)
        deadline = monotonic() + 24
        while operation.status == AsyncStatus.STARTED:
            if stop.wait(.03) or monotonic() > deadline:
                operation.cancel()
                return [], "本页识别超时。可稍后重试或使用框选。"
        result = operation.get_results()
        return _lines(result, width, height), "没有识别到文字。请尝试框选图像。"


def _ocr(pixels, width, height, stop):
    from winrt.runtime import ApartmentType, init_apartment, uninit_apartment
    init_apartment(ApartmentType.MULTI_THREADED)
    try:
        return _engine_run(pixels, width, height, stop)
    finally:
        uninit_apartment()


class _Events(QObject):
    finished = Signal(object, str)


class _Task(QRunnable):
    def __init__(self, pixels, width, height):
        super().__init__()
        self.image = pixels, width, height
        self.stop = Event()
        self.events = _Events()

    def run(self):
        if self.stop.is_set():
            return
        try:
            lines, msg = _ocr(*self.image, self.stop)
        except (ImportError, OSError, AttributeError):
            lines, msg = [], "Windows 文字识别不可用。请检查系统语言包，或使用框选。"
        except Exception:
            lines, msg = [], "本页文字识别失败，请重试或使用框选。"
        self.image = None
        if not self.stop.is_set():
            self.events.finished.emit(lines, msg)


class _Scanner(QObject):
    def __init__(self, view):
        super().__init__(view)
        self.task = None
        self.target_page = None
        self.button = QToolButton(view)
        self.button.setText("识别文字")
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.setToolTip("使用 Windows 离线识别当前页，可用于扫描件和文字乱码的 PDF")
        self.button.clicked.connect(self.start)
        view.ocr_layout.addWidget(self.button)
        QApplication.instance().aboutToQuit.connect(self.cancel)

    @Slot()
    def cancel(self):
        if self.task is not None:
            self.task.stop.set()

    @Slot()
    def start(self):
        view = self.parent()
        if self.task is not None or view._released or view.pg is None:
            return
        self.target_page = view.pg
        self.button.setEnabled(False)
        self.button.setText("识别中…")
        try:
            # Only the GUI thread touches PyMuPDF. Pass an immutable grayscale
            # raster to the worker so closing a page never invalidates its input.
            size = view.pg.rect
            zoom = min(4.0, 2350 / max(size.width, size.height, 1.))
            pix = view.pg.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom),
                                     colorspace=pymupdf.csGRAY, alpha=False)
            self.task = task = _Task(pix.samples, pix.width, pix.height)
            task.events.finished.connect(self.done, Qt.QueuedConnection)
            self.destroyed.connect(task.stop.set)
            QThreadPool.globalInstance().start(task)
        except Exception:
            self.done([], "无法读取当前页，请尝试框选区域。")

    @Slot(object, str)
    def done(self, lines, msg):
        view = self.parent()
        self.button.setText("识别文字")
        self.button.setEnabled(True)
        if self.task:
            self.destroyed.disconnect(self.task.stop.set)
        self.task = None
        page, self.target_page = self.target_page, None
        if view._released or view.pg is not page:
            return
        if lines:
            view.ocr_ready(lines)
        else:
            view._message(msg)


def attach(view):
    """Give a constructed PaperView an OCR action. Ignore image views."""
    if view.doc is not None and not hasattr(view, "scanner"):
        view.scanner = _Scanner(view)
    return getattr(view, "scanner", None)
