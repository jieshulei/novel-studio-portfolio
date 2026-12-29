"""Archive independently reviewed candidate units and recover their continuity handoff."""

import argparse
import json
from pathlib import Path
import re
import sys
import tempfile

from studio_run import StudioError, present, read_utf8, run_lock, write_atomic
from task_inputs import check_content, decode_receipt, sha


FILES = ("input.md", "candidate.md", "review.md", "handoff.json")
RECEIPT = "delivery.json"
CONTINUITY_FILE = "continuity.json"
HANDOFF = ("happened", "pending_payoffs", "author_decisions")
UNIT_NAME = re.compile(r"unit-(\d{4,})\Z")
CANDIDATE_ROOTS = (("review",), ("candidates",), ("drafts",), ("chapters", "candidates"), ("chapters", "drafts"))


class DeliveryChanged(StudioError):
    def __init__(self, expected, actual):
        self.expected = expected
        self.actual = actual
        super().__init__("最新交付已变化，请从最新归档重新准备委托。")


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def unit_path(root, number):
    return root / f"unit-{number:04d}"


def validate_destination(root):
    parts = tuple(part.casefold() for part in root.parts)
    for index, (parent, child) in enumerate(zip(parts, parts[1:])):
        if parent == "novel_studio_rebuild" and (child == "book" or child.startswith("book_")):
            relative = parts[index + 2:]
            if not any(relative[:len(folder)] == folder and len(relative) > len(folder) for folder in CANDIDATE_ROOTS):
                raise StudioError("正式书的接回序列须另存到该书候选或审读目录下的独立子目录。")
        if parent == "codex_workspaces" and child == "novels":
            relative = parts[index + 2:]
            if len(relative) < 3 or relative[:2] != ("sample-book", "drafts"):
                raise StudioError("旧小说目录仅作为只读来源，已恢复的示例书仅可接回本书 drafts 的独立子目录。")


def handoff_fields(text):
    data = json.loads(text)
    if not isinstance(data, dict) or set(data) != {"stop_point", *HANDOFF}:
        raise StudioError("交接须提供 stop_point、happened、pending_payoffs、author_decisions。")
    point = data["stop_point"]
    if not isinstance(point, str) or not point.strip():
        raise StudioError("交接须附具体故事停止点。")
    for field in HANDOFF:
        entries = data[field]
        if not isinstance(entries, list) or any(not isinstance(item, str) or not item.strip() for item in entries):
            raise StudioError(f"{field} 须用文字条目列表，确无事项可用空列表。")
    return data


def read_handoff(text):
    data = handoff_fields(text)
    seen = set()
    for field in HANDOFF:
        values = [item.strip() for item in data[field]]
        if len(set(values)) != len(values) or seen.intersection(values):
            raise StudioError("交接条目重复，须核其当前实际归属。")
        seen.update(values)
    return data


def history(root):
    """Use verified immutable receipts as the recovery index."""
    paths = sorted((int(match[1]), path) for path in root.iterdir() if (match := UNIT_NAME.fullmatch(path.name)))
    latest = None
    previous_hash = None
    for expected, (number, path) in enumerate(paths, start=1):
        if number != expected or path != unit_path(root, number) or path.is_symlink() or not path.is_dir():
            raise StudioError(f"交接目录序号或路径异常：{path}")
        raw, text = read_utf8(path / RECEIPT)
        receipt = json.loads(text)
        if (not isinstance(receipt, dict) or receipt.get("schema") != 1 or receipt.get("unit") != number
                or receipt.get("previous_receipt_sha256") != previous_hash
                or receipt.get("author_acceptance") != "pending"
                or not isinstance(receipt.get("label"), str)
                or not isinstance(receipt.get("files"), dict) or set(receipt["files"]) != set(FILES)):
            raise StudioError(f"交接回执的版本或顺序异常：{path}")
        for name, fingerprint in receipt["files"].items():
            data, _ = read_utf8(path / name)
            if sha(data) != fingerprint:
                raise StudioError(f"已接回的文件发生变化：{path / name}")
        if "continuity_sha256" in receipt:
            read_continuity(path, receipt)
        previous_hash = sha(raw)
        latest = path, receipt, previous_hash
    return latest


def read_continuity(path, receipt):
    raw, text = read_utf8(path / CONTINUITY_FILE)
    if sha(raw) != receipt["continuity_sha256"]:
        raise StudioError(f"已接回的文件发生变化：{path / CONTINUITY_FILE}")
    return json.loads(text)


def delivery_result(path, receipt, status):
    _, handoff_text = read_utf8(path / "handoff.json")
    return {
        "status": status,
        "unit": receipt["unit"],
        "label": receipt["label"],
        "candidate": str(path / "candidate.md"),
        "input": str(path / "input.md"),
        "review": str(path / "review.md"),
        "handoff_path": str(path / "handoff.json"),
        "handoff": read_handoff(handoff_text),
        "receipt": str(path / RECEIPT),
        "author_acceptance": "pending",
        "outside_selection": receipt.get("outside_selection", []),
        "next_unit": receipt["unit"] + 1,
        "next_input": [f"prior={path / 'candidate.md'}", f"facts={path / 'handoff.json'}"],
    }


def checked_evidence(text, kind):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    body, receipt = decode_receipt(text)
    if receipt["kind"] != kind:
        raise StudioError(f"需要 {kind}，请使用 task_inputs.py 的相应命令。")
    for source in receipt["sources"]:
        if not isinstance(source, dict) or not isinstance(source.get("path"), str):
            raise StudioError("来源回执缺少可核对的路径。")
    check = check_content(text)
    if not check["ok"]:
        raise StudioError("来源或回执内容已变化：" + json.dumps(check["stale"], ensure_ascii=False))
    return body, receipt["sources"], check["outside_selection"]


def review_needs_revision(body):
    lines = body.lstrip().splitlines()
    return bool(lines) and lines[0].strip() == "DECISION: REVISE"


def require_source(records, role, path, fingerprint, *, whole=True):
    if not any(record.get("role") == role and Path(record["path"]) == path
               and record.get("file_sha256") == fingerprint and (not whole or record.get("whole_file") is True)
               for record in records):
        scope = "完整" if whole else "实际选段及原件版本"
        raise StudioError(f"缺少 {role} 对应的{scope}来源：{path}")


def receive(root, unit, pack, prose, review, handoff, writer, reviewer, label=None, *, continuity=None):
    root = Path(root).resolve()
    validate_destination(root)
    sources = {name: Path(path).absolute() for name, path in zip(FILES, (pack, prose, review, handoff))}
    if unit < 1:
        raise StudioError("单元号从本批交接的 1 起，与实际章号无关。")
    writer, reviewer = writer.strip(), reviewer.strip()
    if not writer or not reviewer or writer.casefold() == reviewer.casefold():
        raise StudioError("请分别注明实际执笔者和独立审读者。")
    label = label.strip() if label else f"交接单元 {unit}"
    if not label:
        raise StudioError("交接单元名称不能只含空格。")
    root.mkdir(parents=True, exist_ok=True)
    with run_lock(root):
        latest = history(root)
        path = unit_path(root, unit)
        read = {name: read_utf8(source) for name, source in sources.items()}
        fingerprints = {name: sha(data) for name, (data, _) in read.items()}
        identity = {"files": fingerprints, "label": label, "writer": writer, "reviewer": reviewer}
        if continuity is not None:
            sidecar = json_bytes(continuity)
            identity["continuity_sha256"] = sha(sidecar)
        if present(path):
            _, old_text = read_utf8(path / RECEIPT)
            old = json.loads(old_text)
            if all(value == old.get(key) for key, value in identity.items()):
                return delivery_result(path, old, "already_received")
        current_hash = latest[2] if latest else None
        if continuity is not None:
            expected = continuity["previous"]["receipt_sha256"]
            if expected != current_hash:
                raise DeliveryChanged(expected, current_hash)
            if fingerprints != continuity["files"]:
                raise StudioError("接续校验后归档文件已变化，请重新核对。")
        if present(path):
            raise StudioError(f"单元 {unit} 已有不同接回记录。原件保留，请另选候选序列目录。")
        last_number = latest[1]["unit"] if latest else 0
        if unit != last_number + 1:
            raise StudioError(f"下一个交接单元应为 {last_number + 1}。")

        task_body, input_records, input_changes = checked_evidence(read["input.md"][1], "writer_input")
        import book_scope
        if book_scope.managed(root) or book_scope.managed(pack):
            book_scope.check(book_scope.task_id(task_body), series=root,
                             outputs=sources.values(), sources=input_records)
        _, input_receipt = decode_receipt(read["input.md"][1].replace("\r\n", "\n").replace("\r", "\n"))
        expected_continuity = continuity["previous"] if continuity is not None else None
        if input_receipt.get("continuity") != expected_continuity:
            raise StudioError("该委托需要对应的接续校验，请使用 unit_continuity.py receive。")
        if not {"task", "method"}.issubset({record.get("role") for record in input_records if record.get("whole_file")}):
            raise StudioError("写作输入应含 task_inputs 组装的完整任务及方法。")
        if latest:
            previous, old, _ = latest
            require_source(input_records, "prior", previous / "candidate.md", old["files"]["candidate.md"], whole=False)
            require_source(input_records, "facts", previous / "handoff.json", old["files"]["handoff.json"])

        review_body, review_records, review_changes = checked_evidence(read["review.md"][1], "review_evidence")
        if not review_body.strip():
            raise StudioError("独立审读须保留实际意见。")
        if review_needs_revision(review_body):
            raise StudioError("审读仍要求修订，请用修后正文和实际复核再接回。")
        require_source(review_records, "prose", sources["candidate.md"].resolve(), fingerprints["candidate.md"])
        require_source(review_records, "task", sources["input.md"].resolve(), fingerprints["input.md"])
        read_handoff(read["handoff.json"][1])

        receipt = {
            "schema": 1,
            "unit": unit,
            **identity,
            "previous_receipt_sha256": latest[2] if latest else None,
            "author_acceptance": "pending",
            "review_identity": "source_version_and_declared_roles",
            "outside_selection": [*input_changes, *review_changes],
        }
        # All materials become visible together after validation. Temporary directories are not units.
        with tempfile.TemporaryDirectory(dir=root, prefix=".receiving-") as temporary:
            staging = Path(temporary)
            for name, (data, _) in read.items():
                write_atomic(staging / name, data)
            if continuity is not None:
                write_atomic(staging / CONTINUITY_FILE, sidecar)
            write_atomic(staging / RECEIPT, json_bytes(receipt))
            staging.rename(path)
        return delivery_result(path, receipt, "received")


def resume(root, *, continuity=False):
    root = Path(root).resolve()
    validate_destination(root)
    latest = history(root) if root.exists() else None
    if latest is None:
        return {"status": "empty", "next_unit": 1}
    result = delivery_result(*latest[:2], "resumed")
    if continuity:
        path, receipt, fingerprint = latest
        result["receipt_sha256"] = fingerprint
        result["candidate_sha256"] = receipt["files"]["candidate.md"]
        result["handoff_sha256"] = receipt["files"]["handoff.json"]
        if "continuity_sha256" in receipt:
            result["continuity"] = read_continuity(path, receipt)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    receiving = commands.add_parser("receive", help="接回一个已有独立审读的候选单元")
    receiving.add_argument("root", type=Path, help="只用于这一条独立候选序列的目录")
    receiving.add_argument("unit", type=int, help="本次序列的接回顺序，从 1 起，与章节号无关")
    receiving.add_argument("--label", help="实际章段或交付单元名")
    for name in ("input", "prose", "review", "handoff"):
        receiving.add_argument(f"--{name}", required=True, type=Path)
    receiving.add_argument("--writer", required=True, help="实际执笔者")
    receiving.add_argument("--reviewer", required=True, help="实际独立审读者")
    restoring = commands.add_parser("resume", help="核对已接回序列并定位最新候选及交接状态")
    restoring.add_argument("root", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "receive":
            result = receive(args.root, args.unit, args.input, args.prose, args.review, args.handoff,
                             args.writer, args.reviewer, args.label)
        else:
            result = resume(args.root)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        result = {"status": "error", "message": str(exc)}
    print(json.dumps(result, ensure_ascii=not sys.stdout.encoding or sys.stdout.encoding.lower() != "utf-8"))
    return 2 if result["status"] == "error" else 0


if __name__ == "__main__":
    sys.exit(main())
