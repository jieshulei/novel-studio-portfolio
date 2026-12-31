"""Interrupt, replace a source, recover, then retry. Only touches temporary fixtures."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent


def trace(folder):
    sources = folder / "sources"
    job = folder / "job"
    shutil.copytree(HERE / "fixtures", sources)
    changed = sources / "brief-v2.md"
    original = changed.read_bytes()

    def invoke(command, *args, expected=0):
        proc = subprocess.run([sys.executable, "-B", "-X", "utf8", str(HERE / "handoff.py"),
                               command, str(job), *args], capture_output=True, encoding="utf8")
        if proc.returncode != expected:
            raise RuntimeError(proc.stderr or proc.stdout)
        return json.loads(proc.stdout)

    prepared = invoke("prepare", "--fixtures", str(sources))
    print("输入", [(s["role"], s["file"], s["lines"]) for s in prepared["input"]["sources"]])
    paused = invoke("run", "--stop-after", "draft")
    changed.write_bytes(original.replace(b"V2", b"V3", 1))
    blocked = invoke("run", expected=2)
    if "selected_input_changed" not in blocked["error"] or "brief-v2.md" not in blocked["error"]:
        raise AssertionError(blocked["error"])
    print("阻断原因", blocked["error"])
    # Only undo the injected fault in this disposable copy. Real updates need a new packet.
    changed.write_bytes(original)
    resumed = invoke("run")
    repeated = invoke("run")
    rows = []
    for label, report in zip(("暂停", "换版", "恢复", "重复"), (paused, blocked, resumed, repeated)):
        steps = [c["stage"] for c in report["calls"]]
        rows.append((report["status"], steps, report["candidate_count"]))
        print(label, *rows[-1], "· 预设回放")
    if rows != [("paused", ["plan", "draft"], 0), ("error", [], 0),
                ("candidate_ready", ["review"], 1), ("candidate_ready", [], 1)]:
        raise AssertionError(rows)
    if resumed["candidate"] != repeated["candidate"]:
        raise AssertionError("重复执行改变了候选")
    print("候选指纹一致。真实模型调用 0 次，作者采用未测。")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        trace(Path(temp))
