"""Local handoff from a verified studio unit to the reader. No model calls."""
from pathlib import Path
from html import escape
from datetime import datetime, timezone
from io import BytesIO
import hashlib
import json
import re
import sys
import uuid
import zipfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "SKILL/fanqie-fiction-studio/scripts"))
import unit_delivery
from prepare_unit import chapter_ranges
from studio_run import run_lock
from task_inputs import decode_receipt

def digest(data):
    return hashlib.sha256(data).hexdigest()

def read_book(data):
    with zipfile.ZipFile(BytesIO(data)) as z:
        if z.read("mimetype") != b"application/epub+zip":
            raise ValueError("不是 EPUB")
        opf = ET.fromstring(z.read("OEBPS/book.opf"))
        pointers = {e.get("id"): e.get("href") for e in opf.findall(".//{*}item")}
        pages = []
        for item in opf.findall(".//{*}itemref"):
            node = ET.fromstring(z.read("OEBPS/" + pointers[item.get("idref")]))
            if node.find(".//{*}nav") is not None:
                continue
            h = node.find(".//{*}h1")
            paras = ["".join(p.itertext()) for p in node.findall(".//{*}p")]
            if h is None or not paras:
                raise ValueError("每章需要标题和正文")
            pages.append(["".join(h.itertext()), paras])
        if not pages:
            raise ValueError("空书")
        return pages

def checked_file(item):
    data = (ROOT / item["epub"]).read_bytes()
    if digest(data) != item.get("sha256"):
        raise ValueError("书目记录与 EPUB 不符。请从原接回稿核对，不能用 build 替换正文。")
    return data

def session_config(identity):
    """Check only local session headers and turn configuration, never content."""
    name, sep, key = identity.rpartition("@")
    if not sep or not name or not key:
        raise ValueError("须使用 模型/档位@实际会话ID")
    if name.startswith("external/"):
        return name, key
    if str(uuid.UUID(key)) != key:
        raise ValueError("缺少本机会话 ID")
    sessions = Path.home() / ".codex/sessions"
    paths = list(sessions.glob("*/*/*/*-" + key + ".jsonl"))
    if len(paths) != 1:
        raise ValueError("无法核对本机会话 " + key)
    configs = set()
    with paths[0].open(encoding="utf-8") as stream:
        for row in stream:
            if '"turn_context"' not in row[:160]:
                continue
            record = json.loads(row)
            if record.get("type") == "turn_context":
                p = record["payload"]
                configs.add(str(p.get("model")) + "/" + str(p.get("effort")))
    if configs != {name}:
        raise ValueError(f"会话型号或档位与声明不符，须使用配置明确的独立会话。{configs}")
    return name, key

def check_roles(key, writer, reviewer):
    expected = json.loads((ROOT/"执笔配置.json").read_text(encoding="utf8"))
    author, wid = session_config(writer)
    reader, rid = session_config(reviewer)
    if wid.casefold() == rid.casefold():
        raise ValueError("执笔和独立审读不能是同一会话")
    if author != expected.get(key, expected["default"]):
        raise ValueError("实际主笔与本书配置不符")
    if not author.startswith("external/") and not author.endswith("/low"):
        raise ValueError("本机正文须用 low")
    if reader.startswith("external/") and not rid.strip():
        raise ValueError("外部审读缺少可追溯来源")

def approved(key, unit):
    unit = unit.resolve()
    latest = unit_delivery.history(unit.parent)
    if not latest or latest[0] != unit:
        raise ValueError("须提供当前序列最新已接回的 unit-目录")
    _, receipt, fingerprint = latest
    check_roles(key, receipt["writer"], receipt["reviewer"])
    raw = {f:(unit/f).read_bytes() for f in unit_delivery.FILES}
    if any(digest(data) != receipt["files"][f] for f, data in raw.items()):
        raise ValueError("交付文件已变化")
    review, binding = decode_receipt(raw["review.md"].decode("utf-8-sig").replace("\r\n","\n"))
    lines = review.strip().splitlines()
    if not lines or lines[0].strip() != "DECISION: PASS" or not "".join(lines[1:]).strip():
        raise ValueError("须先修订并独立回读最终正文，保留 PASS 与具体意见")
    for role, f in (("prose","candidate.md"),("task","input.md")):
        if not any(s["role"] == role and s.get("whole_file") and
                   s["file_sha256"] == digest(raw[f]) for s in binding["sources"]):
            raise ValueError("审读未绑定当前完整输入和正文")
    pack, sources = decode_receipt(raw["input.md"].decode("utf-8-sig").replace("\r\n","\n"))
    task = pack.split("## 输入 2｜",1)[0]
    if not re.search(r"书架\s*ID\s*[：:]?\s*"+re.escape(key)+r"(?![a-z0-9-])", task):
        raise ValueError("任务中的书架 ID 不匹配")
    import book_scope
    if book_scope.managed(unit):
        if book_scope.task_id(task) != key:
            raise ValueError("接回稿与目标书不符")
        book_scope.check(key, series=unit.parent, sources=sources["sources"])
    if not any(s["role"] in {"voice","prior","research","prose"} for s in sources["sources"]):
        raise ValueError("缺写前选用的连续原文或研究材料")
    return parse_text(raw["candidate.md"].decode("utf-8-sig")), fingerprint

def parse_text(text):
    lines = text.strip().splitlines()
    ranges = chapter_ranges(lines)
    if not ranges or next(iter(ranges.values()))[0] != 1:
        raise ValueError("候选只放章题和正文，第一行用 # 第一章 标题")
    pages = {}
    for n,(first,last) in ranges.items():
        title = " ".join(lines[first-1].lstrip("#").split())
        paras = [l.strip() for l in lines[first:last] if l.strip()]
        if n < 1 or not paras or any(p.startswith("#") for p in paras):
            raise ValueError(f"请核对第 {n} 章的段落和标题")
        pages[n] = [title,paras]
    return pages

def merge(old, reviewed, restart, start):
    full = [] if restart else list(old)
    if restart and (start != 1 or min(reviewed) != 1):
        raise ValueError("开新版本须从第一章起")
    if start not in reviewed:
        raise ValueError("阅读起点须属于本批审核章段")
    for n, page in reviewed.items():
        if n > len(full) + 1:
            raise ValueError("不可跳章交付")
        full[n-1:n] = [page]
    return full

def epub(title, pages):
    output = BytesIO()
    def html(name, body):
        return ('<?xml version="1.0" encoding="utf-8"?>'
                '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="zh-CN">'
                '<head><title>'+escape(name)+'</title></head><body>'+body+'</body></html>')
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype",b"application/epub+zip",compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",'<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        items, spine, links = [], [], []
        for n, (heading, paras) in enumerate(pages,1):
            name = f"c{n}"
            items.append(f'<item id="{name}" href="{name}.xhtml" media-type="application/xhtml+xml"/>')
            spine.append(f'<itemref idref="{name}"/>')
            links.append(f'<li><a href="{name}.xhtml">{escape(heading)}</a></li>')
            body = "<h1>"+escape(heading)+"</h1>"+"".join("<p>"+escape(p)+"</p>" for p in paras)
            z.writestr(f"OEBPS/{name}.xhtml",html(heading,body))
        z.writestr("OEBPS/nav.xhtml",html(title,'<nav epub:type="toc"><h1>目录</h1><ol>'+"".join(links)+'</ol></nav>'))
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        z.writestr("OEBPS/book.opf",
           '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">'
           '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
           f'<dc:identifier id="uid">urn:uuid:{uuid.uuid4()}</dc:identifier><dc:title>{escape(title)}</dc:title>'
           f'<dc:language>zh-CN</dc:language><meta property="dcterms:modified">{now}</meta></metadata>'
           '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
           +"".join(items)+'</manifest><spine>'+"".join(spine)+'</spine></package>')
    return output.getvalue()

def prepare(key, title, path, unit, start, previous, restart):
    reviewed, fingerprint = approved(key, unit)
    old = read_book(checked_file(previous)) if previous else []
    pages = merge(old, reviewed, restart, start)
    binary = path.read_bytes() if path.exists() else epub(title, pages)
    if read_book(binary) != pages:
        raise ValueError("EPUB 内容与审读稿或既有章节不符，请另存新文件")
    if not path.exists():
        with path.open("xb") as target:
            target.write(binary)
    return dict(sha256=digest(binary), receipt=fingerprint,
                edition=fingerprint[:16] if restart else (previous or {}).get("edition",""))
