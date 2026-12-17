import sys,os,uuid
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent/'app'))
from desk import *
from PySide6.QtTest import QTest
app=init_app()
lib=Library((Path('work/tmp')/uuid.uuid4().hex).resolve())
style(app,False)
root=seed(lib)
a=next(p for p in lib.files if p.endswith('.py'))
lib.change(a,description='HELLO',fav=1)
lib.change(a.upper(),touched=stamp())
lib.reload()
assert lib.meta(a)['description']=='HELLO' and lib.meta(a.upper())['fav']
window=Desk(lib)
window.resize(1024,670)
window.show()
app.processEvents()
view=window.open_file(a.upper())
QTest.qWait(40)
assert window.side.desc.toPlainText()=='HELLO'
b=os.path.join(root,'changed.py')
os.rename(a,b)
window.refresh()
assert view.source==b,view.source
assert len(lib.notes(b))==1 and lib.meta(b)['fav']
assert window.side.path==b
assert view.jump(lib.notes(b)[0]['anchor'])
def accept():
    d=app.activeModalWidget()
    if isinstance(d,NoteDialog):
        d.body.setPlainText('快捷键测试')
        d.accept()

window.activateWindow()
view.edit.setFocus()
QTest.qWait(80)
QTimer.singleShot(70,accept)
QTest.keyClick(view.edit,Qt.Key_M,Qt.ControlModifier)
QTest.qWait(100)
assert len(lib.notes(b))==2
for s in ('.docx','.pdf','.png','.html'):
    p=next(k for k in lib.files if k.endswith(s))
    view=window.open_file(p)
    if s=='.docx':view.set_editable(True)
    QTest.qWait(120)
    print(s,window.size().width(),window.splitter.sizes())
window.close()
print('OK: path case, external rename with open tab, annotation shortcut, small viewport')

