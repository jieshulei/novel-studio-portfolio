"""Use the local route table only inside the owner's private studio."""
import json
from pathlib import Path
import re
from urllib.parse import unquote

STUDIO = Path(__file__).resolve().parents[3]
TABLE = STUDIO / '分书.json'

def routes():
    if not TABLE.exists() and ((STUDIO/'分书.example.json').is_file() or not (STUDIO/'随身书架').is_dir()):
        return {}  # standalone method package
    result = json.loads(TABLE.read_text(encoding='utf-8-sig'))
    for cfg in result.values():
        cfg['root'] = (STUDIO/cfg['root']).resolve()
        cfg['area'] = (cfg['root']/cfg['area']).resolve()
        cfg['series'] = (cfg['area']/cfg['series']).resolve()
        if not cfg['area'].is_relative_to(cfg['root']) or not cfg['series'].is_relative_to(cfg['area']):
            raise ValueError('分书目录越界')
    if len(set(c['series'] for c in result.values())) != len(result):
        raise ValueError('两条分支共用交付序列')
    return result

def pointer(c, label):
    source = (c['root']/c['entry']).read_text(encoding='utf-8-sig')
    targets = re.findall(r'\['+label+r'\]\(([^)]+)\)', source)
    if len(targets)!=1:
        raise ValueError(f'请在本书入口维护唯一的 [{label}] 链接，旧链接改为批次名')
    p = (c['root']/unquote(targets[0].split('#')[0])).resolve(strict=True)
    if not p.is_relative_to(c['area']):
        raise ValueError(f'{label} 指向其他书或其他分支')
    return p

def task_id(text):
    # Match the task only, never a quotation in subsequent input materials.
    head = text.split('## 输入 2｜',1)[0]
    ids = set(re.findall(r'书架\s*ID\s*[：:]?\s*([a-z][a-z0-9-]*)',head))
    if len(ids) != 1:
        raise ValueError('任务首段须有唯一书架 ID')
    return ids.pop()

def check(key, series=None, outputs=(), sources=(), *, shelf=False):
    data = routes()
    if not data:
        if shelf:
            raise ValueError("分书表为空，请先登记本地分支")
        return
    cfg = data.get(key)
    if cfg and not cfg['active']:
        raise ValueError('对照分支只读，须按作者新决定先调整分工')
    if shelf and not cfg:
        raise ValueError('新书上架前先登记独立书架 ID、目录与接续序列')
    if series is not None:
        directory = Path(series).resolve()
        if cfg and directory != cfg['series']:
            raise ValueError('书架 ID 与交付序列不符')
        if not cfg and any(directory.is_relative_to(c['root']) for c in data.values()):
            raise ValueError('当前书内不接收未登记的交付序列')
    for dest in outputs:
        path = Path(dest).resolve()
        if cfg and (not path.is_relative_to(cfg['area']) or path.is_relative_to(cfg['series'])):
            raise ValueError('输出应另存本分支候选区，不能写入已接回序列')
        if not cfg and any(path.is_relative_to(c['root']) for c in data.values()):
            raise ValueError('未登记的任务不能写入活动书')
    for record in sources:
        path = Path(record['path']).resolve()
        for other, c in data.items():
            if other != key and any(path.is_relative_to((STUDIO/p).resolve()) for p in c.get('research',[])):
                raise ValueError(f'专项资料归另一本书或分支：{path}')
            if not path.is_relative_to(c['root']):
                continue
            if not cfg or c['root'] != cfg['root']:
                raise ValueError(f'输入来自其他作品，请移出本书任务：{path}')
            if key != other and path.is_relative_to(c['area']):
                raise ValueError(f'输入来自另一分支：{path}')
        if cfg and record['role'] in ('facts','prior','prose','authority'):
            if not path.is_relative_to(cfg['root']):
                raise ValueError(f'前情和事实必须来自本书：{path}')
            if cfg.get('branch_only', cfg['root'].name == 'BOOK') and not (path.is_relative_to(cfg['area']) or path == cfg['root']/cfg['entry']):
                raise ValueError('本分支不能将旧稿或旧交接作为事实')
            if cfg.get('legacy', False) and (
                    path.name in ('characters.md','fact-snapshot.md') or path.is_relative_to(cfg['root']/'chapters')):
                raise ValueError('旧版人物、事实和正式章节不作当前前情')

def managed(path):
    return any(Path(path).resolve().is_relative_to(c['root']) for c in routes().values())

def check_pack(task, records, output):
    if managed(output) or managed(records[0]['path']):
        key = task_id(task)
        check(key, outputs=[output], sources=records)
        c = routes()[key]
        # Limit story facts and prose to this edition. Research and voice
        # excerpts may refer to earlier experiments in the same book.
        entry = c['root']/c['entry']
        if not entry.exists() or '[当前交接]' not in entry.read_text(encoding='utf-8-sig'):
            if c['series'].exists() or any(r['role'] in ('prior','prose') for r in records):
                raise ValueError('接续前请恢复本书当前链接')
            return
        facts = pointer(c, '当前交接')
        prose = pointer(c, '当前连读')
        allowed = {prose}
        if facts.name == 'handoff.json':
            allowed.add(facts.with_name('candidate.md'))
        for record in records:
            path = Path(record['path']).resolve()
            if record['role'] in ('prior','prose') and path not in allowed:
                raise ValueError('不是现行前文。对照样本用 voice 或 research，不作前情')
            if record['role']=='facts' and path != facts:
                raise ValueError('事实与当前交接来源不同')


def writer_note(task, output):
    """Only one branch-specific editorial line belongs in a local writer packet."""
    dest = Path(output).resolve()
    for key, cfg in routes().items():
        if not cfg["active"] or not dest.is_relative_to(cfg["area"]):
            continue
        if task_id(task) != key:
            raise ValueError("委托与候选分支不一致")
        guide = (cfg["root"] / "接手.md").resolve()
        if not guide.is_file():
            return None  # portable copies may not include a local guide
        if not guide.is_relative_to(cfg["root"]):
            raise ValueError("本书接手页越界")
        marker = f"**主笔参考 · {key}**"
        matches = [(i, line) for i, line in enumerate(
            guide.read_text(encoding="utf-8-sig").splitlines(), 1) if line.startswith(marker)]
        if len(matches) > 1:
            raise ValueError("本分支主笔参考重复，请在原处更新")
        if matches:
            number, line = matches[0]
            if line not in task:
                return f"{guide}#L{number}-L{number}"
    return None
