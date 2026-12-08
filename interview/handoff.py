"""Create and run one materials handoff from selected synthetic inputs."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "SKILL" / "fanqie-fiction-studio" / "scripts"))

import studio_auto
import studio_run
import task_inputs


def prepare(output, fixtures):
    task_inputs.build(argparse.Namespace(
        task=fixtures / "task.md",
        skill=HERE / "method.json",
        staged_method=True,
        input=[f"authority={fixtures / 'brief-v2.md'}#L1-L10",
               f"facts={fixtures / 'review-notes.md'}",
               f"prior={fixtures / 'brief-v1.md'}"],
        lesson=[], catalog=None, material=[],
        output=output / "input.md",
    ))


def packet_details(packet):
    raw, content = studio_run.read_utf8(packet)
    body, receipt = task_inputs.decode_receipt(content)
    if receipt["kind"] != "writer_input" or "stage_prompts" not in receipt:
        raise ValueError("请使用 prepare 生成素材交接输入包。")
    sources = receipt["sources"]
    return body, sources, {
        "path": packet.name,
        "sha256": studio_run.digest(raw),
        "sources": [{"file": Path(source["path"]).name, "role": source["role"],
                     "lines": [source["start"], source["end"]],
                     "selected_sha256": source["selected_sha256"]}
                    for source in sources],
    }


def snapshot(run_dir):
    path = run_dir / studio_run.STATE
    if not path.exists():
        return None
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        return {
            "run_id": state["run_id"],
            "input_sha256": state["task_sha256"],
            "completed": {stage: {"path": f"run/{studio_run.STAGE_FILES[stage]}", "sha256": digest}
                          for stage, digest in state["completed"].items()},
        }
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {"error": "无法读取运行状态", "path": f"run/{studio_run.STATE}"}


def portable_message(message, output, sources):
    paths = {source["path"]: Path(source["path"]).name for source in sources}
    paths[str(output)] = "."
    for old, label in sorted(paths.items(), key=lambda item: len(item[0]), reverse=True):
        # Sources can appear as JSON data inside an engine error.
        escaped = json.dumps(old, ensure_ascii=False)[1:-1]
        message = message.replace(escaped, label).replace(old, label)
    return message


def codex_config():
    version = subprocess.run([studio_auto.locate_codex(), "--version"], check=True,
                             timeout=10, capture_output=True, encoding="utf-8")
    return {"cli_version": version.stdout.strip(), "requested_model": studio_auto.MODEL}


def staged_transport(output, run_dir, requested):
    marker = output / "transport.json"
    if not studio_run.present(marker):
        if studio_run.present(run_dir / studio_run.STATE):
            return None
        try:
            studio_run.write_atomic(marker, (json.dumps(requested) + "\n").encode("utf-8"))
        except FileExistsError:
            pass
    _, recorded = studio_run.read_utf8(marker)
    return json.loads(recorded)


def record_run(args, output, packet, *, one_shot=False):
    body, sources, inputs = packet_details(packet)
    run_dir = output / "run"
    mode = "offline_replay" if args.mode == "offline" else "codex_cli"
    calls = []
    report = {
        "sample": "material-handoff",
        "spec_version": "V2",
        "mode": mode,
        "entry": "one-shot" if one_shot else "staged",
        "pid": os.getpid(),
        "input": inputs,
        "calls": calls,
    }
    if not one_shot:
        report["state_before"] = snapshot(run_dir)
    if args.mode == "offline":
        report["offline_case"] = args.offline_case
    started = time.perf_counter()

    def transport(stage, prompt, response, effort, timeout):
        start = time.perf_counter()
        call = {"stage": stage, "effort": effort,
                "prompt_sha256": studio_run.digest(prompt.encode("utf-8"))}
        calls.append(call)
        try:
            if args.mode == "offline":
                answers = json.loads((HERE / "offline" / f"{args.offline_case}.json").read_text(encoding="utf-8"))
                response.write_text(answers[stage], encoding="utf-8", newline="\n")
            else:
                studio_auto.run_codex(prompt, response, effort, timeout)
            call["response_sha256"] = studio_run.digest(response.read_bytes())
            call["result"] = "returned"
        except (OSError, ValueError, KeyError) as error:
            call["result"] = "error"
            call["error"] = portable_message(str(error), output, sources)
            raise
        finally:
            call["seconds"] = round(time.perf_counter() - start, 6)

    try:
        if not one_shot:
            requested = {"mode": mode, "input_sha256": inputs["sha256"]}
            if args.mode == "offline":
                requested["offline_case"] = args.offline_case
            recorded = staged_transport(output, run_dir, requested)
            report["run_mode"] = recorded["mode"] if recorded is not None else "unverified_legacy"
            if recorded is not None and recorded != requested:
                raise studio_run.StudioError("运行来源或输入已变化，请使用原设置续跑或在新目录准备。")
        if args.mode == "codex":
            report.update(codex_config())
        if one_shot:
            path = output / "one-shot.md"
            if studio_run.present(path):
                raise ValueError("one-shot.md 已存在。请保留原结果。")
            studio_auto.verify_sources(packet.read_text(encoding="utf-8"), set())
            prompt = ("按下方任务和方法一次写成完整交接单。仅使用所给材料，直接交 Markdown 正文。\n\n" + body)
            with tempfile.TemporaryDirectory(prefix="handoff-one-shot-") as directory:
                response = Path(directory) / "response.md"
                transport("one-shot", prompt, response, studio_auto.EFFORT["draft"], args.timeout)
                raw, current = studio_run.read_utf8(packet)
                if studio_run.digest(raw) != inputs["sha256"]:
                    raise studio_run.StudioError("一次性调用期间输入包已变化。")
                studio_auto.verify_sources(current, set())
                answer, _ = studio_run.read_utf8(response)
                studio_run.write_atomic(path, answer)
            report.update(status="one_shot_ready", artifact={"path": path.name, "sha256": studio_run.digest(answer)})
        else:
            result = studio_auto.run_auto(run_dir, packet, timeout=args.timeout, retries=args.retries,
                                          stop_after=args.stop_after, stage_transport=transport)
            report["status"] = result["status"]
            for key in ("stage", "source_stage", "author_acceptance", "message"):
                if key in result:
                    report[key] = result[key]
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        report.update(status="error", error=portable_message(str(error), output, sources))

    if not one_shot:
        report["state_after"] = snapshot(run_dir)
        candidate = run_dir / studio_run.CANDIDATE
        report["candidate_count"] = int(candidate.is_file())
        if candidate.is_file():
            report["candidate"] = {"path": f"run/{candidate.name}",
                                   "sha256": studio_run.digest(candidate.read_bytes())}
    report["seconds"] = round(time.perf_counter() - started, 6)
    destination = Path("reports") / (uuid.uuid4().hex[:12] + ".json")
    report["report"] = destination.as_posix()
    path = output / destination
    path.parent.mkdir(parents=True, exist_ok=True)
    studio_run.write_atomic(path, (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("prepare", help="Pin the selected sources and stage method")
    build.add_argument("output", type=Path)
    build.add_argument("--fixtures", type=Path, default=HERE / "fixtures")
    run = commands.add_parser("run", help="Run or resume the prepared handoff")
    run.add_argument("output", type=Path)
    run.add_argument("--mode", choices=("offline", "codex"), default="offline")
    run.add_argument("--offline-case", choices=("keep", "updated", "unresolved"), default="keep")
    run.add_argument("--stop-after", choices=studio_run.STAGES)
    run.add_argument("--timeout", type=int, default=600)
    run.add_argument("--retries", type=int, default=0)
    once = commands.add_parser("one-shot", help="Compare with a single real call on the same packet")
    once.add_argument("output", type=Path)
    once.add_argument("--timeout", type=int, default=600)
    once.set_defaults(mode="codex")
    args = parser.parse_args()
    output = args.output.resolve()
    packet = output / "input.md"
    try:
        if args.command == "prepare":
            prepare(output, args.fixtures)
            _, _, inputs = packet_details(packet)
            result = {"status": "prepared", "spec_version": "V2", "input": inputs}
        elif not 1 <= args.timeout <= 3600:
            raise ValueError("--timeout 必须在 1 至 3600 秒之间。")
        else:
            result = record_run(args, output, packet, one_shot=args.command == "one-shot")
    except (OSError, ValueError, KeyError, TypeError) as error:
        result = {"status": "error", "error": portable_message(str(error), output, [])}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result["status"] in ("error", "unresolved") else 0


if __name__ == "__main__":
    raise SystemExit(main())
