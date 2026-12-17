from finder import *
from lookup import search_iter

NAV={'roots':('我的文库','grid','#007aff'),'fav':('我的收藏','star','#f8a118'),'recent':('最近打开','time','#007aff'),'ideas':('想法中心','bulb','#a05eea'),'todo':('待办事项','check','#24a56b')}

class Catalog:
    def panels(self):
        self.tree=Finder(self,True);t=self.tree
        t.setHeaderHidden(True);t.setObjectName('tree')
        t.setIndentation(16);t.setExpandsOnDoubleClick(False)
        t.itemExpanded.connect(self.populate)
        t.itemClicked.connect(lambda i,c:self.pick(i))
        t.itemDoubleClicked.connect(lambda i,c:self.tree_open(i))
        t.customContextMenuRequested.connect(lambda pos:self.context(self.tree,pos))
        self.left=QWidget()
        self.left.setObjectName('navigator')
        l=box(self.left,True,0,(10,0,10,10))
        h=box(pad=(12,13,4,4))
        h.addWidget(label('浏览','section'),1)
        h.addWidget(btn('',self.add_folder,'addfolder','添加本地文件夹'))
        l.addLayout(h);l.addWidget(t,1)
        h=box(pad=(10,8,4,0))
        device=label()
        device.setPixmap(icon('drive','#8c949f').pixmap(17,17))
        h.addWidget(device);h.addWidget(label('本地资料库','small'),1)
        l.addLayout(h)
        self.left.setMinimumWidth(176)
        self.page=QWidget();self.page.setObjectName('library')
        l=box(self.page,True,0,(14,0,14,6))
        h=box(pad=(0,12,0,10),gap=5)
        self.up=btn('',self.go_up,'up','返回上级目录')
        h.addWidget(self.up)
        self.crumb=label('','title')
        self.crumb.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        h.addWidget(self.crumb,1)
        self.cat=MenuChoice()
        self.cat.addItems(['全部类别']+list(CATS))
        self.cat.currentIndexChanged.connect(lambda:self.show_list() if self.mode in ('ideas','todo') else None)
        h.addWidget(self.cat)
        self.scopes=MenuChoice()
        self.scopes.setMaximumWidth(155)
        self.scopes.currentIndexChanged.connect(lambda:self.show_list() if self.mode in ('ideas','todo') else None)
        h.addWidget(self.scopes)
        self.counter=label('','small')
        h.addWidget(self.counter)
        self.export_btn=btn('',self.export,'export','导出当前列表中的想法')
        h.addWidget(self.export_btn)
        self.eye=btn('',self.preview,'eye','快速查看   空格')
        self.eye.setEnabled(False);h.addWidget(self.eye)
        h.addWidget(btn('',self.refresh,'reload','刷新  F5'))
        l.addLayout(h)
        self.list=Finder(self)
        t=self.list
        t.setRootIsDecorated(False)
        t.setAlternatingRowColors(False)
        t.setSortingEnabled(False)
        t.header().setStretchLastSection(False)
        t.header().setSectionsClickable(True)
        t.header().setDefaultAlignment(Qt.AlignLeft|Qt.AlignVCenter)
        t.header().sectionClicked.connect(self.sort_by)
        t.itemSelectionChanged.connect(self.on_selected)
        t.itemDoubleClicked.connect(self.activate)
        t.itemClicked.connect(self.click_row)
        t.customContextMenuRequested.connect(lambda pos:self.context(self.list,pos))
        self.blank=QWidget()
        v=box(self.blank,True,gap=12,pad=(25,5,25,5))
        v.addStretch()
        pict=label();pict.setPixmap(logo().pixmap(52,52));v.addWidget(pict,0,Qt.AlignCenter)
        self.blank_title=label('','title',True)
        self.blank_tip=label('','dim',True)
        for item in [self.blank_title,self.blank_tip]:
            item.setAlignment(Qt.AlignCenter);v.addWidget(item)
        self.blank_action=btn('添加文件夹',self.add_folder,style='primary')
        v.addWidget(self.blank_action,0,Qt.AlignCenter)
        v.addStretch(2)
        self.main_grid=QStackedWidget()
        self.main_grid.addWidget(t);self.main_grid.addWidget(self.blank)
        l.addWidget(self.main_grid,1)
        self.search_timer=QTimer(self,interval=9)
        self.search_timer.timeout.connect(self.search_step)
        self.scanning=None
        self.watcher=QFileSystemWatcher(self)
        self.reload_timer=QTimer(self,singleShot=True,interval=500)
        self.watcher.directoryChanged.connect(lambda *_:self.reload_timer.start())
        self.reload_timer.timeout.connect(self.live_refresh)
        self.stack.addWidget(self.page)
    def preview(self,tree=None):
        tree=tree or self.list
        i=tree.currentItem()
        p=getattr(i,'path','')
        if not p:return
        self.side.flush()
        if tree==self.list:
            files=list(dict.fromkeys(x.path for j in range(tree.topLevelItemCount()) if (x:=tree.topLevelItem(j)).path))
        else:
            owner=i.parent() or tree.invisibleRootItem()
            files=[x.path for j in range(owner.childCount()) if getattr((x:=owner.child(j)),'path','')]
        if p not in files:files=[p]
        d=QuickLook(self,files,files.index(p))
        if d.exec():self.open_file(d.path)
        elif tree==self.list and d.path in self.rows:tree.setCurrentItem(self.rows[d.path])
        d.deleteLater()
    def sort_by(self,c):
        t=self.list
        asc=Qt.DescendingOrder if t.header().sortIndicatorSection()==c and t.header().sortIndicatorOrder()==Qt.AscendingOrder else Qt.AscendingOrder
        t.header().setSortIndicatorShown(True)
        t.sortItems(c,asc)
    def build_tree(self):
        t=self.tree
        expanded={p for p,i in getattr(self,'nodes',{}).items() if i.isExpanded()}
        t.clear();self.nodes={};self.nav={}
        for k,(name,s,c) in NAV.items():
            i=QTreeWidgetItem(t,[name]);i.mode=k
            i.setIcon(0,icon(s,c,c if s=='star' else 'none'))
            self.nav[k]=i
        i=QTreeWidgetItem(t,['项目文件夹'])
        i.setFlags(Qt.NoItemFlags)
        f=QFont(t.font());f.setPixelSize(12);f.setWeight(QFont.DemiBold)
        i.setFont(0,f)
        i.setForeground(0,QColor('#8e97a4'))
        prev=self.scopes.currentData()
        self.scopes.blockSignals(True)
        self.scopes.clear();self.scopes.addItem('全部项目','')
        for p in self.lib.roots:
            it=self.make_node(t,p,True)
            self.scopes.addItem(short(p),p)
            if not os.path.isdir(p):it.setForeground(0,QColor('#cb6a67'))
        self.scopes.setCurrentIndex(max(0,self.scopes.findData(prev)))
        self.scopes.blockSignals(False)
        for p in sorted(expanded,key=len):
            if p in self.nodes:self.nodes[p].setExpanded(True)
    def make_node(self,owner,p,folder):
        i=QTreeWidgetItem(owner,[short(p)]);i.path=p
        self.nodes[p]=i
        i.setIcon(0,fileicon(p))
        if folder:i.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)
        return i
    def populate(self,i):
        if i.childCount() or not hasattr(i,'path'):return
        try:
            for e in entries(i.path):
                self.make_node(i,e.path,e.is_dir())
        except OSError as e:self.msg(str(e))
    def select_node(self,p,expand=False):
        for r in self.lib.roots:
            if under(p,r) and r in self.nodes:
                cur=r
                if r!=p:
                    for part in Path(os.path.relpath(p,r)).parts:
                        if cur not in self.nodes:break
                        self.nodes[cur].setExpanded(True);cur=os.path.join(cur,part)
                break
        if p in self.nodes:
            self.tree.setCurrentItem(self.nodes[p])
            if expand:self.nodes[p].setExpanded(True)
        else:self.tree.clearSelection()
    def pick(self,i):
        if hasattr(i,'mode'):
            self.navigate(i.mode);return
        p=getattr(i,'path','')
        if not p:return
        if os.path.isdir(p):self.navigate('dir',p)
        elif os.path.isfile(p):
            self.navigate('dir',os.path.dirname(p),p)
        else:self.missing(p)
    def tree_open(self,i):
        p=getattr(i,'path','')
        if p and os.path.isdir(p):i.setExpanded(not i.isExpanded())
        elif p:self.open_file(p)
    def go_up(self):
        if self.mode=='dir' and self.folder not in self.lib.roots:
            self.navigate('dir',os.path.dirname(self.folder),self.folder)
        elif self.mode=='search' and self.folder:self.navigate('dir',self.folder)
        else:self.navigate('roots')
    def navigate(self,mode,folder='',select=''):
        self.side.flush()
        self.tabs.setCurrentIndex(0)
        self.mode=mode
        if mode!='search':self.folder=folder
        self.debounce.stop()
        self.query.blockSignals(True);self.query.clear();self.query.blockSignals(False)
        if mode in ('ideas','todo'):
            self.set_scope(1)
        elif self.target.currentIndex()==1:self.set_scope(0)
        if mode=='dir':self.select_node(folder)
        elif mode in self.nav:self.tree.setCurrentItem(self.nav[mode])
        self.show_list(select)
    def click_row(self,i,col):
        if col==3 and not hasattr(i,'note'):self.side.favorite()
    def activate(self,i,col=0):
        if hasattr(i,'note'):self.follow(i.note)
        elif os.path.isdir(i.path):self.navigate('dir',i.path)
        else:self.open_file(i.path)
    def on_selected(self):
        if self.tabs.currentIndex()!=0:return
        it=self.list.selectedItems()
        self.eye.setEnabled(bool(it and getattr(it[0],'path',None)))
        if it:
            i=it[0];self.inspect(i.path)
            if hasattr(i,'note'):self.side.focus_note(i.note['id'])
    def inspect(self,p,force=False):
        self.side.load(p,force)
        trail='研迹'
        for root in sorted(self.lib.roots,key=len,reverse=True):
            if under(p,root):
                trail='   /   '.join([short(root),*Path(os.path.relpath(p,root)).parts])
                break
        else:
            if p:trail=p
        self.location.setText(self.location.fontMetrics().elidedText(trail,Qt.ElideMiddle,max(380,self.width()-370)))
        self.location.setToolTip(p)
    def sync_row(self,p):
        if not hasattr(self,'rows'):return
        if p in self.rows:
            i=self.rows[p]
            m=self.lib.meta(p)
            i.setText(2,str(self.lib.counts[p]) if self.lib.counts[p] else '—')
            i.setIcon(3,icon('star','#df9f2d','#f2bb48') if m['fav'] else QIcon())
            try:i.setText(4,datetime.fromtimestamp(os.path.getmtime(p)).strftime('%Y-%m-%d %H:%M'))
            except OSError:i.setText(4,'原件缺失')
    def add_row(self,p):
        p=self.lib.key(p)
        if p in self.rows:return
        self.reconnect(p)
        i=QTreeWidgetItem(self.list,[short(p),kind(p),'','',''])
        i.path=p;i.setIcon(0,fileicon(p))
        i.setTextAlignment(2,Qt.AlignCenter)
        for j in (1,2,4):i.setForeground(j,QColor('#a8adb6' if dark() else '#717682'))
        self.rows[p]=i
        self.sync_row(p)
    def show_list(self,select=''):
        self.side.flush()
        self.search_timer.stop();self.scanning=None
        t=self.list;t.setUpdatesEnabled(False);t.blockSignals(True)
        t.clear();self.rows={};self.displayed=[];self.eye.setEnabled(False)
        ideas=self.mode in ('ideas','todo')
        for b in (self.cat,self.scopes,self.export_btn):b.setVisible(ideas)
        self.up.setEnabled(self.mode!='roots')
        self.crumb.setText(NAV[self.mode][0] if self.mode in NAV else '搜索结果' if self.mode=='search' else short(self.folder))
        self.crumb.setToolTip(self.folder)
        t.setColumnCount(5)
        t.setHeaderLabels(['想法','类别','来源','评级','修改时间'] if ideas else ['名称','类型','标注','★','修改时间'])
        widths=[0,100,134,75,160] if ideas else [0,96,64,43,160]
        t.headerItem().setTextAlignment(2,Qt.AlignCenter if not ideas else Qt.AlignLeft|Qt.AlignVCenter)
        t.headerItem().setTextAlignment(3,Qt.AlignCenter)
        for j,w in enumerate(widths):
            t.header().setSectionResizeMode(j,QHeaderView.Interactive if j else QHeaderView.Stretch)
            if j:t.setColumnWidth(j,w)
        t.header().setSortIndicatorShown(False)
        self.reset_columns()
        if self.watcher.directories():self.watcher.removePaths(self.watcher.directories())
        try:
            if ideas:
                term=self.query.text().strip().casefold()
                project=self.scopes.currentData()
                for n in self.lib.notes():
                    p=n['path']
                    if self.mode=='todo' and (n['cat']!='待办事项' or n['done']):continue
                    if self.cat.currentIndex()>0 and n['cat']!=self.cat.currentText():continue
                    if project and not under(p,project):continue
                    if term:
                        urls=[r['href'] for b in n.get('rich',{}).get('blocks',[]) for r in b['runs'] if r.get('href')]
                        if term not in ' '.join([p,n['tag'],n['cat'],n['body'],n['link'],n['anchor'].get('quote',''),*urls]).casefold():continue
                    self.displayed.append(n)
                    display=n['body']
                    if display in ('文字高亮','重点标记') and n['anchor'].get('quote'):display=n['anchor']['quote']
                    i=QTreeWidgetItem(t,[('✓ ' if n['done'] else '')+display.replace('\n',' '),n['cat'],short(p),'★'*n['stars'],n['updated'][:16]])
                    i.path=p;i.note=n
                    i.setIcon(0,icon('tag',n['color'],n['color']));i.setForeground(3,QColor('#d69b31'))
            elif self.mode=='search':
                self.scanning=search_iter(self.lib.roots,self.query.text().strip(),self.lib.files.copy(),self.target.currentIndex()==2)
                self.search_timer.start()
            else:
                if self.mode=='roots':files=self.lib.roots
                elif self.mode=='dir':
                    self.watcher.addPath(self.folder)
                    files=[e.path for e in entries(self.folder)]
                elif self.mode=='fav':files=[p for p,m in self.lib.files.items() if m['fav']]
                else:files=[p for p,m in sorted(self.lib.files.items(),key=lambda x:x[1]['touched'],reverse=True) if m['touched']][:150]
                for p in files:self.add_row(p)
        except OSError as e:self.msg(str(e))
        finally:
            t.setUpdatesEnabled(True);t.blockSignals(False)
        self.result_count()
        if self.tabs.currentIndex()!=0:return
        if select in self.rows:t.setCurrentItem(self.rows[select])
        elif ideas and t.topLevelItemCount():t.setCurrentItem(t.topLevelItem(0))
        else:self.inspect(self.folder if self.mode=='dir' else '')
    def reset_columns(self):
        if not self.list.columnCount() or self.list.columnCount()<5:return
        self.scopes.setMaximumWidth(111 if self.list.width()<605 else 155)
        self.counter.setVisible(self.list.width()>500 or self.mode not in ('todo','ideas'))
        self.eye.setVisible(self.mode not in ('ideas','todo') or self.list.width()>615)
        self.list.setColumnHidden(4,self.list.width()<608)
        self.list.setColumnHidden(3,self.list.width()<420)
        self.list.setColumnHidden(2,self.list.width()<355)
    def result_count(self):
        n=self.list.topLevelItemCount()
        self.counter.setText(('检索中 · ' if self.scanning else '')+str(n)+' 项')
        self.main_grid.setCurrentIndex(0 if n else 1)
        self.blank_action.setVisible(self.mode=='roots')
        title,tip={
            'roots':('开始整理你的研究资料','添加已有项目文件夹，或将文件夹拖到这里。文件保留在原位置。'),
            'dir':('文件夹为空','点击上方「新建」创建文件或子文件夹。'),
            'search':('正在检索…' if self.scanning else '没有匹配的文件','可更换关键词，或试试「全文」搜索。'),
            'ideas':('没有匹配的想法','按 Ctrl+N 记录独立想法，也可以从文档中选取内容。'),
            'todo':('暂无待办事项','添加想法时选择「待办事项」，即可在此跟进。'),
            'fav':('暂无收藏','选中文件后点击右上角的星号。'),
            'recent':('暂无记录','双击文件即可在这里留下访问记录。')
        }[self.mode]
        self.blank_title.setText(title);self.blank_tip.setText(tip)
    def set_scope(self,x):
        self.target.blockSignals(True);self.target.setCurrentIndex(x);self.target.blockSignals(False)
    def do_search(self):
        self.debounce.stop()
        self.tabs.setCurrentIndex(0)
        if self.target.currentIndex()==1:
            if self.mode not in ('ideas','todo'):self.mode='ideas'
        elif self.query.text().strip():self.mode='search'
        else:self.mode='dir' if self.folder else 'roots'
        self.show_list()
    def search_step(self):
        start=time.monotonic()
        try:
            while self.scanning and time.monotonic()-start<.016:
                p=next(self.scanning)
                if p:self.add_row(p)
        except StopIteration:
            self.scanning=None;self.search_timer.stop()
        except Exception as e:
            self.scanning=None;self.search_timer.stop();self.msg(str(e))
        self.result_count()
    def live_refresh(self):
        if self.mode=='dir' and os.path.isdir(self.folder):self.refresh()
    def refresh(self):
        self.reload_timer.stop()
        self.side.flush()
        p=self.side.path
        self.build_tree()
        if self.mode=='dir':self.select_node(self.folder)
        elif self.mode in self.nav:self.tree.setCurrentItem(self.nav[self.mode])
        self.show_list(p)
