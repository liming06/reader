"""Qt offscreen tests for Inspector rich text. No real URLs or documents used."""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path.insert(0, str(Path(__file__).parent / 'app'))

from PySide6.QtCore import Qt, QPoint, QTimer, QUrl
from PySide6.QtGui import QColor, QContextMenuEvent, QFont, QImage
from PySide6.QtWidgets import QApplication, QWidget, QMenu
from PySide6.QtTest import QTest
from look import style
from richnote import png_data
import notepreview as np


app = QApplication.instance() or QApplication([])
app.setStyle('Fusion')
font = QFont('Microsoft YaHei UI')
font.setPixelSize(14)
app.setFont(font)


class Host(QWidget):
    def __init__(self):
        super().__init__()
        self.lib = self
        self.followed = []
        self.menus = []
        image = QImage(840, 420, QImage.Format_RGB32)
        image.fill(QColor('#458dcd'))
        self.key, self.png = png_data(image)

    def images(self, note_id):
        return {self.key: self.png}

    def follow(self, note):
        self.followed.append(note['id'])

    def note_menu(self, note, pos):
        self.menus.append(note['id'])


class PreviewTest(unittest.TestCase):
    def setUp(self):
        style(app, False)
        self.host = Host()
        self.blocks = [
            {'runs': [{'text': 'Read  ', 'bold': True},
                      {'text': 'Paper', 'href': 'https://example.org/paper?id=3'}]},
            {'align': 'center', 'runs': [{'image': self.host.key, 'width': 730, 'height': 365}]},
            {'list': 'bullet', 'runs': [{'text': 'Experiment', 'italic': True, 'underline': True,
                                         'strike': True, 'background': '#FFEE00', 'color': '#172033'}]}
        ]
        self.note = dict(id=9, body='Read Paper', rich={'blocks': self.blocks},
                         cat='论文写作', anchor={'label': '第 3 页'})
        self.preview = None

    def show(self, width=245):
        self.preview = np.NotePreview(self.host, self.note)
        self.preview.resize(width, 90)
        self.preview.show()
        QTest.qWait(25)
        return self.preview.view

    def tearDown(self):
        if self.preview:
            self.preview.close()
            self.preview.deleteLater()
        self.host.close()
        self.host.deleteLater()
        app.processEvents()

    def test_format_and_resize(self):
        view = self.show()
        self.assertTrue(view.isReadOnly())
        doc = view.document()
        self.assertGreaterEqual(doc.begin().begin().fragment().charFormat().fontWeight(), QFont.DemiBold)
        self.assertIsNotNone(doc.lastBlock().textList())
        fmt = doc.lastBlock().begin().fragment().charFormat()
        self.assertTrue(fmt.fontItalic() and fmt.fontUnderline() and fmt.fontStrikeOut())
        self.assertEqual(fmt.background().color().name(), '#ffee00')
        for width in (245, 177, 280):
            self.preview.resize(width, 210)
            QTest.qWait(30)
            image = doc.findBlockByNumber(1).begin().fragment().charFormat().toImageFormat()
            self.assertLessEqual(image.width(), width)
            self.assertGreater(image.width(), width - 10)
            self.assertAlmostEqual(image.width() / image.height(), 2., delta=.02)
            self.assertEqual(view._target(QPoint(width // 2, 55)), ('image', self.host.key))
            self.assertFalse(self.preview.more.isVisible())

    def test_pointer_actions(self):
        view = self.show()
        v = view.viewport()
        QTest.mouseClick(v, Qt.LeftButton, pos=QPoint(6, 9))
        self.assertEqual(self.host.followed, [9])
        with patch.object(np, 'show_picture') as show:
            QTest.mouseClick(v, Qt.LeftButton, pos=QPoint(145, 50))
            show.assert_called_once_with(view, self.host.png)
        with patch.object(np, '_open_url') as opener:
            p = next(x for x in range(v.width()) if view._target(QPoint(x, 9))[0] == 'link')
            QTest.mouseClick(v, Qt.LeftButton, pos=QPoint(p+3, 9))
            opener.assert_called_once_with('https://example.org/paper?id=3')
        QTest.mousePress(v, Qt.LeftButton, pos=QPoint(3, 9))
        QTest.mouseMove(v, QPoint(38, 9))
        QTest.mouseRelease(v, Qt.LeftButton, pos=QPoint(38, 9))
        self.assertTrue(view.textCursor().hasSelection())
        QTest.keyClick(view, Qt.Key_C, Qt.ControlModifier)
        self.assertEqual(app.clipboard().text(), view.textCursor().selectedText())
        self.assertEqual(self.host.followed, [9])

    def test_contextual_copy(self):
        view = self.show()
        picked = []

        class Menu(QMenu):
            def exec(self, pos):
                for action in self.actions():
                    if action.text() in ('复制链接', '复制图片'):
                        action.trigger()
                        picked.append(action.text())
                        return

        def context(pos):
            v = view.viewport()
            event = QContextMenuEvent(QContextMenuEvent.Mouse, pos, v.mapToGlobal(pos))
            app.sendEvent(v, event)

        with patch.object(np, 'QMenu', Menu):
            p = next(x for x in range(view.width()) if view._target(QPoint(x, 9))[0] == 'link')
            context(QPoint(p+3, 9))
            self.assertEqual(app.clipboard().text(), 'https://example.org/paper?id=3')
            context(QPoint(145, 50))
            self.assertEqual(app.clipboard().image().width(), 840)
            context(QPoint(3, 9))
            self.assertEqual(self.host.menus, [9])
        self.assertEqual(picked, ['复制链接', '复制图片'])

    def test_copy_and_block_unsafe_urls(self):
        self.blocks.append({'runs': [{'text': 'Unsafe', 'href': 'file:///C:/windows/notepad.exe'}]})
        view = self.show()
        self.assertFalse(view.document().lastBlock().begin().fragment().charFormat().isAnchor())
        with patch.object(np, 'QDesktopServices') as service:
            self.assertFalse(np._open_url('file:///C:/windows/notepad.exe'))
            self.assertFalse(np._open_url('javascript:alert(1)'))
            self.assertFalse(np._open_url('http://x@example.org'))
            service.openUrl.assert_not_called()
            np._open_url('https://example.org')
            service.openUrl.assert_called_once_with(QUrl('https://example.org'))
        view.copy_all()
        mime = app.clipboard().mimeData()
        self.assertIn('data:image/png;base64,', mime.html())
        self.assertIn('https://example.org/paper?id=3', mime.html())
        self.assertIn('Read', mime.text())
        self.assertNotIn('yanji:', mime.html())
        np._copy_image(self.host.png)
        self.assertEqual(app.clipboard().image().width(), 840)

    def test_long_entry_and_dialog(self):
        self.blocks.append({'runs': [{'text': '试验记录 ' * 240}]})
        view = self.show()
        self.assertLessEqual(view.height(), view.limit)
        self.assertTrue(self.preview.more.isVisible())
        found = []

        def inspect():
            d = app.activeModalWidget()
            child = d.findChild(np._NoteText)
            found.append('试验记录' in child.toPlainText() and not child.compact)
            d.accept()

        QTimer.singleShot(50, inspect)
        self.preview.more.click()
        self.assertEqual(found, [True])

    def test_zoom_dialog(self):
        found = []

        def inspect():
            d = app.activeModalWidget()
            v = d.findChild(np._Picture)
            v.change(1.)
            v.zoom(1.25)
            found.append(v.transform().m11())
            v.change()
            found.append(v.transform().m11())
            d.accept()

        QTimer.singleShot(50, inspect)
        np.show_picture(self.host, self.host.png)
        self.assertEqual(found[0], 1.25)
        self.assertTrue(0 < found[1] <= 1.)

    def test_dark_and_missing_picture(self):
        style(app, True)
        self.blocks[0]['runs'][0]['color'] = '#000000'
        self.blocks[1]['runs'][0]['image'] = 'a' * 64
        view = self.show()
        self.assertIn('图片缺失', view.toPlainText())
        self.assertGreater(view.document().begin().begin().fragment().charFormat().foreground().color().lightness(), 180)


if __name__ == '__main__':
    try:
        unittest.main(verbosity=2)
    finally:
        # Release simulated clipboard content while the offscreen Qt plugin is active.
        if app.platformName()=='offscreen':app.clipboard().clear()
