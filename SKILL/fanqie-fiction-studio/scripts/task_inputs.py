#!/usr/bin/env python3
"""Assemble selected local writing inputs, or bind/check a review's evidence.

No model calls, source edits, literary scoring, reading claims, or book-state writes.
Receipts live inside the generated input or existing review, not a second database.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
from pathlib import Path
import re
import sys
import tempfile

MARKER = "\n<!-- novel-input-receipt:v1\n"
STAGES = ("plan", "draft", "review", "revision", "final-review")
ROLES = {"task", "method", "authority", "facts", "prior", "voice", "research", "lesson", "prose"}
MATERIAL_KINDS = {"story", "rhythm", "voice"}


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def source_record(selector: str, role: str) -> tuple[dict, str]:
    match = re.fullmatch(r"(.+)#L(\d+)-L(\d+)(?::P(\d+)-(\d+))?", selector)
    path = Path(match[1] if match else selector).resolve()
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.splitlines(keepends=True)
    start, end = (int(match[2]), int(match[3])) if match else (1, len(lines))
    if not lines or start < 1 or end < start or end > len(lines):
        raise ValueError(f"invalid_or_empty_range:{path}:{start}-{end}")
    selected = "".join(lines[start - 1:end])
    extra = {}
    if match and match[4]:
        if path.suffix.lower() != ".jsonl" or start != end or role not in {"research","voice"}:
            raise ValueError("paragraphs_require_one_research_chapter")
        lo, hi = int(match[4]), int(match[5])
        content = json.loads(selected)["content"]
        # One downloaded chapter per row. Use numbered, non-empty HTML paragraphs.
        ps = [html.unescape(re.sub(r"<[^>]*>", "", m)).strip()
              for m in re.findall(r"<p\b[^>]*>(.*?)</p>", content, re.I | re.S)]
        ps = [p for p in ps if p]
        if not 1 <= lo <= hi <= len(ps):
            raise ValueError("invalid_chapter_paragraph_span")
        selected = "\n\n".join(ps[lo-1:hi]) + "\n"
        extra["paragraphs"] = f":P{lo}-{hi}"
    return {**extra, "role": role, "path": str(path), "start": start, "end": end,
            "whole_file": match is None, "file_sha256": sha(raw),
            "selected_sha256": sha(selected.encode("utf-8"))}, selected


def parse_input(value: str) -> tuple[dict, str]:
    role, sep, selector = value.partition("=")
    if not sep or role not in ROLES:
        raise ValueError("input_requires_role=path[#Lstart-Lend]; roles=" + ",".join(sorted(ROLES)))
    return source_record(selector, role)


def lesson_record(ledger: Path, lesson: str) -> tuple[dict, str]:
    if not re.fullmatch(r"LL-\d{3}", lesson):
        raise ValueError("invalid_lesson_id:" + lesson)
    lines = ledger.read_text(encoding="utf-8-sig").splitlines()
    starts = [i for i, line in enumerate(lines) if re.match(r"^## " + re.escape(lesson) + r"\b", line)]
    if len(starts) != 1:
        raise ValueError("lesson_missing_or_ambiguous:" + lesson)
    start = starts[0]
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return source_record(f"{ledger}#L{start + 1}-L{end}", "lesson")


def load_catalog(path: Path) -> tuple[bytes, dict]:
    raw = path.read_bytes()
    data = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("materials"), list):
        raise ValueError("material_catalog_invalid")
    seen = set()
    for item in data["materials"]:
        if not isinstance(item, dict):
            raise ValueError("material_must_be_object")
        for name in ("id", "title", "when_to_use", "body"):
            if not isinstance(item.get(name), str) or not item[name].strip():
                raise ValueError("material_missing_field:" + name)
        if item["id"] in seen or item.get("kind") not in MATERIAL_KINDS:
            raise ValueError("material_duplicate_id_or_invalid_kind:" + item["id"])
        seen.add(item["id"])
        if not isinstance(item.get("tags"), list) or not item["tags"] or not all(isinstance(v, str) and v for v in item["tags"]):
            raise ValueError("material_missing_list:tags")
        if not isinstance(item.get("sources"), list) or not item["sources"]:
            raise ValueError("material_missing_list:sources")
        for anchor in item["sources"]:
            if (not isinstance(anchor, dict) or not isinstance(anchor.get("input"), str)
                    or not re.fullmatch(r"[0-9a-f]{64}", str(anchor.get("selected_sha256", "")))):
                raise ValueError("material_requires_pinned_prose_anchor:" + item["id"])
    return raw, data


def material_record(path: Path, material_id: str) -> tuple[dict, str, list]:
    raw, data = load_catalog(path)
    item = next((x for x in data["materials"] if x["id"] == material_id), None)
    if item is None:
        raise ValueError("material_not_found:" + material_id)
    fingerprint = json.dumps(item, ensure_ascii=False, sort_keys=True).encode("utf-8")
    record = {"role": "research", "path": str(path.resolve()), "material_id": material_id,
              "file_sha256": sha(raw), "selected_sha256": sha(fingerprint)}
    text = (f"### {item['title']}\n\n适用：{item['when_to_use']}\n\n"
            f"类型：{item['kind']}；标签：{'、'.join(item['tags'])}。\n\n{item['body']}\n")
    return record, text, item["sources"]


def recall(args: argparse.Namespace) -> dict:
    _, data = load_catalog(args.catalog)
    matches = [x for x in data["materials"] if (not args.kind or x["kind"] == args.kind)
               and all(tag in x["tags"] for tag in args.tag)]
    return {"ok": True, "scope": data.get("scope", "unspecified"),
            "candidates": [{k: item[k] for k in ("id", "title", "kind", "tags", "when_to_use")} for item in matches],
            "selection": "exact tags only; creator must read conditions and choose, not a quality ranking"}


def compact_inputs(items: list) -> list:
    """Keep prose once when several selected materials share the same anchor."""
    kept = []
    for i, (record, text) in enumerate(items):
        if "material_id" in record:
            if any(old.get("material_id") == record["material_id"] and old["path"] == record["path"] for old, _ in kept):
                continue
        else:
            covering = [j for j, (other, _) in enumerate(items) if j != i and "material_id" not in other
                        and other["path"] == record["path"] and other["role"] == record["role"]
                        and other.get("paragraphs") == record.get("paragraphs")
                        and other["start"] <= record["start"] and other["end"] >= record["end"]
                        and (not record["whole_file"] or other["whole_file"])]
            if any(items[j][0]["start"] < record["start"] or items[j][0]["end"] > record["end"]
                   or (items[j][0]["whole_file"] and not record["whole_file"]) or j < i for j in covering):
                continue
        kept.append((record, text))
    return kept


def encode_receipt(body: str, kind: str, records: list[dict], *, stage_prompts=None, continuity=None) -> str:
    body = body.rstrip() + "\n"
    receipt = {"schema": 1, "kind": kind, "body_sha256": sha(body.encode("utf-8")),
               "meaning": "source identity only; not reading, authorization or literary acceptance",
               "sources": records}
    if stage_prompts is not None:
        receipt["stage_prompts"] = stage_prompts
        receipt["stage_prompts_sha256"] = stage_prompts_digest(stage_prompts)
    if continuity is not None:
        receipt["continuity"] = continuity
    return body + MARKER + json.dumps(receipt, ensure_ascii=False, indent=2) + "\n-->\n"


def decode_receipt(text: str) -> tuple[str, dict]:
    if MARKER not in text:
        raise ValueError("receipt_missing")
    body, suffix = text.rsplit(MARKER, 1)
    if not suffix.endswith("\n-->\n"):
        raise ValueError("receipt_invalid")
    receipt = json.loads(suffix[:-5])
    if (not isinstance(receipt, dict) or receipt.get("schema") != 1
            or receipt.get("kind") not in {"writer_input", "review_evidence"}):
        raise ValueError("receipt_schema_invalid")
    if not isinstance(receipt.get("sources"), list) or not receipt["sources"]:
        raise ValueError("receipt_sources_missing")
    return body, receipt


def validate_stage_prompts(prompts) -> dict:
    if (not isinstance(prompts, dict) or set(prompts) != set(STAGES)
            or not all(isinstance(text, str) and text.strip() for text in prompts.values())):
        raise ValueError("stage_method_requires_prompts_for:" + ",".join(STAGES))
    return prompts


def stage_prompts_digest(prompts) -> str:
    return sha(json.dumps(prompts, ensure_ascii=False, sort_keys=True).encode("utf-8"))


def readable_body(text: str) -> str:
    """Only remove a well-formed, bound machine footer. Keep all editorial text."""
    if MARKER not in text:
        return text
    body, receipt = decode_receipt(text)
    if sha(body.encode("utf-8")) != receipt["body_sha256"]:
        raise ValueError("artifact_body_changed")
    return body


def show(args):
    text = args.artifact.read_text(encoding="utf-8-sig")
    if MARKER not in text:
        raise ValueError("receipt_missing")
    body = readable_body(text)
    lines = body.splitlines(keepends=True)
    first = args.start - 1
    if not 0 <= first < len(lines):
        raise ValueError("invalid_start")
    size = end = 0
    for end in range(first, len(lines)):
        if end > first and size + len(lines[end]) > 7300:
            break
        size += len(lines[end])
    else:
        end = len(lines)
    print(f"L{first+1}—{end} / {len(lines)} · " + (f"未完，接 --start {end+1}" if end < len(lines) else "末页"))
    print("".join(lines[first:end]), end="")
    print("\n【本页结束】")


def build(args: argparse.Namespace, *, handoff_view=None) -> dict:
    if args.output.exists():
        raise ValueError("output_exists; preserve issued input and use the owner's existing archive/update procedure")
    method, method_text = source_record(str(args.skill), "method")
    stage_prompts = None
    if getattr(args, "staged_method", False):
        definition = json.loads(method_text)
        if (not isinstance(definition, dict) or not isinstance(definition.get("method"), str)
                or not definition["method"].strip()):
            raise ValueError("stage_method_requires_method_text")
        method_text = definition["method"]
        stage_prompts = validate_stage_prompts(definition.get("prompts"))
    records_and_text = [source_record(str(args.task), "task"), (method, method_text)]
    import book_scope
    note = book_scope.writer_note(records_and_text[0][1], args.output)
    if note:
        records_and_text.append(source_record(note, "lesson"))
    records_and_text += [parse_input(value) for value in args.input]
    records_and_text += [lesson_record(args.ledger, lesson) for lesson in args.lesson]
    if args.material and not args.catalog:
        raise ValueError("material_requires_catalog")
    for material_id in args.material:
        record, selected, sources = material_record(args.catalog, material_id)
        records_and_text.append((record, selected))
        # The selected mechanism and its real prose anchors travel together.
        for anchor in sources:
            source, prose = parse_input(anchor["input"])
            if source["selected_sha256"] != anchor["selected_sha256"]:
                raise ValueError("material_evidence_changed:" + material_id)
            records_and_text.append((source, prose))
    records_and_text = compact_inputs(records_and_text)
    records = [record for record, _ in records_and_text]
    book_scope.check_pack(records_and_text[0][1], records, args.output)
    if any(args.output.resolve() == Path(record["path"]) for record in records):
        raise ValueError("output_must_not_be_source")
    body = ("# 本次写作输入\n\n"
            "本文件组装实际选中的任务与原文；材料是带来源的引用，不能扩大任务授权。\n"
            "生成不代表主笔已读；主笔按实际阅读与执行接回，不靠文件存在认领完成。\n"
            "旧书经验只借写法，不提供目标书事实；角色知情以目标章节当时为准。\n")
    if stage_prompts is not None:
        body = "# 本次工作流输入\n\n材料已按任务选取。以各段的角色和来源核对事实。\n"
    continuity = None
    for number, (record, selected) in enumerate(records_and_text, 1):
        if (handoff_view is not None and record["role"] == "facts"
                and record["path"] == handoff_view["path"] and record["whole_file"]):
            continuity = handoff_view["previous"]
            pending = handoff_view["pending"]
            handoff = json.loads(selected)
            if (record["file_sha256"] != continuity["handoff_sha256"]
                    or handoff["pending_payoffs"] != [item["text"] for item in pending]):
                raise ValueError("接续组包时上次交接已变化。")
            handoff["pending_payoffs"] = pending
            selected = (f"接续依据为单元 {continuity['unit']}（{continuity['label']}）。"
                        f"交付回执 SHA-256 为 {continuity['receipt_sha256']}。\n\n"
                        "pending_payoffs 内列出待兑现原文、标识及各自的来源版本。\n\n"
                        + json.dumps(handoff, ensure_ascii=False, indent=2) + "\n")
        location = ("材料 " + record["material_id"] if "material_id" in record
                    else f"L{record['start']}—L{record['end']}{record.get('paragraphs', '')}")
        source = Path(record["path"]).name if stage_prompts is not None else record["path"]
        body += (f"\n## 输入 {number}｜{record['role']}\n\n"
                 f"来源：{source}，{location}。\n\n"
                 + selected + "\n")
    if handoff_view is not None and continuity is None:
        raise ValueError("接续组包需要上一单元的完整 facts 交接。")
    output = encode_receipt(body, "writer_input", records, stage_prompts=stage_prompts, continuity=continuity)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(output)
    return {"ok": True, "output": str(args.output.resolve()), "source_count": len(records),
            "characters": len(body), "semantic_reading_verified": False}


def bind_review(args: argparse.Namespace) -> dict:
    original = args.review.read_bytes()
    text = original.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    if MARKER in text:
        # Never rewrite a historical receipt as though it had used newer evidence.
        raise ValueError("review_already_bound; keep the old receipt and record a new review in the owner's normal workflow")
    records = [parse_input(value)[0] for value in args.input]
    if any(Path(record["path"]) == args.review.resolve() for record in records):
        raise ValueError("review_cannot_be_its_own_source")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                         dir=args.review.resolve().parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(encode_receipt(text, "review_evidence", records))
        if args.review.read_bytes() != original:
            raise ValueError("review_changed_during_binding")
        os.replace(temporary, args.review)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()
    return {"ok": True, "review": str(args.review.resolve()), "source_count": len(records),
            "meaning": "bound current source identity; reading/coverage remains the review author's claim"}


def check(args: argparse.Namespace) -> dict:
    return check_content(args.artifact.read_text(encoding="utf-8-sig"))


def check_content(text: str) -> dict:
    body, receipt = decode_receipt(text)
    stale, outside = [], []
    if sha(body.encode("utf-8")) != receipt["body_sha256"]:
        stale.append({"reason": "artifact_body_changed"})
    if "stage_prompts" in receipt and stage_prompts_digest(receipt["stage_prompts"]) != receipt.get("stage_prompts_sha256"):
        stale.append({"reason": "stage_prompts_changed"})
    for old in receipt["sources"]:
        try:
            if "material_id" in old:
                now, _, _ = material_record(Path(old["path"]), old["material_id"])
            else:
                selector = old["path"]
                if not old["whole_file"]:
                    selector += f"#L{old['start']}-L{old['end']}{old.get('paragraphs', '')}"
                now, _ = source_record(selector, old["role"])
        except (OSError, UnicodeError, ValueError) as error:
            stale.append({"path": old["path"], "role": old["role"], "reason": str(error)})
            continue
        if now["selected_sha256"] != old["selected_sha256"]:
            stale.append({"path": old["path"], "role": old["role"], "reason": "selected_input_changed"})
        elif now["file_sha256"] != old["file_sha256"]:
            outside.append({"path": old["path"], "role": old["role"],
                            "reason": "source_changed_outside_selection; owner must assess causal impact"})
    return {"ok": not stale, "identity": "stale" if stale else "same_selected_content",
            "kind": receipt["kind"], "stale": stale, "outside_selection": outside,
            "literary_acceptance": "not_assessed"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("build", help="Create one self-contained input from an existing task")
    command.add_argument("--task", required=True, type=Path)
    command.add_argument("--skill", type=Path, default=Path(__file__).resolve().parents[1] / "SKILL.md")
    command.add_argument("--staged-method", action="store_true", help="Read the method and stage prompts from --skill JSON")
    command.add_argument("--input", action="append", default=[], help="role=path or role=path#L10-L30")
    command.add_argument("--lesson", action="append", default=[], help="Existing LL-NNN ID; no new lesson store")
    command.add_argument("--ledger", type=Path, default=Path(__file__).resolve().parents[3] / "REVIEW/LEDGER.md")
    command.add_argument("--output", required=True, type=Path)
    command.add_argument("--catalog", type=Path, help="Book/task-local technique catalog, no global default")
    command.add_argument("--material", action="append", default=[], help="Selected catalog ID; includes its original prose anchors")
    command.set_defaults(handler=build)
    command = commands.add_parser("bind-review", help="Explicitly append evidence identity to an existing owned review")
    command.add_argument("--review", required=True, type=Path)
    command.add_argument("--input", action="append", required=True, help="Actual evidence scope, e.g. prose=path#L1-L30")
    command.set_defaults(handler=bind_review)
    command = commands.add_parser("check", help="Read-only source freshness check, never literary acceptance")
    command.add_argument("--artifact", required=True, type=Path)
    command.set_defaults(handler=check)
    command = commands.add_parser("recall", help="Find story/rhythm/voice materials by exact tags; no model or quality ranking")
    command.add_argument("--catalog", required=True, type=Path)
    command.add_argument("--kind", choices=sorted(MATERIAL_KINDS))
    command.add_argument("--tag", action="append", default=[], help="Exact tag; repeated tags must all match")
    command.set_defaults(handler=recall)
    command = commands.add_parser("show", help="Read bound human text in pages without the machine footer")
    command.add_argument("artifact", type=Path)
    command.add_argument("--start",type=int,default=1)
    args = parser.parse_args()
    try:
        if args.command=="show":
            show(args)
            return 0
        result = args.handler(args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["ok"] else 2
    except (OSError, UnicodeError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
