"""Local, source-bound chapter retrieval. Baselines never issue writing packets."""
import argparse
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
import json
import math
from pathlib import Path
import re
import sys
import unicodedata

ROOT=Path(__file__).resolve().parent.parent
TOOLS=ROOT/'SKILL/fanqie-fiction-studio/scripts'
sys.path.insert(0,str(TOOLS))
import task_inputs


@dataclass(frozen=True)
class Chapter:
    file: Path
    number: int
    start: int
    end: int
    status: str
    digest: str


@dataclass(frozen=True)
class Passage:
    entry: Chapter
    start: int
    end: int
    text: str
    terms: Counter


def chapter(path,number,start=1,end=None,status='current'):
    path=Path(path).resolve()
    raw=path.read_bytes()
    return Chapter(path,number,start,len(raw.decode('utf-8-sig').splitlines()) if end is None else end,
                   status,task_inputs.sha(raw))


def terms(text):
    words=re.findall(r'[一-鿿]+|[a-z0-9]+',unicodedata.normalize('NFKC',text).lower())
    for w in words:
        if w.isascii():
            yield w
        else:
            yield from (w[i:i+2] for i in range(len(w)-1))


def validate(entries):
    seen=set()
    spans={}
    for e in entries:
        if not all(type(i) is int and i>0 for i in (e.number,e.start,e.end)) or e.end<e.start:
            raise ValueError('章节或行号无效')
        if e.status not in ('current','retired','candidate','plan'):
            raise ValueError('未知版本状态')
        if e.status=='current':
            if e.number in seen:
                raise ValueError('同一章节有多个现行版本')
            seen.add(e.number)
        for start,end in spans.setdefault(e.file,[]):
            if e.start<=end and start<=e.end:
                raise ValueError('同一文件的章节行号重叠')
        spans[e.file].append((e.start,e.end))


class Index:
    def __init__(self,entries,cutoff,mode='filtered'):
        entries=list(entries)
        validate(entries)
        if type(cutoff) is not int or cutoff<1 or mode not in ('recent','all','filtered'):
            raise ValueError('截止章节或检索方式无效')
        self.mode,self.cutoff=mode,cutoff
        self.manifest=None
        self.docs=[]
        self.sources={}
        self.df=Counter()

        @lru_cache(None)
        def contents(path):
            raw=path.read_bytes()
            return task_inputs.sha(raw),raw.decode('utf-8-sig').splitlines()

        for entry in entries:
            if mode!='all' and (entry.status!='current' or entry.number>cutoff):
                continue
            digest,lines=contents(entry.file)
            if digest!=entry.digest or entry.end>len(lines):
                raise ValueError('来源或章节边界已变化，需重新确认版本')
            self.sources[entry.file]=digest
            ids=[i for i in range(entry.start,entry.end+1) if lines[i-1].strip()
                 and not lines[i-1].lstrip().startswith('#')]
            for pos in range(0,len(ids),2):
                left,right=ids[pos],ids[min(pos+2,len(ids)-1)]
                text='\n'.join(lines[left-1:right])
                counts=Counter(terms(text))
                if counts:
                    self.docs.append(Passage(entry,left,right,text,counts))
                    self.df.update(counts.keys())
                if right==ids[-1]:
                    break
        self.mean=sum(d.terms.total() for d in self.docs)/max(1,len(self.docs))

    def verify(self):
        for path,digest in self.sources.items():
            if task_inputs.sha(path.read_bytes())!=digest:
                raise ValueError('索引后原文已换版，停止交付')

    def search(self,query,k=3):
        if not isinstance(query,str) or len(query)>300 or not 1<=k<=10:
            raise ValueError('查询或数量超限')
        keys=sorted(set(terms(query)))
        if not keys:
            return []
        self.verify()
        if self.mode=='recent':
            return sorted(self.docs,key=lambda d:(d.entry.number,d.end),reverse=True)[:k]
        def score(doc):
            total=0.
            for key in keys:
                tf=doc.terms[key]
                if tf:
                    idf=math.log(1+(len(self.docs)-self.df[key]+0.5)/(self.df[key]+0.5))
                    total+=idf*tf*2.2/(tf+1.2*(0.25+0.75*doc.terms.total()/self.mean))
            return total
        ranked=sorted(((score(d),d) for d in self.docs),key=lambda pair:-pair[0])
        return [d for weight,d in ranked[:k] if weight>0]


def demo_entries():
    case=ROOT/'interview/writing_case'
    follow=ROOT/'interview/fixtures/continuity'
    return [chapter(case/'book/current.md',1),chapter(case/'book/retired.md',1,status='retired'),
            chapter(case/'without-follow-up.md',2,status='candidate'),
            chapter(case/'with-follow-up.md',2),chapter(follow/'chapter-3.md',3),
            chapter(follow/'chapter-4.md',4),chapter(case/'plan.md',2,status='plan')]


def package(index,query,folder):
    if index.mode!='filtered':
        raise ValueError('对照检索禁止提交')
    matches=index.search(query)
    if not matches:
        raise ValueError('没有匹配的原文，暂停组包')
    folder=Path(folder).resolve()
    folder.mkdir(parents=True,exist_ok=False)
    task=folder/'question.md'
    task.write_text(f'仅参考第 {index.cutoff} 章及以前的现行选段。请核对原文，仅列依据，不推断尚未发生的事。检索问题如下。\n'+query,encoding='utf-8')
    out=folder/'pending.md'
    selectors=[f'prior={d.entry.file}#L{d.start}-L{d.end}' for d in matches]
    task_inputs.build(argparse.Namespace(task=task,skill=TOOLS.parent/'SKILL.md',input=selectors,
        ledger=None,lesson=[],material=[],output=out))
    index.verify()
    body=out.read_text(encoding='utf-8')
    result=task_inputs.check_content(body)
    _,receipt=task_inputs.decode_receipt(body)
    expected={(str(d.entry.file),d.start,d.end,d.entry.digest) for d in matches}
    actual={(s['path'],s['start'],s['end'],s['file_sha256']) for s in receipt['sources'] if s['role']=='prior'}
    if not result['ok'] or result['outside_selection'] or expected!=actual:
        raise ValueError('来源校验失败')
    if index.manifest:
        edition=dict(sha256=index.sources[index.manifest],cutoff=index.cutoff,
                     packet=task_inputs.sha(out.read_bytes()))
        (folder/'edition.json').write_text(json.dumps(edition),encoding='utf-8')
    out.rename(folder/'input.md')
    return dict(cutoff=index.cutoff,query=query,verified=True,
        excerpts=[dict(chapter=d.entry.number,start=d.start,end=d.end,text=d.text,
                       file=d.entry.file.name,sha256=d.entry.digest) for d in matches])


def verify_packet(folder,manifest=None):
    path=folder/'input.md'
    content=path.read_text(encoding='utf-8')
    check=task_inputs.check_content(content)
    if not check['ok'] or check['outside_selection']:
        raise ValueError('原稿或选段已改变，需重新检索')
    if (folder/'edition.json').exists() or manifest:
        edition=json.loads((folder/'edition.json').read_text(encoding='utf-8'))
        if (not manifest or task_inputs.sha(manifest.read_bytes())!=edition['sha256']
                or task_inputs.sha(path.read_bytes())!=edition['packet']):
            raise ValueError('版本清单或任务已变化，需重新检索')
    return {'verified': True}


def from_manifest(path,cutoff):
    raw=path.read_bytes()
    entries=[Chapter((path.parent/r['file']).resolve(),r['number'],r['start'],r['end'],
                    r['status'],r['sha256']) for r in json.loads(raw.decode('utf-8-sig'))]
    index=Index(entries,cutoff)
    index.manifest=path.resolve()
    index.sources[index.manifest]=task_inputs.sha(raw)
    return index


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('question',nargs='?')
    p.add_argument('--through',type=int)
    p.add_argument('--check',action='store_true')
    p.add_argument('--manifest',type=Path)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    if a.check:
        print(json.dumps(verify_packet(a.output,a.manifest)))
        sys.exit()
    if not a.question or not a.through:
        p.error('请给出查询及 --through 截止章节')
    if a.manifest:
        index=from_manifest(a.manifest,a.through)
    else:
        index=Index(demo_entries(),a.through)
    print(json.dumps(package(index,a.question,a.output),ensure_ascii=False,indent=2))
