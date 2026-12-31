"""从本书现有 materials.json 按问题查找。只读明确选定的证据。"""
from pathlib import Path
import re

import book_scope
import task_inputs

def catalog(c):
    if not c.get('materials'):
        return None
    path=(c['root']/c['materials']).resolve()
    if not path.is_relative_to(c['root']):
        raise ValueError('本书资料目录越界')
    return path

def items(key,c):
    path=catalog(c)
    if not path:
        return []
    _,data=task_inputs.load_catalog(path)
    if data.get('scope')!=key or not c['active']:
        raise ValueError('资料目录与当前分支不符')
    return data['materials']

# Only act on positive scene cues. Adjacent short clauses may split subject and verb. Never mine the entire manuscript.
ADMIN=re.compile(r'字数|章号|章节号|错字|错别字|标点|进度|目录|文件名|排版|格式|书架|批注|回执|停点|版本号|路径|下载|EPUB|分支|同步情况|路程|用时|车程|时间核对|时间线|时间表|距离|票价|时刻表|第几章|哪一章')
NEG=re.compile(r'不要|不需要|不用|不再|暂不|无需|先不|不必|跳过|略过|禁止|不想写|不写|不谈|不读|不查|不涉及|不考虑|不讨论')
def scene_windows(question):
    """Only join neighboring comma clauses. A discarded clause is a boundary."""
    previous = ''
    for part in re.split(r'([。？！!?；;\n，,])', question):
        if part in ('，', ','):
            continue
        part=re.sub(r'书架\s*ID\s*[：:]?\s*[a-z0-9-]+','',part)
        part=part.strip().lstrip('#-* ')
        if not part or part in '。？！!?；;' or ADMIN.search(part) or re.search(r'https?://|#L\d+|\.md\b|[\\/]',part):
            previous = ''
            continue
        head = NEG.split(part,1)[0].strip()
        if head:
            yield head
            if previous and len(previous) + len(head) <= 48:
                yield previous + '，' + head
        previous = head if part == head else ''


def rank(key,c,question):
    windows = list(scene_windows(question))
    if not windows:
        return []
    candidates=[]
    for item in items(key,c):
        hits=set()
        for tag in item['tags']:
            tokens=tag.split('+')
            if any(all(word in clause for word in tokens) for clause in windows):
                hits.add(tag)
        if hits:
            score=max(len(tag.replace('+','')) for tag in hits)+min(3,len(hits)-1)
            candidates.append((score,item))
    return [item for _,item in sorted(candidates,key=lambda pair:-pair[0])]

def next_scene(facts,chain):
    if chain:
        from unit_delivery import read_handoff
        data=read_handoff(facts.read_text(encoding='utf-8-sig'))
        return data['stop_point']+'\n'+'\n'.join(data['pending_payoffs'][:1])
    text=task_inputs.readable_body(facts.read_text(encoding='utf-8-sig'))
    m=re.search(r'^## 从[^\n]*接起\s*\n+([^\n]+)',text,re.M)
    return m[1] if m else ''

def hint(item):
    return f"{item['id']} · {item['when_to_use']}"

def evidence(key,c,identifier):
    item=next((v for v in items(key,c) if v['id']==identifier),None)
    if not item:
        raise ValueError('未找到本分支案例，请按本书接手页回查')
    path=catalog(c)
    anchors=task_inputs.material_record(path,identifier)[2]
    out=[f"【{key} · {item['title']}】",item['when_to_use'],item['body'],
         '以下为本机参考与编辑判断，不作新增事实或作者授权。']
    permitted=[c['root'],*((book_scope.STUDIO/r).resolve() for r in c.get('research',[]))]
    for a in anchors:
        role,_,selector=a['input'].partition('=')
        p=Path(selector.split('#L',1)[0]).resolve()
        if role not in ('voice','research') or not any(p.is_relative_to(r) for r in permitted):
            raise ValueError(f"案例 {identifier} 引用了未登记来源或角色")
        book_scope.check(key,sources=[dict(path=p,role=role)])
        record,excerpt=task_inputs.parse_input(a['input'])
        if record['selected_sha256']!=a['selected_sha256']:
            raise ValueError(f"案例 {identifier} 的原段已变化，请按位置重核后再取：{selector}")
        out.append(f"〔{role}〕{selector}\n{excerpt.rstrip()}")
    out.append(f'【案例结束】有用才在 prepare_unit.py --book 中加 --material {identifier}。参考仅限本机，不交给独立初读者。')
    return '\n'.join(out)

def suggest(key,c,question,expand=False):
    found=rank(key,c,question)
    if not found:
        return '未命中明确场景，不追加资料。若确有缺口，改用本书 --找 或研究入口。' if expand else ''
    if not expand:
        return '下一场可对照 '+hint(found[0])+' 用 --取 '+found[0]['id']+' 读原段。'
    result=evidence(key,c,found[0]['id'])
    if len(found)>1:
        result+='\n另一候选（未加载） '+hint(found[1])+' 用 --取 '+found[1]['id']
    return result

def task_suggestions(book,task):
    """A planning reminder only. No raw source is loaded or silently packed."""
    for key,c in book_scope.routes().items():
        if c['active'] and c['root']==book and c.get('materials'):
            return [dict(id=i['id'],title=i['title'],when_to_use=i['when_to_use'],
                         inspect=f"接手.py {key} --取 {i['id']}",included=False)
                    for i in rank(key,c,task)[:2]]
    return []
