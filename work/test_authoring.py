"""Keyboard, link and photo actions, using an isolated Qt clipboard."""
import sys,os,uuid
from pathlib import Path
os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path.insert(0,str(Path(__file__).parent/'app'))
from desk import *
from composer import LinkSheet
from PySide6.QtTest import QTest

app=init_app()
lib=Library((Path(__file__).parent/'tmp'/uuid.uuid4().hex).resolve())
style(app,True)
w=Desk(lib)
d=NoteDialog(w,'')
d.resize(750,586)
d.show();d.activateWindow()
e=d.body
e.setFocus();QTest.qWait(60)
e.insertPlainText('结果说明')
e.selectAll()
def link():
    s=app.activeModalWidget()
    if isinstance(s,LinkSheet):
        s.url.setText('https://example.org/paper')
        s.accept()
QTimer.singleShot(70,link)
QTest.keyClick(e,Qt.Key_K,Qt.ControlModifier)
assert e.payload()[1]['blocks'][0]['runs'][0]['href']=='https://example.org/paper'
d.activateWindow();e.setFocus();QTest.qWait(90)
img=QImage(350,90,QImage.Format_ARGB32)
img.fill(QColor('#37a6e1'))
app.clipboard().setImage(img)
QTest.keyClick(e,Qt.Key_V,Qt.ControlModifier)
app.clipboard().clear()
QTest.qWait(80)
assert len(e.payload()[2])==1
pos=next((QPoint(x,y) for y in range(5,e.viewport().height(),10) for x in (15,100,160) if e.image_at(QPoint(x,y))),None)
assert pos
e.resize_photo(e.image_at(pos),160)
assert any(r.get('width')==160 for b in e.payload()[1]['blocks'] for r in b['runs'])
e.insertPlainText('多段文字')
QTest.keyClick(e,Qt.Key_Return,Qt.ControlModifier)
QTest.qWait(60)
assert d.result()==QDialog.Accepted
n=lib.notes('')[0]
assert '多段文字' in n['body'] and len(lib.images(n['id']))==1
w.close()
lib.db.close()
print('OK: keyboard link creation, screenshot paste, resize, save and standalone rich note')
