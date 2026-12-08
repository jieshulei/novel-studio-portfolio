"""Record and advance one independent fiction sample, using local UTF-8 files."""

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

import task_inputs


class StudioError(ValueError):
    """The run needs a different input or repair before it can advance."""


SCHEMA = 1
STATE = ".studio-state.json"
LOCK = ".studio.lock"
CANDIDATE = "candidate.md"
STAGES = task_inputs.STAGES
STAGE_FILES = {stage: f"{stage}.md" for stage in STAGES}
RESERVED = {*STAGE_FILES.values(), STATE, LOCK, CANDIDATE}

PROMPTS = {
    "plan": (
        "从任务出发，构思能连续读完的小说单元。写清要兑现的读者期待、人物当下各想争取什么、"
        "一次具体行动与回应怎样改变处境、哪里展开兑现及正文停在哪。挑出会影响落笔的事实和篇幅"
        "约束。多章爽文在首个回报之后，再想一种能让读者享受本书卖点的局面："
        "谁因为主角刚赢下的东西而改变主意，主角这次又想怎样占到便宜或尽兴？"
        "选更想读的走向。任务已定的方向保留；用具体来回给主笔可写的材料，台词与叙述细节留给主笔。"
    ),
    "draft": (
        "按任务和构思写完整连读正文。把关键行动、对方回应与回报写到读者能经历其过程；"
        "人物按各自在意的事情说话做事，篇幅留给真会改变局面的部分。保留任务所要的直接快乐、"
        "偏爱或关系回报等具体体验，遵守事实、章长、视角与停止点等任务约束。文件仅放正文。"
    ),
    "review": (
        "通读实际初稿后对照任务和构思。首先判断阅读期待、人物行动与回应、回报、取舍与收尾"
        "是否成立，再核事实、视角、章长和其他明定要求。多章爽文要从第一章吸引人的那一点追到后文："
        "若把办事过程缩成几句，实际少了哪段特别想看的戏？如果后续只剩流程可讲，回到人物和事件另选走法。"
        "用原文具体处说明哪里成立，哪里确需动；"
        "要修则指出范围、可执行改法及应保住的原稿乐趣。首行为 DECISION: KEEP 或 DECISION: REVISE，"
        "下一行起写依据。"
    ),
    "revision": (
        "据完整初稿和审读意见修订。回看对应正文，解决成立的问题；保住已有效的人物声音、"
        "乐趣与因果，只在影响整段时扩大范围。交完整可连读的正文，遵守任务要求。文件仅放正文。"
    ),
    "final-review": (
        "通读修订稿及必要的原稿对照，重看受影响场面和接缝。逐项核实实际改动是否解决原问题、"
        "保住成立的乐趣与人物声音、满足任务硬要求。仍需实质修订时具体指出余留问题。"
        "首行为 DECISION: KEEP 或 DECISION: REVISE，下一行起写依据。"
    ),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def present(path):
    return path.exists() or path.is_symlink()


def read_utf8(path):
    if path.is_symlink() or not path.is_file():
        raise StudioError(f"需要普通 UTF-8 文件：{path}")
    data = path.read_bytes()
    content = data.decode("utf-8-sig")
    if not content.strip():
        raise StudioError(f"文件没有内容：{path}")
    return data, content


def review_decision(content, path):
    lines = content.splitlines()
    choices = {"DECISION: KEEP": "keep", "DECISION: REVISE": "revise"}
    if not lines or lines[0] not in choices or not any(line.strip() for line in lines[1:]):
        raise StudioError(f"{path.name} 首行须是 DECISION: KEEP 或 DECISION: REVISE，其后须有依据。")
    return choices[lines[0]]


def require_fresh_sources(content):
    if task_inputs.MARKER not in content:
        return None
    report = task_inputs.check_content(content)
    if not report["ok"]:
        detail = json.dumps(report["stale"], ensure_ascii=False)
        raise StudioError("输入包已过期，请核对原件并重新组包：" + detail)
    return report


def checked_review(content, path, stage, completed, *, require_binding):
    if require_binding:
        manuscript = "draft" if stage == "review" else "revision"
        target = path.with_name(STAGE_FILES[manuscript])
        try:
            body, receipt = task_inputs.decode_receipt(content)
            source, = receipt["sources"]
            if (receipt["kind"] != "review_evidence" or not isinstance(source, dict)
                    or source.get("role") != "prose" or source.get("path") != str(target)
                    or source.get("whole_file") is not True
                    or source.get("file_sha256") != completed[manuscript]):
                raise ValueError("review_manuscript_mismatch")
            report = task_inputs.check_content(content)
            if not report["ok"] or report["outside_selection"]:
                raise ValueError("review_evidence_changed")
        except (ValueError, KeyError, TypeError) as error:
            raise StudioError(f"{path.name} 无法匹配 {target.name} 的稿次：{error}") from error
        content = body
    return review_decision(content, path)


def write_atomic(path, data, *, replace=False):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".studio-", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        if replace:
            os.replace(temporary, path)
        elif os.name == "nt":
            temporary.rename(path)  # Windows rename refuses to clobber an existing file.
        else:
            os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def run_lock(run_dir):
    path = run_dir / LOCK
    if path.is_symlink():
        raise StudioError(f"运行锁不能使用链接：{path}")
    with path.open("a+b") as stream:
        if os.name == "nt":
            import msvcrt

            if stream.tell() == 0:
                stream.write(b"\0")
                stream.flush()
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        yield


def validate_scope(run_dir, task_file):
    for path in (run_dir, task_file):
        parts = tuple(part.casefold() for part in path.parts)
        for parent, child in zip(parts, parts[1:]):
            if (parent == "novel_studio_rebuild" and child.startswith("book")) or (
                parent == "codex_workspaces" and child == "novels"
            ):
                raise StudioError(f"请在独立试写范围内使用运行器：{path}")
    if task_file.parent == run_dir and task_file.name.casefold() in RESERVED:
        raise StudioError(f"任务文件不能占用流程产物路径：{task_file}")


def save_state(path, state):
    data = (json.dumps(state, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    write_atomic(path, data, replace=True)


def scheduled_stage(done, choices):
    for stage in STAGES[:3]:
        if stage not in done:
            return stage
    if choices["review"] == "revise":
        for stage in STAGES[3:]:
            if stage not in done:
                return stage
    return None


def stage_result(run_dir, task_file, state, stage, stage_prompts):
    read_paths = [str(task_file), *(str(run_dir / STAGE_FILES[name]) for name in state["completed"])]
    action = {
        "status": "awaiting_stage",
        "mode": "independent_sample",
        "run_id": state["run_id"],
        "stage": stage,
        "output": str(run_dir / STAGE_FILES[stage]),
        "read": read_paths,
        "dependencies": dict(zip(read_paths, (state["task_sha256"], *state["completed"].values()))),
        "prompt": (PROMPTS if stage_prompts is None else stage_prompts)[stage],
    }
    if stage_prompts is not None:
        action["staged_method"] = True
    return action


def advance(run_dir, task_file, *, check_sources=False):
    task_data, task_content = read_utf8(task_file)
    task_hash = digest(task_data)
    normalized = task_content.replace("\r\n", "\n")
    stage_prompts = None
    if task_inputs.MARKER in normalized:
        _, receipt = task_inputs.decode_receipt(normalized)
        if receipt["kind"] == "writer_input" and "stage_prompts" in receipt:
            stage_prompts = task_inputs.validate_stage_prompts(receipt["stage_prompts"])
    staged = stage_prompts is not None
    if check_sources or staged:
        require_fresh_sources(normalized)

    state_path = run_dir / STATE
    candidate = run_dir / CANDIDATE
    if present(state_path):
        _, content = read_utf8(state_path)
        state = json.loads(content)
        if not isinstance(state, dict) or state.get("schema") != SCHEMA:
            raise StudioError(f"运行状态版本无法识别：{state_path}")
        if state.get("task") != str(task_file) or state.get("task_sha256") != task_hash:
            raise StudioError("任务路径或内容已变。请保留原运行记录并为新任务使用新目录。")
        if not isinstance(state.get("completed"), dict) or not isinstance(state.get("run_id"), str):
            raise StudioError(f"运行状态字段无效：{state_path}")
    else:
        if any(present(run_dir / name) for name in (*STAGE_FILES.values(), CANDIDATE)):
            raise StudioError("运行目录已有流程产物，且未找到运行状态。请使用新的运行目录。")
        state = {
            "schema": SCHEMA,
            "run_id": os.urandom(16).hex(),
            "task": str(task_file),
            "task_sha256": task_hash,
            "completed": {},
        }
        save_state(state_path, state)

    completed = state["completed"]
    contents = {}
    choices = {}
    for stage, saved_hash in completed.items():
        if stage != scheduled_stage(contents, choices):
            raise StudioError(f"已保存阶段的顺序无效：{state_path}")
        path = run_dir / STAGE_FILES[stage]
        data, content = read_utf8(path)
        if digest(data) != saved_hash:
            raise StudioError(f"已确认的 {path.name} 内容已变，后续结果的依据已失效。")
        contents[stage] = data
        if stage in ("review", "final-review"):
            choices[stage] = checked_review(content, path, stage, completed, require_binding=staged)

    pending = scheduled_stage(contents, choices)
    for stage, filename in STAGE_FILES.items():
        if stage not in completed and stage != pending and present(run_dir / filename):
            raise StudioError(f"发现未到阶段的文件 {filename}，请保留其原件并从正确阶段继续。")
    if pending and present(candidate):
        raise StudioError(f"流程尚未结束，{CANDIDATE} 已被占用。")
    if pending:
        path = run_dir / STAGE_FILES[pending]
        if not present(path):
            return stage_result(run_dir, task_file, state, pending, stage_prompts)
        data, content = read_utf8(path)
        if pending in ("review", "final-review"):
            choices[pending] = checked_review(content, path, pending, completed, require_binding=staged)
        contents[pending] = data
        completed[pending] = digest(data)
        save_state(state_path, state)
        pending = scheduled_stage(contents, choices)
        if pending:
            return stage_result(run_dir, task_file, state, pending, stage_prompts)

    review_stage = "final-review" if "final-review" in completed else "review"
    result = {
        "mode": "independent_sample",
        "run_id": state["run_id"],
        "review": str(run_dir / STAGE_FILES[review_stage]),
        "author_acceptance": "pending",
    }
    if choices[review_stage] == "revise":
        if present(candidate):
            raise StudioError(f"终审仍要求修订，{CANDIDATE} 已被占用。")
        return {
            **result,
            "status": "unresolved",
            "revision": str(run_dir / STAGE_FILES["revision"]),
            "message": "终审仍有实质问题，原因见终审文件。",
        }

    chosen_stage = "revision" if review_stage == "final-review" else "draft"
    selected = contents[chosen_stage]
    if present(candidate):
        existing, _ = read_utf8(candidate)
        if existing != selected:
            raise StudioError(f"{CANDIDATE} 已存在且与本次通过审读的正文不同。")
    else:
        write_atomic(candidate, selected)
    return {**result, "status": "candidate_ready", "candidate": str(candidate), "source_stage": chosen_stage}


def paths_for_run(run_dir, task_file):
    run_dir = Path(run_dir).resolve()
    task_file = Path(task_file).resolve(strict=True)
    validate_scope(run_dir, task_file)
    if not task_file.is_file():
        raise StudioError(f"任务文件不存在或不是普通文件：{task_file}")
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir, task_file


def next_action(run_dir, task_file, *, check_sources=False):
    """Resume a run and consume its currently requested stage if present."""
    run_dir, task_file = paths_for_run(run_dir, task_file)
    with run_lock(run_dir):
        return advance(run_dir, task_file, check_sources=check_sources)


def submit_stage(run_dir, task_file, action, source, *, check_sources=False):
    """Publish a stage only if its assignment and all read inputs are still current."""
    run_dir, task_file = paths_for_run(run_dir, task_file)
    with run_lock(run_dir):
        current = advance(run_dir, task_file, check_sources=check_sources)
        if current["status"] != "awaiting_stage" or current != action:
            raise StudioError("该阶段的分配已经失效，请重新查询运行状态。")
        output = Path(current["output"])
        data, content = read_utf8(Path(source))
        if current["stage"] in ("review", "final-review"):
            completed = {stage: current["dependencies"][str(run_dir / name)]
                         for stage, name in STAGE_FILES.items()
                         if str(run_dir / name) in current["dependencies"]}
            checked_review(content, output, current["stage"], completed,
                           require_binding=current.get("staged_method", False))
        write_atomic(output, data)
        return advance(run_dir, task_file, check_sources=check_sources)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    step = commands.add_parser("next", help="启动、接续或查看一次独立试写。")
    step.add_argument("run_dir", type=Path)
    step.add_argument("task_file", type=Path)
    args = parser.parse_args()
    try:
        result = next_action(args.run_dir, args.task_file)
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "error", "message": str(exc)}, ensure_ascii=True))
        return 2
    print(json.dumps(result, ensure_ascii=not sys.stdout.encoding or sys.stdout.encoding.lower() != "utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
