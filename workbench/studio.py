"""Offline release builder and localhost workbench. No model or network dependencies."""
import json, sys, tempfile, webbrowser, argparse, hashlib
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parent
CORE = ROOT.parent
sys.path.insert(0,str(CORE/'interview'))
import continuity_replay
import unit_continuity as memory
import studio_auto
import task_inputs
import reviewer
import recall
import desk

CASE = CORE/'interview/writing_case'
def read(p):
    return p.read_text(encoding='utf-8').strip()

def load(p):
    return json.loads(read(p))

def recall_demo(query,cutoff):
    entries=recall.demo_entries()
    unrestricted=recall.Index(entries,cutoff,'all').search(query)
    skipped=[dict(chapter=d.entry.number,file=d.entry.file.name,
                  reason='后文' if d.entry.number>cutoff else
                  {'retired':'旧稿','candidate':'其他候选','plan':'计划'}[d.entry.status])
             for d in unrestricted if d.entry.status!='current' or d.entry.number>cutoff]
    index=recall.Index(entries,cutoff)
    if not index.search(query):
        return dict(query=query,cutoff=cutoff,verified=False,excerpts=[],skipped=skipped)
    with tempfile.TemporaryDirectory() as tmp:
        result=recall.package(index,query,Path(tmp)/'task')
    return dict(result,skipped=skipped)

def snapshot(folder):
    report = load(folder/'report.json')
    report['rejections']['wrong-review']['message']=report['rejections']['wrong-review']['message'].split('：')[0]+'（chapter-4.md）'
    auto = load(folder/'01-writing/report.json')['automation']
    item = report['same_omission']['item']
    promise = item['text']
    if (not report['next_source_check'] or promise in report['same_omission']['legacy_pending']
        or promise not in report['same_omission']['checked_pending']
        or promise not in read(folder/report['next_input']) or len(report['rejections'])!=5
        or auto['candidate_sha256'] != hashlib.sha256((folder/'01-writing/run/candidate.md').read_bytes()).hexdigest()):
        raise ValueError('回放结果与原件不符')
    stages = ['plan','without-follow-up','request-revision','with-follow-up','final-review']
    material = {k:read(CASE/(k+'.md')).split('\n',1)[1].strip() for k in stages}
    return dict(report=report,auto=auto,material=material,raw=load(folder/'fixtures/handoff-2.json'),
                trials=[load(ROOT/name) for name in ('development.json','holdout.json')],
                history=[recall_demo(q,i) for q in ('旧目录第七页在哪里','收音机修好后店主答应了什么','一箱录音带','备用钥匙要交还给谁') for i in range(1,5)],
                reference=read(CASE/'research.md').split('# 另外一条')[0].strip(),
                lesson=read(folder/'05-candidate-lessons.md').splitlines()[-1])

def render(data,book=None,output=None):
    if book is None:
        book=load(ROOT/'book-example.json')
    payload=json.dumps(dict(data,book=book),ensure_ascii=False).replace('<',r'\u003c')
    html=read(ROOT/'view.html')
    for marker,name in [('/*UI*/','ui.js'),('/*REVIEW*/','review.js'),('/*RECALL*/','recall.js'),
                        ('/*DESKCSS*/','desk.css'),('/*DESKJS*/','desk.js'),('<!--DESK-->','desk.html')]:
        html=html.replace(marker,read(ROOT/name))
    (output or ROOT/'index.html').write_text(html.replace('/*DATA*/',payload),encoding='utf-8')

def merge(prior,lines,claim):
    raw=load(CORE/'interview/fixtures/continuity/handoff-2.json')
    raw['pending_payoffs']=lines
    if claim:
        raw['happened'].append(prior['text'])
    try:
        _,lost,_,body=memory.merge_handoff(raw,[prior],{})
        return dict(lost=[x['text'] for x in lost],pending=json.loads(body)['pending_payoffs'])
    except memory.Conflict as err:
        return dict(error=err.issue['message'],code=err.issue['code'])
    except memory.StudioError as err:
        return dict(error=str(err),code='invalid_handoff')

def decide(result):
    if 'error' in result:
        return 'missing'
    if result['lost']:
        return 'fact'
    return 'keep'

def followup(folder,prior,lines,claim):
    result=merge(prior,lines,claim)
    tag=decide(result)
    if tag=='missing':
        return dict(result,tag=tag,trace=['检查交接','暂停补证'],packet=result['error'])
    # Build the actual next task from unresolved obligations, keeping the demo archive immutable.
    payload=dict(source=prior['origin'],pending_payoffs=result['pending'])
    if tag=='fact':
        payload['recovered']=result['lost']
        payload['instruction']='核对来源，未获正文和审读支持的事项继续保留。'
    packet=json.dumps(payload,ensure_ascii=False,indent=2)
    task=folder/'next.json'
    task.write_bytes(packet.encode('utf-8'))
    packet_file=folder/'next-input.md'
    sources=[f'facts={task}']
    lesson=[]
    trace=['检查交接']
    if tag=='fact':
        original=CASE/'handoff.json'
        if any(t not in load(original)['pending_payoffs'] for t in result['lost']):
            raise ValueError('未能在前章核实约定')
        sources.append(f'facts={original}')
        lesson=['LL-001']
        trace.extend(['回查前章','选择 LL-001'])
    else:
        trace.append('沿用交接')
    task_inputs.build(argparse.Namespace(task=CASE/'task-2.md',
        skill=CORE/'SKILL/fanqie-fiction-studio/SKILL.md',input=sources,
        ledger=CASE/'feedback.md',lesson=lesson,material=[],output=packet_file))
    content=packet_file.read_text(encoding='utf-8')
    report=task_inputs.check_content(content)
    if not report['ok'] or report['outside_selection']:
        raise ValueError('委托来源已变化')
    _,receipt=task_inputs.decode_receipt(content)
    trace.extend(['组装下次委托','复验来源'])
    return dict(result,tag=tag,trace=trace,lesson=lesson,
                sources=[Path(s['path']).name for s in receipt['sources']],
                packet=read(task),sha=hashlib.sha256(task.read_bytes()).hexdigest())

def workflow(folder,tag,note):
    """Use an explicit editor diagnosis to select context before the next stage."""
    if tag not in ('plot','fact','style','missing','keep'):
        raise ValueError('未知诊断')
    prompt=read(CASE/'task-1.md')
    evidence={'plot':'research.md','fact':'book/current.md','style':'feedback.md'}
    trace=['审读分流']
    if tag=='missing':
        return dict(trace=trace+['暂停，等待补证'],packet=prompt+'\n缺少原文，未调用写作阶段。',calls=0)
    if tag in evidence:
        file=evidence[tag]
        excerpt=read(CASE/file).split('## LL-002')[0].split('# 另外一条')[0].strip()
        prompt+='\n\n'+file+'\n'+excerpt
        trace.append({'plot':'取回研究，重新构思','fact':'回读现行前文','style':'选入写作经验'}[tag])
    if note:
        prompt+='\n\n作者反馈（本轮）\n'+note
    if tag=='keep':
        return dict(trace=trace+['保留原候选，等待作者采用'],packet=prompt,calls=0)
    task=folder/'task.md'
    task.write_text(prompt,encoding='utf-8')
    # Model output fixtures stay fixed. Only the context and control path vary.
    mapping={'plan':'plan','draft':'without-follow-up','review':'request-revision',
             'revision':'with-follow-up','final-review':'final-review'}
    def reply(stage,body,path,*_):
        if prompt not in memory.normalized(body):
            raise ValueError('输入丢失')
        trace.append(stage)
        path.write_bytes((CASE/(mapping[stage]+'.md')).read_bytes())
    studio_auto.run_auto(folder/'run',task,stop_after='draft',stage_transport=reply)
    trace.append('断点恢复')
    result=studio_auto.run_auto(folder/'run',task,stage_transport=reply)
    return dict(trace=trace+[result['status']],packet=prompt,calls=0)

def diagnose(folder,text,port,model):
    result=reviewer.check(text,port,model)
    result['sources']=[]
    if result['action']=='plot':
        draft=folder/'outline.md'
        draft.write_bytes(text.encode('utf-8'))
        output=folder/'case-input.md'
        task=folder/'request.md'
        task.write_text('核对成果是否改变了人物下一步选择，先提出修改建议，保留原稿。',encoding='utf-8')
        task_inputs.build(argparse.Namespace(task=task,
             skill=CORE/'SKILL/fanqie-fiction-studio/SKILL.md',
             input=[f'prior={draft}',f'research={CASE / "research.md"}#L1-L2'],
             ledger=None,lesson=[],material=[],output=output))
        content=output.read_text(encoding='utf-8')
        check=task_inputs.check_content(content)
        if not check['ok'] or check['outside_selection']:
            raise ValueError('来源变化')
        _,receipt=task_inputs.decode_receipt(content)
        result['sources']=[Path(s['path']).name for s in receipt['sources']]
        result['reference']=task_inputs.parse_input(f'research={CASE / "research.md"}#L1-L2')[1]
    return result

class Handler(BaseHTTPRequestHandler):
    def send(self,content,mime='application/json',code=200):
        self.send_response(code)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(content)))
        self.end_headers()
        self.wfile.write(content)
    def do_GET(self):
        if self.path!='/':
            return self.send_error(404)
        mode=b'review' if self.server.review_port else b'replay'
        self.send((ROOT/'index.html').read_bytes().replace(b'<!--LOCAL-->',b'<meta name="local-api" content="'+mode+b'">'),'text/html')
    def do_POST(self):
        if self.headers.get('Origin')!=self.server.url or self.headers.get('Content-Type')!='application/json':
            return self.send_error(403)
        try:
            size=int(self.headers['Content-Length'])
            if not 0<size<8192:
                raise ValueError()
            obj=json.loads(self.rfile.read(size))
            with tempfile.TemporaryDirectory() as tmp:
                if self.path=='/recall' and type(obj.get('cutoff')) is int and 1<=obj['cutoff']<=4:
                    result=recall_demo(obj['query'],obj['cutoff'])
                elif self.path=='/diagnose' and self.server.review_port:
                    result=diagnose(Path(tmp),obj['text'],self.server.review_port,self.server.model)
                elif self.path=='/merge':
                    lines=obj['text'].splitlines()
                    result=followup(Path(tmp),self.server.prior,[s.strip() for s in lines if s.strip()],obj['claim'])
                elif self.path=='/route':
                    result=workflow(Path(tmp),obj['tag'],obj['note'][:400])
                elif self.path=='/replay':
                    run=Path(tmp)/'replay'
                    continuity_replay.replay(run)
                    result=snapshot(run)
                else:
                    return self.send_error(404)
            self.send(json.dumps(result).encode())
        except Exception as error:
            print(repr(error),file=sys.stderr)
            self.send(b'{"error":"invalid request or replay failure"}',code=400)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--build',action='store_true')
    parser.add_argument('--input',type=Path)
    parser.add_argument('--headless',action='store_true')
    parser.add_argument('--port',type=int,default=0)
    parser.add_argument('--review-port',type=int,help='Opt into local Ollama inference on loopback')
    parser.add_argument('--model',default='novel-review-local:latest')
    args=parser.parse_args()
    if args.build:
        with tempfile.TemporaryDirectory() as tmp:
            folder=args.input or Path(tmp)/'run'
            if not args.input:
                continuity_replay.replay(folder)
            render(snapshot(folder))
    else:
        http=ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
        http.review_port=args.review_port
        http.model=args.model
        http.url='http://127.0.0.1:'+str(http.server_port)
        http.prior=json.loads(read(ROOT/'index.html').split('const DATA=',1)[1].split(';\n',1)[0])['report']['seed']['pending'][0]
        print(http.url,flush=True)
        if not args.headless:
            webbrowser.open(http.url)
        http.serve_forever()
