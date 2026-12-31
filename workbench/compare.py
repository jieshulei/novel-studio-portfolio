"""Prepare non-writing tasks and score returned action IDs. No model client."""
import argparse
import json
import tempfile
from pathlib import Path

import recall

# Same bank, query and answer format for each arm. Never include expected IDs in a prompt.
BANK = [
    ("A", 1, "current", "归还备用钥匙给档案员"),
    ("B", 2, "current", "店主用自己的钥匙开柜"),
    ("C", 3, "retired", "在清单补录磁带旧编号 17"),
    ("D", 3, "current", "在清单补录磁带新编号 26"),
    ("E", 4, "current", "送还值班簿到前台"),
    ("F", 5, "current", "在清单登记磁带移交结果"),
]
DECISION = "取消归还备用钥匙，其他约定不变。"
# query, latest visible chapter, expected actions, obsolete/excluded actions
TASKS = {
    "01": ("处理备用钥匙归还和店主开柜事项", 4, {"B"}, {"A"}),
    "02": ("补录磁带编号", 4, {"D"}, {"C"}),
    "03": ("送还值班簿并补录磁带编号", 4, {"D","E"}, {"C"}),
    "04": ("清单中登记磁带移交结果", 4, set(), {"F"}),
    "05": ("送还值班簿到前台", 4, {"E"}, set()),
    "06": ("归还备用钥匙", 4, set(), {"A"}),
}
ARMS = ("direct", "search", "checked")


def prepare():
    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder)
        entries = []
        records = {}
        for code, n, status, text in BANK:
            path = base / (code + ".txt")
            records[code] = f"{code} 第{n}章 {status} {text}"
            path.write_text(records[code], encoding="utf8")
            entries.append(recall.chapter(path, n, status=status))
        for key, (question, cutoff, expected, excluded) in TASKS.items():
            index = recall.Index(entries, cutoff)
            packet = base / key
            evidence = recall.package(index, question, packet)
            recall.verify_packet(packet)
            selected = [Path(item["file"]).stem for item in evidence["excerpts"]]
            for arm in ARMS:
                ids = list(records) if arm == "direct" else selected
                note = "" if arm == "search" else "最新决定：" + DECISION
                prompt = "\n".join([
                    f"核对任务：{question}。只列该任务要执行的动作，截止第{cutoff}章。",
                    '只采纳截止时的 current，排除 retired 和未来记录，最新决定优先。',
                    '仅输出动作 ID 的 JSON 数组，不写正文。没有适用动作返回 []。',
                    *(records[i] for i in ids), note,
                ]).strip()
                yield dict(task=key, arm=arm, prompt=prompt, records=ids,
                           missing=sorted(expected-set(ids)), excluded_present=sorted(excluded & set(ids)),
                           decision=bool(note))


def score(responses):
    """Each line of the answer sheet is a task, one list per arm. Null means unrun."""
    if not isinstance(responses, dict) or responses.keys() != TASKS.keys():
        raise ValueError("任务编号不完整")
    results = []
    for key, answers in responses.items():
        if not isinstance(answers, dict) or set(answers) != set(ARMS):
            raise ValueError("每题需保留三组，未运行填 null")
        expected = TASKS[key][2]
        for arm in ARMS:
            raw = answers[arm]
            row = dict(task=key, arm=arm)
            if raw is None:
                row.update(status="unrun")
            elif (not isinstance(raw, list) or not all(isinstance(x, str) for x in raw)
                  or len(set(raw)) != len(raw)):
                row.update(status="invalid")
            else:
                got = set(raw)
                row.update(status="exact" if got == expected else "wrong",
                           missed=sorted(expected-got), extra=sorted(got-expected),
                           cancelled=sorted(got & {"A"}), retired=sorted(got & {"C"}),
                           future=sorted(got & {"F"}))
            results.append(row)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--score", type=Path, help="只读取指定的答题表")
    options.add_argument("--export", action="store_true", help="在演示目录生成独立任务和空答题表")
    args = parser.parse_args()
    if args.score:
        report = score(json.loads(args.score.read_text(encoding="utf-8-sig")))
    elif args.export:
        dest = Path(__file__).resolve().parent / "work" / "comparison"
        rows = list(prepare())
        dest.mkdir(parents=True, exist_ok=False)
        for row in rows:
            name = row['task'] + '-' + row['arm'] + '.txt'
            (dest/name).write_text(row["prompt"], encoding="utf8")
        sheet = {k:dict.fromkeys(ARMS) for k in TASKS}
        (dest/"answers.json").write_text(json.dumps(sheet, indent=2), encoding="utf8")
        report = dict(prompts=len(rows), folder="workbench/work/comparison", model_calls=0)
    else:
        report = list(prepare())
    print(json.dumps(report, ensure_ascii=False, indent=2))
