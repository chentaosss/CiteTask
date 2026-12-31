"""三路独立检索。单账号、同一文档集合，任何一路都不读人工答案。"""
from common import *
from app import hybrid
from app.document_scope import compact
from collections import defaultdict

methods = ['keyword','vector','fusion']

def literal(v):
    return '['+','.join(format(x,'.9g') for x in v)+']'

def retrieve(conn, mode, query, v):
    def keyword():
        terms = hybrid._terms(compact(query))
        if not terms:
            return []
        expr = '+'.join('(strpos(body,%s)>0)::int*'+str(1+t.isascii()) for t in terms)
        sql = f"""SELECT id FROM (SELECT id, {expr} AS score FROM corpus) x
                  WHERE score>0 ORDER BY score DESC,id LIMIT 24"""
        return [r[0] for r in conn.execute(sql,terms)]
    def dense():
        return [r[0] for r in conn.execute(
            'SELECT id FROM corpus ORDER BY vec <=> %s::vector,id LIMIT 24',(v,))]
    if mode=='keyword':
        return keyword()[:5]
    if mode=='vector':
        return dense()[:5]
    scores = defaultdict(float)
    for group in (keyword(),dense()):
        for rank,k in enumerate(group,1):
            scores[k] += 1/(10+rank)
    return sorted(scores,key=lambda k:(-scores[k],k))[:5]

def run():
    inf,vs,qs = vectors()
    rows = []
    with isolated_app() as app,app.app_context(),db.engine.begin() as sa:
        print('quality temp PG',db.engine.url.port)
        conn = sa.connection.driver_connection
        conn.prepare_threshold = None
        conn.execute('CREATE TEMP TABLE corpus(id int primary key,body text,vec vector(1024))')
        with conn.cursor().copy('COPY corpus FROM STDIN') as cp:
            for i,(_,_,_,title,body) in enumerate(chunks[1:],1):
                cp.write_row((i,compact(title+'\n'+body),literal(vs[i])))
        conn.execute('ANALYZE corpus')
        assert conn.execute('select count(*) from corpus').fetchone()[0]==4603
        for ix,k in enumerate(sample[:4]+list(questions)):
            c = questions[k]
            v = literal(qs[k])
            for j in range(3):
                mode = methods[(ix+j)%3]
                start = ms()
                ids = retrieve(conn,mode,c['q'],v)
                elapsed = round(ms()-start,3)
                if ix<4:
                    continue
                labels = [chunks[i][2] for i in ids]
                gold = set(c['gold'])
                n = len(gold.intersection(labels))
                emb = 0 if mode=='keyword' else inf['query_ms'][k]
                rows.append(dict(id=k,group=k[0],method=mode,q=c['q'],gold=' '.join(c['gold']),
                         top5=' '.join(labels),recall=n/len(gold),complete=int(n==len(gold)),
                         hit=int(n>0),db_ms=elapsed,encode_ms=emb,sum_ms=round(elapsed+emb,3)))
            if ix%20==0:
                print('retrieval',ix)
    write_csv(out/'quality.csv',rows)
    print('quality closed',len(rows))

if __name__=='__main__':
    run()
