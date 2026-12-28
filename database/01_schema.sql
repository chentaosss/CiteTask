-- 由 backend/export_schema.py 离线生成，勿手改。仅用于已启用 vector 的空库。
-- 已有库请使用 flask db upgrade。遇错请回滚，不要手动标记版本。
BEGIN;
SET LOCAL search_path TO public;

DO $guard$
BEGIN
    IF EXISTS (SELECT FROM pg_tables WHERE schemaname = 'public') THEN
        RAISE EXCEPTION 'Expected an empty public schema; use migrations for existing databases';
    END IF;
    IF NOT EXISTS (SELECT FROM pg_extension WHERE extname = 'vector'
                   AND extnamespace = 'public'::regnamespace) THEN
        RAISE EXCEPTION 'Enable vector in public before installing tables';
    END IF;
END
$guard$;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0604ccf6cb1c

CREATE TABLE users (
    id SERIAL NOT NULL,
    username VARCHAR(64) NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (username)
);

INSERT INTO alembic_version (version_num) VALUES ('0604ccf6cb1c') RETURNING alembic_version.version_num;

-- Running upgrade 0604ccf6cb1c -> 85fba2adbc33

CREATE TABLE tasks (
    id SERIAL NOT NULL,
    user_id INTEGER NOT NULL,
    title VARCHAR(200) NOT NULL,
    completed BOOLEAN DEFAULT false NOT NULL,
    due_date DATE,
    PRIMARY KEY (id),
    FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_tasks_user_id ON tasks (user_id);

UPDATE alembic_version SET version_num='85fba2adbc33' WHERE alembic_version.version_num = '0604ccf6cb1c';

-- Running upgrade 85fba2adbc33 -> 481c37fa85d9

CREATE TABLE documents (
    id SERIAL NOT NULL,
    user_id INTEGER NOT NULL,
    title VARCHAR(200) NOT NULL,
    body TEXT NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_documents_user_id ON documents (user_id);

CREATE TABLE chunks (
    id SERIAL NOT NULL,
    document_id INTEGER NOT NULL,
    position INTEGER NOT NULL,
    content TEXT NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(document_id) REFERENCES documents (id) ON DELETE CASCADE
);

UPDATE alembic_version SET version_num='481c37fa85d9' WHERE alembic_version.version_num = '85fba2adbc33';

-- Running upgrade 481c37fa85d9 -> e87a3edc13fa

ALTER TABLE chunks ADD CONSTRAINT uq_chunks_document_position UNIQUE (document_id, position);

ALTER TABLE chunks ADD CONSTRAINT ck_chunks_position_positive CHECK (position >= 1);

UPDATE alembic_version SET version_num='e87a3edc13fa' WHERE alembic_version.version_num = '481c37fa85d9';

-- Running upgrade e87a3edc13fa -> 316d1e9766b5

CREATE TABLE task_sources (
    id SERIAL NOT NULL,
    task_id INTEGER NOT NULL,
    chunk_id INTEGER,
    document_title VARCHAR(200) NOT NULL,
    chunk_position INTEGER NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_task_sources_position_positive CHECK (chunk_position >= 1),
    CONSTRAINT ck_task_sources_title_not_blank CHECK (length(trim(document_title)) > 0),
    FOREIGN KEY(chunk_id) REFERENCES chunks (id) ON DELETE SET NULL,
    FOREIGN KEY(task_id) REFERENCES tasks (id) ON DELETE CASCADE,
    CONSTRAINT uq_task_sources_task_chunk UNIQUE (task_id, chunk_id)
);

CREATE INDEX ix_task_sources_chunk_id ON task_sources (chunk_id);

UPDATE alembic_version SET version_num='316d1e9766b5' WHERE alembic_version.version_num = 'e87a3edc13fa';

-- Running upgrade 316d1e9766b5 -> 5cd7b4f271aa

CREATE TABLE chunk_embeddings (
    chunk_id INTEGER NOT NULL,
    model_digest VARCHAR(64) NOT NULL,
    input_version INTEGER NOT NULL,
    model_name VARCHAR(200) NOT NULL,
    embedding VECTOR(1024) NOT NULL,
    generated_at TIMESTAMP WITH TIME ZONE DEFAULT statement_timestamp() NOT NULL,
    PRIMARY KEY (chunk_id, model_digest, input_version),
    FOREIGN KEY(chunk_id) REFERENCES chunks (id) ON DELETE CASCADE,
    CONSTRAINT ck_embedding_model_name CHECK (length(trim(model_name)) > 0),
    CONSTRAINT ck_embedding_digest CHECK (model_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_embedding_version CHECK (input_version > 0),
    CONSTRAINT ck_embedding_unit CHECK (abs(vector_norm(embedding) - 1) <= 0.0001)
);

CREATE INDEX ix_chunk_embeddings_cosine ON chunk_embeddings USING hnsw (embedding vector_cosine_ops);

UPDATE alembic_version SET version_num='5cd7b4f271aa' WHERE alembic_version.version_num = '316d1e9766b5';

-- Running upgrade 5cd7b4f271aa -> 9f4b2c73a8de

CREATE TABLE memories (
    id SERIAL NOT NULL,
    user_id INTEGER NOT NULL,
    preference_key VARCHAR(32) NOT NULL,
    value VARCHAR(32) NOT NULL,
    enabled BOOLEAN DEFAULT true NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT statement_timestamp() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT statement_timestamp() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
    CONSTRAINT uq_memories_user_key UNIQUE (user_id, preference_key),
    CONSTRAINT ck_memories_key_value CHECK ((preference_key = 'answer_order' AND value IN ('tasks_first', 'conclusion_first')) OR (preference_key = 'answer_detail' AND value IN ('brief', 'expanded')))
);

UPDATE alembic_version SET version_num='9f4b2c73a8de' WHERE alembic_version.version_num = '5cd7b4f271aa';

-- Running upgrade 9f4b2c73a8de -> af173bc2d1ef

ALTER TABLE memories ALTER COLUMN value TYPE VARCHAR(200);

ALTER TABLE memories DROP CONSTRAINT ck_memories_key_value;

ALTER TABLE memories ADD CONSTRAINT ck_memories_key_value CHECK ((preference_key = 'answer_order' AND value IN ('tasks_first', 'conclusion_first')) OR (preference_key = 'answer_detail' AND value IN ('brief', 'expanded')) OR (preference_key = 'custom' AND value ~ '[^[:space:]]'));

ALTER TABLE memories DROP CONSTRAINT uq_memories_user_key;

CREATE UNIQUE INDEX uq_memories_user_key ON memories (user_id, preference_key) WHERE preference_key <> 'custom';

CREATE UNIQUE INDEX uq_memories_user_custom ON memories (user_id, value) WHERE preference_key = 'custom';

UPDATE alembic_version SET version_num='af173bc2d1ef' WHERE alembic_version.version_num = '9f4b2c73a8de';

COMMIT;
