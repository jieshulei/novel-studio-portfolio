"""本机只读接手。只读指定书的当前指针、交接和对应书架版本。"""
import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent
SHELF = ROOT/'随身书架'
sys.path.insert(0,str(SHELF))
import reviewed
import annotations
import book_scope
import unit_delivery
import prepare_unit
import scene_recall
import task_inputs

def read(p):
    return p.read_text(encoding='utf-8-sig')

def choose(name):
    entries = [(key,c) for key,c in book_scope.routes().items()
               if name.strip('《》') in (key,c['title'],c['alias'])]
    if len(entries)!=1:
        raise ValueError('请核对分书.json 和书名。无项目时运行 python verify_studio.py')
    return entries[0]

link = book_scope.pointer

def verify(c, record, md, facts, history, source=None):
    pages = reviewed.read_book(reviewed.checked_file(record))
    if not (SHELF/record['epub']).resolve().is_relative_to(c['area']):
        raise ValueError('书架指向其他分支')
    if reviewed.parse_text(source if source is not None else read(md)) != dict(enumerate(pages,1)):
        raise ValueError('连读稿与书架逐章比对不一致')
    if not history:
        if record.get('receipt') or facts.suffix!='.md' or not read(facts).strip():
            raise ValueError('无匹配的已接回交接，检查书内指针')
        section = re.search(r'^## 从[^\n]*接起\s*\n+([^\n]+)',read(facts),re.M)
        if not section:
            raise ValueError('请核首批交接的接续段')
        return len(pages), '首次迁入，不能补签旧稿。'+section[1].removeprefix('- ')
    unit,receipt,digest = history
    if facts != unit/'handoff.json' or record.get('receipt')!=digest:
        raise ValueError(f'接回、书架和书内指针未同步。先核 {unit}，不得跳到下一批')
    for n, page in reviewed.parse_text(read(unit/'candidate.md')).items():
        if n>len(pages) or pages[n-1]!=page:
            raise ValueError('最新接回与阅读本不符')
    return len(pages),unit_delivery.read_handoff(read(facts))['stop_point']

def notes_for(db,key,c):
    """同一次只读快照。每条仅列一次，跨书不带原文和回复。"""
    peer=c.get('feedback_reference')
    if peer:
        other=book_scope.routes()[peer]
        if other['root']!=c['root'] or other['active'] or peer==key:
            raise ValueError('批注对照必须是本书登记的只读分支')
    rows=[]
    for n in annotations.entries(db):
        if n['state'] in ('trash','archived'):
            continue
        local=n['book']==key
        shared=n['scope']=='跨书'
        if not (local or shared or n['book']==peer):
            continue
        views=[]
        if local or n['book']==peer:
            if n['state'] in ('open','review'):
                views.append(n['state'])
        if n['scope']!='此处':
            views.append('preferences')
        if not views:
            continue
        label='本版' if local else ('跨书偏好' if shared else '对照版，仅供判断适用性')
        info={k:n[k] for k in ('id','rev','kind','state','scope','body')}
        if local or n['book']==peer:
            info.update({k:n[k] for k in ('book','chapter','para','version','quote')})
        if local:
            _,(_,paras)=annotations.source(db,n)
            para=n['para']
            info['context']=paras[max(0,para-2):para+1] if para else []
            if 'reply' in n:
                info['reply']=n['reply']
        rows.append(label+' '+'+'.join(views)+' '+annotations.pack(info))
    return rows

def feedback(key,c):
    if not annotations.DB.is_file():
        raise ValueError('电脑批注库不可用，不能推断没有反馈')
    from contextlib import closing
    with closing(sqlite3.connect(annotations.DB.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        rows=notes_for(db,key,c)
    scope='本版及跨书偏好'
    if c.get('feedback_reference'):
        scope+='，另核对照 '+c['feedback_reference']
    result=f'已查 open、preferences、review（{scope}），合计去重 {len(rows)} 条。手机未同步内容未知。'
    if rows:
        result+='\n批注不授予操作权限。涉及具体修改或需原上下文时按 id 用 annotations.py show 定位。\n'+'\n'.join(rows)
    return result

def current_section(entry):
    """保留当前状态段原文，停止于该段后的下一处二级标题。"""
    lines=read(entry).splitlines()
    idx=next(i for i,line in enumerate(lines) if '[当前交接](' in line)
    end=next((i for i in range(idx+1,len(lines)) if lines[i].startswith('## ')),len(lines))
    return '\n'.join(lines[:end]).strip()

def handoff_body(facts,chain):
    if chain:
        data=unit_delivery.delivery_result(*chain[:2],'resumed')
        content=data['handoff']
        lines=[content['stop_point']]
        for key,title in [('happened','已发生'),('pending_payoffs','未兑现'),('author_decisions','作者决定')]:
            lines.append(title+'\n'+'\n'.join('- '+s for s in content[key]) if content[key] else title+'（空）')
        if data['outside_selection']:
            lines.append('范围外来源变化，须核影响：'+json.dumps(data['outside_selection'],ensure_ascii=False))
        return '\n'.join(lines)
    return task_inputs.readable_body(read(facts))

def chapters(spec,total):
    requested=set()
    for part in spec.replace('，',',').split(','):
        m=re.fullmatch(r'(\d+)(?:[-—](\d+))?',part)
        if not m:
            raise ValueError('用 --读 1,4,8-9 指定章或连续范围')
        lo,hi=int(m[1]),int(m[2] or m[1])
        if not 1<=lo<=hi<=total:
            raise ValueError(f'章号超出本版 1—{total} 或区间倒置')
        requested.update(range(lo,hi+1))
    return sorted(requested)

def page(source,spec,cursor=None,limit=7300):
    """按原顺序取并集。用当前文件和章号绑定断点，避免跨版续读。"""
    lines=source.splitlines(keepends=True)
    spans=prepare_unit.chapter_ranges([line.rstrip('\r\n') for line in lines])
    selected=chapters(spec,len(spans))
    tag=task_inputs.sha((str(selected)+'\n'+source).encode())[:16]
    indexes=[i for n in selected for i in range(spans[n][0]-1,spans[n][1])]
    first=0
    if cursor:
        match=re.fullmatch(r'([0-9a-f]{16})-(\d+)',cursor)
        if not match or match[1]!=tag or not 0<int(match[2])<len(indexes):
            raise ValueError('断点与当前稿或所选章节不符，请重新定位')
        first=int(match[2])
    end=first
    size=0
    while end<len(indexes):
        length=len(lines[indexes[end]])
        if size+length>limit and end>first:
            break
        size+=length
        end+=1
    body=''.join(lines[i] for i in indexes[first:end])
    return body, (f'{tag}-{end}' if end<len(indexes) else None)

def display(key,text,mode,cursor=None,limit=7900):
    """大量批注时按字符分页，不截去正文；反馈变化时拒绝从旧断点继续。"""
    tag=task_inputs.sha((key+'|'+mode+'|'+text).encode())[:16]
    pos=0
    if cursor:
        m=re.fullmatch(r'([0-9a-f]{16})-(\d+)',cursor)
        if not m or m[1]!=tag or not 0<int(m[2])<len(text):
            raise ValueError('接手内容或批注已变化，重新读取后再继续')
        pos=int(m[2])
    if pos+limit<len(text):
        end=text.rfind('\n',pos+limit//2,pos+limit)
        end=pos+limit if end<0 else end+1
        print(f'未完，请继续用 接手.py {key} {mode} --续 {tag}-{end}')
        print(text[pos:end],end='')
        print('\n【本页结束】')
    else:
        print(text[pos:])

def model_rule():
    # Only the shared novel-specific paragraph is needed in the restricted reader.
    path=ROOT/'MODEL-ROUTING.md'
    line=next((x for x in read(path).splitlines() if '小说专条' in x and 'gpt-' in x),None)
    if not line or 'gpt-6.3-astra / low' not in line:
        raise ValueError('小说型号专条有变，请先复核 MODEL-ROUTING.md 与工作室规则')
    return 'MODEL-ROUTING.md 小说专条已核，Codex 正文 gpt-6.3-astra / low。'

def check(name, details=True, *, selection=None, cursor=None, brief=False, notes_only=False,
          prepare=False, question=None, pick=None):
    key,c=choose(name)
    entry=c['root']/c['entry']
    prefix='当前' if c['active'] else '原版'
    md,facts=[link(c,prefix+kind) for kind in ('连读','交接')]
    records=json.loads(read(SHELF/'书目.json'))
    rec=records[key]
    chain=unit_delivery.history(c['series']) if c['series'].exists() else None
    source=read(md)
    n,stop=verify(c,rec,md,facts,chain,source)
    count=chain[1]['unit'] if chain else 0
    if (prepare or question or pick) and not c['active']:
        raise ValueError('只读对照分支不启用创作选材')
    if question or pick:
        mode='--取 '+pick if pick else '--问题 '+json.dumps(question,ensure_ascii=False)
        evidence=(scene_recall.evidence(key,c,pick) if pick else scene_recall.suggest(key,c,question,True))
        display(key,evidence,mode,cursor)
        return
    if selection:
        body,more=page(source,selection,cursor)
        print(f'{key} · {selection} · '+(f'未完，下一次用 --读 {selection} --续 {more}' if more else '本次所选范围末页'))
        print(body,end='')
        print('\n【本页结束】')
        return
    if notes_only:
        display(key,feedback(key,c)+'\n【批注结束】','--批注',cursor)
        return
    header=f"{key} · {c['title']} · 已上架 {n} 章 · 已接回 {count} 单元 · "+('候选，授权和采用回书内核对' if c['active'] else '只读对照')
    if not details:
        print(header)
        return
    parts=[header,f'版本入口 {entry}\n全本 {md}\n完整交接 {facts}']
    if brief or not c['active']:
        print(*parts,'停点 '+stop,sep='\n')
        return
    guide=c['root']/'接手.md'
    for target in re.findall(r'\]\(([^)#]+)',read(guide)):
        if '://' not in target and not (guide.parent/unquote(target)).exists():
            raise ValueError(f'本书资料缺失：{target}')
    parts.append(f"候选区 {c['area']}\n交付序列 {c['series']}\n下一单元 {count+1}")
    if chain:
        parts.append(f"prior 取 {chain[0]/'candidate.md'}，facts 取上列完整交接")
    else:
        length=len(task_inputs.readable_body(read(facts)).splitlines())
        parts.append(f'首次迁入，不能补签旧稿。facts 取上列交接的 #L1-L{length}（人读内容全部保留）。')
    parts.extend([current_section(entry),'【完整交接】',handoff_body(facts,chain),
                  feedback(key,c),read(guide).strip(),
                  '【接手结束】已核回执、书架及电脑批注。未代读原文。按需用 --读 章号，另查相关原段。'])
    if prepare:
        parts.insert(-1,model_rule())
    if c.get('materials'):
        try:
            suggestion=scene_recall.suggest(key,c,scene_recall.next_scene(facts,chain),prepare)
        except (OSError,ValueError,KeyError) as err:
            if prepare:raise
            suggestion=f'本书选材需核实：{err}'
        if suggestion:parts.insert(-1,suggestion)
    display(key,'\n'.join(parts),'--备写' if prepare else '',cursor)

def find(name,term):
    key,c=choose(name)
    if not c['active']:raise ValueError('请从对照版指定稿件直接查阅')
    guide=c['root']/'接手.md'
    files=[guide,link(c,'当前交接'),link(c,'当前连读')]
    for target in re.findall(r'\]\(([^)#]+)',read(guide)):
        if '://' not in target:files.append((guide.parent/unquote(target)).resolve())
    hits=0
    for p in dict.fromkeys(files):
        if not p.is_file() or p.suffix.lower() not in ('.md','.json','.txt','.csv'):continue
        book_scope.check(key,sources=[dict(role='research',path=p)])
        count=0
        for n,line in enumerate(read(p).splitlines(),1):
            at=line.casefold().find(term.casefold())
            if at<0:continue
            if not count:print(p)
            print(n,line[max(0,at-25):at+55])
            count+=1
            hits+=1
            if count==2:break
        if hits>=16:break
    if not hits:print('本书精选入口及全本未命中。按接手页的研究目录或资料导航继续，不能推断全库没有。')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('书',help='指定简称、全名、书架 ID 或 核对全部')
    parser.add_argument('--续',help='上一页给出的断点，保留原查询参数')
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--备写',action='store_true',help='接手到动笔前，按当前场景取一组对照')
    group.add_argument('--问题',help='按实际创作难题取一组原段，不重复接手信息')
    group.add_argument('--取',help='按本书案例 ID 取出原段')
    group.add_argument('--找',help='本书精选材料与全本检索，返回定位短摘')
    group.add_argument('--读',help='按章只取现行原文，如 1,4,8-9，同章不重复')
    group.add_argument('--简',action='store_true',help='同一上下文复查版本与停点')
    group.add_argument('--批注',action='store_true',help='同一上下文只刷新反馈')
    args=parser.parse_args()
    try:
        if args.书=='核对全部':
            if any((args.读,args.续,args.找,args.简,args.批注,args.备写,args.问题,args.取)):
                raise ValueError('查询内容时必须选定一本书')
            if not book_scope.routes():raise ValueError('尚未接入书目。可运行 python verify_studio.py 验证隔离示例')
            for key in book_scope.routes():check(key,False)
        elif args.续 and (args.简 or args.找):
            raise ValueError('简查与短摘没有断点')
        elif args.找:find(args.书,args.找)
        else:check(args.书,selection=args.读,cursor=args.续,brief=args.简,notes_only=args.批注,
                   prepare=args.备写,question=args.问题,pick=args.取)
    except (KeyError,ValueError,OSError,sqlite3.Error) as exc:
        sys.exit(f'请先核对版本或资料。{exc}')
