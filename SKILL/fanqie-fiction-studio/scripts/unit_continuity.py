"""Prepare and check the outstanding promises in a candidate handoff."""

import argparse
import json
from pathlib import Path
import re
import sys

from studio_run import StudioError, read_utf8, write_atomic
import task_inputs
import unit_delivery


CHECK = "check.json"
HANDOFF = "handoff.checked.json"


class Conflict(StudioError):
    def __init__(self, code, message, items=(), **evidence):
        super().__init__(message)
        self.issue = {"code": code, "message": message, "items": list(items), **evidence}


def normalized(text):
    return text.replace("\r\n", "\n").replace("\r", "\n")


def payoff_id(text):
    return "P-" + task_inputs.sha(text.strip().encode("utf-8"))[:16]


def origin(stamp):
    unit = stamp["unit"]
    return {"unit": unit, "label": stamp["label"], "handoff": f"unit-{unit:04d}/handoff.json",
            "handoff_sha256": stamp["handoff_sha256"]}


def payoff(text, source):
    return {"id": payoff_id(text), "text": text, "origin": source}


def delivery_details(restored):
    stamp = {key: restored[key] for key in ("unit", "label", "receipt_sha256", "handoff_sha256")}
    pending_text = restored["handoff"]["pending_payoffs"]
    if "continuity" in restored:
        pending = restored["continuity"]["pending"]
        if [item["text"] for item in pending] != pending_text:
            raise StudioError("待兑现元数据与已归档的交接不一致。")
    else:
        pending = [payoff(text, origin(stamp)) for text in pending_text]
    ids = [item["id"] for item in pending]
    if len(set(ids)) != len(ids) or ids != [payoff_id(text) for text in pending_text]:
        raise StudioError("已归档的待兑现标识不一致。")
    return stamp, pending


def current_delivery(root):
    restored = unit_delivery.resume(root, continuity=True)
    if restored["status"] == "empty":
        raise Conflict("archive_empty", "接续前需要一份已接回的候选归档。")
    stamp, pending = delivery_details(restored)
    return restored, stamp, pending


def resume(args):
    restored = unit_delivery.resume(args.archive, continuity=True)
    if restored["status"] == "resumed":
        _, restored["pending"] = delivery_details(restored)
    return restored


def outside_archived_unit(path, root):
    path, root = path.resolve(), root.resolve()
    if path.is_relative_to(root):
        relative = path.relative_to(root).parts
        if relative and unit_delivery.UNIT_NAME.fullmatch(relative[0]):
            raise StudioError("请把新产物写到已归档单元之外。")
    return path


def prepare(args):
    restored, stamp, pending = current_delivery(args.archive)
    output = outside_archived_unit(args.output, args.archive)
    bundle = task_inputs.build(argparse.Namespace(
        task=args.task, skill=args.skill, input=restored["next_input"] + args.input,
        ledger=args.ledger, lesson=args.lesson, material=[], output=output,
    ), handoff_view={"path": restored["handoff_path"], "previous": stamp, "pending": pending})
    return {"status": "prepared", "unit": restored["next_unit"], "previous": stamp, "pending": pending,
            "packet": output.name, "source_count": bundle["source_count"], "selected_lessons": args.lesson}


def read_dispositions(text, prior_by_id):
    if text is None:
        return {}
    data = json.loads(text)
    if not isinstance(data, dict) or not isinstance(data.get("dispositions"), list):
        raise Conflict("invalid_dispositions", "处置文件须提供 dispositions 列表。")
    decisions = {}
    for entry in data["dispositions"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            raise Conflict("invalid_disposition", "每项处置须注明旧承诺的 id。")
        item = entry["id"]
        if item not in prior_by_id or item in decisions:
            raise Conflict("invalid_payoff_id", "处置标识未知或重复。", [item])
        if entry.get("status") not in ("fulfilled", "withdrawn"):
            raise Conflict("invalid_disposition", "处置状态须为 fulfilled 或 withdrawn。", [item])
        decisions[item] = entry
    return decisions


def excerpt(path, text, lines, item, code):
    body = normalized(text).splitlines(keepends=True)
    if (not isinstance(lines, list) or len(lines) != 2 or any(type(n) is not int for n in lines)
            or not 1 <= lines[0] <= lines[1] <= len(body)):
        raise Conflict(code, "请指定证据文件中有效的正文行段。", [item], file=path.name, lines=lines)
    selected = "".join(body[lines[0] - 1:lines[1]]).rstrip("\n")
    if not selected.strip():
        raise Conflict(code, "所引行段没有正文。", [item], file=path.name, lines=lines)
    return {"file": path.name, "lines": lines, "text": selected,
            "selected_sha256": task_inputs.sha(selected.encode("utf-8"))}


def require_reason(proof, item, status, code):
    prefix = f"{item} {status} "
    lines = [line.strip().removeprefix("- ") for line in proof["text"].splitlines()]
    if not any(line.startswith(prefix) and line[len(prefix):].strip() for line in lines):
        raise Conflict(code, "所引行段须明确写出该标识、处置状态和理由。", [item],
                       file=proof["file"], lines=proof["lines"])


def draft_and_author_evidence(decisions, paths, texts):
    verified = {}
    for item, entry in decisions.items():
        status = entry["status"]
        if status == "fulfilled":
            passage = entry.get("passage")
            if not isinstance(passage, dict) or not isinstance(passage.get("quote"), str):
                raise Conflict("draft_evidence_required", "兑现需要当前稿件的行段和引文。", [item], file=paths["prose"].name)
            proof = excerpt(paths["prose"], texts["prose"], passage.get("lines"), item, "draft_evidence_required")
            if normalized(passage["quote"]).rstrip("\n") != proof["text"]:
                raise Conflict("draft_passage_changed", "所引文字与当前稿件的行段不符。", [item],
                               file=proof["file"], lines=proof["lines"])
            verified[item] = {"passage": proof}
        else:
            if "author" not in paths:
                raise Conflict("author_decision_required", "撤销承诺需要作者的明确决定。", [item])
            proof = excerpt(paths["author"], texts["author"], entry.get("author_lines"),
                            item, "author_decision_required")
            require_reason(proof, item, status, "author_decision_required")
            verified[item] = {"author_decision": proof}
    return verified


def review_evidence(paths, texts, hashes, decisions):
    try:
        body, records, _ = unit_delivery.checked_evidence(texts["review"], "review_evidence")
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise Conflict("review_evidence_stale", str(error), decisions, file=paths["review"].name) from error
    if not body.strip() or unit_delivery.review_needs_revision(body):
        raise Conflict("review_not_ready", "须保留实际审读意见并解决需修订的问题。", decisions)
    for key, role, code in (("prose", "prose", "review_manuscript_mismatch"),
                            ("input", "task", "review_input_mismatch"),
                            ("dispositions", "facts", "review_dispositions_unbound"),
                            ("author", "authority", "author_decision_unbound")):
        if key not in paths:
            continue
        affected = [item for item, entry in decisions.items() if key != "author" or entry["status"] == "withdrawn"]
        if key == "author" and not affected:
            continue
        try:
            unit_delivery.require_source(records, role, paths[key], hashes[key])
        except StudioError as error:
            raise Conflict(code, str(error), affected, file=paths[key].name) from error
    return body


def merge_handoff(raw, previous, decisions):
    pending, omissions, added = [], [], []
    incoming = {text.strip() for text in raw["pending_payoffs"]}
    happened = {text.strip() for text in raw["happened"]}
    authors = {text.strip() for text in raw["author_decisions"]}
    seen = set()
    for entry in previous:
        item, text = entry["id"], entry["text"].strip()
        status = decisions.get(item, {}).get("status")
        if text in happened and status != "fulfilled":
            raise Conflict("unproved_happened", "旧待兑现项进入已发生，却没有本稿兑现和审读依据。", [item])
        if text in authors and status != "withdrawn":
            raise Conflict("unproved_author_decision", "旧待兑现项进入作者决定，却没有作者的撤销记录。", [item])
        if status is None:
            pending.append(entry)
            if text not in incoming:
                omissions.append(entry)
        seen.add(text)
    for text in raw["pending_payoffs"]:
        if text.strip() not in seen:
            added.append(text)
            seen.add(text.strip())
    fixed = {**raw, "pending_payoffs": [item["text"] for item in pending] + added}
    encoded = unit_delivery.json_bytes(fixed)
    unit_delivery.read_handoff(encoded.decode("utf-8"))
    return pending, omissions, added, encoded


def verify(args, report):
    restored, stamp, previous = current_delivery(args.archive)
    report["previous"] = stamp
    paths = {name: value.resolve() for name in ("input", "prose", "review", "handoff", "dispositions", "author")
             if (value := getattr(args, name)) is not None}
    read = {name: read_utf8(path) for name, path in paths.items()}
    texts = {name: content for name, (_, content) in read.items()}
    hashes = {name: task_inputs.sha(raw) for name, (raw, _) in read.items()}
    report["sources"] = {name: {"file": paths[name].name, "sha256": digest} for name, digest in hashes.items()}
    _, header = task_inputs.decode_receipt(normalized(texts["input"]))
    expected = header.get("continuity")
    if expected is None:
        raise Conflict("continuity_input_required", "请先从有效归档 prepare 接续委托。")
    if expected != stamp:
        raise Conflict("latest_delivery_changed", "准备后最新交付已变化，请重新组包。",
                       prepared=expected, current=stamp)

    _, inputs, _ = unit_delivery.checked_evidence(texts["input"], "writer_input")
    unit_delivery.require_source(inputs, "prior", Path(restored["candidate"]), restored["candidate_sha256"],
                                 whole=False)
    unit_delivery.require_source(inputs, "facts", Path(restored["handoff_path"]), stamp["handoff_sha256"])
    raw = unit_delivery.handoff_fields(texts["handoff"])
    prior_by_id = {item["id"]: item for item in previous}
    decisions = read_dispositions(texts.get("dispositions"), prior_by_id)
    proofs = draft_and_author_evidence(decisions, paths, texts)
    review_body = review_evidence(paths, texts, hashes, decisions)
    updates = []
    for item, entry in decisions.items():
        status = entry["status"]
        proof = excerpt(paths["review"], review_body, entry.get("review_lines"), item, "review_reason_required")
        require_reason(proof, item, status, "review_reason_required")
        updates.append({**prior_by_id[item], "status": status, **proofs[item], "review": proof})
    pending, omissions, added, fixed = merge_handoff(raw, previous, decisions)
    unit = restored["next_unit"]
    label = args.label if args.label is not None else f"交接单元 {unit}"
    label = label.strip()
    if not label:
        raise StudioError("交接单元名称不能只含空格。")
    fixed_hash = task_inputs.sha(fixed)
    pending += [payoff(text, origin({"unit": unit, "label": label, "handoff_sha256": fixed_hash})) for text in added]
    if len({item["id"] for item in pending}) != len(pending):
        raise StudioError("待兑现标识冲突，请检查交接原文。")
    files = dict(zip(unit_delivery.FILES, (hashes["input"], hashes["prose"], hashes["review"], fixed_hash)))
    sidecar = {"schema": 1, "previous": stamp, "unit": unit, "files": files,
               "evidence_sources": report["sources"],
               "original_handoff_sha256": hashes["handoff"], "pending": pending,
               "omissions": omissions, "dispositions": updates}
    report.update(unit=unit, label=label, pending=pending, omissions=omissions, dispositions=updates,
                  corrected_handoff={"file": HANDOFF, "sha256": fixed_hash})
    return fixed, sidecar


def check_and_receive(args):
    out = outside_archived_unit(args.output, args.archive)
    out.mkdir(parents=True)
    report = {"status": "checked", "report": CHECK}
    try:
        fixed, sidecar = verify(args, report)
        corrected = out / HANDOFF
        write_atomic(corrected, fixed)
        if args.command == "receive":
            result = unit_delivery.receive(args.archive, report["unit"], args.input, args.prose, args.review,
                                           corrected, args.writer, args.reviewer, report["label"],
                                           continuity=sidecar)
            report.update(status=result["status"], author_acceptance=result["author_acceptance"])
    except unit_delivery.DeliveryChanged as error:
        report.update(status="error", issue=Conflict("latest_delivery_changed", str(error),
                                                     expected=error.expected, actual=error.actual).issue)
    except Conflict as error:
        report.update(status="error", issue=error.issue)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        report.update(status="error", issue={"code": "invalid_submission", "message": str(error), "items": []})
    write_atomic(out / CHECK, unit_delivery.json_bytes(report))
    return report


def lesson(args):
    check = args.check / CHECK
    checked_bytes, text = read_utf8(check)
    report = json.loads(text)
    if report.get("status") not in {"checked", "received", "already_received"}:
        raise StudioError("经验须来自一次实际补回漏项的有效检查。")
    candidates = [item for item in report["omissions"] if args.payoff is None or args.payoff == item["id"]]
    if len(candidates) != 1:
        raise StudioError("请用 --payoff 选一项实际补回的承诺。")
    item, = candidates
    corrected_bytes, corrected_text = read_utf8(args.check / HANDOFF)
    corrected = unit_delivery.read_handoff(corrected_text)
    if (task_inputs.sha(corrected_bytes) != report["corrected_handoff"]["sha256"]
            or item["text"] not in corrected["pending_payoffs"]):
        raise StudioError("回执与补正后的交接不一致。")
    existing = args.base_ledger.read_text(encoding="utf-8-sig").rstrip() if args.base_ledger else "# 接续候选经验"
    if not re.fullmatch(r"LL-\d{3}", args.lesson_id) or re.search(rf"^## {args.lesson_id}\b", existing, re.MULTILINE):
        raise StudioError("请指定新的 LL-xxx 经验标识。")
    draft = report["sources"]["prose"]
    stored = item["origin"]
    note = (
        f"\n\n## {args.lesson_id} 跨章交接漏项后的逐条核对\n\n"
        f"状态为候选。单元 {report['unit']}（{report['label']}）的回稿漏掉了承诺 `{item['id']}`。\n\n"
        f"原项来自单元 {stored['unit']}（{stored['label']}）的 `{stored['handoff']}`，"
        f"交接 SHA-256 为 `{stored['handoff_sha256']}`。当轮稿件为 `{draft['file']}`，"
        f"SHA-256 为 `{draft['sha256']}`。\n\n"
        f"接续检查从已核对的清单补回原项到 `{HANDOFF}`。"
        f"本次记录为 `{args.check.resolve().name}/{CHECK}`，SHA-256 为 `{task_inputs.sha(checked_bytes)}`。\n\n"
        "在接续同一故事且旧承诺尚无当前稿与审读依据结清时，逐项复核并保留原文。"
        "负责人可在新委托中明确选用这条经验。\n"
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(args.output, (existing + note).encode("utf-8"))
    return {"status": "lesson_candidate", "lesson": args.lesson_id, "payoff": item["id"], "ledger": args.output.name}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    building = commands.add_parser("prepare", help="从最新已核对的归档组装一次接续委托")
    building.add_argument("archive", type=Path)
    building.add_argument("--task", required=True, type=Path)
    building.add_argument("--output", required=True, type=Path)
    building.add_argument("--skill", type=Path, default=Path(__file__).resolve().parents[1] / "SKILL.md")
    building.add_argument("--input", action="append", default=[])
    building.add_argument("--lesson", action="append", default=[])
    building.add_argument("--ledger", type=Path, default=Path(__file__).resolve().parents[3] / "REVIEW" / "LEDGER.md")
    building.set_defaults(handler=prepare)
    for name, help_text in (("check", "核对回稿并写出待归档的交接副本"),
                            ("receive", "重新核对后用原入口接回候选")):
        receiving = commands.add_parser(name, help=help_text)
        receiving.add_argument("archive", type=Path)
        for field in ("input", "prose", "review", "handoff", "output"):
            receiving.add_argument(f"--{field}", required=True, type=Path)
        receiving.add_argument("--dispositions", type=Path)
        receiving.add_argument("--author", type=Path)
        receiving.add_argument("--label")
        if name == "receive":
            receiving.add_argument("--writer", required=True)
            receiving.add_argument("--reviewer", required=True)
        receiving.set_defaults(handler=check_and_receive)
    restoring = commands.add_parser("resume", help="核对归档并显示待兑现标识和出处")
    restoring.add_argument("archive", type=Path)
    restoring.set_defaults(handler=resume)
    feedback = commands.add_parser("lesson", help="从一次可核对的漏项生成候选经验")
    feedback.add_argument("check", type=Path)
    feedback.add_argument("--output", required=True, type=Path)
    feedback.add_argument("--lesson-id", required=True)
    feedback.add_argument("--payoff")
    feedback.add_argument("--base-ledger", type=Path)
    feedback.set_defaults(handler=lesson)
    args = parser.parse_args()
    try:
        result = args.handler(args)
    except Conflict as error:
        result = {"status": "error", "issue": error.issue}
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        result = {"status": "error", "message": str(error)}
    print(json.dumps(result, ensure_ascii=not sys.stdout.encoding or sys.stdout.encoding.lower() != "utf-8", indent=2))
    return 2 if result["status"] == "error" else 0


if __name__ == "__main__":
    sys.exit(main())
