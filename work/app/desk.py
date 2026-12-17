from catalog import Catalog, NAV
from finder import QuickLook,TabStrip,SearchField,MenuChoice
from actions import *
from examples import seed
import traceback

def init_app():
    app=QApplication(sys.argv[:1]);app.setApplicationName('研迹')
    app.setStyle('Fusion')
    if app.platformName()=='offscreen':
        for name in ('msyh.ttc','msyhbd.ttc','consola.ttf','seguisym.ttf'):
            QFontDatabase.addApplicationFont('C:/Windows/Fonts/'+name)
    font=QFont('Microsoft YaHei UI');font.setPixelSize(14)
    app.setFont(font)
    app.setWindowIcon(logo())
    tr=QTranslator(app)
    if tr.load('qtbase_zh_CN',QLibraryInfo.path(QLibraryInfo.TranslationsPath)):app.installTranslator(tr)
    return app

class Desk(QMainWindow,Catalog,FileActions):
    def __init__(self,lib):
        super().__init__()
        self.lib=lib
        self.setWindowTitle('研迹')
        self.focus_state=None
        self.quick_undo=None
        self.setMinimumSize(960,580)
        size=QApplication.primaryScreen().availableGeometry()
        self.resize(min(1420,size.width()-50),min(890,size.height()-50))
        self.setAcceptDrops(True)
        self.mode='roots';self.folder=''
        self.debounce=QTimer(self,singleShot=True,interval=360)
        self.debounce.timeout.connect(self.do_search)
        frame=QWidget()
        self.setCentralWidget(frame)
        layout=box(frame,True,0)
        self.tabs=TabStrip(frame)
        self.tabs.setExpanding(False);self.tabs.setUsesScrollButtons(True);self.tabs.setElideMode(Qt.ElideMiddle)
        self.tabs.setDrawBase(False);self.tabs.setDocumentMode(True);self.tabs.setTabsClosable(False)
        self.tabs.addTab(logo(),'我的文库')
        self.tabs.setTabButton(0,QTabBar.RightSide,None)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self.switch)
        bar=QWidget();bar.setObjectName('tools')
        h=box(bar,False,4,(16,11,14,11))
        badge=label();badge.setPixmap(logo().pixmap(33,33))
        h.addWidget(badge);h.addSpacing(3)
        h.addWidget(label('研迹','brand'));h.addSpacing(10)
        h.addWidget(btn('',lambda:self.toggle(self.left),'leftpanel','切换左侧栏   Ctrl+['))
        h.addSpacing(5);h.addWidget(line(True));h.addSpacing(6)
        h.addWidget(btn('添加文件夹',self.add_folder,'addfolder','连接已有文件夹   Ctrl+Shift+O'))
        b=btn('新建',ico='plus',tip='新建文件或文件夹')
        m=QMenu(b);self.populate_new(m);b.setMenu(m)
        h.addWidget(b)
        h.addWidget(btn('打开',self.browse,'open','打开文件   Ctrl+O'))
        h.addSpacing(4)
        write=btn('记想法',self.standalone,tip='创建独立想法   Ctrl+N',style='primary')
        write.setIcon(icon('note','#ffffff'));h.addWidget(write)
        h.addStretch(1)
        self.searchwrap=QFrame()
        self.searchwrap.setObjectName('searchWrap')
        self.searchwrap.setMaximumWidth(426)
        search=box(self.searchwrap,False,1,(7,2,3,2))
        self.target=MenuChoice();self.target.addItems(['文件与描述','想法','全文'])
        self.target.setToolTip('搜索范围为添加到文库的文件夹。全文包括文本、Word 正文与 PDF 文字层。')
        self.target.currentIndexChanged.connect(self.do_search)
        self.query=SearchField()
        self.magnifier=label();self.magnifier.setPixmap(icon('search','#858892').pixmap(17,17))
        search.addSpacing(3);search.addWidget(self.magnifier)
        self.query.setClearButtonEnabled(True)
        self.query.setPlaceholderText('搜索文库   Ctrl+P')
        self.query.setMinimumWidth(120);self.query.setMaximumWidth(332)
        self.query.textChanged.connect(lambda *_:self.debounce.start())
        self.query.returnPressed.connect(self.do_search)
        search.addWidget(self.query,1)
        search.addWidget(line(True));search.addWidget(self.target)
        h.addWidget(self.searchwrap,5)
        h.addSpacing(7)
        self.concentrate=btn('',self.focus_mode,'focus','进入或退出专注模式   F11')
        self.concentrate.setCheckable(True);h.addWidget(self.concentrate)
        self.night_button=btn('',self.theme,'sun' if dark() else 'moon','浅色与深色模式')
        h.addWidget(self.night_button)
        h.addWidget(btn('',lambda:self.toggle(self.side),'panel','切换信息与标注   Ctrl+]'))
        self.menu_button=btn('',ico='dots',tip='更多操作与设置')
        self.more=QMenu(self.menu_button);self.menu_button.setMenu(self.more);h.addWidget(self.menu_button)
        layout.addWidget(bar)
        layout.addWidget(self.tabs)
        layout.addWidget(line())
        self.splitter=QSplitter()
        self.splitter.setHandleWidth(1)
        self.splitter.setChildrenCollapsible(False)
        self.stack=QStackedWidget();self.stack.setObjectName('workspace')
        self.stack.setMinimumWidth(325)
        self.panels()
        self.side=Inspector(self)
        self.splitter.addWidget(self.left)
        self.splitter.addWidget(self.stack)
        self.splitter.addWidget(self.side)
        self.splitter.setStretchFactor(0,0);self.splitter.setStretchFactor(1,1);self.splitter.setStretchFactor(2,0)
        self.splitter.setSizes(self.lib.get('widths',[245,max(420,self.width()-565),318]))
        layout.addWidget(self.splitter,1)
        self.location=label('','small')
        self.location.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.statusBar().addWidget(self.location,1)
        self.location.setContentsMargins(12,0,0,0)
        self.statusBar().setSizeGripEnabled(False)
        self.tip=label('空格  快速查看      双击  打开','small')
        self.statusBar().addPermanentWidget(self.tip)
        self.tip.setContentsMargins(0,0,12,0)
        self.undo_btn=btn('撤销高亮',self.undo_quick,style='blue')
        self.statusBar().addPermanentWidget(self.undo_btn)
        self.undo_btn.hide()
        self.undo_timer=QTimer(self,singleShot=True,interval=6500);self.undo_timer.timeout.connect(self.undo_btn.hide)
        self.splitter.splitterMoved.connect(lambda *_:self.reset_columns())
        self.menus()
        self.build_tree()
        r=self.lib.get('last','')
        if not r or not any(under(r,root) for root in self.lib.roots) or not os.path.isdir(r):
            r=next((p for p in self.lib.roots if os.path.isdir(p)),None)
        if r:self.navigate('dir',r);self.select_node(r,True)
        else:self.navigate('roots')
        QTimer.singleShot(0,self.reset_columns)
    def menus(self):
        def add(m,name,fn,shortcut=''):
            a=m.addAction(name)
            if shortcut:a.setShortcut(QKeySequence(shortcut));self.addAction(a)
            a.triggered.connect(lambda _:fn())
            return a
        f=self.more.addMenu('文件')
        add(f,'添加项目文件夹',self.add_folder,'Ctrl+Shift+O')
        add(f,'打开文件…',self.browse,'Ctrl+O')
        self.populate_new(f.addMenu('新建'))
        f.addSeparator()
        add(f,'保存',lambda:self.save_editor(self.stack.currentWidget()),'Ctrl+S')
        add(f,'另存为副本…',lambda:self.save_editor(self.stack.currentWidget(),True),'Ctrl+Shift+S')
        add(f,'历史版本',lambda:self.history(self.side.path))
        add(f,'用系统默认应用打开',lambda:self.external(self.side.path))
        f.addSeparator()
        add(f,'关闭标签页',lambda:self.close_tab(self.tabs.currentIndex()),'Ctrl+W')
        add(f,'退出',self.close,'Alt+F4')
        f=self.more.addMenu('编辑')
        add(f,'切换阅读与编辑',self.toggle_editor,'Ctrl+E')
        add(f,'查找与替换',self.find,'Ctrl+F')
        add(f,'编辑总体描述',lambda:self.description(self.side.path) if self.side.path else None)
        add(f,'收藏或取消收藏',self.side.favorite,'Ctrl+D')
        f=self.more.addMenu('查看')
        add(f,'我的文库',lambda:self.navigate('roots'),'Ctrl+1')
        add(f,'想法中心',lambda:self.navigate('ideas'),'Ctrl+2')
        add(f,'搜索文库',self.search_box,'Ctrl+P')
        add(f,'刷新',self.refresh,'F5')
        f.addSeparator()
        add(f,'切换左栏',lambda:self.toggle(self.left),'Ctrl+[')
        add(f,'切换右栏',lambda:self.toggle(self.side),'Ctrl+]')
        add(f,'专注模式',self.focus_mode,'F11')
        self.night_action=add(f,'深色模式',self.theme)
        self.night_action.setCheckable(True);self.night_action.setChecked(dark())
        f=self.more.addMenu('标注')
        add(f,'添加想法',self.annotate,'Ctrl+M')
        add(f,'独立想法',self.standalone,'Ctrl+N')
        add(f,'导出想法…',self.export)
        f=self.more.addMenu('工具')
        add(f,'备份描述和想法…',self.backup_library)
        add(f,'恢复描述和想法…',self.restore_library)
        add(f,'打开本地数据目录',lambda:self.external(str(self.lib.home)))
        f=self.more.addMenu('帮助')
        add(f,'使用说明',self.help,'F1')
        add(f,'关于研迹',lambda:QMessageBox.information(self,'研迹 · Research Desk','研迹 1.2  ·  个人科研资料库\n\n数据目录\n'+str(self.lib.home)+'\n\n桌面界面使用 Qt / PySide6，PDF 使用 PyMuPDF，另使用 lxml、Pygments 和 Send2Trash。'))
    def focus_mode(self):
        if self.focus_state is None:
            self.focus_state=(not self.left.isHidden(),not self.side.isHidden())
            self.side.flush();self.left.hide();self.side.hide()
            self.concentrate.setChecked(True)
        else:
            left,right=self.focus_state;self.focus_state=None
            self.left.setVisible(left);self.side.setVisible(right)
            self.concentrate.setChecked(False)
        QTimer.singleShot(0,self.reset_columns)
    def toggle(self,widget):
        if self.focus_state:
            self.focus_state=None
            self.concentrate.setChecked(False)
        widget.setVisible(not widget.isVisible())
        QTimer.singleShot(0,self.reset_columns)
    def theme(self):
        self.lib.put('dark',not dark())
        style(QApplication.instance(),self.lib.get('dark'))
        self.night_action.setChecked(dark())
        self.night_button.setProperty('symbol','sun' if dark() else 'moon')
        for button in self.findChildren(QPushButton):
            if button.property('symbol'):
                button.setIcon(icon(button.property('symbol')))
        self.side.load(self.side.path,True);self.refresh()
    def search_box(self):
        self.query.setFocus();self.query.selectAll()
    def toggle_editor(self):
        w=self.stack.currentWidget()
        if isinstance(w,Editor):w.set_editable(w.edit.isReadOnly())
        else:self.msg('打开 Word 文档或代码等文本文件后可进行内部编辑。')
    def find(self):
        w=self.stack.currentWidget()
        if hasattr(w,'find'):w.find()
        else:self.search_box()
    def switch(self,j):
        if j<0 or j>=self.stack.count():return
        self.side.flush();self.stack.setCurrentIndex(j)
        if hasattr(self,'tip'):
            w=self.stack.currentWidget()
            self.tip.setText(('选中内容后按 Ctrl+M 记想法' if isinstance(w,PaperView) else 'Ctrl+E  编辑      Ctrl+M  记想法' if isinstance(w,Editor) else '') if j else '空格  快速查看      双击  打开')
        if j:
            self.debounce.stop()
            p=self.stack.widget(j).source
            self.inspect(p)
            self.select_node(p)
        else:
            if self.mode=='dir':self.select_node(self.folder)
            elif self.mode in self.nav:self.tree.setCurrentItem(self.nav[self.mode])
            if self.list.selectedItems():self.on_selected()
            else:self.inspect(self.folder if self.mode=='dir' else '')
            self.reset_columns()
    def highlight_note(self,nid):
        if self.focus_state:self.focus_mode()
        self.side.show()
        self.side.focus_note(nid)
        QTimer.singleShot(5,lambda:self.side.focus_note(nid))
    def mark(self,view,anchor,color):
        p=view.source
        if not anchor or not anchor.get('rects'):return
        self.side.flush()
        nid=self.lib.save_note(p,'区域高亮' if anchor.get('kind')=='area' else '文字高亮','重点内容',anchor,color=color)
        self.updated(p)
        self.quick_undo=(p,nid)
        self.undo_btn.show();self.undo_timer.start()
        self.statusBar().showMessage('已保存高亮',6400)
        if self.side.path==p and self.side.isVisible():self.side.focus_note(nid)
    def undo_quick(self):
        self.undo_btn.hide();self.undo_timer.stop()
        if self.quick_undo:
            p,nid=self.quick_undo;self.quick_undo=None
            n=next((n for n in self.lib.notes(p) if n['id']==nid),None)
            if n and n['body'] in ('文字高亮','区域高亮') and n['updated']==n['created']:
                self.lib.remove_note(n);self.updated(p);self.msg('已撤销高亮')
    def annotate(self):
        w=self.stack.currentWidget()
        anchor=w.selection() if hasattr(w,'selection') else None
        self.edit_note(None,self.side.path,anchor or {})
    def standalone(self):self.edit_note(None,'',{})
    def edit_note(self,n=None,p=None,anchor=None):
        self.side.flush()
        if n:p=n['path']
        p=p or ''
        self.quick_undo=None;self.undo_btn.hide()
        dialog=NoteDialog(self,p,anchor,n)
        result=dialog.exec()
        dialog.deleteLater()
        if result:
            self.updated(p)
            if not p:self.navigate('ideas')
    def updated(self,p):
        self.side.flush()
        if self.side.path==p:self.side.draw_notes()
        for j in range(1,self.stack.count()):
            w=self.stack.widget(j)
            if w.source==p and hasattr(w,'set_notes'):w.set_notes(self.lib.notes(p))
        if self.mode in ('ideas','todo'):self.show_list()
        else:self.sync_row(p)
        self.msg('已更新本地想法。')
    def note_menu(self,n,pos):
        m=QMenu(self)
        m.addAction('编辑想法',lambda:self.edit_note(n))
        m.addAction('定位原文',lambda:self.follow(n))
        w=self.stack.currentWidget()
        if getattr(w,'source',None)==n['path'] and hasattr(w,'selection') and w.selection():
            m.addAction('重新关联到当前选区',lambda:self.edit_note(n,anchor=w.selection()))
        if n['link']:m.addAction('查看关联文件',lambda:self.open_file(n['link']))
        m.addAction('复制想法',lambda:self.copy_note(n))
        m.addAction('标为未完成' if n['done'] else '标为完成',lambda:self.done_note(n))
        m.addSeparator()
        m.addAction('删除想法',lambda:self.delete_note(n))
        m.exec(pos)
    def copy_note(self,n):
        if n.get('rich'):
            from richnote import load_rich
            from notepreview import _copy_fragment
            images=self.lib.images(n['id'])
            view=QTextEdit()
            load_rich(view,n['rich'],images)
            view.selectAll()
            _copy_fragment(view.textCursor(),images)
        else:QApplication.clipboard().setText(n['body'])
    def delete_note(self,n):
        if self.ask('确定删除想法？','将同时移除原文上的高亮，原文件内容不受影响。'):
            self.lib.remove_note(n);self.updated(n['path'])
    def done_note(self,n):
        self.lib.save_note(n['path'],n['body'],n['cat'],n['anchor'],n['tag'],n['stars'],n['link'],not n['done'],n['id'],n['color'])
        self.updated(n['path'])
    def follow(self,n):
        if not n['path']:return self.edit_note(n)
        w=self.open_file(n['path'])
        if n['anchor'] and hasattr(w,'jump') and w.jump(n['anchor']) is False:
            self.msg('无法可靠定位。请核对摘录，选中原文后右键标注卡片重新关联。')
        self.highlight_note(n['id'])
    def export(self):
        self.side.flush()
        if self.tabs.currentIndex()==0 and self.mode in ('ideas','todo'):notes=self.displayed
        elif self.side.path:notes=self.lib.notes(self.side.path)
        else:notes=self.lib.notes()
        if not notes:return self.msg('这里没有可导出的想法。')
        name,fmt=QFileDialog.getSaveFileName(self,'导出 '+str(len(notes))+' 条想法','科研想法','Markdown (*.md);;Word 文档 (*.docx)')
        if name:
            if not ext(name):name+='.docx' if 'docx' in fmt else '.md'
            p=norm(name)
            if any(p.casefold()==k.casefold() for k in self.lib.files):return self.warn('请另取名称，避免覆盖文库原件。')
            ready=[dict(n,images=self.lib.images(n['id'])) if n.get('rich') else n for n in notes]
            assets=export_notes(p,ready)
            self.msg('已导出，图片文件夹请与 Markdown 一同保留。' if assets else '已导出到 '+p)
    def backup_library(self):
        self.side.flush()
        name=QFileDialog.getSaveFileName(self,'备份项目信息、描述和想法','研迹备份_'+time.strftime('%Y%m%d_%H%M%S')+'.db','研迹数据库 (*.db)')[0]
        if name:
            if ext(name)!='.db' or os.path.exists(name):return self.warn('请选择新的 .db 文件名。')
            self.lib.snapshot(name);self.msg('资料库已备份。论文、代码原件和版本文件需要另行保留。')
    def restore_library(self):
        name=QFileDialog.getOpenFileName(self,'恢复资料库','','研迹数据库 (*.db)')[0]
        if not name:return
        if not self.ask('用备份替换当前资料库？','仅选择你自己导出的备份。当前记录将自动备份，磁盘文件不变。'):return
        if not self.close_under():return
        self.side.flush();self.lib.restore(name)
        self.build_tree();self.navigate('roots');self.inspect('',True);self.msg('已恢复。')
    def help(self):
        d=QDialog(self);d.resize(620,535);d.setWindowTitle('使用说明')
        l=box(d,True,10,(12,12,12,12));t=QTextBrowser()
        t.setMarkdown((Path(__file__).parent/'guide.md').read_text('utf-8'))
        l.addWidget(t);l.addWidget(btn('关闭',d.accept,style='outline'),0,Qt.AlignRight);d.exec()
    def resizeEvent(self,e):
        super().resizeEvent(e)
        if hasattr(self,'list'):QTimer.singleShot(0,self.reset_columns)
    def dragEnterEvent(self,e):
        if any(u.isLocalFile() for u in e.mimeData().urls()):e.acceptProposedAction()
    def dropEvent(self,e):
        for u in e.mimeData().urls():
            if u.isLocalFile():
                p=u.toLocalFile()
                if os.path.isdir(p):self.add_folder(p)
                else:self.open_file(p)
        e.acceptProposedAction()
    def closeEvent(self,e):
        e.ignore()
        self.side.flush()
        if not self.close_under():return
        if self.focus_state:self.focus_mode()
        if self.folder:self.lib.put('last',self.folder)
        if all(self.splitter.sizes()):self.lib.put('widths',self.splitter.sizes())
        e.accept()

def self_test(app,ocr=False):
    # Exercise the packaged Qt plugins and document engines without user data.
    import tempfile
    with tempfile.TemporaryDirectory(prefix='YanjiTest-') as testdir:
        lib=Library(Path(testdir).resolve())
        style(app,False)
        root=seed(lib)
        window=Desk(lib)
        window.resize(1280,800)
        window.show()
        app.processEvents()
        assert window.list.topLevelItemCount()==8
        assert (Path(__file__).parent/'guide.md').is_file()
        for s in ('.py','.m','.html','.pdf','.png','.docx'):
            p=next(k for k in lib.files if k.endswith(s))
            raw=Path(p).read_bytes()
            w=window.open_file(p)
            app.processEvents()
            w.grab()
            for n in lib.notes(p):
                if n['anchor']:assert w.jump(n['anchor']) is not False
            if s=='.pdf':
                assert w.lines and w.scanner
                w.pick_text((0,0),(0,1))
                selected=w.selection()['quote']
                w.highlight('#ffbe00')
                assert lib.notes(p)[0]['anchor']['quote']==selected
                window.undo_quick()
                assert len(lib.notes(p))==1
                if ocr:
                    w.scanner.button.click()
                    deadline=time.monotonic()+27
                    while w.scanner.task and time.monotonic()<deadline:
                        app.processEvents()
                        time.sleep(.02)
                    assert w._ocr.get(1),w.hint.text()
            if isinstance(w,Editor):
                w.set_editable(True)
                w.edit.moveCursor(QTextCursor.End)
                w.edit.insertPlainText('自检')
                data=w.dump()
                lib.write(p,data,w.fingerprint)
                w.saved()
                assert lib.versions(p)
                if s=='.docx':assert '自检' in WordModel(data).plain_text()
            else:assert Path(p).read_bytes()==raw
        note=NoteDialog(window,'')
        note.body.insert_link('参考链接','https://example.org/paper')
        note.body.insert_photo(QImage(next(k for k in lib.files if k.endswith('.png'))))
        note.tools.toggle('bold')
        note.body.insertPlainText('测试图文想法')
        note.accept()
        n=lib.notes('')[0]
        assert n['rich'] and lib.images(n['id'])
        edit=NoteDialog(window,'',n=n)
        assert edit.body.payload()[1]==n['rich']
        lib.snapshot(str(Path(testdir)/'test.db'))
        export_notes(str(Path(testdir)/'notes.docx'),[dict(r,images=lib.images(r['id'])) for r in lib.notes()])
        window.navigate('ideas')
        app.processEvents()
        window.close()
        app.processEvents()
        lib.db.close()

def main():
    if sys.argv[1:] in (['--self-test'],['--self-test-ocr']):
        os.environ['QT_QPA_PLATFORM']='offscreen'
        try:
            app=init_app()
            self_test(app,sys.argv[1]=='--self-test-ocr')
        except Exception:
            if sys.stderr:traceback.print_exc()
            sys.exit(1)
        return
    app=init_app()
    home=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'YanjiDesk'
    home.mkdir(parents=True,exist_ok=True)
    lock=QLockFile(str(home/'running.lock'))
    lock.setStaleLockTime(0)
    if not lock.tryLock(150):
        QMessageBox.information(None,'研迹','资料库已打开。请切换到已运行的研迹窗口。')
        return
    def exception(t,v,tb):
        with (home/'errors.log').open('a',encoding='utf-8') as f:
            print(stamp(),file=f);traceback.print_exception(t,v,tb,file=f)
        QMessageBox.warning(None,'研迹 · 操作未完成',str(v)[:500]+'\n\n可在本地数据目录查看 errors.log。')
    sys.excepthook=exception
    lib=Library(home)
    style(app,lib.get('dark',False))
    if lib.get('roots') is None:
        try:seed(lib)
        except Exception:
            with (home/'errors.log').open('a',encoding='utf-8') as f:traceback.print_exc(file=f)
    w=Desk(lib)
    w.show()
    for arg in sys.argv[1:]:
        if os.path.exists(arg):
            if os.path.isdir(arg):w.add_folder(arg)
            else:w.open_file(arg)
    app.exec()
    lib.db.close()
    lock.unlock()
if __name__=='__main__':main()
