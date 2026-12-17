"""Offline integration checks on rasterized synthetic pages, no user data."""
import os
from pathlib import Path
import sys
from time import monotonic, sleep
import uuid

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).parent / "app"))
import pymupdf as pdf
from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from paper import PaperView
from recognize import attach


def make_pdf():
    with pdf.open() as raw, pdf.open() as scan:
        page = raw.new_page(width=535, height=425)
        page.insert_text((42, 84), "中文测试与英文识别", fontname="china-s", fontsize=26)
        page.insert_text((42, 138), "A sample sentence", fontsize=32)
        pix = page.get_pixmap(matrix=pdf.Matrix(2.5, 2.5))
        target = scan.new_page(width=535, height=425)
        target.insert_image(target.rect, pixmap=pix)
        scan.new_page()
        return scan.tobytes()


def wait_for(task):
    start = monotonic()
    while task.task and monotonic() - start < 27:
        QApplication.processEvents()
        sleep(.02)
    assert task.button.isEnabled()


def check(path):
    view = PaperView(str(path))
    task = attach(view)
    view.resize(840, 780)
    view.show()
    QTest.qWait(200)
    assert not view.lines
    task.button.click()
    assert not task.button.isEnabled()
    wait_for(task)
    print(view.hint.text())
    assert view.lines and not view.area.isChecked()
    rows = ["".join(c for c, _ in chars) for _, chars in view.lines]
    print(rows)
    chinese = next(i for i, row in enumerate(rows) if "测试" in row)
    def pos(line, char):
        return view.sheet.scaled(view.lines[line][1][char][1]).center().toPoint()
    i = rows[chinese].index("测试")
    QTest.mousePress(view.sheet, Qt.LeftButton, pos=pos(chinese, i))
    QTest.mouseMove(view.sheet, pos(chinese, i + 1))
    QTest.mouseRelease(view.sheet, Qt.LeftButton, pos=pos(chinese, i + 1))
    assert view.selection()["quote"] == "测试"
    assert any("sample" in row.lower() for row in rows)
    task.button.click()
    view._load(2)
    wait_for(task)
    assert not view.lines
    task.button.click()
    wait_for(task)
    assert not view.lines and "没有识别" in view.hint.text()
    view._load(1)
    assert view.lines
    task.button.click()
    view.release()
    view.close()
    view.deleteLater()
    QTest.qWait(35)
    assert QThreadPool.globalInstance().waitForDone(6000)
    QTest.qWait(40)


if __name__ == "__main__":
    app = QApplication([])
    name = Path(__file__).parent / "tmp" / (uuid.uuid4().hex + ".pdf")
    name.parent.mkdir(exist_ok=True)
    raw = make_pdf()
    try:
        name.write_bytes(raw)
        check(name)
        assert name.read_bytes() == raw
        print("OK: local OCR, precise Chinese selection, stale results, blank page and closing during OCR")
    finally:
        name.unlink(missing_ok=True)
