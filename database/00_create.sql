-- 只在新环境运行一次。用管理员连接 postgres，使用 psql -X -f 执行。
-- 不接受同名角色或数据库，避免把已有账号绑定到一个新的库。
\set ON_ERROR_STOP on
DO $check$
BEGIN
    IF EXISTS (SELECT FROM pg_database WHERE datname = 'course_demo')
       OR EXISTS (SELECT FROM pg_roles WHERE rolname = 'course_demo_app') THEN
        RAISE EXCEPTION 'course_demo or course_demo_app already exists; nothing changed';
    END IF;
    IF NOT EXISTS (SELECT FROM pg_available_extensions WHERE name = 'vector') THEN
        RAISE EXCEPTION 'Install pgvector for this PostgreSQL server first';
    END IF;
END
$check$;

-- 不在脚本中写密码。交互部署时用 \password course_demo_app 设置。
CREATE ROLE course_demo_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
CREATE DATABASE course_demo OWNER course_demo_app ENCODING 'UTF8' TEMPLATE template0;
\connect course_demo
CREATE EXTENSION vector WITH SCHEMA public;
