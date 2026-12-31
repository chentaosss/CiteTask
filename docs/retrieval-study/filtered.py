"""用项目生成的真实 SQL 对照。仅在研究进程中截取语句，不替换应用文件。"""
from common import *
import re
from app import semantic, hybrid, document_scope
from app.models import Document, Chunk
from sqlalchemy import tuple_
from psycopg.rows import dict_row
from speed import explain

def render(stmt):
    return str(stmt.compile(dialect=db.engine.dialect,compile_kwargs={'literal_binds':True}))

def statements(owner, doc, digest, vec, k):
    base, dist = semantic._ranked(owner,digest,vec)
    if doc:
        base = base.where(Document.id==doc)
    scope = document_scope.Scope((doc,) if doc else (), '', ())
    topic = hybrid.topics(questions[k]['q'],scope)[0][0]
    terms = hybrid._terms(topic)
    # 只取出原 _views 的两条查询。下方用同一个真实连接执行与计时。
    with patch.object(db.session,'execute') as execute:
        execute.return_value.mappings.return_value = []
        hybrid._views(base,dist,terms)
        original = render(execute.call_args_list[0].args[0])
        sparse = render(execute.call_args_list[1].args[0]) if terms else None
    near = base.order_by(dist).fetch(24,with_ties=True).subquery()
    friendly = render(db.select(near).order_by(near.c.similarity.desc(),near.c.chunk_id).limit(24))
    return original,friendly,sparse,base,topic,terms

def sqlrows(conn,sql):
    with conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(sql).fetchall()

def reranked(conn,dense,sparse_sql,base,topic,terms):
    # 与 hybrid.retrieve 的单组流程一致，止于规则重排，不含任何模型调用。
    start = ms()
    sparse = sqlrows(conn,sparse_sql) if sparse_sql else []
    sparse_ms = ms()-start
    nearby = set()
    for row in dense[:8]+sparse[:6]:
        radius = 14 if re.search(r"扣分|计0分|清零|酌情扣|扣除",row["content"]) else 1
        nearby.update((row["document_id"],row["position"]+i) for i in range(-radius,radius+1))
    neighbors = sqlrows(conn,render(base.where(tuple_(Chunk.document_id,Chunk.position).in_(nearby))))
    final = hybrid.rerank(topic,dense,sparse,neighbors,terms)[:5]
    return final, sparse_ms

def ids(rows):
    return [r['chunk_id'] for r in rows]

def join(seq):
    return ' '.join(map(str,seq))

def overlap(a,b):
    return len(set(a)&set(b))/len(b)

def compare(conn,digest,qs):
    # 统一范围与问题以隔离查询路径。窄范围包含无关问题，只用于压力测试。
    from quality import literal
    # 看到 50k 自然计划后追加的诊断，保持原图不变，只在此会话调整页成本。
    sql = 'SELECT chunk_id FROM chunk_embeddings ORDER BY embedding <=> %s::vector LIMIT 5'
    conn.execute('SET random_page_cost=1.1')
    cost_plan = explain(conn,'50000-cost11',sql,(literal(qs[sample[0]]),))
    ref = {r['id']:r['exact'] for r in csv.DictReader((out/'speed.csv').open(encoding='utf-8-sig'))
           if r['size']=='50000' and r['method']=='exact'}
    probe = []
    for rep in range(4):
        for k in sample[rep:]+sample[:rep]:
            args = (literal(qs[k]),)
            start = ms()
            got = [r[0] for r in conn.execute(sql,args)]
            elapsed = ms()-start
            if rep:
                probe.append(dict(size=50000,method='cost11',rep=rep,id=k,ms=round(elapsed,3),
                      sample_plan_hnsw=int(cost_plan),ids=join(got),exact=ref[k],
                      recall=overlap(got,list(map(int,ref[k].split())))))
    write_csv(out/'cost.csv',probe)
    conn.execute('RESET random_page_cost')
    mixed = []
    for label,owner,doc in [('wide',1,None),('minor',2,None),('tiny',3,None),('document',1,1)]:
        allowed = {r[0] for r in conn.execute("""SELECT c.id FROM chunks c JOIN documents d ON d.id=c.document_id
                WHERE d.user_id=%s AND (%s::int IS NULL OR d.id=%s::int)""",(owner,doc,doc))}
        print(label,len(allowed))
        # 独立记录现有纯语义接口的自然计划和精确计划。
        if not doc:
            for exact in (True,False):
                stmt = semantic.nearest_statement(owner,digest,list(qs[sample[0]]),5,exact=exact)
                explain(conn,label+'-semantic-'+('exact' if exact else 'auto'),render(stmt),None)
        chosen = sample[::4]
        queries = {k:statements(owner,doc,digest,list(qs[k]),k) for k in chosen}
        refs = {}
        plans = {}
        for rep in range(4):
            paths = ['original','auto40','prefer40','prefer120']
            for method in paths[rep:]+paths[:rep]:
                conn.execute('SET hnsw.ef_search='+('120' if method=='prefer120' else '40'))
                if method.startswith('prefer'):
                    conn.execute('SET enable_sort=off')
                    conn.execute('SET enable_seqscan=off')
                else:
                    conn.execute('RESET enable_sort')
                    conn.execute('RESET enable_seqscan')
                for k in chosen[rep:]+chosen[:rep]:
                    orig,auto,sparse,base,topic,terms = queries[k]
                    sql = orig if method=='original' else auto
                    if rep==0 and k==chosen[0]:
                        plans[method] = explain(conn,label+'-'+method,sql,None)
                        if method=='original':
                            assert not plans[method]
                            if sparse:
                                explain(conn,label+'-sparse',sparse,None)
                    start = ms()
                    dense = sqlrows(conn,sql)
                    primary_ms = ms()-start
                    raw = ids(dense)
                    fallback = len(raw)<min(24,len(allowed))
                    if fallback:
                        conn.execute('RESET enable_sort')
                        conn.execute('RESET enable_seqscan')
                        dense = sqlrows(conn,orig)
                        if method.startswith('prefer'):
                            conn.execute('SET enable_sort=off')
                            conn.execute('SET enable_seqscan=off')
                    dense_ms = ms()-start
                    if method.startswith('prefer'):
                        conn.execute('RESET enable_sort')
                        conn.execute('RESET enable_seqscan')
                    final,lex_ms = reranked(conn,dense,sparse,base,topic,terms)
                    total = ms()-start
                    if method.startswith('prefer'):
                        conn.execute('SET enable_sort=off')
                        conn.execute('SET enable_seqscan=off')
                    assert set(raw+ids(dense)+ids(final))<=allowed
                    assert len(dense)==24 and len(final)==5
                    if method=='original' and rep==0:
                        refs[k] = (ids(dense),ids(final))
                    baseline,top = refs[k]
                    if method=='original' or fallback:
                        assert ids(dense)==baseline and ids(final)==top
                    if rep:
                        mixed.append(dict(scope=label,rows=len(allowed),method=method,rep=rep,id=k,
                            sample_plan_hnsw=int(plans[method]),raw_n=len(raw),fallback=int(fallback),
                            primary_ms=round(primary_ms,3),dense_ms=round(dense_ms,3),
                            sparse_ms=round(lex_ms,3),total_ms=round(total,3),
                            raw_recall=overlap(raw,baseline),dense_recall=overlap(ids(dense),baseline),
                            final_overlap=overlap(ids(final),top),raw=join(raw),dense=join(ids(dense)),
                            top5=join(ids(final)),original24=join(baseline),original5=join(top)))
                print(label,rep,method,flush=True)
        write_csv(out/'filtered.csv',mixed)
        conn.execute('RESET enable_sort')
        conn.execute('RESET enable_seqscan')
        conn.execute('RESET hnsw.ef_search')
        conn.commit()
