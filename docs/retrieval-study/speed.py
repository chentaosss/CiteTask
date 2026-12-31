"""同库逐级扩容。每一级重新建图，不复用上一级索引。"""
import random, re
from common import *
from quality import literal

idx = 'ix_chunk_embeddings_cosine'
plans = out/'plans'
plans.mkdir(exist_ok=True)

def explain(conn, name, sql, args):
    p = conn.execute('EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) '+sql,args).fetchone()[0][0]
    raw = json.dumps(p,ensure_ascii=False)
    # 向量常量很长，也不应发布。完整保留执行树和各节点计数。
    raw = re.sub(r"\[[-0-9.eE+, ]{1500,}\]",'[vector1024]',raw)
    save(plans/(name+'.json'),json.loads(raw))
    return idx in raw

def populate(conn, vs, digest):
    conn.execute("SET statement_timeout='15min'")
    conn.execute("SET maintenance_work_mem='768MB'")
    conn.execute("SET max_parallel_maintenance_workers=0")
    conn.execute("SET max_parallel_workers_per_gather=0")
    conn.execute("SET jit=off")
    conn.execute('DROP INDEX ix_chunk_embeddings_cosine')
    conn.execute("INSERT INTO users(id,username,password_hash) VALUES (1,'alpha','!'),(2,'beta','!'),(3,'gamma','!')")
    with conn.cursor().copy('COPY documents(id,user_id,title,body) FROM STDIN') as cp:
        for d in docs:
            cp.write_row((d['document'],1,d['title'],''))
    with conn.cursor().copy('COPY chunks(id,document_id,position,content) FROM STDIN') as cp:
        for i,(d,n,_,_,b) in enumerate(chunks[1:],1):
            cp.write_row((i,d,n,b))
    conn.execute("CREATE TEMP TABLE seeds(i int primary key, chunk_id int, v vector(1024))")
    ids = list(range(1,len(chunks)))
    random.Random(20261229).shuffle(ids)
    with conn.cursor().copy('COPY seeds FROM STDIN') as cp:
        for n,i in enumerate(ids,1):
            cp.write_row((n,i,literal(vs[i])))
    conn.execute("ANALYZE seeds")
    conn.commit()

def build(conn, last, size, digest):
    if last:
        conn.execute('DROP INDEX ix_chunk_embeddings_cosine')
    if last<4603:
        conn.execute("""INSERT INTO chunk_embeddings(chunk_id,model_digest,input_version,model_name,embedding)
            SELECT chunk_id,%s,1,%s,v FROM seeds WHERE i>%s AND i<=%s ORDER BY i""",
            (digest,ollama.MODEL,last,size))
    if size>4603:
        start = max(last,4603)+1
        conn.execute("""INSERT INTO documents(id,user_id,title,body)
             SELECT DISTINCT d,CASE WHEN d=100 THEN 3 WHEN d%%5=0 THEN 2 ELSE 1 END,'模拟批次'||d,''
             FROM (SELECT 100+(x-4604)/100 AS d FROM generate_series(%s::int,%s::int) x) t
             ON CONFLICT DO NOTHING""",(start,size))
        conn.execute("""INSERT INTO chunks(id,document_id,position,content)
              SELECT x,100+(x-4604)/100,(x-4604)%%100+1,'合成向量压力记录 '||x
              FROM generate_series(%s::int,%s::int) x""",(start,size))
        conn.execute("""INSERT INTO chunk_embeddings(chunk_id,model_digest,input_version,model_name,embedding)
              SELECT x,%s,1,%s,l2_normalize(a.v+b.v) FROM generate_series(%s::int,%s::int) x
              JOIN seeds a ON a.i=1+(x-4604)%%4603
              JOIN seeds b ON b.i=1+((x-4604)%%4603+1+(x-4604)/4603)%%4603 ORDER BY x""",
              (digest,ollama.MODEL,start,size))
    conn.commit()
    assert conn.execute('SELECT count(*) FROM chunk_embeddings').fetchone()[0]==size
    start = ms()
    conn.execute('CREATE INDEX ix_chunk_embeddings_cosine ON chunk_embeddings USING hnsw (embedding vector_cosine_ops) WITH (m=16,ef_construction=64)')
    conn.commit()
    elapsed = round(ms()-start,3)
    for table in ['chunks','documents','chunk_embeddings']:
        conn.execute('ANALYZE '+table)
    conn.commit()
    return dict(size=size,real=min(size,4603),synthetic=max(0,size-4603),build_ms=elapsed,
                index_bytes=conn.execute("select pg_relation_size('ix_chunk_embeddings_cosine')").fetchone()[0],
                table_bytes=conn.execute("select pg_table_size('chunk_embeddings')").fetchone()[0])

def test(conn,size,qs):
    query = 'SELECT chunk_id FROM chunk_embeddings ORDER BY embedding <=> %s::vector LIMIT 5'
    exact = 'SELECT chunk_id FROM chunk_embeddings ORDER BY (embedding <=> %s::vector)+0,chunk_id LIMIT 5'
    paths = {'exact':(exact,40,'on'),'natural':(query,40,'on'),
             'prefer':(query,40,'off'),'ef120':(query,120,'off')}
    result,reference = [],{}
    params = {k:(literal(qs[k]),) for k in sample}
    for rep in range(4):
        names = list(paths)
        for name in names[rep:]+names[:rep]:
            sql,ef,seq = paths[name]
            conn.execute(f'SET enable_seqscan={seq}')
            conn.execute(f'SET hnsw.ef_search={ef}')
            if rep==0:
                used = explain(conn,f'{size}-{name}',sql,params[sample[0]])
                if name!='natural':
                    assert used==(name!='exact')
                paths[name] = (sql,ef,seq)
            hnsw = idx in (plans/f'{size}-{name}.json').read_text(encoding='utf8')
            for k in sample[rep:]+sample[:rep]:
                start = ms()
                ids = [x[0] for x in conn.execute(sql,params[k])]
                elapsed = round(ms()-start,3)
                if rep==0 and name=='exact':
                    reference[k] = ids
                if rep>0:
                    assert len(ids)==5 and (name!='exact' or ids==reference[k])
                    result.append(dict(size=size,method=name,rep=rep,id=k,ms=elapsed,
                        sample_plan_hnsw=int(hnsw),ids=' '.join(map(str,ids)),
                        exact=' '.join(map(str,reference[k])),recall=len(set(ids)&set(reference[k]))/5))
            print(size,rep,name,flush=True)
    conn.execute('RESET enable_seqscan')
    conn.execute('RESET hnsw.ef_search')
    conn.commit()
    return result

def run():
    inf,vs,qs = vectors()
    digest = inf['models'][ollama.MODEL]
    stats,raw = [],[]
    with isolated_app() as app,app.app_context():
        print('speed temp PG',db.engine.url.port)
        with db.engine.connect() as sa:
            conn = sa.connection.driver_connection
            conn.prepare_threshold = None
            populate(conn,vs,digest)
            settings = {s:conn.execute('SHOW '+s).fetchone()[0] for s in
                 ('server_version','shared_buffers','work_mem','maintenance_work_mem','max_parallel_workers_per_gather',
                  'max_parallel_maintenance_workers','jit','random_page_cost','effective_cache_size')}
            settings['vector'] = conn.execute("select extversion from pg_extension where extname='vector'").fetchone()[0]
            save(out/'postgres.json',settings)
            last = 0
            for size in (1000,10000,50000):
                stats.append(build(conn,last,size,digest))
                print(stats[-1],flush=True)
                write_csv(out/'build.csv',stats)
                raw.extend(test(conn,size,qs))
                write_csv(out/'speed.csv',raw)
                last = size
            from filtered import compare
            compare(conn,digest,qs)
    print('speed closed')

if __name__=='__main__':
    run()
