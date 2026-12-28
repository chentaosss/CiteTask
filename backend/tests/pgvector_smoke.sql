-- 在独立连接中运行。全程仅使用临时表，结束后回滚。
BEGIN;
SET LOCAL search_path = pg_catalog, public;

SELECT current_database() AS database_name, current_user AS role_name,
       extversion AS vector_version
FROM pg_extension WHERE extname = 'vector';

-- 两维示例补零至 1024 维，便于手算并核对计划使用的向量维度。
CREATE TEMP TABLE step68_vectors (id integer PRIMARY KEY, embedding vector(1024) NOT NULL);
INSERT INTO step68_vectors
SELECT id, (ARRAY[x, y]::real[] || array_fill(0::real, ARRAY[1022]))::vector
FROM (VALUES (1, 1, 0), (2, 3, 4), (3, 0, 1), (4, -1, 0)) AS v(id, x, y);

SELECT id, vector_dims(embedding) AS dims,
       round((embedding <=> q)::numeric, 4) AS distance,
       round((1 - (embedding <=> q))::numeric, 4) AS similarity
FROM step68_vectors
CROSS JOIN (SELECT embedding AS q FROM step68_vectors WHERE id = 1) AS query_vector
ORDER BY embedding <=> q;

DO $$
DECLARE
    q vector := (SELECT embedding FROM step68_vectors WHERE id = 1);
    scores numeric[];
BEGIN
    SELECT array_agg(round((1 - (embedding <=> q))::numeric, 4) ORDER BY id)
    INTO scores FROM step68_vectors;
    IF scores IS DISTINCT FROM ARRAY[1, 0.6, 0, -1]::numeric[] THEN
        RAISE EXCEPTION 'Unexpected cosine similarities: %', scores;
    END IF;
    BEGIN
        INSERT INTO step68_vectors VALUES (5, '[1,2,3]');
        RAISE EXCEPTION 'Dimension mismatch was accepted';
    EXCEPTION WHEN SQLSTATE '22000' THEN
        NULL;
    END;
END $$;

-- 小表通常优先顺序扫描。仅为验证索引可用性，在本事务中关闭顺序扫描偏好。
CREATE INDEX step68_hnsw ON step68_vectors USING hnsw (embedding vector_cosine_ops);
SET LOCAL enable_seqscan = off;
DO $$
DECLARE
    q vector := (SELECT embedding FROM step68_vectors WHERE id = 1);
    plan json;
    hits integer[];
BEGIN
    EXECUTE 'EXPLAIN (FORMAT JSON) SELECT id FROM step68_vectors ORDER BY embedding <=> $1 LIMIT 2'
    INTO plan USING q;
    IF plan::text NOT LIKE '%step68_hnsw%' THEN
        RAISE EXCEPTION 'HNSW index missing from plan: %', plan;
    END IF;
    hits := ARRAY(SELECT id FROM step68_vectors ORDER BY embedding <=> q LIMIT 2);
    IF hits IS DISTINCT FROM ARRAY[1, 2] THEN
        RAISE EXCEPTION 'Unexpected HNSW results: %', hits;
    END IF;
END $$;
ROLLBACK;
