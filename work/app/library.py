"""Local research folders, metadata, margins and recoverable document writes."""
import os, sys, json, sqlite3, shutil, tempfile, time, uuid, hashlib
from pathlib import Path
from datetime import datetime
from contextlib import closing
from html import escape
from collections import Counter

# Versions 1.0 and 1.1 can still read the plain notes and restore these
# backups. Their restore routine rejects triggers and schema changes on notes.
_OWNER = 'n.id=r.nid AND n.created=r.created AND n.body=r.plain'
_RICH_TABLES = ('note_rich', 'note_images')

def _image_keys(rich):
    if not isinstance(rich,dict) or (rich and not isinstance(rich.get('blocks'),list)):
        raise ValueError('富文本笔记格式有误。')
    keys=set()
    for block in rich.get('blocks',[]):
        if not isinstance(block,dict) or not isinstance(block.get('runs'),list):
            raise ValueError('富文本段落格式有误。')
        for run in block['runs']:
            if not isinstance(run,dict):
                raise ValueError('富文本内容格式有误。')
            if 'image' in run:
                key=run['image']
                if not isinstance(key,str) or len(key)!=64 or any(c not in '0123456789abcdef' for c in key):
                    raise ValueError('笔记的图片标识无效。')
                keys.add(key)
            elif not isinstance(run.get('text'),str):
                raise ValueError('富文本内容缺少文字或图片。')
    return keys

def _check_png(key,png):
    if (not isinstance(png,bytes) or not png.startswith(b'\x89PNG\r\n\x1a\n')
            or hashlib.sha256(png).hexdigest()!=key):
        raise ValueError('笔记图片校验失败，请重新插入。')

def _check_rich_backup(src):
    # Old applications may have removed or edited notes without cleaning up
    # the two side tables. Only validate live attachments, one image at a time.
    for nid,payload in src.execute('SELECT r.nid,r.payload FROM notes n JOIN note_rich r ON '+_OWNER):
        expected=_image_keys(json.loads(payload))
        for key,png in src.execute('SELECT sha,png FROM note_images WHERE nid=?',(nid,)):
            _check_png(key,png)
            if key not in expected:raise ValueError('备份中的图片与笔记不匹配。')
            expected.remove(key)
        if expected:raise ValueError('备份缺少笔记图片。')

TEXT=set('.py .pyw .html .htm .m .md .markdown .txt .tex .bib .cpp .c .h .hpp .json .log .js .jsx .tsx .ts .css .scss .xml .csv .tsv .yaml .yml .toml .ini .cfg .sql .r .jl .rs .java .cpp .sh .bat .ps1 .lua .go .ipynb .rst .svg .sci .v .f90'.split())
PAPER=set('.pdf .png .jpg .jpeg .bmp .webp .gif .tif .tiff'.split())
EDIT=TEXT|{'.docx'}
CATS={'重点内容':'#e7ae29','创新想法':'#39a379','待解决问题':'#e46a68','理论知识':'#558ae6','待办事项':'#e98336','论文写作':'#9978da','普通备注':'#8c96a7'}
STATES=['未分类','未读','阅读中','已读','待修改','进行中','已完成']
SKIP={'.git','.hg','.svn','__pycache__','.venv','node_modules','$RECYCLE.BIN','System Volume Information'}
def norm(p):
    return os.path.normpath(os.path.abspath(p)) if p else ''
def under(p,base):
    return bool(base and p) and (p.casefold()==base.casefold() or p.casefold().startswith(base.rstrip('\\/').casefold()+os.sep))
def short(p):
    return os.path.basename(p) or p or '独立想法'
def ext(p):
    return Path(p).suffix.lower()
def kind(p):
    if os.path.isdir(p): return '文件夹'
    return {'.m':'MATLAB','.py':'Python','.pyw':'Python','.docx':'Word','.doc':'Word','.tex':'LaTeX','.md':'Markdown','.txt':'文本','.xls':'Excel','.xlsx':'Excel'}.get(ext(p),ext(p)[1:].upper() or '文件')
def stamp():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')
def size_str(n):
    for u in ('B','KB','MB','GB'):
        if n<1024 or u=='GB': return ('%d'%n if u=='B' else '%.1f'%n)+' '+u
        n/=1024
def digest(data):
    return hashlib.sha256(data).digest()
def ident(p):
    try:
        s=os.stat(p)
        return str((s.st_dev,s.st_ino,getattr(s,'st_birthtime_ns',s.st_ctime_ns))) if s.st_ino else ''
    except OSError:return ''
def entries(p):
    with os.scandir(p) as it:
        items=[e for e in it if e.name not in SKIP and not e.name.startswith(('~$','.yanji-'))]
    return sorted(items,key=lambda e:(not e.is_dir(), e.name.casefold()))
def atomic_write(path,data,expected=None):
    path=Path(path)
    fd,tmp=tempfile.mkstemp(prefix='.yanji-',dir=str(path.parent))
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if expected is None:
            if path.exists():raise FileExistsError('文件已存在，请另取名称。')
            os.rename(tmp,path)
        else:
            if digest(path.read_bytes())!=expected:raise ValueError('文件在保存期间被其他程序改动，请另存为新文件。')
            os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def validate_name(name):
    if not name or name.endswith((' ','.')) or any(c in '<>:"/\\|?*' or ord(c)<32 for c in name) or Path(name).is_reserved():
        raise ValueError('请输入有效的文件名，不能包含路径或特殊字符。')
    return name

class Library:
    def __init__(self,home):
        self.home=Path(home)
        self.home.mkdir(parents=True,exist_ok=True)
        self.archive=self.home/'versions'
        self.archive.mkdir(exist_ok=True)
        self.db=sqlite3.connect(str(self.home/'library.sqlite3'),timeout=4)
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS prefs(k TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS files(path TEXT COLLATE NOCASE PRIMARY KEY, description TEXT DEFAULT '', tags TEXT DEFAULT '', status TEXT DEFAULT '未分类', fav INTEGER DEFAULT 0, touched TEXT DEFAULT '', identity TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, path TEXT COLLATE NOCASE, body TEXT, cat TEXT, color TEXT, anchor TEXT, tag TEXT, stars INTEGER, link TEXT COLLATE NOCASE, done INTEGER, created TEXT, updated TEXT);
        CREATE INDEX IF NOT EXISTS npath ON notes(path);
        CREATE TABLE IF NOT EXISTS versions(path TEXT COLLATE NOCASE, time TEXT, filename TEXT, size INTEGER);
        """)
        self._ensure_rich_schema()
        self.reload()
    def _ensure_rich_schema(self):
        with self.db:
            self.db.execute('''CREATE TABLE IF NOT EXISTS note_rich(
                nid INTEGER PRIMARY KEY, created TEXT NOT NULL,
                plain TEXT NOT NULL, payload TEXT NOT NULL)''')
            self.db.execute('''CREATE TABLE IF NOT EXISTS note_images(
                nid INTEGER NOT NULL, sha TEXT NOT NULL, png BLOB NOT NULL,
                PRIMARY KEY(nid,sha))''')
            self.db.execute('DELETE FROM note_rich AS r WHERE NOT EXISTS (SELECT 1 FROM notes n WHERE '+_OWNER+')')
            self.db.execute('DELETE FROM note_images WHERE nid NOT IN (SELECT nid FROM note_rich)')
    def reload(self):
        self.roots=self.get('roots',[])
        self.files={r['path']:dict(r) for r in self.db.execute('SELECT * FROM files')}
        self.keys={os.path.normcase(p):p for p in self.files}
        self.identities={r['identity']:k for k,r in self.files.items() if r['identity']}
        self.counts=Counter(dict(self.db.execute('SELECT path,count(*) FROM notes GROUP BY path')))
    def get(self,k,default=None):
        r=self.db.execute('SELECT value FROM prefs WHERE k=?',(k,)).fetchone()
        return json.loads(r[0]) if r else default
    def put(self,k,value):
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO prefs VALUES (?,?)',(k,json.dumps(value,ensure_ascii=False)))
        if k=='roots':self.roots=value
    def key(self,p):
        return self.keys.get(os.path.normcase(p),p) if p else ''
    def check_new(self,p):
        if self.key(p) in self.files:raise ValueError('该路径保留了原件的记录。为避免混合标注和历史版本，请使用其他名称。')
    def meta(self,p):
        p=self.key(p)
        return self.files.get(p,dict(path=p,description='',tags='',status='未分类',fav=0,touched='',identity=''))
    def change(self,p,**fields):
        p=self.key(p)
        m=self.meta(p).copy()
        m.update(fields)
        m['identity']=ident(p) or m['identity']
        with self.db:self.db.execute('INSERT OR REPLACE INTO files VALUES (:path,:description,:tags,:status,:fav,:touched,:identity)',m)
        self.files[p]=m
        self.keys[os.path.normcase(p)]=p
        if m['identity']:self.identities[m['identity']]=p
    def recover_path(self,p):
        if self.key(p) not in self.files and self.identities:
            old=self.identities.get(ident(p))
            if old and not os.path.exists(old) and old in self.files and self.files[old]['identity']==ident(p):
                self.relocate(old,p)
                return old
    def relocate(self,old,new):
        old=self.key(old)
        mapped=lambda p: new+p[len(old):] if under(p,old) else p
        newroots=[mapped(p) for p in self.roots]
        with self.db:
            for k in list(self.files):
                if not under(k,old):continue
                dest=mapped(k)
                if self.key(dest) in self.files and k.casefold()!=dest.casefold():raise ValueError('目标路径已有历史记录，请选择其他名称。')
                self.db.execute('UPDATE files SET path=?,identity=? WHERE path=?',(dest,ident(dest),k))
                self.db.execute('UPDATE notes SET path=? WHERE path=?',(dest,k))
                self.db.execute('UPDATE versions SET path=? WHERE path=?',(dest,k))
            for r in list(self.db.execute("SELECT DISTINCT link FROM notes WHERE link<>''")):
                if under(r[0],old):self.db.execute('UPDATE notes SET link=? WHERE link=?',(mapped(r[0]),r[0]))
            self.db.execute('INSERT OR REPLACE INTO prefs VALUES (?,?)',('roots',json.dumps(newroots)))
        self.reload()
    def notes(self,p=None):
        query=('SELECT n.*,r.payload AS rich FROM notes n LEFT JOIN note_rich r ON '+_OWNER
               +(' WHERE n.path=?' if p is not None else '')+' ORDER BY n.updated DESC,n.id DESC')
        return [dict(dict(r),anchor=json.loads(r['anchor']),rich=json.loads(r['rich']) if r['rich'] else {})
                for r in self.db.execute(query,(self.key(p),) if p is not None else ())]
    def images(self,nid):
        q=('SELECT i.sha,i.png FROM notes n JOIN note_rich r ON '+_OWNER+
           ' JOIN note_images i ON i.nid=r.nid WHERE n.id=?')
        return dict(self.db.execute(q,(nid,)))
    def _clear_rich(self,nid):
        self.db.execute('DELETE FROM note_images WHERE nid=?',(nid,))
        self.db.execute('DELETE FROM note_rich WHERE nid=?',(nid,))
    def _save_rich(self,nid,created,body,rich,images):
        if not rich:
            self._clear_rich(nid)
            return
        refs=_image_keys(rich)
        payload=json.dumps(rich,ensure_ascii=False,allow_nan=False,separators=(',',':'))
        self.db.execute('INSERT OR REPLACE INTO note_rich VALUES (?,?,?,?)',(nid,created,body,payload))
        old={r[0] for r in self.db.execute('SELECT sha FROM note_images WHERE nid=?',(nid,))}
        for key in refs:
            if images is not None and key in images:
                _check_png(key,images[key])
                if key not in old:
                    self.db.execute('INSERT INTO note_images VALUES (?,?,?)',(nid,key,images[key]))
            elif key not in old:
                raise ValueError('缺少笔记中的图片。请重新插入后保存。')
        self.db.executemany('DELETE FROM note_images WHERE nid=? AND sha=?',((nid,k) for k in old-refs))
    def save_note(self,p,body,cat,anchor=None,tag='',stars=0,link='',done=False,nid=None,color=None,
                  rich=None,images=None):
        p=self.key(p)
        if rich is not None and not isinstance(rich,dict):raise ValueError('富文本笔记格式有误。')
        if images is not None and not isinstance(images,dict):raise ValueError('笔记图片格式有误。')
        new_file=bool(p and p not in self.files)
        previous=None
        # A fractional timestamp distinguishes a rich note from an ID reused
        # by an older version, even when it inserts identical text that second.
        now=datetime.now().isoformat(' ',timespec='microseconds') if rich else stamp()
        values=(p,body,cat,color or CATS.get(cat,'#5083cf'),json.dumps(anchor or {},ensure_ascii=False),tag,stars,link,int(done),now)
        with self.db:
            if new_file:
                identity=ident(p)
                self.db.execute('INSERT INTO files(path,identity) VALUES (?,?)',(p,identity))
            if nid:
                row=self.db.execute('SELECT path,created,body FROM notes WHERE id=?',(nid,)).fetchone()
                if not row:raise ValueError('这条想法已删除，请重新打开列表。')
                previous,created,plain=row
                if rich and '.' not in created:created+='.000000'
                self.db.execute('UPDATE notes SET path=?,body=?,cat=?,color=?,anchor=?,tag=?,stars=?,link=?,done=?,updated=?,created=? WHERE id=?',values+(created,nid))
                if rich is None and plain!=body:
                    self.db.execute('UPDATE note_rich SET plain=? WHERE nid=? AND created=? AND plain=?',
                                    (body,nid,created,plain))
            else:
                created=now
                nid=self.db.execute('INSERT INTO notes(path,body,cat,color,anchor,tag,stars,link,done,updated,created) VALUES (?,?,?,?,?,?,?,?,?,?,?)',values+(created,)).lastrowid
                self._clear_rich(nid)
            if rich is not None:self._save_rich(nid,created,body,rich,images)
        if new_file:
            self.files[p]=dict(self.meta(p),identity=identity)
            self.keys[os.path.normcase(p)]=p
            if identity:self.identities[identity]=p
        if previous!=p:
            self.counts[p]+=1
            if previous is not None:self.counts[previous]-=1
        return nid
    def remove_note(self,n):
        with self.db:
            self._clear_rich(n['id'])
            changed=self.db.execute('DELETE FROM notes WHERE id=?',(n['id'],)).rowcount
        if changed:self.counts[n['path']]-=1
    def backup(self,p,data):
        name=datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:10]+ext(p)
        atomic_write(self.archive/name,data)
        with self.db:self.db.execute('INSERT INTO versions VALUES (?,?,?,?)',(p,stamp(),name,len(data)))
    def write(self,p,data,expected=None):
        p=self.key(p)
        if expected!=None:
            orig=Path(p).read_bytes()
            if digest(orig)!=expected:raise ValueError('磁盘上的原件已经发生变化。请先另存为新文件，以免覆盖外部修改。')
            if orig==data:return
            self.backup(p,orig)
        atomic_write(p,data,expected)
        self.change(p,touched=stamp())
    def versions(self,p):
        return list(self.db.execute('SELECT * FROM versions WHERE path=? ORDER BY rowid DESC',(self.key(p),)))
    def snapshot(self,path):
        # Keep image-heavy backups off the Python heap. SQLite writes a
        # consistent standalone database before it becomes visible at path.
        path=Path(path)
        if path.resolve()==(self.home/'library.sqlite3').resolve():
            raise ValueError('备份不能覆盖当前资料库。')
        def version():
            try:
                s=path.stat()
                return (s.st_ino,s.st_mtime_ns,s.st_size)
            except FileNotFoundError:return None
        old=version()
        fd,tmp=tempfile.mkstemp(prefix='.yanji-',dir=str(path.parent))
        os.close(fd)
        try:
            with closing(sqlite3.connect(tmp)) as conn:
                self.db.backup(conn)
                conn.execute('PRAGMA journal_mode=DELETE').fetchone()
            if version()!=old:raise ValueError('备份位置已有修改，请另选名称。')
            if old is None:os.rename(tmp,path)
            else:os.replace(tmp,path)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
    def restore(self,path):
        with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as src:
            src.execute('PRAGMA trusted_schema=OFF')
            if src.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('备份校验未通过')
            tables={r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            extra=tables.intersection(_RICH_TABLES)
            if extra and len(extra)!=len(_RICH_TABLES):raise ValueError('备份中的富文本数据不完整。')
            for tbl in ('prefs','notes','files','versions',*extra):
                if list(src.execute('pragma table_info('+tbl+')').fetchall())!=[tuple(r) for r in self.db.execute('pragma table_info('+tbl+')')]:
                    raise ValueError('备份与当前版本不匹配。')
            if src.execute("SELECT 1 FROM sqlite_master WHERE type IN ('trigger','view')").fetchone():raise ValueError('不支持的数据库结构。')
            for r in src.execute('SELECT filename FROM versions'):
                validate_name(r[0])
            for r in src.execute('SELECT anchor FROM notes'):json.loads(r[0])
            for r in src.execute('SELECT value FROM prefs'):json.loads(r[0])
            if extra:_check_rich_backup(src)
            self.snapshot(self.home/('before_restore_'+uuid.uuid4().hex[:10]+'.db'))
            src.backup(self.db)
        self.db.execute('PRAGMA journal_mode=WAL')
        self._ensure_rich_schema()
        self.reload()

