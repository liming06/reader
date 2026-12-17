"""Run with work/venv/Scripts/python.exe work/test_editor.py."""
import codecs
import io
import json
import os
from pathlib import Path
import sys
import unittest
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent / "app"))

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor, QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from editor import Editor, Snapshot
from look import style
from wordio import WordModel


app = QApplication.instance() or QApplication([])
app.setFont(QFont("Microsoft YaHei UI", 10))
style(app, False)


class Cases(unittest.TestCase):
    def make(self, raw=b"", path="test.py"):
        obj = Editor(path, raw)
        obj.resize(560, 380)
        obj.show()
        app.processEvents()
        self.addCleanup(obj.deleteLater)
        self.addCleanup(obj.close)
        self.assertFalse(obj.dirty)
        self.assertTrue(obj.edit.isReadOnly())
        return obj

    def test_roundtrip(self):
        for codec, bom in (
            ("utf-8", b""), ("utf-8", codecs.BOM_UTF8),
            ("utf-16-le", codecs.BOM_UTF16_LE), ("utf-16-be", codecs.BOM_UTF16_BE),
            ("utf-32-le", codecs.BOM_UTF32_LE), ("utf-32-be", codecs.BOM_UTF32_BE),
            ("gb18030", b""),
        ):
            original = "中文\u00a0原稿😀\r\n脚注\n# last"
            raw = bom + original.encode(codec)
            obj = self.make(raw, "test.txt")
            self.assertEqual(obj.dump(), raw)
            obj.set_editable(True)
            obj.edit.insertPlainText("首段")
            self.assertEqual(obj.dump(), bom + ("首段" + original).encode(codec))
            obj.edit.undo()
            self.assertEqual(obj.dump(), raw)
            self.assertFalse(obj.dirty)

    def test_binary(self):
        with self.assertRaises(ValueError):
            Editor("test.m", b"MAT\x00\x00")
        with self.assertRaises(ValueError):
            Editor("test.txt", b"\xff\xfc\xff")

    def test_dirty(self):
        obj = self.make(b"print(10)\n")
        dirty, saved, saved_as = [], [], []
        obj.changed.connect(dirty.append)
        obj.save_requested.connect(lambda: saved.append(True))
        obj.save_as_requested.connect(lambda: saved_as.append(True))
        QTest.keyClick(obj.edit, Qt.Key.Key_X)
        self.assertEqual(obj.dump(), b"print(10)\n")
        self.assertFalse(obj.save.isEnabled())
        obj.mode.click()
        QTest.keyClick(obj.edit, Qt.Key.Key_X)
        self.assertTrue(obj.dirty)
        self.assertTrue(obj.save.isEnabled())
        obj.mode.click()
        obj.save.click()
        self.assertEqual(saved, [True])
        obj.saved()
        self.assertEqual(dirty, [True, False])
        self.assertFalse(obj.dirty)
        obj.mode.click()
        obj.edit.undo()
        self.assertTrue(obj.dirty)
        obj.edit.redo()
        self.assertFalse(obj.dirty)

    def test_anchors(self):
        obj = self.make("😀 第一行\n😀中文内容 😀\nlast line".encode())
        obj.edit.find("中文内容")
        note = obj.selection()
        self.assertEqual(note["quote"], "中文内容")
        self.assertEqual(note["line"], 2)
        annotations, clicks = [], []
        obj.annotate.connect(annotations.append)
        obj.clicked.connect(clicks.append)
        obj.add.click()
        self.assertEqual(annotations, [note])
        obj.set_notes([{"id": 12, "anchor": note, "color": "#558ae6"}])
        self.assertEqual(len(obj.edit.extraSelections()), 1)
        self.assertFalse(obj.dirty)
        cursor = obj.edit.textCursor()
        cursor.setPosition(cursor.selectionStart() + 1)
        pt = obj.edit.cursorRect(cursor).center()
        QTest.mouseClick(obj.edit.viewport(), Qt.MouseButton.LeftButton, pos=pt)
        self.assertEqual(clicks, [12])
        obj.set_editable(True)
        obj.edit.moveCursor(QTextCursor.MoveOperation.Start)
        obj.edit.insertPlainText("前置😀\n中文内容也出现于此。\n")
        self.assertTrue(obj.jump(json.loads(json.dumps(note))))
        self.assertEqual(obj.selection()["line"], 4)
        self.assertEqual(obj.selection()["quote"], "中文内容")
        obj.edit.selectAll()
        obj.edit.insertPlainText("文字已被删除")
        self.assertFalse(obj.jump(note))

    def test_ambiguous(self):
        s = Snapshot("abc 000 abc")
        self.assertIsNone(s.locate({"kind": "text", "quote": "abc"}))
        self.assertEqual(s.locate({"kind": "text", "quote": "abc", "after": " 000"}), (0, 3))

    def test_find_replace(self):
        obj = self.make(b"foo\nFoo\nfOO foo")
        obj.find()
        obj.term.setText("foo")
        obj.replacement.setText("foofoo")
        obj._next()
        self.assertEqual(obj.selection()["line"], 1)
        obj._next(True)
        self.assertEqual(obj.selection()["line"], 3)
        obj._replace_all()
        self.assertFalse(obj.dirty)
        obj.set_editable(True)
        obj._replace_all()
        self.assertEqual(obj.dump(), b"foofoo\nfoofoo\nfoofoo foofoo")
        obj.edit.undo()
        self.assertEqual(obj.dump(), b"foo\nFoo\nfOO foo")
        obj.match_case.setChecked(True)
        obj.replacement.setText("")
        obj._replace_all()
        self.assertEqual(obj.dump(), b"\nFoo\nfOO ")
        QTest.keyClick(obj.term, Qt.Key.Key_Escape)
        self.assertTrue(obj.search.isHidden())

    def test_indent(self):
        obj = self.make(b"foo\nbar\nend")
        obj.set_editable(True)
        obj.edit.selectAll()
        QTest.keyClick(obj.edit, Qt.Key.Key_Tab)
        self.assertEqual(obj.dump(), b"    foo\n    bar\n    end")
        QTest.keyClick(obj.edit, Qt.Key.Key_Backtab)
        self.assertEqual(obj.dump(), b"foo\nbar\nend")

    def test_lexers(self):
        for name, data in (("a.py", "print(0)\n# 中文\n"), ("a.m", "x = 3;\nplot(x);"),
                           ("a.html", "<!doctype html><h1 id='x'>标题</h1>")):
            obj = self.make(data.encode(), name)
            self.assertTrue(obj.syntax.spans)
            self.assertTrue(obj.edit.document().firstBlock().layout().formats())
            style(app, True)
            QTest.qWait(300)
            self.assertFalse(obj.dirty)
            self.assertTrue(obj.edit.document().firstBlock().layout().formats())
            self.assertFalse(obj.syntax.timer.isActive())
            style(app, False)

    def test_word(self):
        obj = self.make(b"", "new.docx")
        self.assertFalse(obj.edit.acceptRichText())
        self.assertTrue(obj.format_bar.isHidden())
        obj.set_editable(True)
        self.assertTrue(obj.format_bar.isVisible())
        obj.edit.insertPlainText("中文😀 Word\n摘要")
        raw = obj.dump()
        self.assertEqual(WordModel(raw).plain_text(), "中文😀 Word\n摘要")
        obj.saved()
        obj.edit.moveCursor(QTextCursor.MoveOperation.Start)
        obj.edit.find("摘要")
        note = obj.selection()
        self.assertEqual(note["label"], "第 2 段")
        other = self.make(raw, "loaded.docx")
        self.assertTrue(other.jump(note))
        other.set_notes([{"id": 7, "anchor": note}])
        self.assertFalse(other.dirty)
        self.assertEqual(raw, other.dump())
        stream = io.BytesIO(raw)
        with zipfile.ZipFile(stream, "a") as archive:
            archive.writestr("word/settings.xml", '<w:settings xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:trackRevisions/></w:settings>')
        locked = self.make(stream.getvalue(), "locked.docx")
        locked.set_editable(True)
        self.assertTrue(locked.edit.isReadOnly())
        self.assertFalse(locked.mode.isEnabled())
        self.assertTrue(locked.notice.isVisible())


if __name__ == "__main__":
    unittest.main(verbosity=2)
