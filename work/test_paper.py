from pathlib import Path
import os, json, uuid
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
import pymupdf as pdf
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QPoint, Qt, QRectF
from PySide6.QtTest import QTest
from PySide6.QtGui import QImage
from app.paper import PaperView

app = QApplication([])
temp = Path(__file__).parent / 'tmp'
temp.mkdir(exist_ok=True)
stem = str(uuid.uuid4())
filename = temp / (stem + '试验.pdf')
image = temp / (stem + '.png')

def show(name):
    v = PaperView(str(name))
    v.resize(620, 710)
    v.show()
    QTest.qWait(300)
    assert not v.sheet.image.isNull()
    return v

def drag(v, start, end):
    QTest.mousePress(v.sheet, Qt.LeftButton, pos=start)
    QTest.mouseMove(v.sheet, end)
    QTest.mouseRelease(v.sheet, Qt.LeftButton, pos=end)
    assert v.sheet.press is None

def double(v, pos, expected):
    QTest.mouseDClick(v.sheet, Qt.LeftButton, pos=pos)
    QTest.mouseRelease(v.sheet, Qt.LeftButton, pos=pos)
    assert v.selection() and v.selection()['quote'] == expected, (expected, v.selection())
    assert v.pop.isVisible() and v.sheet.press is None

def test_precision():
    with pdf.open() as d:
        p = d.new_page(width=600, height=740)
        p.insert_text((40, 24), 'alpha_beta8  0.023e-5  12,345.67%', fontsize=14)
        p.insert_text((40, 60), '第一项：求导与积分', fontname='china-s', fontsize=17)
        p.insert_text((40, 77), '第二项：基函数', fontname='china-s', fontsize=17)
        p.insert_text((40, 120), 'iiiiiiii', fontsize=10)
        p = d.new_page(width=600, height=740)
        for i in range(4):
            for x, text in [(42, 'Left'), (319, 'Right')]:
                p.insert_text((x, 50+i*14), text + str(i), fontsize=15)
        p = d.new_page(width=600, height=740)
        raw = d.tobytes()
    filename.write_bytes(raw)
    v = show(filename)
    picked, marks = [], []
    v.annotate.connect(picked.append)
    v.quick_mark.connect(lambda a, c: marks.append((a, c)))
    box = lambda i, j: v.sheet.scaled(v.lines[i][1][j][1])
    char = lambda i, j: box(i, j).center().toPoint()
    assert v.text_mode.isChecked() and not v.area.isChecked(), v.lines
    double(v, char(0, 3), "alpha_beta8")
    double(v, char(0, 15), "0.023e-5")
    double(v, char(0, 27), "12,345.67%")
    double(v, char(1, 4), "求")
    QTest.mouseClick(v.pop.note, Qt.LeftButton)
    assert picked[-1]['quote'] == '求'
    QTest.mouseClick(v.pop.colors[1], Qt.LeftButton)
    assert marks[-1] == (v.selection(), '#30bd73')
    v.set_notes([dict(id=45, anchor=marks[-1][0], color=marks[-1][1], body="选中单字")])
    assert not v.pop.isVisible()
    for i in (0, 1, 4, 7):
        r = box(1, i)
        left = QPoint(round(r.left()), round(r.center().y()))
        right = QPoint(round(r.right()), round(r.center().y()))
        for a, b in ((left, right), (right, left)):
            drag(v, a, b)
            assert v.selection()['quote'] == v.lines[1][1][i][0], (i, v.selection())
            assert v.pop.isVisible()
    for a, b in [(char(3, 0), char(3, 1)), (char(3, 5), char(3, 4))]:
        drag(v, a, b)
        assert v.selection()['quote'] == 'ii', (a, b, v.selection())
    for a, b in [(char(1, 0) - QPoint(17, 0), char(1, 1)),
                 (char(1, 1), char(1, 0) - QPoint(17, 0))]:
        drag(v, a, b)
        assert v.selection()['quote'] == '第一', v.selection()
    drag(v, char(1, 6), char(2, 1))
    assert v.selection()['quote'] == '与积分\n第二', v.selection()
    drag(v, char(2, 1), char(1, 6))
    assert v.selection()['quote'] == '与积分\n第二'
    QTest.mouseMove(v.sheet, char(3, 4))
    assert v.selection()['quote'] == '与积分\n第二'
    QTest.keyClick(v.sheet, Qt.Key_Escape)
    assert not v.pop.isVisible() and not v.selection()
    drag(v, QPoint(300,400), QPoint(500,600))
    assert not v.selection()
    QTest.mouseClick(v.area, Qt.LeftButton)
    drag(v, char(1, 1), char(2, 3))
    assert v.selection()['kind'] == 'area'
    QTest.mouseClick(v.text_mode, Qt.LeftButton)
    assert v.text_mode.isChecked() and not v.selection()
    v.next.click()
    rows = [''.join(ch for ch, _ in row) for _, row in v.lines]
    assert rows == ['Left'+str(i) for i in range(4)]+['Right'+str(i) for i in range(4)], rows
    drag(v, char(0, 2), char(2, 3))
    assert v.selection()['quote'] == 'ft0\nLeft1\nLeft', v.selection()
    drag(v, char(7, 0), char(4, 3))
    assert v.selection()['quote'] == 'ht0\nRight1\nRight2\nR', v.selection()
    v.next.click()
    assert v.area.isChecked() and not v.text_mode.isEnabled()
    v.ocr_ready([(QRectF(.1,.1,.1,.05), [(ch,QRectF(.1+.05*i,.1,.05,.05))
                                            for i,ch in enumerate('识别')])])
    assert v.text_mode.isChecked() and v.text_mode.isEnabled()
    drag(v, char(0, 1), char(0, 0))
    assert v.selection()['quote'] == '识别'
    v.prev.click()
    v.next.click()
    double(v, char(0, 1), '别')
    assert filename.read_bytes() == raw
    v.release()
    v.close()
    filename.unlink()

def test_pdf():
    with pdf.open() as d:
        p = d.new_page()
        p.insert_text((48,65), 'A sample PDF report', fontsize=16)
        p.insert_text((48,95), 'Another line for testing', fontsize=16)
        p = d.new_page()
        p.insert_text((48,65), 'Second', fontsize=16)
        p.set_rotation(90)
        p = d.new_page()
        p.insert_text((48,65), '创新想法', fontname='china-s', fontsize=18)
        d.new_page()
        raw = d.tobytes()
    filename.write_bytes(raw)
    v = show(filename)
    assert len(v.lines) == 2
    clicks, adds = [], []
    v.clicked.connect(clicks.append)
    v.annotate.connect(adds.append)
    char = lambda i, j: v.sheet.scaled(v.lines[i][1][j][1]).center().toPoint()
    drag(v, char(0, 2), char(0, 7))
    note = v.selection()
    assert note and note['quote'] == 'sample', note
    v.add.click()
    assert adds == [note]
    v.set_notes([dict(id=13, anchor=json.loads(json.dumps(note)), color='#3d92c2', body='annotation')])
    QTest.qWait(50)
    assert not v.selection() and len(v.marks) == 1
    v.zoom_in()
    QTest.qWait(200)
    QTest.mouseClick(v.sheet, Qt.LeftButton, pos=char(0, 5))
    assert clicks == [13]
    drag(v, char(1, 6), char(0, 2))
    assert v.selection()['quote'] == 'sample PDF report\nAnother', v.selection()
    v.find()
    v.query.setText('Second')
    v.search()
    QTest.qWait(100)
    assert v.page == 2 and len(v.hits) == 1
    drag(v, char(0, 0), char(0, 5))
    assert v.selection()['quote'] == 'Second', v.selection()
    v.next.click()
    assert v.page == 3
    drag(v, char(0, 0), char(0, 2))
    assert v.selection()['quote'] == '创新想', v.selection()
    v.next.click()
    drag(v, QPoint(30, 50), QPoint(80, 150))
    area = v.selection()
    assert area['kind'] == 'area'
    assert v.jump(note) and v.page == 1 and v.active
    v.area.click()
    drag(v, char(0, 0), char(1, 5))
    assert v.selection()['kind'] == 'area'
    v.jump(area)
    v.jump(dict(area, page=99))
    assert v.hint.isVisible()
    assert filename.read_bytes() == raw
    filename.unlink()
    v.release()
    v.release()
    v.close()

def test_image():
    img = QImage(512,512,QImage.Format_RGB32)
    img.fill(Qt.white)
    assert img.save(str(image))
    v = show(image)
    drag(v, QPoint(60,80), QPoint(370,520))
    a = v.selection()
    assert a['kind'] == 'area' and a['page'] == 1
    v.set_notes([dict(id=1, anchor=a, body='region')])
    v.zoom_out()
    assert v.jump(a)
    QTest.qWait(200)
    assert v.sheet.hit((0.3,0.3))['id'] == 1
    image.unlink()
    v.release()
    v.close()

try:
    test_pdf()
    test_precision()
    test_image()
    print('PaperView tests passed')
finally:
    filename.unlink(missing_ok=True)
    image.unlink(missing_ok=True)
