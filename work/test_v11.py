"""Interaction checks for the local 1.1 upgrade."""
import os, sys, uuid
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent/'app'))
from desk import *
from PySide6.QtTest import QTest
app=init_app()
lib=Library((Path(__file__).parent/'tmp'/uuid.uuid4().hex).resolve())
style(app,False)
root=seed(lib)
w=Desk(lib)
w.resize(1440,890);w.show();w.activateWindow()
QTest.qWait(150)
def capture(name):
    QTest.qWait(175)
    w.grab().save(str(Path(__file__).parent/'tmp'/(name+'.png')))
pdf=next(k for k in lib.files if k.endswith('.pdf'))
raw=Path(pdf).read_bytes()
original=lib.notes(pdf)
w.list.setCurrentItem(w.rows[pdf])
w.list.setFocus()
capture('latest-library')
assert not w.tabs.isVisible()
peek=[]
def preview():
    d=app.activeModalWidget()
    if isinstance(d,QuickLook):
        assert d.path==pdf and not d.picture.isNull()
        QTest.keyClick(d,Qt.Key_Right)
        assert d.path.endswith('.docx') and d.text.toPlainText()
        peek.append(True)
        QTest.keyClick(d,Qt.Key_Space)
QTimer.singleShot(200,preview)
QTest.keyClick(w.list,Qt.Key_Space)
assert peek;w.activateWindow();QTest.qWait(100)
w.list.setCurrentItem(w.rows[pdf])
QTest.keyClick(w.list,Qt.Key_Return)
QTest.qWait(180)
v=w.stack.currentWidget()
assert isinstance(v,PaperView) and w.tabs.isVisible() and v.text_mode.isChecked()
def text(i):
    return ''.join(c for c,box in v.lines[i][1])
def pos(i,j):
    return v.sheet.scaled(v.lines[i][1][j][1]).center().toPoint()
def choose(t):
    for i in range(len(v.lines)):
        a=text(i).find(t)
        if a>=0:break
    else:raise AssertionError(t)
    if len(t)==1:
        QTest.mouseDClick(v.sheet,Qt.LeftButton,pos=pos(i,a))
        QTest.mouseRelease(v.sheet,Qt.LeftButton,pos=pos(i,a))
    else:
        QTest.mousePress(v.sheet,Qt.LeftButton,pos=pos(i,a))
        QTest.mouseMove(v.sheet,pos(i,a+len(t)-1))
        QTest.mouseRelease(v.sheet,Qt.LeftButton,pos=pos(i,a+len(t)-1))
    QTest.qWait(60)
    assert v.selection()['quote']==t and v.pop.isVisible(),v.selection()
choose('系')
QTest.mouseClick(v.pop.colors[1],Qt.LeftButton)
assert len(lib.notes(pdf))==len(original)+1
assert lib.notes(pdf)[0]['color']=='#30bd73'
assert lib.notes(pdf)[0]['anchor']['quote']=='系'
assert not v.pop.isVisible() and not v.selection()
QTest.mouseClick(w.undo_btn,Qt.LeftButton)
assert lib.notes(pdf)==original
choose('初始位移和频率相同')
QTest.keyClick(v.sheet,Qt.Key_H,Qt.ControlModifier)
QTest.qWait(50)
assert lib.notes(pdf)[0]['anchor']['quote']=='初始位移和频率相同'
w.undo_btn.hide()
w.statusBar().clearMessage()
choose('如何影响振幅')
capture('latest-pdf')
QTest.keyClick(v.sheet,Qt.Key_F11);QTest.qWait(180)
assert not w.left.isVisible() and not w.side.isVisible()
QTest.keyClick(v.sheet,Qt.Key_F11);QTest.qWait(180)
assert w.left.isVisible() and w.side.isVisible()
v.clear_selection()
QTest.keyClick(v.sheet,Qt.Key_F,Qt.ControlModifier)
assert v.query.isVisible()
v._hide_search()
w.resize(1024,670)
capture('small-pdf')
w.night_button.click();w.resize(1330,820)
QTest.qWait(180)
assert dark()
v.scroller.verticalScrollBar().setValue(0)
choose('衰减系数')
capture('latest-night')
w.close()
app.processEvents()
lib.db.close()
lib=Library(lib.home)
assert lib.notes(pdf)[0]['anchor']['quote']=='初始位移和频率相同'
assert Path(pdf).read_bytes()==raw
lib.db.close()
print('OK: Quick Look, double-click, precise highlight, undo, Ctrl+H, focus mode, shortcuts, night mode, persistence and source bytes')


