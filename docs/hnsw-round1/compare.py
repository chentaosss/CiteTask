"""在同一临时实例、同一张图上交替执行原代码与当前代码。先按 README 编码。"""
import re
import sys
from pathlib import Path
from types import ModuleType

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent/'retrieval-study'))
import os
if not os.getenv('CITETASK_STUDY_RUN'):
    raise RuntimeError('请使用独立的 CITETASK_STUDY_RUN')
from common import *
from speed import populate, build, explain
from app import semantic, hybrid, rag, document_scope, embedding_jobs
from flask_jwt_extended import create_access_token
from sqlalchemy import event

baseline = 'c985ccc25813a39203e4d4fc25fa048d55ab41f3'

def old(name):
    path = 'backend/app/'+name+'.py'
    data = subprocess.check_output(['git','show',baseline+':'+path],cwd=ROOT)
    module = ModuleType('app.old_'+name)
    module.__package__ = 'app'
    exec(compile(data,path,'exec'),module.__dict__)
    return module

before = old('semantic')
before.hybrid = old('hybrid')
variants = {'before':before,'after':semantic}
inf,vs,qs = vectors()
digest = inf['models'][ollama.MODEL]
assert inf['models']==read(here.parent/'retrieval-study/results/freeze.json')['models']

def ids(rows):
    return [r['chunk_id'] for r in rows]

def joined(values):
    return ' '.join(map(str,values))

def query(app,version,k,owner,doc,ready,plan=None,stress=False):
    # 只缓存模型编码；完整执行应用的选路、向量/词法两路、邻段、规则重排。
    api = variants[version]
    module = api.hybrid
    scope = document_scope.Scope((doc,) if doc else (), '', ())
    original = module.rerank
    trace = {}
    def capture(topic,dense,sparse,neighbors,terms):
        trace['dense'] = ids(dense)
        trace['all'] = ids(dense+sparse+neighbors)
        return original(topic,dense,sparse,neighbors,terms)
    def observe(conn,cursor,sql,params,context,many):
        if ' <=> ' not in sql or 'ORDER BY' not in sql or 'strpos(' in sql:
            return
        if 'n' in trace:
            trace['retry'] = True
            return
        trace.update(n=cursor.rowcount,route='distance' if 'WITH TIES' in sql else 'exact')
        if plan:
            trace['hnsw'] = explain(cursor.connection,plan,sql,params)
    if stress:
        db.session.execute(db.text('SET LOCAL hnsw.iterative_scan=off'))
    def embedded(texts,model):
        assert texts==[questions[k]['q']] and model==digest
        return [qs[k].tolist()]
    event.listen(db.engine,'after_cursor_execute',observe)
    try:
        with patch.object(module,'rerank',capture),patch.object(ollama,'embed',embedded):
            kw = dict(ready=ready) if version=='after' else {}
            start = ms()
            items = module.retrieve(api._ranked,owner,digest,questions[k]['q'],scope,**kw)
            trace['ms'] = round(ms()-start,3)
    finally:
        event.remove(db.engine,'after_cursor_execute',observe)
    trace['final'] = ids(items)
    return trace

def measure(app,conn,label,owner=1,doc=None,real=False,stress=False):
    allowed = {r[0] for r in conn.execute("""SELECT c.id FROM chunks c JOIN documents d ON c.document_id=d.id
         JOIN chunk_embeddings e ON e.chunk_id=c.id WHERE d.user_id=%s AND (%s::int IS NULL OR d.id=%s::int)
         AND e.model_digest=%s AND e.input_version=1""",(owner,doc,doc,digest))}
    ready,_ = embedding_jobs.coverage(owner,digest)
    db.session.remove()
    assert len(allowed)==ready or doc
    keys = list(questions) if real else sample[::4]
    plans = {}
    for v in variants:
        ex = query(app,v,keys[0],owner,doc,ready,label+'-'+v,stress)
        plans[v] = int(ex['hnsw'])
        print(label,v,ready,ex['route'],plans[v],ex['ms'],flush=True)
    rows = []
    for rep in range(1 if real else 4):
        for i,k in enumerate(keys):
            pair = {}
            for v in list(variants)[::(-1 if (rep+i)%2 else 1)]:
                t = pair[v] = query(app,v,k,owner,doc,ready,stress=stress)
                assert set(t['all']+t['final'])<=allowed and len(t['dense'])==24
                if t.get('retry'):
                    assert t['n']<24
            if not real and rep==0:
                continue
            ref = pair['before']
            for v,t in pair.items():
                if t.get('retry') or t['route']=='exact':
                    assert t['dense']==ref['dense'] and t['final']==ref['final']
                row = dict(scope=label,visible=len(allowed),id=k,rep=rep,variant=v,route=t['route'],
                     plan_hnsw=plans[v],first_n=t['n'],retry=int(t.get('retry',False)),ms=t['ms'],
                     recall24=len(set(t['dense'])&set(ref['dense']))/24,
                     overlap5=len(set(t['final'][:5])&set(ref['final'][:5]))/5,
                     dense=joined(t['dense']),top10=joined(t['final']))
                if real:
                    c = questions[k]
                    top = [chunks[j][2] if j<len(chunks) else 'synthetic.'+str(j)
                           for j in t['final'][:5]]
                    n = len(set(top)&set(c['gold']))
                    row.update(gold=joined(c['gold']),top5=joined(top),recall=n/len(c['gold']),
                               complete=int(n==len(c['gold'])),hit=int(n>0))
                rows.append(row)
        if real or rep:
            write_csv(out/(label+'.csv'),rows)
    print(label,'done',len(rows),flush=True)

def qa(app, large):
    rows = []
    with app.app_context():
        headers = {'Authorization':'Bearer '+create_access_token(identity='1')}
    client = app.test_client()
    with models() as tags:
        assert tags==inf['models']
        ollama.embed(['预热'],digest)
        ollama.chat([{'role':'user','content':'回答好'}],{'type':'object','properties':{'ok':{'type':'boolean'}}})
        for ix,k in enumerate(sample):
            c = questions[k]
            for v in list(variants)[::(-1 if ix%2 else 1)]:
                routes = []
                def watch(conn,cursor,sql,params,context,many):
                    if ' <=> ' in sql and 'ORDER BY' in sql and 'strpos(' not in sql:
                        routes.append('distance' if 'WITH TIES' in sql else 'exact')
                with patch.object(rag,'semantic',variants[v]):
                    event.listen(db.engine,'after_cursor_execute',watch)
                    start = ms()
                    try:
                        reply = client.post('/api/qa',headers=headers,json={'query':c['q']})
                        elapsed = round(ms()-start,3)
                    finally:
                        event.remove(db.engine,'after_cursor_execute',watch)
                assert reply.status_code==200
                r = reply.json['data']
                refs = [chunks[j][2] if j<len(chunks) else 'synthetic.'+str(j)
                        for j in ids(r['citations'])]
                rows.append(dict(id=k,variant=v,status=r['status'],ms=elapsed,
                    refs=joined(refs),gold=joined(c['gold']),covers=int(set(c['gold'])<=set(refs)),
                    exact=int(set(c['gold'])==set(refs)),route=joined(routes),answer=r['answer'] or ''))
            write_csv(out/('large-private.csv' if large else 'qa-private.csv'),rows)
            print(k,rows[-2]['status'],rows[-1]['status'],flush=True)

def bench():
    with isolated_app() as app,app.app_context(),db.engine.connect() as sa:
        conn = sa.connection.driver_connection
        populate(conn,vs,digest)
        if '--qa' in sys.argv or '--large' in sys.argv:
            large = '--large' in sys.argv
            build(conn,0,10000 if large else 4603,digest)
            qa(app,large)
            return
        last = 0
        for size in [1000,4603,10000,50000]:
            print(build(conn,last,size,digest))
            last = size
            measure(app,conn,str(size),real=size==4603)
            if size==10000:
                measure(app,conn,'mixed-quality',real=True)
        measure(app,conn,'minor',owner=2)
        measure(app,conn,'tiny',owner=3)
        measure(app,conn,'doc',doc=1)
        # 只在临时压力数据里重新分配 81 份模拟文档。账号3可见 8200/50000。
        conn.execute('UPDATE documents SET user_id=3 WHERE id BETWEEN 101 AND 181')
        conn.execute('ANALYZE documents')
        conn.commit()
        measure(app,conn,'thin',owner=3)
        conn.execute('UPDATE documents SET user_id=CASE WHEN id%5=0 THEN 2 ELSE 1 END WHERE id BETWEEN 101 AND 181')
        conn.execute('ANALYZE documents')
        conn.commit()
        # 制造其他用户的极近干扰项。模拟先取图近邻再过滤时，足量向量只返回少量候选。
        from quality import literal
        for i,k in enumerate(sample[::4]):
            conn.execute("""WITH picked AS (
                SELECT c.id FROM chunks c JOIN documents d ON d.id=c.document_id
                WHERE d.user_id=1 AND c.id>4603 ORDER BY c.id OFFSET %s LIMIT 360)
                UPDATE chunk_embeddings e SET embedding=l2_normalize(%s::vector+
                       e.embedding * array_fill(0.05::real,ARRAY[1024])::vector)
                FROM picked WHERE e.chunk_id=picked.id""",(i*360,literal(qs[k])))
        conn.execute("ANALYZE chunk_embeddings")
        conn.commit()
        measure(app,conn,'stress',owner=2,stress=True)
    print('isolated benchmark closed')

if __name__=='__main__':
    bench()
