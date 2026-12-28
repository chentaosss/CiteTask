# CiteTask · 本地文档问答与任务管理

CiteTask 让你从文档里查到要求，核对出处，再把要做的事记成任务。每条任务都能关联多段原文，之后打开任务详情就能回看依据。

[快速开始](#快速开始) · [持久化部署](docs/数据库初始化与部署验收.md) · [OpenAPI](docs/openapi.json) · [开发与测试](#开发与测试)

## 从提问到创建任务

例如，导入《海风调研计划》后，先问“时间安排是什么？”，再追问“地点呢？”和“需要交哪些材料？”。CiteTask 会沿用同一份计划，从第 3 段和第 6 段分别找到安全承诺书和个人照片的要求。点击 **从引用创建任务**，就可以给“准备调研材料”设置截止日期，并保留两处出处。

![CiteTask 连续追问示例，回答下方列出了两段原文，可查看出处、创建任务或添加到已有任务](docs/round12/browser/grouped.png)

## 核心功能

- **导入和检索**　支持 TXT、Markdown、DOCX 和文字版 PDF。可以指定文档提问，也可以在个人资料库里结合关键词和向量查找相关段落。
- **多轮问答**　追问时沿用已确认的上下文。多条要求分散在不同段落时，按项列出引用。对象不明确或条款冲突时，提示用户核对。
- **任务跟踪**　从引用新建任务，或把新找到的依据添加到已有任务。可按完成状态筛选任务，查看进度和[来源详情](docs/deployment/demo-sources.png)。
- **个人工作区**　各账号的资料、任务和回答偏好独立保存。Ollama 在本机完成文本向量化和回答生成，偏好建议由用户确认后保存。

单个文件最多 10 MB、20 万字符、3000 段，PDF 最多 200 页。扫描件需先做 OCR。

## 快速开始

以下命令适用于 Windows x64 和 PowerShell。预览脚本会新建临时 PostgreSQL 实例并导入示例数据，退出后清理。需要保留资料和任务时，请直接按[持久化部署指南](docs/数据库初始化与部署验收.md)配置数据库。

| 组件 | 已验证的开发环境 |
| --- | --- |
| 前端 | Vue 3、TypeScript、Vite、Axios，Node.js 24、npm 11 |
| 后端 | Python 3.14 x64、Flask 3、SQLAlchemy、Marshmallow、JWT |
| 存储与检索 | PostgreSQL 18.7、pgvector 1.0.0 |
| 本地问答 | Ollama、Qwen3 4B、Qwen3 Embedding 0.6B |

### 1. 安装依赖

先安装 PostgreSQL 和匹配其主版本的 [pgvector 服务端扩展](docs/开发与历轮验证索引.md#向量检索环境)。预览脚本需要 `initdb`、`pg_ctl`、`postgres` 和 `psql`。即使跳过模型，也需要数据库端的 `vector` 扩展。

~~~powershell
git clone https://github.com/chentaosss/CiteTask.git
Set-Location CiteTask
py -3.14 -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-test.txt -c backend\constraints-win-py314.txt
.\backend\.venv\Scripts\python.exe -m pip check
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
~~~

### 2. 启动基础模式

在仓库根目录执行以下命令，将 `PG_BIN` 改为本机的 PostgreSQL 安装路径。基础模式可以体验资料管理、关键词检索和任务跟踪，无需安装 Ollama。

~~~powershell
$env:PG_BIN = 'D:\PostgreSQL\18\bin'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\preview-demo.ps1 -NoModel -Port 15173
~~~

打开 [http://127.0.0.1:15173/](http://127.0.0.1:15173/)，用 `demo` 和终端打印的随机密码登录。换用 `guest` 和它的独立密码，可以看到空白工作区。按 Ctrl+C 停止预览，再启动下一步。API 闲置两小时后也会清理临时库。

### 3. 启用本地问答

在同一个 PowerShell 窗口中运行。以下命令假设 Ollama 已加入 PATH，服务监听本机 11434 端口。只需下载缺少的模型。使用独立版时，可按[部署指南](docs/数据库初始化与部署验收.md)配置路径，并向预览脚本传入 `-OllamaDir`。

~~~powershell
ollama list
ollama pull qwen3-embedding:0.6b
ollama pull qwen3:4b-instruct-2507-q4_K_M
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\preview-demo.ps1 -Port 15173
~~~

等待向量就绪，用本次启动生成的 `demo` 密码重新登录。试着问“概要的篇幅有限制吗？”，点击回答中的《报告要求》第 2 段，核对“100～200 字”的要求，然后从引用创建任务。

## 开发与测试

| 模块 | 实现 |
| --- | --- |
| [Vue 前端](frontend/src) | 文件导入、问答交互、原文定位与[任务来源管理](frontend/src/taskSources.ts) |
| [Flask 后端](backend/app) | [问答入口](backend/app/rag.py)、[语义检索](backend/app/semantic.py)、[分项核对](backend/app/facets.py)与[任务接口](backend/app/tasks.py) |
| [数据库](database) | 表结构、演示数据、只读检查脚本和 [Alembic 迁移](backend/migrations) |
| [自动化测试](backend/tests) | 隔离数据库测试及[浏览器流程](frontend/tests) |

**接口调试**　在预览终端打印的 Flask 地址后追加 `/api/docs` 或 `/api/openapi.json`。开发端口为 5000 时可直接打开 [Swagger UI](http://127.0.0.1:5000/api/docs)。登录后将 `access_token` 填入 Authorize，详见[接口调试指南](docs/OpenAPI与SwaggerUI验收.md)。

**持久化部署**　参照 [环境变量示例](backend/.env.example) 配置 `backend/.env`。新库和已有库的操作不同，请按[建库与升级步骤](docs/数据库初始化与部署验收.md)执行。示例数据由 `seed-demo` 命令导入，请勿直接执行 `02_demo.sql`。默认配置仅供本机使用，切勿提交密钥、令牌或个人数据。

**自动检查**　给预览命令加上 `-Verify`，脚本会检查服务、登录和示例数据，输出 `PASS` 后退出。启用模型时还会检查向量、问答引用和账号隔离。

已设置 `PG_BIN` 后，可在仓库根目录运行后端测试。没有模型时跳过第一行，依赖模型的测试会自动跳过。

~~~powershell
$env:TEST_OLLAMA = '1'
Push-Location backend
try {
    .\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s tests -t . -v
} finally {
    Pop-Location
}
~~~

更多实现细节见[检索优化与评测](docs/第十轮真实场景RAG优化与统一测试.md)、[分项回答与歧义处理](docs/第十二轮分项回答与歧义处理.md)和[开发记录](docs/开发与历轮验证索引.md)。
