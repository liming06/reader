"""Check local search, note export roundtrips and source-file isolation."""
import sys
import uuid
import zipfile
from pathlib import Path
from lxml import etree as ET
import pymupdf

sys.path.insert(0, str(Path(__file__).parent / "app"))
from lookup import search_iter, export_notes, TEXT_LIMIT, CHUNK

root = Path(__file__).parent / "tmp" / uuid.uuid4().hex
sub = root / "图表"
skip = root / ".git"
sub.mkdir(parents=True)
skip.mkdir()
py = root / "sample.py"
html = root / "figure.html"
matlab = root / "仿真.m"
big = root / "large.py"
pdf = sub / "报告.pdf"
docx = sub / "笔记.docx"
md = sub / "笔记.md"

meta = {
    str(py): {"description": "带宽 test123"},
    str(html): {"tags": "计算机"},
    str(matlab): {"status": "未读"},
    str(sub): {"description": "实验文件夹"},
}


def get(q, full=False):
    result = list(search_iter([str(root), str(sub)], q, meta, full))
    assert None in result
    return [Path(r) for r in result if r]


def run():
    py.write_bytes((" " * (CHUNK - 2) + "变量One = 55").encode())
    matlab.write_text("矩阵Y = 3;", encoding="gb18030")
    html.write_text("<h2>实验结果</h2>", encoding="utf-16")
    big.write_bytes(b"first match" + b" " * TEXT_LIMIT)
    (sub / "broken.docx").write_bytes(b"NOT A FILE")
    (skip / "sample.py").write_text("print(1)", encoding="utf-8")
    with pymupdf.open() as d:
        d.new_page().insert_text((20, 20), "Text", fontsize=12)
        d.new_page().insert_text((20, 20), "最终结果", fontname="china-s", fontsize=15)
        pdf.write_bytes(d.tobytes())
    assert get("sample") == [py]
    assert get("TEST123") == [py]
    assert get("计算机") == [html]
    assert get("矩阵") == []
    assert get("未读") == [matlab]
    assert get("文件夹") == [sub]
    assert get("变量one", True) == [py]
    assert get("矩阵y", True) == [matlab]
    assert get("实验结果", True) == [html]
    assert get("最终结果", True) == [pdf]
    assert get("first match", True) == []
    records = [
        dict(path=str(py), body="思路一\n\t→ ➕ <&> 数值积分", cat="创新想法", tag="测试",
             stars=4, link=str(pdf), created="2026-12-16", updated="2026-12-17",
             anchor={"kind":"text", "quote":"变量One\n~~~\n\t['</p>']\x01", "label":"第 1 行"}),
        dict(path=str(pdf), body="图表样式", cat="待办事项", done=1,
             anchor={"kind":"area", "label":"第 2 页","rects":[[.05,.1,.3,.7]]}),
        dict(path="", body="独立想法"),
    ]
    export_notes(docx, records)
    export_notes(md, records)
    export_notes(md, records)
    assert get("数值积分", True) == [docx, md]
    mdtext = md.read_text(encoding="utf-8")
    assert "~~~~" in mdtext and "\x01" not in mdtext and "已完成" in mdtext
    with zipfile.ZipFile(docx) as z:
        assert z.testzip() is None
        root = ET.fromstring(z.read("word/document.xml"))
        text = "".join(c.text or "" for c in root.iter("{*}t"))
        assert "思路一" in text and "<&>" in text and "['</p>']" in text
        assert "左 5%" in text and "独立想法" in text and "已完成" in text
    orig = docx.read_bytes()
    try:
        export_notes(docx, [dict(path=str(docx), body="不要覆盖")])
        raise AssertionError()
    except ValueError:
        pass
    assert docx.read_bytes() == orig
    print("Lookup and note export tests passed")


try:
    run()
finally:
    for p in [py, html, matlab, big, pdf, docx, md, sub / "broken.docx", skip / "sample.py"]:
        p.unlink(missing_ok=True)
    sub.rmdir()
    skip.rmdir()
    root.rmdir()
