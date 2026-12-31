"""主实验后追加。真实库上直接调用原混合方法，再用独立重建的图验证候选不足。"""
from common import *
from app import semantic, hybrid, document_scope
from speed import populate,build,explain
from filtered import statements,sqlrows,ids,overlap,join

def real(digest,qs):
    assert db.session.scalar(db.text('select count(*) from chunk_embeddings'))==4603
    rows = []
    for k,c in questions.items():
        scope = document_scope.Scope((),c['q'],())
        def precomputed(texts,model):
            assert texts==[c['q']] and model==digest
            return [list(qs[k])]
        with patch.object(ollama,'embed',precomputed),patch.object(hybrid.intent,'rank_passages',
                side_effect=AssertionError('unexpected model reranking')):
            start = ms()
            got = hybrid.retrieve(semantic._ranked,1,digest,c['q'],scope)[:5]
            elapsed = ms()-start
        labels = [chunks[r['chunk_id']][2] for r in got]
        gold = set(c['gold'])
        n = len(gold.intersection(labels))
        rows.append(dict(id=k,group=k[0],method='project',q=c['q'],gold=' '.join(c['gold']),
                         top5=' '.join(labels),recall=n/len(gold),complete=int(n==len(gold)),
                         hit=int(n>0),db_ms=round(elapsed,3)))
    write_csv(out/'project.csv',rows)
    print('project real',len(rows))

def stress(conn,digest,qs):
    conn.execute("LOAD 'vector'")
    settings = {s:conn.execute('SHOW '+s).fetchone()[0] for s in
                ['hnsw.ef_search','hnsw.iterative_scan','hnsw.max_scan_tuples','hnsw.scan_mem_multiplier']}
    print('defaults',settings)
    save(out/'hnsw.json',settings)
    rows = []
    conn.execute('SET hnsw.ef_search=40')
    conn.execute('SET hnsw.iterative_scan=off')
    for label,owner,doc in [('wide',1,None),('minor',2,None),('tiny',3,None),('document',1,1)]:
        allowed = {r[0] for r in conn.execute("""SELECT c.id FROM chunks c JOIN documents d ON d.id=c.document_id
                WHERE d.user_id=%s AND (%s::int IS NULL OR d.id=%s::int)""",(owner,doc,doc))}
        chosen = sample[::4]
        queries = {k:statements(owner,doc,digest,list(qs[k]),k)[:2] for k in chosen}
        reference = {k:ids(sqlrows(conn,queries[k][0])) for k in chosen}
        for rep in range(4):
            for k in chosen[rep:]+chosen[:rep]:
                orig,auto = queries[k]
                conn.execute('SET enable_seqscan=off')
                conn.execute('SET enable_sort=off')
                if rep==0 and k==chosen[0]:
                    assert explain(conn,'stress-'+label,auto,None)
                start = ms()
                raw = ids(sqlrows(conn,auto))
                first = ms()-start
                conn.execute('RESET enable_sort')
                conn.execute('RESET enable_seqscan')
                fallback = len(raw)<24
                final = ids(sqlrows(conn,orig)) if fallback else raw
                elapsed = ms()-start
                assert set(raw+final)<=allowed and len(final)==24
                if fallback:
                    assert final==reference[k]
                if rep:
                    rows.append(dict(scope=label,id=k,rep=rep,raw_n=len(raw),fallback=int(fallback),
                        initial_ms=round(first,3),total_ms=round(elapsed,3),raw_recall=overlap(raw,reference[k]),
                        final_recall=overlap(final,reference[k]),raw=join(raw),final=join(final),exact=join(reference[k])))
        print('stress',label)
    write_csv(out/'shortage.csv',rows)

def run():
    inf,vs,qs = vectors()
    digest = inf['models'][ollama.MODEL]
    with isolated_app() as app,app.app_context(),db.engine.connect() as sa:
        print('diagnostics temp PG',db.engine.url.port)
        conn = sa.connection.driver_connection
        conn.prepare_threshold = None
        populate(conn,vs,digest)
        build(conn,0,4603,digest)
        real(digest,qs)
        print(build(conn,4603,50000,digest))
        stress(conn,digest,qs)
    print('diagnostics closed')

if __name__=='__main__':
    run()
