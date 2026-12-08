"""Replay two real continuations of the synthetic writing case without a model."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

from writing_replay import HERE, TOOLS, replay as writing_replay


CONTINUITY = "unit_continuity.py"
DELIVERY = "unit_delivery.py"
INPUTS = "task_inputs.py"
WRITER = "合成执笔夹具"
REVIEWER = "合成独立审读夹具"


def invoke(script, *args, status=0):
    result = subprocess.run([sys.executable, "-B", "-X", "utf8", str(TOOLS / script), *map(str, args)],
                            capture_output=True, encoding="utf-8", timeout=30)
    if result.returncode != status:
        raise ValueError(f"{script} 退出码 {result.returncode}。{result.stdout}{result.stderr}")
    return json.loads(result.stdout)


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def bind(review, body, packet, draft, extra=()):
    review.write_text(body, encoding="utf-8")
    selections = [flag for source in (f"prose={draft}", f"task={packet}", *extra) for flag in ("--input", source)]
    return invoke(INPUTS, "bind-review", "--review", review, *selections)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def archive_files(archive):
    return {path.relative_to(archive).as_posix(): sha(path) for path in sorted(archive.glob("unit-*/*"))}


def submission(packet, draft, review, handoff, label, *, dispositions=None, author=None):
    flags = ["--input", packet, "--prose", draft, "--review", review, "--handoff", handoff, "--label", label]
    if dispositions is not None:
        flags += ["--dispositions", dispositions]
    if author is not None:
        flags += ["--author", author]
    return flags


def receive(archive, out, flags, *, rejected=None):
    result = invoke(CONTINUITY, "receive", archive, *flags, "--output", out,
                    "--writer", WRITER, "--reviewer", REVIEWER, status=2 if rejected else 0)
    if rejected and result["issue"]["code"] != rejected:
        raise ValueError(f"期望拒绝原因 {rejected}。实际为 {result['issue']}")
    return result


def replay(output):
    output.mkdir(parents=True)
    fixtures = output / "fixtures"
    shutil.copytree(HERE / "fixtures" / "continuity", fixtures)
    seed = output / "01-writing"
    writing_replay(seed)
    archive = seed / "03-archive"
    legacy = output / "02-legacy"
    shutil.copytree(archive, legacy)
    first = invoke(CONTINUITY, "resume", archive)
    initial_files = archive_files(archive)
    old = first["pending"][0]

    task2 = seed / "fixtures" / "task-2.md"
    draft2 = fixtures / "chapter-3.md"
    raw2 = fixtures / "handoff-2.json"
    sources_before = {path.name: sha(path) for path in (task2, draft2, raw2)}
    body2 = (fixtures / "review-2.md").read_text(encoding="utf-8")

    legacy_packet = output / "legacy-input.md"
    legacy_resume = invoke(DELIVERY, "resume", legacy)
    legacy_flags = [flag for role in legacy_resume["next_input"] for flag in ("--input", role)]
    invoke(INPUTS, "build", "--task", task2, *legacy_flags, "--output", legacy_packet)
    legacy_review = output / "legacy-review.md"
    bind(legacy_review, body2, legacy_packet, draft2)
    invoke(DELIVERY, "receive", legacy, 2, "--input", legacy_packet, "--prose", draft2,
           "--review", legacy_review, "--handoff", raw2, "--writer", WRITER, "--reviewer", REVIEWER,
           "--label", "第003章")
    legacy_after = invoke(DELIVERY, "resume", legacy)

    packet2 = output / "03-input-2.md"
    invoke(CONTINUITY, "prepare", archive, "--task", task2, "--output", packet2)
    review2 = output / "03-review-2.md"
    bind(review2, body2, packet2, draft2)
    flags2 = submission(packet2, draft2, review2, raw2, "第003章")
    out2 = output / "04-receive-2"
    second_report = receive(archive, out2, flags2)
    second = invoke(CONTINUITY, "resume", archive)

    ledger = output / "05-candidate-lessons.md"
    learned = invoke(CONTINUITY, "lesson", out2, "--lesson-id", "LL-003", "--output", ledger,
                     "--base-ledger", seed / "fixtures" / "feedback.md")
    packet3 = output / "06-input-3.md"
    prepared = invoke(CONTINUITY, "prepare", archive, "--task", fixtures / "task-3.md", "--output", packet3,
                      "--ledger", ledger, "--lesson", learned["lesson"])
    by_text = {item["text"]: item["id"] for item in second["pending"]}
    ids = {"missing_page": by_text["旧目录第七页的去向待核实。"],
           "spare_key": by_text["还需要把备用钥匙交还给档案员。"]}
    templates = {}
    for name in ("review-3.md", "author.md", "dispositions.json"):
        template = (fixtures / name).read_text(encoding="utf-8")
        for key, item in ids.items():
            template = template.replace("{" + key + "}", item)
        templates[name] = template
    dispositions = output / "06-dispositions.json"
    dispositions.write_text(templates["dispositions.json"], encoding="utf-8")
    author = output / "06-author.md"
    author.write_text(templates["author.md"], encoding="utf-8")
    draft3, raw3 = fixtures / "chapter-4.md", fixtures / "handoff-3.json"
    review3 = output / "06-review-3.md"
    body3 = templates["review-3.md"]
    proofs = [f"facts={dispositions}", f"authority={author}"]
    bind(review3, body3, packet3, draft3, proofs)
    flags3 = submission(packet3, draft3, review3, raw3, "第004章", dispositions=dispositions, author=author)

    negatives = output / "07-rejections"
    negatives.mkdir()
    before_negatives = archive_files(archive)
    old_draft = negatives / "older-chapter-4.md"
    old_draft.write_text("# 第004章 旧稿\n\n王老师答应下次再找第七页。\n", encoding="utf-8")
    wrong_review = negatives / "old-review.md"
    bind(wrong_review, body3, packet3, old_draft, proofs)
    wrong_flags = submission(packet3, draft3, wrong_review, raw3, "第004章",
                             dispositions=dispositions, author=author)
    wrong = receive(archive, negatives / "wrong-review", wrong_flags, rejected="review_manuscript_mismatch")

    changed_draft = negatives / "changed-chapter-4.md"
    shutil.copyfile(draft3, changed_draft)
    changed_review = negatives / "changed-review.md"
    bind(changed_review, body3, packet3, changed_draft, proofs)
    changed_draft.write_text(draft3.read_text(encoding="utf-8").replace("暂存", "拼好后留下"), encoding="utf-8")
    changed_flags = submission(packet3, changed_draft, changed_review, raw3, "第004章",
                               dispositions=dispositions, author=author)
    changed = receive(archive, negatives / "changed-passage", changed_flags, rejected="draft_passage_changed")

    no_author = submission(packet3, draft3, review3, raw3, "第004章", dispositions=dispositions)
    unauthorized = receive(archive, negatives / "no-author", no_author, rejected="author_decision_required")

    moved_handoff = negatives / "moved-handoff.json"
    moved = json.loads(raw3.read_text(encoding="utf-8"))
    moved["pending_payoffs"].remove(old["text"])
    moved["happened"].append(old["text"])
    write_json(moved_handoff, moved)
    moved_flags = submission(packet3, draft3, review3, moved_handoff, "第004章")
    unproved = receive(archive, negatives / "moved-to-happened", moved_flags, rejected="unproved_happened")
    if before_negatives != archive_files(archive):
        raise ValueError("负例修改了有效归档。")

    out3 = output / "08-receive-3"
    third_report = receive(archive, out3, flags3)
    third = invoke(CONTINUITY, "resume", archive)
    before_stale = archive_files(archive)
    stale = receive(archive, negatives / "stale-base", flags3, rejected="latest_delivery_changed")
    if before_stale != archive_files(archive):
        raise ValueError("过期委托修改了有效归档。")

    packet4 = output / "09-input-4.md"
    invoke(CONTINUITY, "prepare", archive, "--task", fixtures / "task-4.md", "--output", packet4)
    original_inputs_unchanged = sources_before == {path.name: sha(path) for path in (task2, draft2, raw2)}
    seed_files_unchanged = initial_files == {k: v for k, v in archive_files(archive).items()
                                            if k.startswith("unit-0001/")}

    def stage(result, restored, out):
        return {"status": result["status"], "restore": restored["status"], "unit": restored["unit"],
                "receipt_sha256": restored["receipt_sha256"], "author_acceptance": restored["author_acceptance"],
                "pending": restored["pending"], "check": (out / "check.json").relative_to(output).as_posix()}

    report = {
        "mode": "offline_fixture_replay", "model_calls": 0, "archive": archive.relative_to(output).as_posix(),
        "seed": {"unit": first["unit"], "receipt_sha256": first["receipt_sha256"], "pending": first["pending"]},
        "same_omission": {
            "item": old, "raw_handoff": raw2.relative_to(output).as_posix(), "raw_handoff_sha256": sha(raw2),
            "candidate_sha256": sha(draft2), "legacy_pending": legacy_after["handoff"]["pending_payoffs"],
            "checked_pending": second["handoff"]["pending_payoffs"],
            "original_inputs_unchanged": original_inputs_unchanged, "seed_files_unchanged": seed_files_unchanged,
        },
        "unit_2": stage(second_report, second, out2),
        "unit_3": stage(third_report, third, out3),
        "rejections": {key: result["issue"] for key, result in
                       (("wrong-review", wrong), ("changed-passage", changed), ("no-author", unauthorized),
                        ("moved-to-happened", unproved), ("stale-base", stale))},
        "lesson": {**learned, "source_check": (out2 / "check.json").relative_to(output).as_posix(),
                   "selected_in": packet3.name, "selected_lessons": prepared["selected_lessons"]},
        "next_input": packet4.name,
        "next_source_check": invoke(INPUTS, "check", "--artifact", packet4)["ok"],
    }
    write_json(output / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        report = replay(args.output.resolve())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(2, f"{error}\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
