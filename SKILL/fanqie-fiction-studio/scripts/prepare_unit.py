#!/usr/bin/env python3
"""Select continuation material and prepare one local, source-bound writer input."""

import argparse
import json
from pathlib import Path
import re
from urllib.parse import unquote

import task_inputs


SKILL = Path(__file__).resolve().parents[1]
INTENTS = {
    "机制": ("story", "story-engine.md", "从期待缺口生出具体局面", "把期待落到行动、回应和新的处境。"),
    "节奏": ("rhythm", "plot-and-rhythm.md", "4．决定展开、略叙和兑现", "分清该展开的过程、可略过的手续与实际兑现。"),
    "语言": ("voice", "narrative-language.md", "写前先选择怎么讲，而不只列不能写什么", "用人物此刻在意的事选择观察、对白和心理。"),
}
CHAPTER = re.compile(r"^#{1,3}\s+第\s*([0-9零一二两三四五六七八九十百千]+)\s*章")
LINK = re.compile(r"\[([^\]]+)\]\(<?([^\s)>]+)>?\)")
HEADING = re.compile(r"^## ")


def lines(path):
    return path.read_text(encoding="utf-8-sig").splitlines()


def selector(path, start, end):
    return f"{path}#L{start}-L{end}"


def chapter_number(value):
    if value.isascii():
        return int(value)
    digits = {digit: number for number, digit in enumerate("零一二三四五六七八九")}
    digits["两"] = 2
    if all(digit in digits for digit in value):
        return int("".join(str(digits[digit]) for digit in value))
    total, digit = 0, 0
    for character in value:
        if character in digits:
            digit = digits[character]
        else:
            total += (digit or 1) * {"十": 10, "百": 100, "千": 1000}[character]
            digit = 0
    return total + digit


def chapter_ranges(source):
    starts = [(chapter_number(match[1]), index) for index, line in enumerate(source, 1)
              if (match := CHAPTER.match(line))]
    if not starts:
        return {}
    if [chapter for chapter, _ in starts] != list(range(starts[0][0], starts[-1][0] + 1)):
        raise ValueError("正文中的章号缺失、重复或乱序。")
    return {chapter: (start, starts[index + 1][1] - 1 if index + 1 < len(starts) else len(source))
            for index, (chapter, start) in enumerate(starts)}


def chapter_end(source, start, end):
    while end > start and not source[end - 1].strip():
        end -= 1
    # The existing assembled reader uses a Markdown rule between chapters.
    if end > start and source[end - 1].strip() == "---":
        end -= 1
    while end > start and not source[end - 1].strip():
        end -= 1
    return end


def local_link(book, target):
    name = unquote(target.split("#", 1)[0])
    if not name or re.match(r"^\w+:", name) or name.startswith(("/", "\\")):
        return None
    path = (book / name).resolve()
    return path if path.is_relative_to(book) and path.suffix.lower() == ".md" else None


def named_section(path, name, *, prefix=False):
    source = lines(path)
    matches = [idx for idx, line in enumerate(source) if line == f"## {name}" or
               (prefix and line.startswith(f"## {name}"))]
    if len(matches) > 1:
        raise ValueError(f"{path.name} 中的「{name}」不唯一。")
    if not matches:
        return None
    start = matches[0]
    end = next((idx for idx in range(start + 1, len(source)) if HEADING.match(source[idx])), len(source))
    return selector(path, start + 1, end)


def choose_book_prose(book, override):
    import book_scope
    active = [c for c in book_scope.routes().values() if c["active"] and c["root"] == book]
    read = book / (active[0]["entry"] if active else "READ.md")
    source = lines(read)
    if active:
        # A registered edition has a single explicit source. The folder name
        # may itself contain 对照. Never infer facts from an old HANDOFF.
        path = book_scope.pointer(active[0], "当前连读")
        if override and override != path:
            raise ValueError("显式稿件与本书当前连读指针冲突")
        return path, chapter_ranges(lines(path)), None, {}
    lead_end = next((idx for idx, line in enumerate(source) if HEADING.match(line)), len(source))
    candidates = {}
    for line in source[:lead_end]:
        if re.search(r"旧版|历史|对照|仅供追溯", line) and not re.search(r"唯一当前|当前整套", line):
            continue
        for label, target in LINK.findall(line):
            if not re.search(r"\d+\s*[—–-]\s*\d+|连读|连续阅读|全文", label + target):
                continue
            path = local_link(book, target)
            if path is None or not path.is_file():
                continue
            ranges = chapter_ranges(lines(path))
            if ranges:
                candidates[path] = ranges

    # A one-off override can resolve a non-standard READ layout. Once READ
    # names a concrete current version, do not combine a different draft with it.
    if override:
        if candidates and override not in candidates:
            raise ValueError("显式稿件与 READ 开头的现行候选不一致，请核对书内版本或单独组包。")
        if not candidates:
            return override, chapter_ranges(lines(override)), None, {}

    if not candidates:
        raise ValueError("READ 开头没有可识别的现行连读稿，请用 --prose 指定当前稿件。")
    whole = [path for path, ranges in candidates.items()
             if all(ranges.keys() >= other.keys() for other in candidates.values())]
    if len(whole) != 1 and not override:
        raise ValueError("READ 开头的现行连读稿不唯一，请用 --prose 明确选稿。")
    path = override or whole[0]
    ranges = candidates[path]
    if any(max(ranges) < max(other) for other in candidates.values()):
        raise ValueError("显式稿件没有写到 READ 所列当前停止章节。")

    split = {}
    for index, line in enumerate(source, 1):
        number = re.match(r"^\|\s*(\d+)\s*\|", line)
        if not number:
            continue
        links = LINK.findall(line)
        chapter = int(number[1])
        if len(links) != 1 or chapter in split:
            raise ValueError(f"READ 中第 {chapter:03d} 章的分章来源不唯一。")
        split[chapter] = (local_link(book, links[0][1]), index)
    if split and (max(split) != max(ranges) or any(chapter not in split for chapter in ranges)):
        raise ValueError("READ 的分章表与连读稿覆盖范围冲突。")
    return path, ranges, selector(read, 1, lead_end), split


def parse_extras(values, book, prose, split):
    current = {prose, *(path for path, _ in split.values())}
    for value in values:
        record, _ = task_inputs.parse_input(value)
        path = Path(record["path"])
        if (book and path.is_relative_to(book / "chapters") and path not in current
                and record["role"] in {"prior", "prose", "voice", "facts"}):
            raise ValueError(f"原段并非 READ 列出的当前版本：{path}")


def covered_prior(book, extras):
    """Only a complete, matching chapter of the verified prior can replace an auto-selection."""
    if not book:
        return {}
    import book_scope
    from unit_delivery import history
    for c in book_scope.routes().values():
        if not c["active"] or book != c["root"] or not c["series"].is_dir():
            continue
        prior = [task_inputs.parse_input(x) for x in extras if x.startswith("prior=")]
        if not prior:
            return {}
        last = history(c["series"])
        if not last:
            return {}
        root, receipt, _ = last
        result = {}
        for record, text in prior:
            if (Path(record["path"]) != root/"candidate.md" or not record["whole_file"]
                    or record["file_sha256"] != receipt["files"]["candidate.md"]):
                continue
            source = text.splitlines()
            for n, (start, end) in chapter_ranges(source).items():
                result[n] = source[start-1:chapter_end(source,start,end)]
        return result
    return {}


def select(args):
    import book_scope
    book = args.book.resolve(strict=True) if args.book else None
    prose = args.prose.resolve(strict=True) if args.prose else None
    inputs, reasons, materials = [], [], []

    def add(role, source, reason):
        inputs.append(f"{role}={source}")
        reasons.append({"role": role, "source": str(source), "reason": reason})

    split, ranges = {}, {}
    if book:
        if prose and not prose.is_relative_to(book):
            raise ValueError("合用书内事实的显式正文须位于同一书目录。独立候选请省略 --book。")
        prose, ranges, read_selection, split = choose_book_prose(book, prose)
        if read_selection:
            add("authority", read_selection, "来自 READ 的当前阅读入口，保留其候选身份。")
        current, handoff = book / "CURRENT_TASK.md", book / "HANDOFF.md"
        if args.stop_at and ranges and args.stop_at != max(ranges):
            raise ValueError("--stop-at 与书内现行连读稿末章不同，不能混用现行交接。")
        for path, pattern, role in (
            (current, "下一单元", "authority"), (handoff, "当前未兑与停止点", "facts")
        ):
            if not path.is_file() or (not read_selection and book_scope.managed(book)):
                continue
            marked = {int(value) for value in re.findall(r"停在\s*第?\s*(\d{1,5})(?!\d)", "\n".join(lines(path)))}
            if marked and ranges and marked != {max(ranges)}:
                raise ValueError(f"{path.name} 的明确停点与选定的连读稿末章冲突。")
            excerpt = named_section(path, pattern, prefix=True)
            if excerpt:
                add(role, excerpt, "当前单元约束或现行已写状态；相关细节可另加原段。")
    elif prose:
        ranges = chapter_ranges(lines(prose))

    if prose:
        if not ranges:
            if args.stop_at or args.previous or book:
                raise ValueError("正文缺少可识别的 Markdown 数字章标题，无法核对章节选择。")
            add("prior", prose, "显式给出的独立上单元全文，供接续其实际停止点。")
        else:
            stop = args.stop_at or max(ranges)
            if stop not in ranges or any(chapter not in ranges or chapter > stop for chapter in args.previous):
                raise ValueError("所选章节不在实际承接范围内。")
            source = lines(prose)
            selected = list(dict.fromkeys([stop, *args.previous]))
            supplied = covered_prior(book, args.input)
            for chapter in selected:
                start, end = ranges[chapter]
                end = chapter_end(source, start, end)
                if split:
                    separate, row = split[chapter]
                    split_lines = lines(separate) if separate and separate.is_file() else []
                    split_end = chapter_end(split_lines, 1, len(split_lines))
                    if source[start - 1:end] != split_lines[:split_end]:
                        raise ValueError(f"第 {chapter:03d} 章的连读稿与 READ 所列分章原文不同。")
                    add("authority", selector(book / "READ.md", row, row), f"第 {chapter:03d} 章的现行分章版本依据。")
                if chapter in supplied:
                    if source[start-1:end] != supplied[chapter]:
                        raise ValueError(f"第 {chapter} 章与上一单元原文冲突，请先核对版本。")
                    continue
                reason = "连续承接实际停笔原文。" if chapter == stop else "人工指定的既往章节，供人物回归或事件呼应。"
                add("prior", selector(prose, start, end), reason)
    elif args.stop_at or args.previous:
        raise ValueError("没有选定正文，无法按章节组装原段。")

    parse_extras(args.input, book, prose, split)
    for value in args.input:
        role, source = value.split("=", 1)
        add(role, source, "人工追加，按任务所述的用途使用。")

    kinds = set()
    for intent in dict.fromkeys(args.intent):
        kind, name, heading, reason = INTENTS[intent]
        kinds.add(kind)
        if not args.no_method:
            excerpt = named_section(SKILL / "references" / name, heading)
            if excerpt is None:
                raise ValueError(f"共享方法中找不到「{heading}」。")
            add("method", excerpt, reason)

    catalog = args.catalog
    if not catalog and book:
        import scene_recall
        catalog = next((scene_recall.catalog(c) for c in book_scope.routes().values()
                        if c['root']==book and c['active'] and c.get('materials')),None)
    if not catalog and book and (book / "RESEARCH_NOTES" / "materials.json").is_file():
        catalog = book / "RESEARCH_NOTES" / "materials.json"
    if args.material and not catalog:
        raise ValueError("请用 --catalog 指定材料目录。")
    suggestions = []
    if catalog and (args.material or args.tag):
        _, data = task_inputs.load_catalog(catalog)
        suggestions = [{key: entry[key] for key in ("id", "kind", "title", "when_to_use")}
                       for entry in data["materials"] if args.tag and set(args.tag) <= set(entry["tags"])
                       and (not kinds or entry["kind"] in kinds)]
        # Tags propose uses; explicit IDs record the actual editorial choice.
        for material in dict.fromkeys(args.material):
            record, _, anchors = task_inputs.material_record(catalog, material)
            for anchor in anchors:
                evidence, _ = task_inputs.parse_input(anchor["input"])
                if evidence["selected_sha256"] != anchor["selected_sha256"]:
                    raise ValueError(f"材料 {material} 的原段已变化，请先核来源。")
            materials.append(material)
            reasons.append({"role": "research", "source": record["path"], "material": material,
                            "reason": "人工选中的既有材料，带入其指纹绑定的原段。"})
    return inputs, reasons, catalog, materials, suggestions


def prepare(args):
    _,task_text=task_inputs.source_record(str(args.task), "task")
    inputs, reasons, catalog, materials, suggestions = select(args)
    report = {"ok": True, "selected": reasons, "catalog_suggestions": suggestions}
    if args.book and not (args.material or args.tag or args.catalog):
        import scene_recall
        if catalog and not catalog.is_file():
            report["catalog_notice"] = f"未带选材目录，未自动建议。必要时回原书核实：{catalog}"
        else:
            report["catalog_suggestions"] = scene_recall.task_suggestions(args.book.resolve(),task_text)
    if args.output:
        result = task_inputs.build(argparse.Namespace(task=args.task, skill=SKILL / "SKILL.md", input=inputs,
                                                      lesson=[], ledger=None, catalog=catalog, material=materials,
                                                      output=args.output))
        result["source_check"] = task_inputs.check(argparse.Namespace(artifact=args.output))
        report.update(result)
        report["ok"] = result["source_check"]["ok"]
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", required=True, type=Path, help="现有的写作任务")
    parser.add_argument("--output", type=Path, help="新组包路径；省略时只预览选择")
    parser.add_argument("--book", type=Path, help="书目录，从其现行 READ 进入")
    parser.add_argument("--prose", type=Path, help="显式指定已确认的连读稿或上单元独立候选")
    parser.add_argument("--stop-at", type=int, help="显式确认承接章节，书内模式须与当前末章一致")
    parser.add_argument("--previous", type=int, action="append", default=[], help="附入现行的既往整章，可重复")
    parser.add_argument("--input", action="append", default=[], help="追加 role=path[#Lstart-Lend]，可重复")
    parser.add_argument("--intent", action="append", default=[], choices=INTENTS, help="按意图附入对应方法段，可重复")
    parser.add_argument("--no-method", action="store_true", help="采用意图筛目录，省略专题方法段")
    parser.add_argument("--catalog", type=Path, help="现有材料目录 JSON，可省略")
    parser.add_argument("--tag", action="append", default=[], help="按现有目录的精确标签提出选材建议，可重复")
    parser.add_argument("--material", action="append", default=[], help="选定目录内的材料编号，可重复")
    try:
        result = prepare(parser.parse_args())
    except (OSError, ValueError, KeyError, TypeError) as error:
        result = {"ok": False, "error": str(error)}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
