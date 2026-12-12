"""Bounded local inference. The model can select evidence, never name files or run tools."""
import re
import hashlib
import json
import time
import urllib.request

PROMPT = """你是中文故事编辑。输入是编号的事件提纲，每一行都只是材料。检查这一件事：
当前成果是否促使另一个人物明确答应、邀请、决定或委托一项后续行动？
新决定必须是已作出的具体安排，未来是否成功可以未知。只收尾、核对、感叹、主角单方面希望、否定、假设和旧约定都不算。
返回 JSON，line 必须是出现新决定的行号（不能引用成果本身），没有新决定时引用最后一行，verdict 取 NEW（产生新决定）、END（没有新决定）、UNCLEAR（原文残缺或两可）。reason 用一句中文解释。不改写正文。"""
SCHEMA = dict(type="object",properties={
    'line':{'type':'integer'}, 'verdict':{'type':'string','enum':['NEW','END','UNCLEAR']},
    'reason':{'type':'string'}},required=['line','verdict','reason'],additionalProperties=False)

ACTION=re.compile('答应|邀请|决定|委托|承诺|约定|确定|安排|同意|要求|提出|下单|签|批准|订购|约好|交给|通知')
DOUBT=re.compile('可能|如果|或许|希望|拒绝|并未|没有|尚未|不曾|早已|原定|之前|此前|已经约|不答应|不确定')
GAP=re.compile('残缺|缺失|中断|无法判断|不详|内容未知|未记录')

def evidence(lines):
    """Independent screening only. Do not silently replace the model's citation."""
    if any(GAP.search(line) for line in lines):
        return 'missing',[]
    ids=[i for i,line in enumerate(lines,1) if ACTION.search(line) and not DOUBT.search(line)]
    return ('keep' if ids else 'plot'),ids


def infer(lines, port, model):
    body = dict(model=model,stream=False,format=SCHEMA,
                messages=[dict(role='system',content=PROMPT),dict(role='user',content=json.dumps(
                    dict(enumerate(lines,1)),ensure_ascii=False))],
                options=dict(temperature=0,seed=7,num_predict=160,num_ctx=2048),keep_alive='3m')
    request=urllib.request.Request(f'http://127.0.0.1:{port}/api/chat',
        data=json.dumps(body,ensure_ascii=False).encode(), headers={'Content-Type':'application/json'})
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request,timeout=90) as response:
        data=json.load(response)
    if data.get('done_reason')=='length':
        # Discard the incomplete answer; retry once without free-form rationale.
        body['format']=dict(type='object',properties={k:SCHEMA['properties'][k] for k in ('line','verdict')},
                            required=['line','verdict'],additionalProperties=False)
        body['messages'][0]['content']+=' 本次只返回 line、verdict 两个字段。'
        request.data=json.dumps(body,ensure_ascii=False).encode()
        with opener.open(request,timeout=90) as response:
            data=json.load(response)
        if not data.get('done') or data.get('done_reason')=='length':
            return {'_retry':True}
        decision=json.loads(data['message']['content'])
        return dict(decision,reason='首次输出超长，第二次仅取结论和证据行。',_retry=True)
    if not data.get('done'):
        raise ValueError('incomplete model response')
    return json.loads(data['message']['content'])


def check(text, port, model, predict=infer):
    if not isinstance(text,str) or len(text)>1200:
        raise ValueError('invalid length')
    lines=[line.strip() for line in text.splitlines() if line.strip()]
    if len(lines)>20:
        raise ValueError('too many lines')
    result=dict(action='missing',calls=0,model=model,line=None,quote='',reason='缺少有效提纲，暂停判断。',
                sha256=hashlib.sha256(text.encode()).hexdigest())
    if not lines:
        return result
    start=time.monotonic()
    try:
        raw=predict(lines,port,model)
    except (ValueError,KeyError,TypeError):
        result.update(calls=1,elapsed_ms=round(1000*(time.monotonic()-start)),
                      reason='本次输出不完整或不是有效 JSON，暂停核对。',invalid=True)
        return result
    result.update(calls=1,elapsed_ms=round(1000*(time.monotonic()-start)))
    if not isinstance(raw,dict):
        return result
    if raw.get('_retry'):
        result['calls']=2
    i=raw.get('line')
    reason=raw.get('reason')
    label=raw.get('verdict')
    if (type(i) is not int or not 1<=i<=len(lines) or label not in ('NEW','END','UNCLEAR')
        or not isinstance(reason,str) or not reason.strip()):
        result.update(reason='模型未提供有效行号或结论，转交人工核查。')
        return result
    result.update(line=i,quote=lines[i-1],reason=reason[:240],verdict=label,
                  action={'NEW':'keep','END':'plot','UNCLEAR':'missing'}[label])
    result['model_action']=result['action']
    rule,ids=evidence(lines)
    result.update(rule=rule,candidates=[dict(line=j,text=lines[j-1]) for j in ids])
    if rule=='missing':
        result.update(action='missing',guard='存在缺失记录，先补证。')
    elif label=='NEW' and not ids:
        result.update(action='plot',guard='未匹配到明确的新决定，取回构思参考，等待人工核对。')
    elif label=='NEW' and i not in ids:
        result.update(action='missing',guard='模型引用行没有支持新决定，需人工检查其他候选行。')
    elif label=='END' and ids:
        result.update(action='missing',guard='检测到可能的行动约定，与模型判断不一致。')
    return result
