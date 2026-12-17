"""Incremental local search and portable note exports."""
from __future__ import annotations

import codecs
import io
import ipaddress
import math
import os
import re
import stat
import struct
import time
import uuid
import zipfile
from datetime import datetime
from html import escape as html_escape
from pathlib import Path
from urllib.parse import quote as urlquote, urlsplit, urlunsplit

from lxml import etree as ET
from library import TEXT, atomic_write, digest, entries, ext, norm, short


MIB = 1024 * 1024
TEXT_LIMIT = 8 * MIB
DOC_LIMIT = PDF_LIMIT = 32 * MIB
XML_LIMIT = 16 * MIB
PDF_PAGES = 500
CHUNK = 64 * 1024
_UNAVAILABLE = (stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_OFFLINE |
                stat.FILE_ATTRIBUTE_DEVICE)


def _text_match(stream, needle):
    """Avoid splitting encoded characters and matches across reads."""
    header = stream.read(4)
    if header.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        codecs_to_try = ("utf-32",)
    elif header.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        codecs_to_try = ("utf-16",)
    elif b"\0" in header:
        return False
    else:
        codecs_to_try = ("utf-8-sig", "gb18030")
    for charset in codecs_to_try:
        stream.seek(0)
        decoder = codecs.getincrementaldecoder(charset)()
        tail = ""
        try:
            total = 0
            while True:
                data = stream.read(CHUNK)
                total += len(data)
                if total > TEXT_LIMIT:
                    break
                s = tail + decoder.decode(data, final=not data).casefold()
                if "\x00" in s:
                    return False
                if needle in s:
                    return True
                if not data:
                    return False
                tail = s[-(len(needle) - 1):] if len(needle) > 1 else ""
                yield None
        except UnicodeError:
            continue
    return False


def _word_match(stream, needle):
    # Read the body in chunks. Join text runs inside each paragraph so
    # formatting changes don't hide an otherwise contiguous phrase.
    with zipfile.ZipFile(stream) as z:
        info = z.getinfo("word/document.xml")
        if info.file_size > XML_LIMIT:
            return False
        parser = ET.XMLPullParser(events=("end",), tag="{*}p", load_dtd=False,
                                  resolve_entities=False, no_network=True)
        with z.open(info) as body:
            while raw := body.read(CHUNK):
                parser.feed(raw)
                for _, para in parser.read_events():
                    text = "".join(el.text or "" for el in para.iter("{*}t"))
                    if needle in text.casefold():
                        return True
                    para.clear()
                yield None
            parser.close()
    return False


def _pdf_match(stream, needle):
    import pymupdf
    # Work from bytes, so even an interrupted search cannot keep a PDF locked.
    buf = bytearray()
    while data := stream.read(512 * 1024):
        buf.extend(data)
        if len(buf) > PDF_LIMIT:
            return False
        yield None
    stream.close()
    with pymupdf.open(stream=buf, filetype="pdf") as doc:
        if doc.needs_pass:
            return False
        for index in range(min(PDF_PAGES, doc.page_count)):
            try:
                text = doc[index].get_text("text", flags=pymupdf.TEXTFLAGS_TEXT |
                                            pymupdf.TEXT_DEHYPHENATE).casefold()
                if (needle in text or needle in " ".join(text.split())
                        or needle in text.replace("\n", "")):
                    return True
            except Exception:
                pass
            yield None
    return False


def _match(path, st, needle):
    suffix = ext(path)
    if suffix in TEXT:
        limit, find = TEXT_LIMIT, _text_match
    elif suffix == ".docx":
        limit, find = DOC_LIMIT, _word_match
    elif suffix == ".pdf":
        limit, find = PDF_LIMIT, _pdf_match
    else:
        return False
    if not 0 < st.st_size <= limit:
        return False
    try:
        with open(path, "rb") as stream:
            return (yield from find(stream, needle))
    except (OSError, ValueError, RuntimeError, KeyError, EOFError, zipfile.BadZipFile,
            ET.XMLSyntaxError, OverflowError, NotImplementedError):
        return False


def search_iter(roots: list[str], q: str, meta: dict[str, dict], full: bool = False):
    """Yield absolute paths once, plus None at scheduling checkpoints.

    The caller can cancel by closing/dropping the iterator. File reads
    and PDF parsing happen on the caller's thread with no GUI dependencies.
    """
    needle = q.strip().casefold()
    visited = set()
    queue = [norm(p) for p in reversed(roots) if p]
    tick = time.monotonic()
    steps = 0
    while queue:
        path = queue.pop()
        steps += 1
        if steps % 32 == 0 or time.monotonic() - tick > .005:
            yield None
            tick = time.monotonic()
        key = os.path.normcase(path)
        if key in visited:
            continue
        visited.add(key)
        try:
            st = os.stat(path, follow_symlinks=False)
            if (getattr(st, "st_file_attributes", 0) & _UNAVAILABLE or
                    not (stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode))):
                continue
        except OSError:
            continue
        info = meta.get(path) or {}
        matched = needle in short(path).casefold() or any(
            needle in str(info.get(field) or "").casefold()
            for field in ("description", "tags", "status")
        )
        if matched:
            yield path
        if stat.S_ISDIR(st.st_mode):
            try:
                queue.extend(e.path for e in reversed(entries(path)))
            except OSError:
                continue
            yield None
        elif full and not matched:
            try:
                if (yield from _match(path, st, needle)):
                    yield path
            except Exception:
                # A damaged or unsupported file must not stop the rest of a search.
                continue


def _clean(value):
    """XML 1.0 characters only, including non-BMP characters."""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]",
                  "", str(value or "")).replace("\r\n", "\n").replace("\r", "\n")


def _host(raw):
    """Return an ASCII hostname, or reject invalid domains and IP addresses."""
    if not raw:
        return ""
    if ":" in raw:
        return "[" + str(ipaddress.IPv6Address(raw)) + "]" if "%" not in raw else ""
    ascii_host = raw.encode("idna").decode("ascii").lower()
    if re.fullmatch(r"[\d.]+", ascii_host):
        return str(ipaddress.IPv4Address(ascii_host))
    if len(ascii_host) > 253 or not all(
            re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
            for part in ascii_host.rstrip(".").split(".")):
        return ""
    return ascii_host


def _safe_link(value):
    """Only permit an inert, well formed web/mail link. Never fetch remote data."""
    if not isinstance(value, str) or len(value) > 8192:
        return ""
    if re.search(r'[\s<>\\\x00-\x1f\x7f-\x9f"]|%(?![0-9a-f]{2})|%(?:00|0d|0a)', value, re.I):
        return ""
    try:
        url = urlsplit(value)
        if url.scheme in ("http", "https"):
            host = _host(url.hostname)
            if not host or url.username is not None or url.port == 0 or url.netloc.endswith(":"):
                return ""
            if url.port:
                host += ":" + str(url.port)
            path = urlquote(url.path, safe="/:@-._~!$&'*+,;=%")
        elif url.scheme == "mailto":
            if url.netloc or url.fragment or url.path.count("@") != 1:
                return ""
            local, domain = url.path.split("@")
            address = _host(domain)
            if (not address or not re.fullmatch(r"[\w.!$%&'*+/=?^{}|~-]{1,64}", local)
                    or local.startswith(".") or local.endswith(".") or ".." in local):
                return ""
            host = ""
            path = urlquote(local, safe="-._~!$&'*+%") + "@" + address
        else:
            return ""
        query = urlquote(url.query, safe="/?:@-._~!$&'*+,;=%")
        fragment = urlquote(url.fragment, safe="/?:@-._~!$&'*+,;=%")
        return urlunsplit((url.scheme, host, path, query, fragment))
    except (UnicodeError, ValueError):
        return ""


def _positive(value):
    try:
        x = float(value)
        return x if 0.0 < x <= 100000 and math.isfinite(x) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _picture(run, images, pictures):
    """Resolve a content hash against note attachments only, never as a file path."""
    key = run["image"]
    if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{64}", key):
        return None
    data = pictures.get(key)
    if data is None:
        data = images.get(key)
        if not isinstance(data, (bytes, bytearray, memoryview)):
            return None
        data = bytes(data)
        if (not data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
                or len(data) < 44 or data[-8:-4] != b"IEND" or digest(data).hex() != key):
            return None
    w, h = struct.unpack_from(">II", data, 16)
    if not w or not h:
        return None
    pictures[key] = data
    width = _positive(run.get("width"))
    height = _positive(run.get("height"))
    width = width or (height * w / h if height else w)
    height = height or width * h / w
    scale = min(1., 565 / width, 800 / height)
    return {"image": key, "width": max(1., width * scale), "height": max(1., height * scale)}


def _content(note, pictures):
    """Whitelist rich fields shared by OOXML and Markdown exporters."""
    rich, images = note.get("rich"), note.get("images")
    if not isinstance(rich, dict) or not isinstance(rich.get("blocks"), list):
        return []
    if not isinstance(images, dict):
        images = {}
    blocks = []
    for b in rich["blocks"]:
        if not isinstance(b, dict) or not isinstance(b.get("runs"), list):
            continue
        align = b.get("align", "left")
        mode = b.get("list", "")
        runs = []
        for src in b["runs"]:
            if not isinstance(src, dict):
                continue
            if src.get("image"):
                run = _picture(src, images, pictures) or {"text": "〔图片不可用〕"}
            else:
                text = _clean(src.get("text"))
                if not text:
                    continue
                run = {"text": text}
                for attr in ("bold", "italic", "underline", "strike"):
                    if src.get(attr):
                        run[attr] = True
                if size := _positive(src.get("size")):
                    run["size"] = min(300., max(1., size))
                if re.fullmatch(r"[\w .-]{1,64}", _clean(src.get("font"))):
                    run["font"] = _clean(src["font"])
                for attr in ("color", "background"):
                    if re.fullmatch(r"#[0-9a-fA-F]{6}", _clean(src.get(attr))):
                        run[attr] = _clean(src[attr])
            if link := _safe_link(src.get("href")):
                run["href"] = link
            runs.append(run)
        blocks.append({"align": align if align in ("left", "center", "right", "justify") else "left",
                       "list": mode if mode in ("bullet", "number") else "", "runs": runs})
    return blocks if any(b["runs"] for b in blocks) else []


def _record(index, note, pictures=None):
    anchor = note.get("anchor") or {}
    path = _clean(note.get("path"))
    title = f"{index:02d}   {short(path)}"
    cat = _clean(note.get("cat") or "普通备注")
    status = ("已完成" if note.get("done") else "待处理") if cat == "待办事项" else ""
    stars = "★" * min(5, max(0, int(note.get("stars") or 0)))
    label = _clean(anchor.get("label"))
    if anchor.get("kind") == "area" and anchor.get("rects"):
        try:
            x0, y0, x1, y1 = anchor["rects"][0]
            label += f"（左 {x0:.0%}，上 {y0:.0%}，宽 {x1 - x0:.0%}，高 {y1 - y0:.0%}）"
        except (TypeError, ValueError, IndexError):
            pass
    tag = _clean(note.get("tag"))
    info = "   ·   ".join(v for v in (cat, status, label, stars, f"标签  {tag}" if tag else "") if v)
    created, updated = _clean(note.get("created")), _clean(note.get("updated"))
    times = "    ".join(v for v in (f"记录于 {created}" if created else "",
                        f"更新于 {updated}" if updated and updated != created else "") if v)
    return (title, info, _clean(note.get("body")), _clean(anchor.get("quote")),
            path, _clean(note.get("link")), times,
            _content(note, pictures if pictures is not None else {}))


def _escape(text):
    # Render imported snippets and paths as literal text in Markdown previews.
    s = re.sub(r"([\\\x60*_\[\]<>|~$])", r"\\\1", text)
    return re.sub(r"^(\s*)([#>+=-])", r"\1\\\2", s, flags=re.MULTILINE)


def _literal(text):
    # Windows paths are easier to read in a source editor without doubling
    # every backslash or escaping brackets, dots and underscores.
    tick = chr(96)
    delim = tick * (1 + max((len(s) for s in re.findall(tick + "+", text)), default=0))
    return delim + " " + text + " " + delim


def _md_rich(blocks, folder):
    parts = []
    previous = ""
    number = 0
    for block in blocks:
        mode = block["list"]
        number = number + 1 if mode == "number" else 0
        prefix = f"{number}. " if number else "- " if mode == "bullet" else ""
        runs = []
        for run in block["runs"]:
            if "image" in run:
                # Portable relative PNG links work even with inline HTML disabled.
                s = f"![想法插图]({folder}/{run['image']}.png)"
            else:
                s = _escape(html_escape(run["text"], quote=False)).replace("!", r"\!")
                s = s.replace("\n", "  \n" + " " * len(prefix))
                style = []
                if "font" in run:
                    style.append(f"font-family:'{run['font']}'")
                if "size" in run:
                    style.append(f"font-size:{run['size']:g}pt")
                if "color" in run:
                    style.append(f"color:{run['color']}")
                if "background" in run:
                    style.append(f"background-color:{run['background']}")
                for attr, tag in (("bold", "strong"), ("italic", "em"),
                                  ("underline", "u"), ("strike", "del")):
                    if run.get(attr):
                        s = f"<{tag}>{s}</{tag}>"
                if style:
                    s = '<span style="' + ";".join(style) + '">' + s + "</span>"
            if run.get("href"):
                s = f"[{s}](<{run['href']}>)"
            runs.append(s)
        line = "".join(runs) or "<br>"
        if block["align"] != "left":
            line = f'<span style="display:block;text-align:{block["align"]}">{line}</span>'
        if parts:
            parts.append("\n" if mode and mode == previous else "\n\n")
        parts.append(prefix + line)
        previous = mode
    return "".join(parts)


def _markdown(title, subtitle, rows, folder=None):
    out = [f"# {title}", subtitle]
    for heading, info, body, quote, path, link, times, rich in rows:
        out.extend(("---", "## " + _escape(heading), _escape(info)))
        if rich:
            out.append(_md_rich(rich, folder))
        elif body:
            out.append(_escape(body).replace("\n", "  \n"))
        if quote:
            fence = "~" * max(3, 1 + max((len(s) for s in re.findall(r"~+", quote)), default=0))
            out.append("**原文摘录**\n\n" + fence + "\n" + quote + "\n" + fence)
        footer = [f"- {key}  {_literal(value)}" for key, value in
                  (("来源", path), ("关联", link)) if value]
        if times:
            footer.append("- " + _escape(times))
        if footer:
            out.append("\n".join(footer))
    return ("\n\n".join(out) + "\n").encode("utf-8")


def _xml(node):
    return ET.tostring(node, encoding="UTF-8", xml_declaration=True, standalone=True)


def _docx(title, subtitle, rows, pictures=None):
    """Create a macro-free, standalone A4 DOCX with styled notes."""
    base = "http://schemas.openxmlformats.org/"
    w = base + "wordprocessingml/2006/main"
    rel = base + "officeDocument/2006/relationships"
    pkg = base + "package/2006/relationships"
    namespaces = {"w": w, "r": rel, "wp": base + "drawingml/2006/wordprocessingDrawing",
                  "a": base + "drawingml/2006/main", "pic": base + "drawingml/2006/picture"}
    W = "{" + w + "}"
    root = ET.Element(W + "document", nsmap=namespaces)
    doc = ET.SubElement(root, W + "body")
    relationships = ET.Element("{" + pkg + "}Relationships", nsmap={None: pkg})
    targets = {}
    list_instances = []
    drawings = 0

    def elem(parent, name, **attrs):
        return ET.SubElement(parent, W + name, {W + k: str(v) for k, v in attrs.items()})

    def rel_id(kind, target):
        key = kind, target
        if key not in targets:
            ident = "rId" + str(len(targets) + 1)
            node = ET.SubElement(relationships, "{" + pkg + "}Relationship", Id=ident,
                                 Target=target, Type=rel + "/" + kind)
            if kind == "hyperlink":
                node.set("TargetMode", "External")
            targets[key] = ident
        return targets[key]

    def text_run(r, value):
        for piece in re.split(r"(\n|\t)", value):
            if piece in ("\n", "\t"):
                elem(r, "br" if piece == "\n" else "tab")
            elif piece:
                t = elem(r, "t")
                t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                t.text = piece

    def image_run(parent, run):
        nonlocal drawings
        drawings += 1
        name = f"插图 {drawings}"
        width, height = (str(round(run[dim] * 9525)) for dim in ("width", "height"))
        pic_id = rel_id("image", f"media/{run['image']}.png")

        def child(p, kind, **attrs):
            prefix, local = kind.split(":")
            return ET.SubElement(p, "{" + namespaces[prefix] + "}" + local, **attrs)

        inline = child(elem(parent, "drawing"), "wp:inline", distT="0", distB="0", distL="0", distR="0")
        child(inline, "wp:extent", cx=width, cy=height)
        child(inline, "wp:docPr", id=str(drawings), name=name, descr=name)
        child(child(inline, "wp:cNvGraphicFramePr"), "a:graphicFrameLocks", noChangeAspect="1")
        data = child(child(inline, "a:graphic"), "a:graphicData", uri=namespaces["pic"])
        picture = child(data, "pic:pic")
        props = child(picture, "pic:nvPicPr")
        child(props, "pic:cNvPr", id=str(drawings), name=name)
        child(props, "pic:cNvPicPr")
        fill = child(picture, "pic:blipFill")
        child(fill, "a:blip").set("{" + rel + "}embed", pic_id)
        child(child(fill, "a:stretch"), "a:fillRect")
        shape = child(picture, "pic:spPr")
        xfrm = child(shape, "a:xfrm")
        child(xfrm, "a:off", x="0", y="0")
        child(xfrm, "a:ext", cx=width, cy=height)
        child(child(shape, "a:prstGeom", prst="rect"), "a:avLst")

    def numbering():
        nums = ET.Element(W + "numbering", nsmap={"w": w})
        for idx, (fmt, label) in enumerate((("bullet", "•"), ("decimal", "%1."))):
            abstract = elem(nums, "abstractNum", abstractNumId=idx)
            elem(abstract, "multiLevelType", val="singleLevel")
            level = elem(abstract, "lvl", ilvl=0)
            elem(level, "start", val=1)
            elem(level, "numFmt", val=fmt)
            elem(level, "lvlText", val=label)
            elem(level, "lvlJc", val="left")
            props = elem(level, "pPr")
            elem(elem(props, "tabs"), "tab", val="num", pos=420)
            elem(props, "ind", left=420, hanging=360)
            if not idx:
                elem(elem(level, "rPr"), "rFonts", ascii="Arial", hAnsi="Arial")
        for ident, mode in enumerate(list_instances, 1):
            n = elem(nums, "num", numId=ident)
            elem(n, "abstractNumId", val=1 if mode == "number" else 0)
            elem(elem(n, "lvlOverride", ilvl=0), "startOverride", val=1)
        return _xml(nums)

    def rich_body(blocks):
        previous = ""
        for block in blocks:
            p = elem(doc, "p")
            props = elem(p, "pPr")
            mode = block["list"]
            if mode:
                if mode != previous:
                    list_instances.append(mode)
                num = elem(props, "numPr")
                elem(num, "ilvl", val=0)
                elem(num, "numId", val=len(list_instances))
            previous = mode
            with_image = any("image" in r for r in block["runs"])
            elem(props, "spacing", before=70 if with_image else 0, after=80 if mode else 135,
                 line=240 if with_image else 319, lineRule="auto")
            elem(props, "jc", val="both" if block["align"] == "justify" else block["align"])
            for run in block["runs"]:
                parent = p
                if run.get("href"):
                    parent = elem(p, "hyperlink", history=1)
                    parent.set("{" + rel + "}id", rel_id("hyperlink", run["href"]))
                r = elem(parent, "r")
                if "image" in run:
                    image_run(r, run)
                    continue
                fmt = elem(r, "rPr")
                name = run.get("font", "Calibri")
                elem(fmt, "rFonts", ascii=name, hAnsi=name, eastAsia=run.get("font", "微软雅黑"))
                if run.get("bold"):
                    elem(fmt, "b")
                if run.get("italic"):
                    elem(fmt, "i")
                if run.get("strike"):
                    elem(fmt, "strike")
                default = "#0563C1" if run.get("href") else "#233041"
                elem(fmt, "color", val=run.get("color", default)[1:].upper())
                elem(fmt, "sz", val=round(run.get("size", 11) * 2))
                if run.get("underline") or run.get("href"):
                    elem(fmt, "u", val="single")
                if run.get("background"):
                    elem(fmt, "shd", val="clear", fill=run["background"][1:].upper())
                text_run(r, run["text"])

    def paragraph(value, size=22, color="233041", *, bold=False, quote=False,
                  before=0, after=95, keep=False, outline=None):
        p = elem(doc, "p")
        props = elem(p, "pPr")
        if keep:
            elem(props, "keepNext")
        if quote or outline == 1:
            border = elem(props, "pBdr")
            if quote:
                elem(border, "left", val="single", sz=18, space=6, color="8AA9D6")
            else:
                elem(border, "top", val="single", sz=5, space=9, color="DDE4EE")
        if quote:
            elem(props, "shd", val="clear", fill="F3F6FA")
        elem(props, "spacing", before=before, after=after, line=319, lineRule="auto")
        if quote:
            elem(props, "ind", left=240, right=120)
        if outline is not None:
            elem(props, "outlineLvl", val=outline)
        r = elem(p, "r")
        fmt = elem(r, "rPr")
        font = "Consolas" if quote else "Calibri"
        elem(fmt, "rFonts", ascii=font, hAnsi=font, eastAsia="微软雅黑")
        if bold:
            elem(fmt, "b")
        elem(fmt, "color", val=color)
        elem(fmt, "sz", val=size)
        text_run(r, value)

    paragraph(title, 39, bold=True, keep=True, outline=0)
    paragraph(subtitle, 19, "647387", after=190)
    for heading, info, body, quote, path, link, times, rich in rows:
        paragraph(heading, 28, bold=True, before=330, keep=True, outline=1)
        paragraph(info, 19, "305C9E", bold=True, keep=True, after=150)
        if rich:
            rich_body(rich)
        elif body:
            paragraph(body, after=135)
        if quote:
            paragraph("原文摘录", 18, "66758B", bold=True, after=65, keep=True)
            paragraph(quote, 19, "364962", quote=True, after=160)
        for label, value in (("来源    ", path), ("关联    ", link), ("", times)):
            if value:
                paragraph(label + value, 17, "627187", after=30)
    sec = elem(doc, "sectPr")
    elem(sec, "pgSz", w=11906, h=16838)
    elem(sec, "pgMar", top=1200, right=1300, bottom=1200, left=1300,
         header=650, footer=650, gutter=0)
    package = io.BytesIO()
    with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as z:
        image_type = '<Default Extension="png" ContentType="image/png"/>' if pictures else ""
        list_type = ""
        if pictures:
            for key, data in pictures.items():
                z.writestr(f"word/media/{key}.png", data)
        if list_instances:
            rel_id("numbering", "numbering.xml")
            list_type = ('<Override PartName="/word/numbering.xml" '
                         'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>')
            z.writestr("word/numbering.xml", numbering())
        z.writestr("[Content_Types].xml",
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   f'{image_type}'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                   f'{list_type}'
                   '</Types>')
        z.writestr("_rels/.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                   '</Relationships>')
        if targets:
            z.writestr("word/_rels/document.xml.rels", _xml(relationships))
        z.writestr("word/document.xml", _xml(root))
    return package.getvalue()


def export_notes(path: str, notes: list[dict]):
    """Return the companion folder for a Markdown image export, if created."""
    target = Path(path)
    suffix = ext(path)
    if suffix not in (".md", ".markdown", ".docx"):
        raise ValueError("请选择 .md 或 .docx 作为导出格式。")
    if target.exists():
        for note in notes:
            for key in ("path", "link"):
                p = note.get(key)
                if p and os.path.normcase(norm(p)) == os.path.normcase(norm(path)):
                    raise ValueError("导出目标是原始或关联文件。请选择新的文件名。")
        original = digest(target.read_bytes())
    else:
        original = None
    pictures = {}
    rows = [_record(i, note, pictures) for i, note in enumerate(notes, 1)]
    title = "科研想法与标注"
    subtitle = f"研迹    ·    {len(notes)} 条记录    ·    导出于 {datetime.now():%Y-%m-%d %H:%M}"
    if suffix == ".docx":
        atomic_write(target, _docx(title, subtitle, rows, pictures), original)
        return None
    if not pictures:
        atomic_write(target, _markdown(title, subtitle, rows), original)
        return None
    # Reserve a fresh directory on every export. A failed replacement must
    # leave any earlier Markdown file and all of its assets intact.
    folder = target.absolute().parent / ("yanji-assets-" + uuid.uuid4().hex[:14])
    folder.mkdir()
    written = []
    try:
        for key, data in pictures.items():
            file = folder / f"{key}.png"
            atomic_write(file, data)
            written.append(file)
        atomic_write(target, _markdown(title, subtitle, rows, folder.name), original)
    except Exception:
        for file in written:
            try:
                file.unlink(missing_ok=True)
            except OSError:
                pass
        try:
            folder.rmdir()
        except OSError:
            pass
        raise
    return str(folder)
