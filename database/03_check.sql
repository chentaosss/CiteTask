-- 只读验收。使用普通应用账号连接目标库，不输出正文、密码哈希或令牌。
BEGIN READ ONLY;
SET LOCAL search_path TO public;
SELECT current_database() AS database_name, current_user AS db_role,
       (SELECT version_num FROM alembic_version) AS revision,
       (SELECT extversion FROM pg_extension WHERE extname = 'vector') AS vector_version,
       to_regclass('public.ix_chunk_embeddings_cosine') AS vector_index;

SELECT u.id, u.username,
       (SELECT count(*) FROM documents d WHERE d.user_id = u.id) AS docs,
       (SELECT count(*) FROM chunks c JOIN documents d ON d.id = c.document_id
        WHERE d.user_id = u.id) AS chunks,
       (SELECT count(*) FROM tasks t WHERE t.user_id = u.id) AS tasks,
       (SELECT count(*) FROM tasks t WHERE t.user_id = u.id AND t.completed) AS completed,
       (SELECT count(*) FROM task_sources s JOIN tasks t ON t.id = s.task_id
        WHERE t.user_id = u.id) AS sources,
       (SELECT count(*) FROM memories m WHERE m.user_id = u.id) AS preferences
FROM users u ORDER BY u.id;

-- 预期为 0。原文被删除后 chunk_id 为空的快照是合法记录。
SELECT count(*) AS cross_account_links
FROM task_sources s JOIN tasks t ON t.id = s.task_id
JOIN chunks c ON c.id = s.chunk_id JOIN documents d ON d.id = c.document_id
WHERE t.user_id <> d.user_id;
COMMIT;
