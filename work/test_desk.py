import sys, os, uuid
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent/'app'))
from desk import *
from PySide6.QtTest import QTest
app=init_app()
uncaught=[]
def err(t,v,tb):
    traceback.print_exception(t,v,tb)
    uncaught.append(v)
sys.excepthook=err
lib=Library((Path('work/tmp')/uuid.uuid4().hex).resolve())
style(app,False)
root=seed(lib)
w=Desk(lib);w.resize(1240,750);w.show()
w.warn=lambda s:uncaught.append(str(s))
QTest.qWait(100)
assert w.side.path==root
select=lambda suffix:next(p for p in lib.files if p.endswith(suffix))
py=select('.py');doc=select('.docx');pdf=select('.pdf')
saved=Path(py).read_bytes()
def test_tip(tree,item):
    pos=tree.visualItemRect(item).center()
    ev=QHelpEvent(QEvent.ToolTip,pos,tree.viewport().mapToGlobal(pos))
    QApplication.sendEvent(tree.viewport(),ev)
    QTest.qWait(40)
    assert '悬停测试' in QToolTip.text(),QToolTip.text()
    QToolTip.hideText()
    actual=[]
    fn=w.context
    w.context=lambda t,p:actual.append(t.itemAt(p).path)
    tree.customContextMenuRequested.emit(pos)
    w.context=fn
    assert actual==[py]
w.list.setCurrentItem(w.rows[py])
assert w.side.path==py
w.side.desc.setPlainText('悬停测试 Python 代码')
QTest.qWait(380)
test_tip(w.list,w.rows[py])
test_tip(w.tree,w.nodes[py])
assert saved==Path(py).read_bytes()
w.list.itemDoubleClicked.emit(w.rows[py],0)
view=w.stack.currentWidget()
assert isinstance(view,Editor)
n=lib.notes(py)[0]
w.follow(n)
assert 'rates' in view.selection()['quote']
def fill_note():
    dialog=app.activeModalWidget()
    if isinstance(dialog,NoteDialog):
        dialog.body.setPlainText('测试精确摘录和保存')
        dialog.accept()
QTimer.singleShot(70,fill_note)
view.add.click()
assert len(lib.notes(py))==2 and saved==Path(py).read_bytes()
view.set_editable(True)
view.edit.moveCursor(QTextCursor.Start);view.edit.insertPlainText('# 测试加入行\n')
assert view.dirty and w.save_editor(view)
assert not view.dirty and w.lib.versions(py) and view.jump(n['anchor'])
Path(py).write_bytes(saved)
view.edit.insertPlainText('x')
assert not w.save_editor(view)
assert '已经发生变化' in uncaught.pop()
assert saved==Path(py).read_bytes()
view.saved()
assert w.close_under()
for file in [doc,select('.html'),select('.m')]:
    data=Path(file).read_bytes()
    v=w.open_file(file)
    assert isinstance(v,Editor)
    v.set_editable(True)
    v.edit.moveCursor(QTextCursor.End)
    v.edit.insertPlainText('试写')
    assert v.dirty
    v.save.click()
    assert not v.dirty,uncaught
    assert (lib.archive/lib.versions(file)[0]['filename']).read_bytes()==data
    assert w.close_under()
    v=w.open_file(file)
    assert '试写' in v.edit.toPlainText()
    assert w.close_under()
original=Path(pdf).read_bytes()
v=w.open_file(pdf)
assert len(v.marks)==1
w.follow(lib.notes(pdf)[0])
v.pick([QRectF(.22,.32,.3,.2)],'','area')
QTimer.singleShot(100,fill_note)
v.add.click()
assert len(lib.notes(pdf))==2
w.close_under()
assert Path(pdf).read_bytes()==original
w.navigate('ideas');assert len(w.displayed)==6
w.query.setText('测试精确');w.do_search()
assert len(w.displayed)==2
w.set_scope(2);w.query.setText('试写');w.do_search();QTest.qWait(550)
assert doc in w.rows
w.navigate('dir',root)
t=QInputDialog.getText
QInputDialog.getText=lambda *args,**kwargs:('改名测试.py',True)
w.transfer(py,'rename')
new=os.path.join(root,'改名测试.py')
assert w.lib.meta(new)['description'].startswith('悬停测试')
assert len(w.lib.notes(new))==2
QInputDialog.getText=lambda *args,**kwargs:('新文件.docx',True)
b=QMenu();w.populate_new(b,root);b.actions()[1].trigger()
assert isinstance(w.stack.currentWidget(),Editor),uncaught
assert w.close_under()
QInputDialog.getText=t
w.side.load(root)
w.side.tags.setText('测试')
lib.snapshot(str(lib.home/'备份.db'))
lib.change(new,description='清除')
lib.restore(str(lib.home/'备份.db'))
assert lib.meta(new)['description'].startswith('悬停测试')
w.close()
app.processEvents()
lib.db.close()
lib=Library(lib.home)
assert len(lib.notes(new))==2
assert not uncaught,uncaught
print('OK: hover, right-click targeting, annotation, save, external conflict, DOCX reopen, PDF region, idea search, content search, rename, menu new DOCX, backup/restore, restart')
