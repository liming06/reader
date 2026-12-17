"""Offscreen round-trip checks. Does not read or write any user document."""
import io
import os
import sys
import unittest
import zipfile
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parent / 'app'))
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage, QTextCursor
from PySide6.QtWidgets import QApplication, QTextEdit, QToolButton
from docx import Document
from docx.oxml import OxmlElement
from docx.shared import Pt, RGBColor
from lxml import etree as ET
from wordio import WordModel, W, BODY, IMAGE_MARK


app = QApplication.instance() or QApplication([])


def data(doc):
    dest = io.BytesIO()
    doc.save(dest)
    return dest.getvalue()


def parts(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        return {name: z.read(name) for name in z.namelist()}


def load(raw=None):
    m = WordModel(raw)
    editor = QTextEdit()
    m.load(editor)
    return m, editor


def replace(editor, old, new):
    cursor = editor.document().find(old)
    assert cursor.hasSelection(), (old, editor.toPlainText())
    cursor.insertText(new)


def obj(tag, parent, **attrs):
    e = OxmlElement('w:' + tag)
    for key, val in attrs.items():
        e.set(W + key, val)
    parent.append(e)
    return e


class Tests(unittest.TestCase):
    def test_blank(self):
        m, e = load()
        self.assertEqual(e.toPlainText(), '')
        self.assertEqual(m.dump(e), m.raw)
        e.insertPlainText('测试\n含 tab\t符号和空格   \n\n正文 🐱')
        modified = m.dump(e)
        self.assertEqual(WordModel(modified).plain_text(), e.toPlainText())
        self.assertEqual([p.text for p in Document(io.BytesIO(modified)).paragraphs],
                         e.toPlainText().splitlines())

    def test_formatting(self):
        d = Document()
        d.add_heading('绪论', level=1)
        p = d.add_paragraph('第一段')
        r = p.add_run('保持强调')
        r.bold = True
        r.font.size = Pt(15)
        r.font.color.rgb = RGBColor.from_string('0011AF')
        p.add_run('尾段')
        d.sections[0].header.paragraphs[0].text = '论文页眉'
        m, e = load(data(d))
        self.assertEqual(m.dump(e), m.raw)
        replace(e, '第一段', '第一段修改')
        replace(e, '保持强调', '修改后')
        cursor = e.document().find('尾段')
        e.setTextCursor(cursor)
        bar = m.toolbar(e)
        buttons = {b.text(): b for b in bar.findChildren(QToolButton)}
        buttons['I'].click()
        buttons['U'].click()
        buttons['对齐'].menu().actions()[1].trigger()
        buttons['字色'].menu().actions()[3].trigger()
        buttons['字号'].menu().actions()[6].trigger()
        buttons['字体'].menu().actions()[1].trigger()
        buttons['上下标'].menu().actions()[1].trigger()
        output = m.dump(e)
        result = Document(io.BytesIO(output))
        self.assertEqual(result.paragraphs[0].style.name, 'Heading 1')
        self.assertEqual(result.paragraphs[1].text, '第一段修改修改后尾段')
        self.assertEqual(result.paragraphs[1].alignment, 1)
        changed = result.paragraphs[1].runs[1]
        self.assertTrue(changed.bold)
        self.assertEqual(changed.font.size.pt, 15)
        self.assertEqual(str(changed.font.color.rgb), '0011AF')
        last = result.paragraphs[1].runs[-1]
        self.assertTrue(last.italic and last.underline)
        self.assertEqual(last.font.size.pt, 14)
        self.assertEqual(last.font.name, '黑体')
        self.assertEqual(last._r.rPr.rFonts.get(W + 'eastAsia'), '黑体')
        self.assertTrue(last.font.superscript)
        self.assertEqual(str(last.font.color.rgb), 'BB3535')
        self.assertEqual(result.sections[0].header.paragraphs[0].text, '论文页眉')
        self.assertEqual({k: v for k,v in parts(m.raw).items() if k != BODY},
                         {k: v for k,v in parts(output).items() if k != BODY})
        replace(e, '修改后', '又改一次')
        self.assertIn('又改一次', WordModel(m.dump(e)).plain_text())

    def test_table_and_graph(self):
        d = Document()
        d.add_paragraph('摘要')
        t = d.add_table(rows=1, cols=2)
        t.cell(0, 0).text = '表格列表'
        t.cell(0, 1).text = '实验数值'
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        img = QImage(30, 30, QImage.Format_RGB32)
        img.fill(Qt.darkGreen)
        img.save(buf, 'PNG')
        d.add_picture(io.BytesIO(bytes(buf.data())))
        d.add_paragraph('图注')
        m, e = load(data(d))
        self.assertIn(IMAGE_MARK, e.toPlainText())
        self.assertEqual(m.dump(e), m.raw)
        replace(e, '摘要', '研究摘要')
        replace(e, '图注', '图 1')
        modified = m.dump(e)
        result = Document(io.BytesIO(modified))
        self.assertEqual(len(result.inline_shapes), 1)
        self.assertEqual(result.tables[0].cell(0, 0).text, '表格列表')
        replace(e, '表格列表', '替代表格')
        with self.assertRaisesRegex(ValueError, '表格'):
            m.dump(e)
        e.undo()
        self.assertEqual(WordModel(m.dump(e)).plain_text(), WordModel(modified).plain_text())
        e.selectAll()
        e.insertPlainText('意外误删')
        with self.assertRaisesRegex(ValueError, '表格'):
            m.dump(e)

    def test_reference_and_bookmark(self):
        d = Document()
        p = d.add_paragraph('请参考')
        obj('bookmarkStart', p._p, id='9', name='test')
        obj('fldChar', p.add_run()._r, fldCharType='begin')
        obj('instrText', p.add_run()._r).text = ' REF test '
        obj('fldChar', p.add_run()._r, fldCharType='separate')
        p.add_run('[1]')
        obj('fldChar', p.add_run()._r, fldCharType='end')
        obj('bookmarkEnd', p._p, id='9')
        p.add_run('。')
        m, e = load(data(d))
        replace(e, '请参考', '文献')
        result = WordModel(m.dump(e))
        self.assertEqual(result.plain_text(), '文献[1]。')
        self.assertIn(b' REF test ', parts(result.raw)[BODY])
        replace(e, '[1]', '[2]')
        with self.assertRaisesRegex(ValueError, '保护'):
            m.dump(e)

    def test_readonly(self):
        d = Document()
        d.add_paragraph('需要修订')
        obj('trackRevisions', d.settings.element)
        m, e = load(data(d))
        self.assertTrue(m.reason)
        replace(e, '修订', '修改')
        with self.assertRaisesRegex(ValueError, '修订'):
            m.dump(e)
        with self.assertRaises(ValueError):
            WordModel(b'not a docx')


if __name__ == '__main__':
    unittest.main(verbosity=2)
