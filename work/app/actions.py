from margins import *
from editor import Editor
from wordio import WordModel
from paper import PaperView
from lookup import export_notes
from send2trash import send2trash

class FileActions:
    def ask(self,title,detail):
        d=QMessageBox(self);d.setWindowTitle('研迹')
        d.setTextFormat(Qt.PlainText);d.setText(title);d.setInformativeText(detail)
        ok=d.addButton('确定',QMessageBox.AcceptRole)
        no=d.addButton('取消',QMessageBox.RejectRole)
        d.setDefaultButton(no);d.exec()
        return d.clickedButton()==ok
    def warn(self,detail):
        d=QMessageBox(self);d.setWindowTitle('研迹')
        d.setTextFormat(Qt.PlainText);d.setText(str(detail))
        d.setIcon(QMessageBox.Warning);d.addButton('知道了',QMessageBox.AcceptRole);d.exec()
    def msg(self,t):
        self.statusBar().showMessage(t,5300)
    def base(self):
        p=self.side.path
        if p and os.path.isdir(p):return p
        return os.path.dirname(p) if p else (self.folder or next(iter(self.lib.roots),''))
    def add_folder(self,p=''):
        p=p or QFileDialog.getExistingDirectory(self,'选择项目文件夹')
        if not p:return
        p=self.lib.key(norm(p))
        p=next((r for r in self.lib.roots if os.path.normcase(p)==os.path.normcase(r)),p)
        if p not in self.lib.roots:
            self.lib.put('roots',self.lib.roots+[p])
            self.build_tree()
        self.navigate('dir',p)
        self.select_node(p,True)
    def forget(self,p):
        if not self.ask('从文库移除这个项目？','保留磁盘上的文件和全部想法。'):return
        self.lib.put('roots',[r for r in self.lib.roots if r!=p])
        self.build_tree();self.navigate('roots')
    def browse(self):
        paths=QFileDialog.getOpenFileNames(self,'打开本地文件',self.base(),'常用文件 (*.docx *.pdf *.py *.m *.html *.htm *.txt *.md *.png *.jpg *.csv *.tex);;所有文件 (*)',options=QFileDialog.DontUseCustomDirectoryIcons)[0]
        for p in paths:self.open_file(p)
    def create_entry(self,suffix,base=''):
        base=base or self.base()
        if not base or not os.path.isdir(base):
            base=QFileDialog.getExistingDirectory(self,'选择保存位置')
            if not base:return
            base=norm(base)
        folder=suffix=='dir'
        name,ok=QInputDialog.getText(self,'新建文件夹' if folder else '新建文件','保存到 '+base,text='新建文件夹' if folder else '未命名'+suffix)
        if not ok:return
        name=validate_name(name)
        if not folder and suffix and not ext(name):name+=suffix
        path=os.path.join(base,name)
        if os.path.exists(path):return self.warn('同名文件或文件夹已存在。')
        self.lib.check_new(path)
        if folder:os.mkdir(path)
        else:
            if ext(path) not in EDIT:raise ValueError('请选择可编辑的文本或 DOCX 扩展名。')
            atomic_write(path,WordModel().raw if ext(path)=='.docx' else b'')
        self.build_tree()
        self.navigate('dir',base,path)
        if not folder:
            w=self.open_file(path)
            if isinstance(w,Editor):w.set_editable(True);w.edit.setFocus()
    def populate_new(self,m,base=''):
        for title,sfx in [('文件夹','dir'),('Word 文档   .docx','.docx'),('Python   .py','.py'),('HTML   .html','.html'),('MATLAB   .m','.m'),('Markdown   .md','.md'),('文本   .txt','.txt'),('LaTeX   .tex','.tex')]:
            m.addAction(icon('folder') if sfx=='dir' else badge(sfx),title,partial(self.create_entry,sfx,base))
    def context(self,tree,point):
        i=tree.itemAt(point);m=QMenu(self)
        pos=tree.viewport().mapToGlobal(point)
        if i and hasattr(i,'note'):return self.note_menu(i.note,pos)
        p=getattr(i,'path','') if i else (self.folder if tree==self.list and self.mode=='dir' else '')
        if p:
            if not os.path.exists(p):
                m.addAction('重新关联路径',partial(self.missing,p))
            else:
                m.addAction('打开',partial(self.open_file,p))
                m.addAction('用系统默认应用打开',partial(self.external,p))
                if os.path.isdir(p):self.populate_new(m.addMenu('新建'),p)
                m.addSeparator()
            m.addAction('编辑总体描述',partial(self.description,p))
            m.addAction('添加整份备注',partial(self.edit_note,None,p,{}))
            m.addAction('取消收藏' if self.lib.meta(p)['fav'] else '加入收藏',partial(self.toggle_fav,p))
            m.addAction('复制完整路径',lambda:QApplication.clipboard().setText(p))
            if os.path.isfile(p):
                m.addAction('打开所在文件夹',partial(self.external,os.path.dirname(p)))
                m.addAction('历史版本',partial(self.history,p))
            if p in self.lib.roots:
                m.addSeparator();m.addAction('从文库移除项目',partial(self.forget,p))
            elif os.path.exists(p):
                m.addSeparator()
                m.addAction('重命名',partial(self.transfer,p,'rename'))
                m.addAction('复制到…',partial(self.transfer,p,'copy'))
                m.addAction('移动到…',partial(self.transfer,p,'move'))
                m.addSeparator()
                m.addAction('移入回收站',partial(self.trash,p))
        else:
            m.addAction('添加文件夹',self.add_folder)
            m.addAction('打开文件',self.browse)
            m.addAction('记录独立想法',self.standalone)
        m.exec(pos)
    def description(self,p):
        if self.side.path!=p:
            if os.path.isdir(p):self.navigate('dir',p)
            else:self.navigate('dir',os.path.dirname(p),p)
        self.side.show();self.inspect(p)
        self.side.desc.setFocus();self.side.scroll.ensureWidgetVisible(self.side.desc)
    def toggle_fav(self,p):
        self.lib.change(p,fav=int(not self.lib.meta(p)['fav']))
        if self.side.path==p:self.side.update_star()
        self.sync_row(p)
        if self.mode=='fav':self.show_list()
    def missing(self,p):
        if not self.ask('找不到原件，是否重新关联？',p+'\n请选择同一份文件或文件夹。原有想法将随之迁移。'):return
        new=QFileDialog.getExistingDirectory(self,'重新选择项目') if p in self.lib.roots or any(under(k,p) and k!=p for k in self.lib.files) else QFileDialog.getOpenFileName(self,'定位原件')[0]
        if new:
            new=norm(new)
            self.side.flush()
            if p not in self.lib.files:self.lib.change(p)
            self.lib.relocate(p,new)
            self.build_tree()
            self.open_file(new)
    def transfer(self,p,op):
        self.side.flush()
        if op=='rename':
            name,ok=QInputDialog.getText(self,'重命名','新名称',text=short(p))
            if not ok or name==short(p):return
            dest=os.path.join(os.path.dirname(p),validate_name(name))
        else:
            folder=QFileDialog.getExistingDirectory(self,'选择目标文件夹',os.path.dirname(p))
            if not folder:return
            dest=os.path.join(norm(folder),short(p))
        if under(dest,p) or os.path.exists(dest) or any(under(k,dest) for k in self.lib.files):
            return self.warn('目标位置已有同名条目、标注记录或位于源目录中。请另选位置或名称。')
        if os.path.islink(p) or os.path.isjunction(p):return self.warn('请在系统资源管理器中处理链接。')
        if op=='copy':
            if os.path.isdir(p):shutil.copytree(p,dest,symlinks=True)
            else:
                with open(p,'rb') as src,open(dest,'xb') as out:shutil.copyfileobj(src,out)
        else:
            if not self.close_under(p):return
            if os.path.splitdrive(p)[0].lower()==os.path.splitdrive(dest)[0].lower():os.rename(p,dest)
            else:
                if not self.ask('确认跨磁盘移动？','将复制至新位置并删除原位置中的文件。'):return
                shutil.move(p,dest)
            self.lib.relocate(p,dest)
        self.build_tree();self.navigate('dir',os.path.dirname(dest),dest)
        self.msg('已完成，副本不继承原件标注。' if op=='copy' else '已更新文件位置和标注关联。')
    def trash(self,p):
        if p in self.lib.roots:return self.forget(p)
        if not self.ask('将此项目移至 Windows 回收站？',p+'\n想法与原文摘录仍保存在研迹。'):return
        self.side.flush()
        if not self.close_under(p):return
        send2trash(p)
        self.build_tree();self.navigate('dir',os.path.dirname(p))
    def external(self,p):
        if not p or not os.path.exists(p):return
        if not os.path.isdir(p) and ext(p) not in PAPER|{'.docx','.doc','.ppt','.pptx','.xls','.xlsx','.txt','.md','.htm','.html','.csv','.rtf'}:
            if not self.ask('是否调用 Windows 的关联程序？','某些文件可能被直接执行。请确认来源可信。\n'+p):return
        os.startfile(p)
    def reconnect(self,p):
        old=self.lib.recover_path(p)
        if old:
            for i in range(1,self.stack.count()):
                w=self.stack.widget(i)
                if under(w.source,old):
                    w.source=p+w.source[len(old):]
                    w.path=w.source
                    self.tabs.setTabToolTip(i,w.source)
                    self.tabs.setTabText(i,clip(short(w.source),24).replace('&','&&'))
                    if isinstance(w,Editor):self.tab_name(w)
                    if self.tabs.currentIndex()==i:self.inspect(w.source,True)
            if self.side.path and under(self.side.path,old):self.inspect(p+self.side.path[len(old):],True)
    def open_file(self,p):
        if not p:return
        self.side.flush();p=self.lib.key(norm(p))
        if not os.path.exists(p):return self.missing(p)
        if os.path.isdir(p):return self.navigate('dir',p)
        self.reconnect(p)
        for i in range(1,self.stack.count()):
            w=self.stack.widget(i)
            if os.path.normcase(w.source)==os.path.normcase(p):
                self.tabs.setCurrentIndex(i);self.inspect(w.source);return w
        s=ext(p)
        if s in PAPER:
            from recognize import attach
            w=PaperView(p)
            attach(w)
            w.quick_mark.connect(lambda anchor,color:self.mark(w,anchor,color))
        elif s in EDIT:
            if os.path.getsize(p)>(128 if s=='.docx' else 15)*1024*1024:
                raise ValueError('超过内置编辑容量，请右键选择「用系统默认应用打开」。')
            raw=Path(p).read_bytes();w=Editor(p,raw);w.fingerprint=digest(raw)
            w.edit.setObjectName('document');w.edit.style().unpolish(w.edit);w.edit.style().polish(w.edit)
            w.changed.connect(lambda dirty:self.tab_name(w))
            w.save_requested.connect(lambda:self.save_editor(w))
            w.save_as_requested.connect(lambda:self.save_editor(w,True))
        else:
            w=QWidget()
            l=box(w,True,12,(45,30,45,30));l.addStretch()
            l.addWidget(label(short(p),'title',True))
            l.addWidget(label('此格式可在右栏记录描述和想法。'+('旧版 .doc 请先用 Word 另存为 .docx，再在研迹内编辑。' if s=='.doc' else '如需查看或编辑内容，请使用关联的应用。'),'dim',True))
            l.addWidget(btn('用系统默认应用打开',lambda:self.external(p),style='primary'),0,Qt.AlignLeft)
            l.addStretch(2)
        w.source=p
        if hasattr(w,'set_notes'):
            w.set_notes(self.lib.notes(p))
            w.annotate.connect(lambda a:self.edit_note(None,w.source,a))
            w.clicked.connect(self.highlight_note)
        self.lib.change(p,touched=stamp())
        j=self.stack.addWidget(w)
        self.tabs.addTab(fileicon(p),clip(short(p),25).replace('&','&&'))
        self.tabs.setTabToolTip(j,p)
        self.tabs.setCurrentIndex(j);w.setFocus()
        return w
    def tab_name(self,w):
        j=self.stack.indexOf(w)
        if j>0:self.tabs.setTabText(j,('●  ' if w.dirty else '')+clip(short(w.source),24).replace('&','&&'))
    def save_editor(self,w,copy=False):
        if not isinstance(w,Editor):return True
        try:
            self.side.flush()
            if not copy and not w.dirty:return True
            p=w.source
            data=w.dump()
            if copy:
                f=Path(p)
                name=QFileDialog.getSaveFileName(self,'另存为副本',str(f.with_name(f.stem+' - 副本'+f.suffix)),f'{f.suffix} (*{f.suffix})')[0]
                if not name:return False
                dest=norm(name)
                if not ext(dest):dest+=ext(p)
                if ext(dest)!=ext(p):raise ValueError('请保持原扩展名。')
                if os.path.exists(dest):raise ValueError('为保留现有文件，请使用新的文件名。')
                self.lib.check_new(dest)
                self.lib.write(dest,data)
                self.msg('已另存副本，当前标签页仍是原文件。')
                return True
            self.lib.write(p,data,w.fingerprint)
            w.fingerprint=digest(data);w.saved()
            self.tab_name(w);self.inspect(p,True);self.sync_row(p);self.msg('已保存，原版本可从「文件 → 历史版本」查看。')
            return True
        except Exception as e:
            self.warn(str(e));return False
    def close_tab(self,i):
        if i<=0:return True
        self.side.flush()
        w=self.stack.widget(i)
        if isinstance(w,Editor) and w.dirty:
            d=QMessageBox(self);d.setWindowTitle('尚未保存')
            d.setTextFormat(Qt.PlainText);d.setText('保存对「'+short(w.source)+'」所做的修改？')
            save=d.addButton('保存',QMessageBox.AcceptRole)
            discard=d.addButton('放弃修改',QMessageBox.DestructiveRole)
            d.addButton('取消',QMessageBox.RejectRole);d.setDefaultButton(save);d.exec()
            if d.clickedButton()==save:
                if not self.save_editor(w):return False
            elif d.clickedButton()!=discard:return False
        if hasattr(w,'release'):w.release()
        self.stack.removeWidget(w)
        self.tabs.removeTab(i);w.deleteLater()
        self.switch(self.tabs.currentIndex())
        return True
    def close_under(self,path=''):
        for i in range(self.stack.count()-1,0,-1):
            if not path or under(self.stack.widget(i).source,path):
                if not self.close_tab(i):return False
        return True
    def history(self,p):
        if not p:return
        rows=self.lib.versions(p)
        if not rows:return self.msg('这个文件暂无历史版本。编辑并保存后，将在此保留原件。')
        d=QDialog(self);d.setWindowTitle('历史版本 · '+short(p));d.resize(530,390)
        l=box(d,True,10,(15,15,15,15))
        l.addWidget(label('选择一个版本，可另存为副本，或将它恢复到原位置。','dim',True))
        versions=QListWidget()
        for r in rows:versions.addItem(r['time']+'     '+size_str(r['size']))
        versions.setCurrentRow(0);l.addWidget(versions)
        def apply(replace):
            file=self.lib.archive/rows[versions.currentRow()]['filename']
            if not file.is_file():return self.warn('找不到这个历史文件。迁移资料库时请同时复制 versions 文件夹。')
            raw=file.read_bytes()
            if replace:
                if not self.ask('将所选版本恢复至原位置？','当前磁盘版本也会保留一份备份。'):return
                if not self.close_under(p):return
                self.lib.write(p,raw,digest(Path(p).read_bytes()) if os.path.exists(p) else None)
                self.open_file(p)
            else:
                f=Path(p);dest=QFileDialog.getSaveFileName(self,'提取副本',str(f.with_name(f.stem+' - 历史'+f.suffix)))[0]
                if not dest:return
                atomic_write(dest,raw)
            d.accept()
        h=box()
        h.addWidget(btn('另存为副本',lambda:apply(False),style='outline'));h.addStretch()
        h.addWidget(btn('恢复此版本',lambda:apply(True),style='primary'))
        l.addLayout(h);d.exec()

