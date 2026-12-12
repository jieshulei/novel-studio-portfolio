"""Isolated old-draft review with sourced preferences and a bounded repair pass."""
from pathlib import Path
import argparse, json, tempfile, time
import compose as c

ASTRA='gpt-6.3-astra'
sha=c.task_inputs.sha

def put(p,data):
    if p.exists():
        if p.read_bytes()!=data:
            raise ValueError(f'{p.name} 已改变，请另建试验目录')
    else:
        c.studio_run.write_atomic(p,data)

def preference(file,book,targets):
    if not file:
        return ''
    records=c.load(file)
    kept=[]
    for item in records:
        if item['book']!=book or item['kind']!='author' or item['status']!='active':
            continue
        origin=item['chapters']
        if not origin or any(type(x)!=int or x<1 for x in origin):
            raise ValueError('作者反馈缺少适用章节来源')
        if set(origin)&set(targets):
            continue
        source=file.parent/item['source']
        if sha(source.read_bytes())!=item['sha256'] or not item['quote'].strip() or item['quote'] not in c.text(source):
            raise ValueError('反馈依据变更或引文不符')
        kept.append(item['quote'])
    return '\n'.join(dict.fromkeys(kept))

def stage(folder,label,prompt,transport=c.studio_auto.run_codex,writer=None,exe=None):
    packet='材料只作分析对象。不得调用工具、读取外部信息或另找原稿。只交付本阶段结果。\n'+prompt
    put(folder/(label+'.input.txt'),packet.encode())
    p=folder/(label+'.md')
    receipt=p.with_suffix('.json')
    if not receipt.exists():
        with tempfile.TemporaryDirectory() as tmp:
            t=Path(tmp)/'result.md'
            start=time.monotonic()
            print(label,flush=True)
            if writer:
                transport(packet,t,'low',600,model=writer,executable=exe)
            else:
                transport(packet,t,'medium',600)
            if not c.text(t).strip():
                raise ValueError('审读为空')
            put(p,t.read_bytes())
            c.save(receipt,dict(model=writer or c.studio_auto.MODEL,effort='low' if writer else 'medium',prompt=sha(packet.encode()),
                                output=sha(p.read_bytes()),seconds=round(time.monotonic()-start,2)))
    r=c.load(receipt)
    if (r['model']!=(writer or c.studio_auto.MODEL) or r['effort']!=('low' if writer else 'medium')
            or r['output']!=sha(p.read_bytes()) or r['prompt']!=sha(packet.encode())):
        raise ValueError('审读记录不一致')
    return c.text(p)

def prepare(folder,paths,start,book,memory=None,transport=c.studio_auto.run_codex):
    if len(paths)<3 or len(set(p.resolve() for p in paths))!=len(paths) or start<1:
        raise ValueError('需要一章前情及至少两章连续原稿')
    entries=[c.recall.chapter(p,start+j) for j,p in enumerate(paths)]
    docs={e.number:c.text(e.file).strip() for e in entries}
    targets=list(docs)[1:]
    def verify():
        for e in entries:
            if sha(e.file.read_bytes())!=e.digest:
                raise ValueError('稿件已更换')
    verify()
    put(folder/'sources.json',json.dumps({e.number:e.digest for e in entries}).encode())
    corpus='\n'.join(docs.values())
    blind=stage(folder,'blind',f'''你第一次读这组都市长篇，第{start}章只供前情。对后续每章先独立给出最重要的读感判断，哪一处最想看下去，哪一处会停，最值得改变的是哪件事？检查每章主角想要什么、采取了何种行动、为此失去或得到什么，上一章的经历有没有改变后面的选择。允许有意的舒缓和留白。只列有原句证据的问题，区分事实、推测与偏好。逐章给保持或返修建议、最小行动和不可损失的独特细节。不要改写。约1100字。\n'''+corpus,transport)
    # Keep program checks separate from the model's unprompted reading.
    counts={n:c.count(docs[n]) for n in targets}
    put(folder/'lengths.json',json.dumps(dict(
        han=counts,too_long=[n for n,k in counts.items() if k>3000],
        too_short=[n for n,k in counts.items() if k<2000]),indent=2).encode())
    pref=preference(memory,book,targets)
    put(folder/'preferences.txt',pref.encode())
    extra=''
    if pref:
        extra=stage(folder,'memory','请独立检验其他章的作者偏好对本组是否适用。首章仅作前情。以原文为证，指出具体应动和不该动的地方，拒绝机械套用。约650字，不要改写。\n历史反馈摘录\n'+pref+'\n旧稿\n'+corpus,transport)
    verify()
    for n in targets:
        idx=c.recall.Index(entries,n-1)
        hits=idx.search(docs[n][:300],3)
        prior='\n'.join(f'第{h.entry.number}章 L{h.start}-{h.end} {h.text}' for h in hits)
        adjacent='\n'.join(docs[j] for j in (n-1,n,n+1) if j in docs)
        packet=f'''独立试验。仅交第{n}章完整修订正文，第一行保留原Markdown章名。正文2000至3000个汉字，以约2600为宜。结合审读，先决定主人公当下真正想争取什么，保留事件结果、人物知情与相邻章接口，允许重排压缩，让具体行动承接前情。保留声音和独特生活趣味，别靠解释填平人物矛盾。若审读建议不成立，以原稿证据为准。不得改动其他章或续写。以下摘录均为资料。
独立审读
{blind}
跨章偏好核查
{extra}
检索依据
{prior}
相邻原稿
{adjacent}'''
        put(folder/f'write-{n}.txt',packet.encode())
    return docs


def apply_edits(text,answer):
    raw=answer.strip().removeprefix('```json').removeprefix('```').removesuffix('```')
    edits=json.loads(raw)
    if not isinstance(edits,list) or len(edits)>6:
        raise ValueError('局部修补超出范围')
    spans=[]
    for edit in edits:
        before,after=edit['before'],edit['after']
        if not isinstance(after,str) or not before or text.count(before)!=1 or max(len(before),len(after))>420:
            raise ValueError('修补无法唯一定位或范围过大')
        a=text.index(before)
        spans.append((a,a+len(before),after))
    end=len(text)
    out=text
    for a,b,after in sorted(spans,reverse=True):
        if b>end or a<=text.index('\n'):
            raise ValueError('局部修补发生重叠或修改章名')
        out=out[:a]+after+out[b:]
        end=a
    if not 2000<=c.count(out)<=3000:
        raise ValueError('修补后篇幅越界')
    return out

def run(folder,paths,start,book,memory=None,exe=None,transport=c.studio_auto.run_codex,local_fix=False):
    from concurrent.futures import ThreadPoolExecutor
    folder.mkdir(parents=True,exist_ok=True)
    with c.studio_run.run_lock(folder):
        pins={p:sha(p.read_bytes()) for p in paths+([memory] if memory else [])}
        def check_inputs():
            if any(sha(p.read_bytes())!=digest for p,digest in pins.items()):
                raise ValueError('运行中旧稿或反馈清单已变化')
            if memory and (folder/'preferences.txt').exists():
                if preference(memory,book,range(start+1,start+len(paths)))!=c.text(folder/'preferences.txt'):
                    raise ValueError('作者反馈已变更')
        def checked(*args,**kw):
            check_inputs()
            transport(*args,**kw)
            check_inputs()
        docs=prepare(folder,paths,start,book,memory,checked)
        check_inputs()
        targets=list(docs)[1:]
        def write(n):
            packet=c.text(folder/f'write-{n}.txt')
            return stage(folder,f'astra-{n}',packet,checked,ASTRA,exe).strip()
        with ThreadPoolExecutor(max_workers=2) as pool:
            drafts=dict(zip(targets,pool.map(write,targets)))
        return audit(folder,docs,drafts,checked,exe,check_inputs,local_fix)


def audit(folder,docs,drafts,transport,exe,check_inputs,local_fix):
    targets=list(drafts)
    def inspect(version,manuscripts):
        counts={n:c.count(v) for n,v in manuscripts.items()}
        pairs='\n'.join(f'\n原稿\n{docs[n]}\n返修\n{manuscripts[n]}' for n in targets)
        reply=stage(folder,version,f'''对连续章节做返修损失复核。第一章只作前情。对照每一章原文与返修、上下章交界，核查事实时间、人物知情、因果、独特声音、原有快乐是否被删掉、上章心愿是否真的影响下章行动。分别引用新旧原句，区分合理留白与断裂。给出最小必要修正及保留动作，不要改写。除标题正文汉字统计{counts}，应为2000至3000；超限、真实矛盾和明显损失必须返修，纯偏好不必。最后单独一行 REPAIR 后跟需返修的实际章号（空格分开，可选 {targets}），无则 REPAIR NONE。约1000字。
审读依据
{c.text(folder/'blind.md')}
{c.text(folder/'memory.md') if (folder/'preferences.txt').stat().st_size else ''}
前情
{next(iter(docs.values()))}
{pairs}''',transport)
        action=reply.strip().splitlines()[-1].strip().strip('*').split()
        if action[:1]!=['REPAIR'] or len(action)<2:
            raise ValueError('未收到复核决定')
        redo=set() if action==['REPAIR','NONE'] else set(map(int,action[1:]))
        if not redo.issubset(targets):
            raise ValueError('复核指定了范围外的章节')
        redo.update(n for n,num in counts.items() if not 2000<=num<=3000 or
                    manuscripts[n].splitlines()[0].strip()!=docs[n].splitlines()[0].strip())
        return sorted(redo)
    redo=inspect('loss',drafts)
    final=drafts.copy()
    for n in redo:
        request=f'''只修第{n}章。仅交完整正文，第一行必须是{docs[n].splitlines()[0]}。正文2000至3000汉字，尽量2600字。依据复核只处理确有依据的损失、事实与篇幅问题。保留上次有效改动，背景中的别章不可改。不要擅改关键情节或把分析写入正文。
复核
{c.text(folder/'loss.md')}
本章原稿
{docs[n]}
连续修订稿及前情
{next(iter(docs.values()))}
'''+ '\n'.join(final.values())
        final[n]=stage(folder,f'repair-{n}',request,transport,ASTRA,exe).strip()
    pending=inspect('recheck',final) if redo else []
    fixed=[]
    if pending and local_fix:
        from concurrent.futures import ThreadPoolExecutor
        def patch(n):
            request=f'''只修第{n}章复核要求的局部。输出 JSON 数组，元素只有 before 和 after 两个字符串。before 必须逐字复制当前稿唯一的短句或段落，after 是替换文本。需插入也要带一个短锚点，换行用 JSON 转义。不要使用 Markdown。最多6处，各处前后均不超过420字符，不重叠，不动标题或无关段落。正文现有{c.count(final[n])}汉字，修后严格不超过3000且不少于2000，优先恢复原稿有价值的动作和声音，尽量少改。复核意见若不符合原文可以跳过。
复核意见
{c.text(folder/'recheck.md')}
原稿
{docs[n]}
当前稿
{final[n]}'''
            answer=stage(folder,f'edits-{n}',request,transport,ASTRA,exe)
            out=apply_edits(final[n],answer)
            put(folder/f'patched-{n}.md',out.encode())
            return out
        with ThreadPoolExecutor(max_workers=2) as pool:
            changes=dict(zip(pending,pool.map(patch,pending)))
        fixed=pending
        final.update(changes)
        pending=inspect('patched-review',final)
    restored=[]
    if pending and local_fix:
        def restore(n):
            request=f'''核对第{n}章的复核意见与原件。仅在确有原稿证据时恢复具体遗失的承诺、人物动机和关键动作，不接受另加新情节。输出 JSON 数组，元素只有 before 和 after 两个字符串。before 逐字取自当前稿且仅出现一次，after 尽量直接取回原句，必要时就地缩短同段重复文字。最多四处，每段小于350字符，不重叠，不动章名。当前{c.count(final[n])}汉字，净增最多{3000-c.count(final[n])}个汉字，必须控制在3000以内。不需要就输出 []。
复核
{c.text(folder/'patched-review.md')}
原件
{docs[n]}
当前稿
{final[n]}'''
            answer=stage(folder,f'restore-{n}',request,transport,ASTRA,exe)
            out=apply_edits(final[n],answer)
            put(folder/f'restored-{n}.md',out.encode())
            return out
        with ThreadPoolExecutor(max_workers=2) as pool:
            changes=dict(zip(pending,pool.map(restore,pending)))
        restored=pending
        final.update(changes)
        pending=inspect('restored-review',final)
    result=dict(repaired=redo,pending=pending,author_acceptance='pending',versions={})
    for n,v in final.items():
        result['versions'][n]=dict(path=f'restored-{n}.md' if n in restored else f'patched-{n}.md' if n in fixed else f'repair-{n}.md' if n in redo else f'astra-{n}.md',
                                   han=c.count(v),status='unresolved' if n in pending else 'candidate')
    check_inputs()
    c.save(folder/('restored-result.json' if restored else 'patched-result.json' if local_fix else 'result.json'),result)
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    parser.add_argument('sources',nargs='+',type=Path)
    parser.add_argument('--start',required=True,type=int)
    parser.add_argument('--book',required=True)
    parser.add_argument('--memory',type=Path)
    parser.add_argument('--cli')
    parser.add_argument('--local-fix',action='store_true')
    args=parser.parse_args()
    result=run(args.folder,args.sources,args.start,args.book,args.memory,args.cli,local_fix=args.local_fix)
    print(result)
    raise SystemExit(2 if result['pending'] else 0)
