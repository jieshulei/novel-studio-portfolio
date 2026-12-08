"""Replay one writing handoff with synthetic fixtures and the shared Studio tools."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys


HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent / "SKILL" / "fanqie-fiction-studio" / "scripts"
SELECTED_METHOD = "result-changes-choice"


def invoke(script, cwd, *args, structured=True):
    """Call the existing CLI using paths resolved inside the sample."""
    command = [sys.executable, "-B", "-X", "utf8", str(TOOLS / script), *map(str, args)]
    result = subprocess.run(command, cwd=cwd, capture_output=True, encoding="utf-8", check=False)
    if result.returncode:
        raise ValueError(f"{script}: {(result.stderr or result.stdout).strip()}")
    return json.loads(result.stdout) if structured else None


def replay(output):
    output.mkdir(parents=True)
    fixtures = output / "fixtures"
    shutil.copytree(HERE / "writing_case", fixtures)
    catalog = fixtures / "catalog.json"
    suggestions = invoke("task_inputs.py", fixtures, "recall", "--catalog", catalog,
                         "--kind", "story", "--tag", "回报后效")
    if SELECTED_METHOD not in {item["id"] for item in suggestions["candidates"]}:
        raise ValueError("找不到本例选定的研究材料。请核对目录和适用条件。")

    packet = output / "01-input.md"
    prepared = invoke("prepare_unit.py", fixtures, "--book", fixtures / "book",
                      "--task", fixtures / "task-1.md", "--catalog", catalog,
                      "--material", SELECTED_METHOD, "--output", packet)
    if not prepared["source_check"]["ok"]:
        raise ValueError("组包来源已变化。请用新的样例目录重跑。")

    draft = fixtures / "with-follow-up.md"
    blind = output / "02-compare"
    invoke("compare_drafts.py", fixtures, "prepare", "--task", packet, "--draft", draft,
           "--draft", fixtures / "without-follow-up.md", "--out", blind, structured=False)
    invoke("compare_drafts.py", fixtures, "verify", blind, structured=False)

    review = fixtures / "review.md"
    binding = invoke("task_inputs.py", fixtures, "bind-review", "--review", review,
                     "--input", f"prose={draft}", "--input", f"task={packet}")
    archive = output / "03-archive"
    received = invoke("unit_delivery.py", fixtures, "receive", archive, 1,
                      "--input", packet, "--prose", draft, "--review", review,
                      "--handoff", fixtures / "handoff.json", "--writer", "固定执笔夹具",
                      "--reviewer", "固定审读夹具", "--label", "小说单元回放")
    restored = invoke("unit_delivery.py", fixtures, "resume", archive)

    next_packet = output / "04-next-input.md"
    next_sources = [flag for source in restored["next_input"] for flag in ("--input", source)]
    invoke("task_inputs.py", fixtures, "build", "--task", fixtures / "task-2.md",
           *next_sources, "--ledger", fixtures / "feedback.md", "--lesson", "LL-001",
           "--output", next_packet)
    next_check = invoke("task_inputs.py", fixtures, "check", "--artifact", next_packet)

    result = {
        "mode": "offline_fixture_replay",
        "model_calls": 0,
        "first_input": packet.relative_to(output).as_posix(),
        "research_candidates": [item["id"] for item in suggestions["candidates"]],
        "research_selected": [item["material"] for item in prepared["selected"] if "material" in item],
        "blind_read_dir": (blind / "read").relative_to(output).as_posix(),
        "anonymous_drafts": len(list((blind / "read").glob("候选*.md"))),
        "review_sources": binding["source_count"],
        "archive_status": received["status"],
        "resume_status": restored["status"],
        "next_unit": restored["next_unit"],
        "author_acceptance": restored["author_acceptance"],
        "pending_payoffs": restored["handoff"]["pending_payoffs"],
        "next_input": next_packet.relative_to(output).as_posix(),
        "next_sources_ok": next_check["ok"],
    }
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    (output / "report.json").write_text(rendered, encoding="utf-8")
    return rendered


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="用于本次回放的新目录")
    args = parser.parse_args()
    try:
        print(replay(args.output.resolve()), end="")
    except FileExistsError:
        parser.exit(2, "请使用新的输出目录，已有回放会保留。\n")
    except (OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
