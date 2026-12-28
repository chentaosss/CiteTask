"""在隔离实例里观测检索和生成的返回值，不改变调用参数、输出或排序。"""
import sys,time,json,re,hashlib,unicodedata,datetime
from app import semantic,generation,db
from app.models import Memory
from flask_jwt_extended import create_access_token

def hashfile(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def norm(s):return re.sub(r'\s+','',unicodedata.normalize('NFKC',s or '')).casefold()
def labels(items):
    values=[]
    for r in items:
        label=key[r['chunk_id']]
        doc,num=label.split('.')
        assert parts[doc][num]==r['content']
        values.append(label)
    return values

def observe(frame,event,value):
    if event=='return' and value is not None:
        if frame.f_code is semantic.search.__code__:trace['retrieved']=labels(value['items'])
        elif frame.f_code is generation.context.__code__:trace['selected']=labels(value[0])

def assess(c,r):
    if r['http']!=200:return ['接口异常']
    if 'want' in c:
        if c['want']==r['suggestion']:return []
        return ['误提取' if not c['want'] else '摘录不同' if r['suggestion'] else '漏提取']
    gold=set(c['gold'])
    scope={v.split('.')[0] for v in gold} if gold else {c['scope']}
    errors=[]
    actual=set(r['citations'])
    if any(v.split('.')[0] not in scope for v in actual):errors.append('跨源引用')
    if not gold:
        if r['status'] not in ('insufficient','needs_review') or actual or r['answer']:errors.append('应拒答')
        return errors
    if r['status']!='answered':return errors+['漏答' if r['status'] in ('insufficient','needs_review') else '生成异常']
    if not gold.issubset(actual):errors.append('证据缺失')
    if any(not re.search(t,norm(r['answer'])) for t in c['terms']):errors.append('事实待核')
    return errors

seal=json.loads((here/'seal.json').read_bytes())
for f,v in seal['files'].items():assert hashfile(here/f)==v,f
assert hashfile(local/'parts.json')==seal['parts']
cases=json.loads((here/'cases.json').read_bytes())
assert len(cases)==seal["count"]
client=app.test_client()
with app.app_context():
    headers={'Authorization':'Bearer '+create_access_token(identity=str(owner))}
    assert not db.session.scalar(db.select(db.func.count()).select_from(Memory))
context=''
with (here/'results.jsonl').open('x',encoding='utf8') as out:
 for ix,c in enumerate(cases):
    group=c.get('dialogue')
    if not group or group!=cases[ix-1].get('dialogue'):context=''
    memory='want' in c
    payload={'query':c['q']}
    if not memory:payload['context']=context
    path='/api/memories/suggest' if memory else '/api/qa'
    trace={'retrieved':[],'selected':[]}
    start=time.perf_counter()
    sys.setprofile(observe)
    try:
        res=client.post(path,headers=headers,json=payload)
    finally:
        sys.setprofile(None)
    ms=round(1000*(time.perf_counter()-start))
    body=res.get_json(silent=True) or {}
    d=body.get('data') or {}
    r=dict(id=c['id'],http=res.status_code,ms=ms,status=d.get('status','memory' if memory else 'error'),message=body.get('message',''),**trace)
    if memory:
        r['suggestion']=d.get('suggestion') or ''
    else:
        r.update(citations=labels(d.get('citations',[])),candidates=labels(d.get('candidates',[])),answer=d.get('answer') or '',resolved=d.get('resolved_query',''),timing=d.get('timing_ms'),has_context=bool(context))
        if d.get('context'):context=d['context']
        elif d.get('status')=='sources_changed':context=''
    r['errors']=assess(c,r)
    out.write(json.dumps(r,ensure_ascii=False)+'\n')
    out.flush()
    if (ix+1)%10==0:print('completed',ix+1,c['id'],ms,flush=True)
with app.app_context():
    assert not db.session.scalar(db.select(db.func.count()).select_from(Memory))
print("finished",hashfile(here/'results.jsonl'))
