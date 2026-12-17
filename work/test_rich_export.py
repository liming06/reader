"""Offline note export regression, using a private, temporary study library."""
import hashlib
import io
import os
import re
import sys
import uuid
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from lxml import etree as ET

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).parent / "app"))
from PySide6.QtGui import QImage, QColor
from PySide6.QtWidgets import QApplication, QTextEdit
from PySide6.QtCore import QBuffer, QIODevice

from library import Library, atomic_write
from lookup import export_notes, _safe_link
from wordio import WordModel


app = QApplication.instance() or QApplication([])
tmp = Path(__file__).parent / "tmp" / uuid.uuid4().hex
tmp.mkdir(parents=True)
db = Library(tmp / "db")
docx = tmp / "试验导出.docx"
md = tmp / "想法记录.md"
image = QImage(380, 200, QImage.Format_ARGB32)
image.fill(QColor("#4990dc"))
buffer = QBuffer()
assert buffer.open(QIODevice.WriteOnly) and image.save(buffer, "PNG")
png = bytes(buffer.data())
buffer.close()
sha = hashlib.sha256(png).hexdigest()
assert re.fullmatch(r"[0-9a-f]{64}", sha)
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
links = [
    "https://example.org/study?q=quantum&id=2#results",
    "mailto:lab+notes@example.org",
    "http://example.org:8080/page",
]
bad = [
    "javascript:alert(1)", "https:///missing-host", "mailto:bad.com",
    "file:///C:/local.txt", "data:text/html,unsafe", "//network/share",
    "https://user:pw@example.org/x", r"https://example.org\@bad", "https://example.org:99080",
    "mailto:example@abc.org%0aReply-To:aaa@example.org", "https://example.org/ bad",
    "https://example.org/)\n![bad](http://example.org/img)",
]
rich = dict(blocks=[
    dict(align="center", runs=[
        dict(text="实验设置", bold=True, italic=True, size=14.5, color="#1278af",
             background="#fef168", font="微软雅黑", underline=True, strike=True),
        dict(text="  网站", href=links[0]),
    ]),
    dict(list="number", runs=[dict(text="第一步\n制备\tA")]),
    dict(list="number", runs=[dict(text="第二步，邮件", href=links[1])]),
    dict(list="bullet", runs=[dict(text="关键步骤", href=links[2])]),
    dict(align="right", runs=[dict(image=sha, width=380, height=200)]),
    dict(align="justify", runs=[dict(text="图表说明")]),
    dict(list="number", runs=[dict(text="另一组实验"), dict(image=sha, width=1280)]),
    dict(runs=[dict(text="此链接无效", href=url) for url in bad] + [
        dict(text='<svg onload="unsafe()">', font='";color:red"><script>', color="not-hex"),
        dict(text="参考", href=links[0])]),
])


def run():
    for url in bad:
        assert not _safe_link(url), url
    for url in links:
        assert _safe_link(url) == url, url
    assert _safe_link("https://例子.测试/p(x)/试验").endswith("/p%28x%29/%E8%AF%95%E9%AA%8C")
    db.save_note("", "经典全文笔记", "论文写作", anchor={"quote":"原始摘录", "label":"第 8 页"})
    db.save_note("", "纯文本占位符，不应重复", "创新想法", tag="实验,资料", stars=4,
                 rich=rich, images={sha: png})
    notes = [dict(n, images=db.images(n["id"])) for n in db.notes()]
    assert export_notes(docx, notes) is None
    raw = docx.read_bytes()
    with ZipFile(io.BytesIO(raw)) as z:
        assert z.testzip() is None
        pictures = [name for name in z.namelist() if name.startswith("word/media/")]
        assert len(pictures) == 1 and z.read(pictures[0]) == png
        for name in z.namelist():
            if name.endswith((".xml", ".rels")):
                ET.fromstring(z.read(name))
        rels = ET.fromstring(z.read("word/_rels/document.xml.rels"))
        target = {r.get("Id"): r.get("Target") for r in rels}
        assert {r.get("Target") for r in rels if r.get("TargetMode") == "External"} == set(links)
        doc = ET.fromstring(z.read("word/document.xml"))
        images = list(doc.iter("{*}blip"))
        assert len(images) == 2 and all("word/" + target[i.get(R+"embed")] == pictures[0] for i in images)
        widths = [int(n.get("cx")) for n in doc.iter("{*}extent")]
        assert widths == [380*9525, 565*9525], widths
        assert [target[n.get(R+"id")] for n in doc.iter(W+"hyperlink")] == links + links[:1]
        text = "".join(n.text or "" for n in doc.iter(W+"t"))
        assert "原始摘录" in text and "经典全文笔记" in text and "占位符" not in text and "图表说明" in text
        assert text.count("此链接无效") == len(bad)
        fmt = next(n for n in doc.iter(W+"t") if n.text=="实验设置").getparent().find(W+"rPr")
        assert fmt.find(W+"sz").get(W+"val") == "29"
        assert fmt.find(W+"rFonts").get(W+"eastAsia") == "微软雅黑"
        assert fmt.find(W+"color").get(W+"val") == "1278AF"
        assert fmt.find(W+"shd").get(W+"fill") == "FEF168"
        for tag in ("b","i","strike","u"):
            assert fmt.find(W+tag) is not None
        assert [n.get(W+"val") for n in doc.iter(W+"numId")] == ["1","1","2","3"]
        assert {"right","center","both"}.issubset(n.get(W+"val") for n in doc.iter(W+"jc"))
        nums = ET.fromstring(z.read("word/numbering.xml"))
        assert len(list(nums.iter(W+"num"))) == 3
        assert {"bullet","decimal"} == {n.get(W+"val") for n in nums.iter(W+"numFmt")}

    editor = QTextEdit()
    model = WordModel(raw)
    model.load(editor)
    assert "实验设置" in editor.toPlainText() and "关键步骤" in editor.toPlainText()
    assert "实验设置" in WordModel(model.dump(editor)).plain_text()

    folder = Path(export_notes(md, notes))
    assert folder.is_absolute() and folder.parent == md.parent
    text = md.read_text(encoding="utf-8")
    for href in links:
        assert "(<" + href + ">)" in text
    assert text.count(f"![想法插图]({folder.name}/{sha}.png)") == 2
    assert (folder / (sha + ".png")).read_bytes() == png
    assert "1. 第一步" in text and "2. [第二步" in text and "- [关键步骤" in text
    assert "font-size:14.5pt" in text and "background-color:#fef168" in text
    assert "<script>" not in text and "<svg" not in text and "javascript:" not in text
    assert "纯文本占位符" not in text and "经典全文笔记" in text

    sentry = folder / "manual.txt"
    sentry.write_text("untouched", encoding="utf-8")
    second = Path(export_notes(md, notes))
    assert second != folder and sentry.read_text(encoding="utf-8") == "untouched"
    assert (folder / (sha + ".png")).read_bytes() == png
    previous = md.read_bytes()
    children = set(tmp.iterdir())

    def fail(path, data, expected=None):
        if path == md:
            raise OSError("intentional test failure")
        atomic_write(path, data, expected)

    with patch("lookup.atomic_write", side_effect=fail):
        try:
            export_notes(md, notes)
            raise AssertionError("write unexpectedly succeeded")
        except OSError:
            pass
    assert set(tmp.iterdir()) == children and md.read_bytes() == previous
    bad_image = {"rich":{"blocks":[{"runs":[{"image":"../other.png"},{"image":sha}]}]},
                 "images":{sha:b"corrupt"}}
    assert export_notes(md, [bad_image]) is None
    assert md.read_text(encoding="utf-8").count("图片不可用") == 2
    print("Rich Word, Markdown, safe-link, image, DB, and replacement tests passed")


try:
    run()
finally:
    db.db.close()
    for child in (tmp / "db").glob("library.sqlite3*"):
        child.unlink(missing_ok=True)
    (tmp / "db" / "versions").rmdir()
    (tmp / "db").rmdir()
    for companion in tmp.glob("yanji-assets-*"):
        (companion / "manual.txt").unlink(missing_ok=True)
        (companion / (sha + ".png")).unlink(missing_ok=True)
        companion.rmdir()
    docx.unlink(missing_ok=True)
    md.unlink(missing_ok=True)
    tmp.rmdir()
