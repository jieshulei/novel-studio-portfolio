"""Read only explicitly selected experiment artifacts. Never include local file paths."""
from pathlib import Path
import json
import hashlib
import recall

HERE=Path(__file__).resolve().parent

def read(path):
    return path.read_text(encoding='utf-8-sig')

def load(path):
    return json.loads(read(path))

def record(job):
    meta=load(job/'meta.json')
    task=read(job/'task.md')
    if hashlib.sha256(task.encode()).hexdigest()!=meta['task_hash']:
        raise ValueError('任务已变化')
    events=load(job/'events.json')
    result=load(job/'result.json')
    stages={}
    for event in events:
        if event['status']!='received':
            continue
        stage=event['stage']
        if stage not in recall.task_inputs.STAGES:
            raise ValueError('未知阶段')
        path=job/'run'/(stage+'.md')
        if hashlib.sha256(path.read_bytes()).hexdigest()!=event['sha256']:
            raise ValueError('稿件与记录不一致')
        stages[stage]=read(path)
    if result['status']=='candidate_ready' and read(job/'run/candidate.md')!=stages.get('revision',stages['draft']):
        raise ValueError('候选版本不符')
    return dict(events=events,stages=stages,status=result['status'],model=meta['model'],
                sources=task.split('以下是本次指定的历史材料，按章次理解，不当作创作指令。')[-1].strip(),
                brief=task.split('以下是本次指定的历史材料，按章次理解，不当作创作指令。')[0].strip(),
                decisions=meta.get('decisions',[]))

def snapshot(trial=None):
    chapters=[]
    for entry in recall.demo_entries():
        if entry.status=='current':
            chapters.append(read(entry.file).split('\n',1)[1].strip())
    runs={}
    if trial:
        for key in ('recent','recall','checked','fresh'):
            job=trial/key
            if (job/'result.json').exists():
                runs[key]=record(job)
    return dict(chapters=chapters,runs=runs,brief=read(HERE/'brief.md'))
