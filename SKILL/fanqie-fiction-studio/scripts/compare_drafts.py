"""Prepare a local blind comparison from two or more complete, unsigned UTF-8 drafts."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import secrets
from tempfile import TemporaryDirectory


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_source(path):
    path = path.resolve(strict=True)
    raw = path.read_bytes()
    if not raw.decode("utf-8-sig").strip():
        raise ValueError(f"文件为空：{path}")
    return {"path": str(path), "sha256": digest(raw)}, raw


def review_sheet(comparison_id, labels):
    return f"""# 同题连读记录

比较编号 {comparison_id}。候选为{'、'.join(labels)}。每份读完再交换。记录原句或章内动作，方便复核。

填写人及身份（作者本人／受邀读者／模型，模型填写实际名称）：
实际读完哪些稿、读到哪里：

1. 续读意愿在哪一处上升或下降？读完想追哪件事？
2. 哪个人物的哪次选择改变了后果？哪里读不懂他的动机？
3. 摘一句靠语气就能认出人物的话。哪些人容易听混？
4. 稿子让你等什么？哪一次兑现让你过瘾，或让你仍在等？
5. 两稿相同场面里，各有什么值得留住的动作、对话或铺垫？哪一稿失去了它，读起来有什么差别？

本次更愿意继续哪一稿（可并列或未能判断），为什么：
作者本人的采用意见（仅本人填写；空白即待定）：
"""


def prepare(task, drafts, out):
    if out.exists():
        raise ValueError(f"请使用新目录，已有目录会保留：{out}")
    if len(drafts) < 2:
        raise ValueError("同题比较至少需要两份稿件")
    task_record, _ = read_source(task)
    variants = [read_source(path) for path in drafts]
    seen = set()
    for record, raw in variants:
        body = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n").strip()
        if body in seen:
            raise ValueError("两份候选正文相同，请核实版本")
        if re.search(r"(?im)^\s*(?:---\s*$|(?:作者|模型|执笔|版本|author|model|version)\s*[:：])", body[:400]) or "<!--" in body:
            raise ValueError(f"请另备仅含正文的完整稿件，移除署名、编辑标记或文件头：{record['path']}")
        seen.add(body)
    secrets.SystemRandom().shuffle(variants)
    comparison_id = secrets.token_hex(8)
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as temporary:
        stage = Path(temporary) / "package"
        reader = stage / "read"
        reader.mkdir(parents=True)
        mapping = {}
        for i, (record, raw) in enumerate(variants, start=1):
            label = f"候选{i:02d}"
            (reader / f"{label}.md").write_bytes(raw)
            mapping[label] = record
        (reader / "读后记录.md").write_text(review_sheet(comparison_id, mapping), encoding="utf-8")
        manifest = {"format": 1, "id": comparison_id, "task": task_record, "drafts": mapping}
        (stage / "private-map.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        stage.rename(out)


def verify(out):
    manifest = json.loads((out / "private-map.json").read_text(encoding="utf-8"))
    if manifest["format"] != 1:
        raise ValueError("版本映射格式未知")
    for label, record in [("委托", manifest["task"]), *manifest["drafts"].items()]:
        if digest(Path(record["path"]).read_bytes()) != record["sha256"]:
            raise ValueError(f"{label}的来源版本已变动")
        if label != "委托":
            if not re.fullmatch(r"候选\d+", label):
                raise ValueError("候选代号无效")
            if digest((out / "read" / f"{label}.md").read_bytes()) != record["sha256"]:
                raise ValueError(f"{label}的盲稿已变动")
    note = (out / "read" / "读后记录.md").read_text(encoding="utf-8-sig")
    if f"比较编号 {manifest['id']}。" not in note:
        raise ValueError("读后记录与版本映射的比较编号不符")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("prepare", help="把同一委托的完整无署名稿复制到盲读目录")
    build.add_argument("--task", required=True, type=Path)
    build.add_argument("--draft", action="append", required=True, type=Path,
                       help="重复传入完整正文文件；先检查文内署名与说明")
    build.add_argument("--out", required=True, type=Path)
    commands.add_parser("verify", help="核对委托、源稿、盲稿与读后记录编号").add_argument("out", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            prepare(args.task, args.draft, args.out)
            print(f"盲读材料在 {args.out / 'read'}，只把这个子目录交给读者。")
        else:
            verify(args.out)
            print("委托、源稿、盲稿及读后记录编号均与映射相符。")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
