"""Exercise rich-note migration and backups in isolated disposable databases."""
from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3
import struct
import sys
from tempfile import TemporaryDirectory
import unittest
import zlib

sys.path.insert(0,str(Path(__file__).parent/'app'))
from library import Library


def pixel(rgb):
    def chunk(name, data):
        return struct.pack('>I',len(data))+name+data+struct.pack('>I',zlib.crc32(name+data))
    raw=(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',1,1,8,2,0,0,0))
         +chunk(b'IDAT',zlib.compress(b'\0'+rgb))+chunk(b'IEND',b''))
    return hashlib.sha256(raw).hexdigest(), raw


key, png=pixel(b'\xff\x10\x70')
key2, png2=pixel(b'\xff\x80\xfe')
rich={'blocks':[{'align':'center','list':'bullet','runs':[
    {'text':'字形','bold':True,'italic':True,'underline':True,'strike':True,
     'size':12,'font':'宋体','color':'#112233','background':'#ffff00','href':'https://example.org'},
    {'image':key,'width':380,'height':200},{'image':key,'width':190,'height':100}]}]}


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        tmp=Path(__file__).parent/'tmp'
        tmp.mkdir(exist_ok=True)
        folder=TemporaryDirectory(dir=tmp)
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name).resolve()
        self.file=str(self.root/'sample.docx')
        self.lib=Library(self.root)
        self.addCleanup(lambda:self.lib.db.close())

    def save(self):
        return self.lib.save_note(self.file,'字形','创新想法',{'quote':'原文'},
                                  rich=rich,images={key:png})

    def test_roundtrip(self):
        nid=self.save()
        self.lib.db.close()
        self.lib=Library(self.root)
        n,=self.lib.notes(self.file)
        self.assertEqual(n['rich'],rich)
        self.assertEqual(self.lib.images(nid),{key:png})
        self.assertEqual(n['anchor']['quote'],'原文')
        self.assertEqual(self.lib.counts[self.file],1)
        self.lib.save_note(self.file,'字形','重点内容',done=True,nid=nid)
        self.assertTrue(self.lib.notes()[0]['done'])
        self.assertEqual(self.lib.images(nid),{key:png})
        self.lib.save_note(self.file,'字形','重点内容',nid=nid,rich=rich)
        self.assertEqual(self.lib.images(nid),{key:png})
        new=self.file+'.renamed'
        self.lib.relocate(self.file,new)
        self.assertEqual(self.lib.notes(new)[0]['rich'],rich)
        self.assertEqual(self.lib.images(nid),{key:png})
        self.lib.save_note(new,'字形','重点内容',nid=nid,rich={},images={})
        self.assertEqual(self.lib.images(nid),{})
        self.assertEqual(self.lib.notes()[0]['rich'],{})

    def test_cleanup(self):
        a=self.save()
        b=self.save()
        other={'blocks':[{'runs':[{'image':key2,'width':150,'height':70}]}]}
        self.lib.save_note(self.file,'图','普通备注',nid=a,rich=other,images={key2:png2})
        self.assertEqual(self.lib.images(a),{key2:png2})
        self.assertEqual(self.lib.images(b),{key:png})
        for n in self.lib.notes():self.lib.remove_note(n)
        for table in ('notes','note_rich','note_images'):
            self.assertEqual(self.lib.db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0],0)
        self.assertEqual(self.lib.counts[self.file],0)

    def test_rollback(self):
        n=self.save()
        with self.assertRaises(ValueError):
            self.lib.save_note(self.file,'新正文','其他',nid=n,rich=rich,images={key:png2})
        self.assertEqual(self.lib.notes()[0]['body'],'字形')
        self.assertEqual(self.lib.images(n),{key:png})
        another=str(self.root/'unrelated.pdf')
        with self.assertRaises(ValueError):
            self.lib.save_note(another,'新正文','其他',rich=rich,images={})
        self.assertNotIn(another,self.lib.files)
        self.assertEqual(len(self.lib.notes()),1)
        self.assertEqual(self.lib.counts[another],0)

    def test_legacy(self):
        n=self.save()
        self.lib.db.execute('UPDATE notes SET done=1 WHERE id=?',(n,))
        self.assertEqual(self.lib.images(n),{key:png})
        self.lib.db.execute("UPDATE notes SET body='旧版改写' WHERE id=?",(n,))
        self.assertEqual(self.lib.notes()[0]['rich'],{})
        self.assertEqual(self.lib.images(n),{})
        self.lib.db.commit()
        self.lib.db.close()
        self.lib=Library(self.root)
        self.assertEqual(self.lib.db.execute('SELECT COUNT(*) FROM note_images').fetchone()[0],0)
        # Even same-second ID reuse with identical plain text cannot attach old images.
        n=self.save()
        sec=next(row['created'][:19] for row in self.lib.notes() if row['id']==n)
        with self.lib.db:
            self.lib.db.execute('DELETE FROM notes WHERE id=?',(n,))
            new=self.lib.db.execute("INSERT INTO notes(path,body,created,updated,anchor) VALUES (?,'字形',?,?,'{}')",
                                    (self.file,sec,sec)).lastrowid
        self.assertEqual(new,n)
        self.assertEqual(self.lib.images(new),{})
        self.assertEqual(next(row['rich'] for row in self.lib.notes() if row['id']==new),{})

    def test_restore(self):
        plain=self.lib.save_note('','旧记录','普通备注')
        old=self.root/'old.db'
        self.lib.snapshot(old)
        with closing(sqlite3.connect(old)) as src:
            src.executescript('DROP TABLE note_rich;DROP TABLE note_images;')
        self.lib.save_note('','字形','普通备注',nid=plain,rich=rich,images={key:png})
        path=self.root/'新备份.db'
        self.lib.snapshot(path)
        self.lib.restore(old)
        self.assertEqual(self.lib.notes()[0]['body'],'旧记录')
        self.assertEqual(self.lib.images(plain),{})
        self.assertEqual(self.lib.notes()[0]['rich'],{})
        self.save()
        self.lib.restore(path)
        self.assertEqual(self.lib.notes()[0]['rich'],rich)
        self.assertEqual(self.lib.images(plain),{key:png})
        with closing(sqlite3.connect(path)) as src:
            self.assertEqual(src.execute("SELECT count(*) FROM sqlite_master WHERE type IN ('trigger','view')").fetchone()[0],0)
            src.execute('UPDATE note_images SET png=?',(png2,))
            src.commit()
        with self.assertRaises(ValueError):self.lib.restore(path)
        self.assertEqual(self.lib.images(plain),{key:png})


if __name__=='__main__':unittest.main(verbosity=2)
