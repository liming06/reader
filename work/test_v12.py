"""Real Qt editing, re-open, search, and persistence; all files generated in isolated tmp."""
from pathlib import Path
import sys,os,uuid,zipfile
os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path.insert(0,str(Path(__file__).parent/'app'))
from desk import *
from PySide6.QtTest import QTest
from composer import LinkSheet,ThoughtEdit
from richnote import safe_url
from notepreview import NotePreview
app=init_app()
lib=Library((Path(__file__).parent/'tmp'/uuid.uuid4().hex).resolve())
style(app,False);seed(lib)
w=Desk(lib)
w.resize(1410,910);w.show();w.activateWindow()
QTest.qWait(90)
def capture(view,n):
    QTest.qWait(100)
    view.grab().save(str(Path(__file__).parent/'tmp'/(n+'.png')))
source=next(p for p in lib.files if p.endswith('.pdf'))
file=next(p for p in lib.files if p.endswith('.png'))
raw=Path(source).read_bytes()
pdf=w.open_file(source)
anchor=lib.notes(source)[0]['anchor']
d=NoteDialog(w,source,anchor)
d.resize(809,760);d.show();d.activateWindow()
e=d.body;tools=d.tools
QTest.qWait(50)
e.setFocus()
e.insertPlainText('衰减模型的参数对照')
e.selectAll()
QTest.keyClick(e,Qt.Key_B,Qt.ControlModifier)
tools.size_change('17')
tools.apply_color('#2673ce')
e.moveCursor(QTextCursor.End)
e.setCurrentCharFormat(QTextCharFormat())
e.insertPlainText('\n记录不同阻尼系数对应的峰值，核对包络线与仿真输出。')
e.insertPlainText('\n')
def enter_web():
    sheet=app.activeModalWidget()
    assert isinstance(sheet,LinkSheet)
    sheet.title.setText('查阅 NumPy 指数函数说明')
    sheet.url.setText('https://numpy.org/doc/stable/reference/generated/numpy.exp.html')
    sheet.accept()
QTimer.singleShot(50,enter_web)
tools.buttons['hyperlink'].click()
QTest.qWait(60)
e.insertPlainText('    ')
e.insert_link('Matplotlib 绘图文档','https://matplotlib.org/')
e.insertPlainText('\n')
image=QImage(file)
assert not image.isNull()
# Inject a MIME image directly without writing to the desktop clipboard.
m=QMimeData();m.setImageData(image)
e.insertFromMimeData(m)
e.insertPlainText('下一步：补充采样间隔的敏感性分析。')
e.moveCursor(QTextCursor.End)
tools.list_style('bullet')
e.insertPlainText('\n对照两组参数的半衰期。')
e.moveCursor(QTextCursor.Start)
d.cat.setCurrentText('创新想法')
d.tags.setText('参数对照, 衰减模型')
d.stars.setCurrentIndex(4)
capture(d,'v12-editor')
text,rich,images=e.payload()
assert len(images)==1
runs=[r for block in rich['blocks'] for r in block['runs']]
assert runs[0].get('bold') and runs[0]['size']==17 and runs[0]['color']=='#2673ce'
assert len([r for r in runs if 'href' in r])==2
assert sum(b['list']=='bullet' for b in rich['blocks'])==2
assert '〔图片〕' in text
d.accept();d.deleteLater()
w.updated(source)
n=lib.notes(source)[0]
assert n['body']==text
assert n['rich']==rich
assert n['id'] in w.side.cards and isinstance(w.side.cards[n['id']].preview,NotePreview)
capture(w,'v12-view')
Path(file).unlink()
d=NoteDialog(w,source,n=n)
d.show()
QTest.qWait(100)
after=d.body.payload()
assert after[0]==text and after[2]==images
assert after[1]==rich
d.accept();d.deleteLater()
w.done_note(lib.notes(source)[0])
assert lib.images(n['id'])==images
w.copy_note(n)
second=NoteDialog(w,'')
second.body.paste()
duplicate=second.body.payload()
assert '衰减模型' in duplicate[0] and len(duplicate[2])==1,duplicate[:2]
assert any(r.get('href','').startswith('https://numpy.org') for b in duplicate[1]['blocks'] for r in b['runs'])
second.body.clear()
second.body.insert_photo(image)
second.body.insert_photo(image)
assert second.save_button.isEnabled()
assert second.body.payload()[0].count('〔图片〕')==2
second.body.selectAll()
second.tools.toggle('italic')
second.tools.clean()
assert len(second.body.payload()[2])==1
second.reject()
second.deleteLater()
w.navigate('ideas');w.query.setText('numpy.org');w.do_search()
assert len(w.displayed)==1
for s in ('.md','.docx'):
    p=str(lib.home/('想法'+s))
    out=export_notes(p,[dict(n,images=images)])
    if s=='.docx':
        with zipfile.ZipFile(p) as z:
            assert any(k.startswith('word/media/') for k in z.namelist())
            assert b'numpy.org' in z.read('word/_rels/document.xml.rels')
    else:assert 'numpy.org' in Path(p).read_text('utf-8') and out
assert Path(source).read_bytes()==raw
w.close();lib.db.close()
lib=Library(lib.home)
assert lib.images(n['id'])==images
lib.db.close()
assert not safe_url('file:///C:/temp/foo') and not safe_url('javascript:1')
if app.platformName()=='offscreen':app.clipboard().clear()
print('OK: styling, two links, image paste, preview, reopen, file independence, link search, export, backup')
