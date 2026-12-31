# CiteTask · 有出处的文档问答与任务管理

**从课程资料里查要求，点开原文核对，再把引用变成能跟踪的任务。** 这套本地检索增强生成（RAG）应用使用 Vue 3、Flask 和 PostgreSQL + pgvector，模型由 Ollama 在本机运行。

[3 分钟演示](docs/showcase/README.md) · [系统架构](#系统架构) · [评测与局限](#评测与局限) · [快速开始](#快速开始) · [开发与测试](#开发与测试)

> **“概要的篇幅有限制吗？”**
>
> CiteTask 找到《报告要求》第 2 段的“正文前须有 100～200 字摘要”。点击 **从引用创建任务**，把这段要求挂到“撰写摘要”上。从任务详情点 **查看原文**，可以直接回到这一段。

[![CiteTask 实机演示。用户问概要篇幅，系统给出摘要字数要求，下方可查看第 2 段或从引用创建任务](docs/showcase/answer.png)](docs/showcase/README.md)

[查看定位到的原文](docs/showcase/source.png)　→　[选择任务来源](docs/showcase/create.png)　→　[从任务回看依据](docs/showcase/task.png)

## 系统架构

![CiteTask 架构图。Vue 在浏览器提取正文，Flask 校验账号并组织检索、问答和任务事务，Ollama 在本机推理，PostgreSQL 和 pgvector 存储业务数据与向量](docs/showcase/architecture.svg)

### 三个关键设计

| 用户会遇到的问题 | 实现与代码入口 |
| --- | --- |
| 问的是“概要”，原文写的是“摘要”，怎么找到？ | [检索入口](backend/app/semantic.py)先按账号和资料范围取候选。小库常规问答走向量近邻，较大语料或跨文档分问可结合[关键词、向量和相邻片段](backend/app/hybrid.py)。 |
| 怎样核对模型给出的出处？ | [生成与校验](backend/app/generation.py)给本轮原文临时编号，检查返回结构、编号和部分数值条件，再映射到真实片段。[问答服务](backend/app/rag.py)返回前复查来源。证据不足时可显示候选供核对，不提供从该回答创建任务的入口。 |
| 原文改了，旧任务会指向新的第 2 段吗？ | [创建任务](backend/app/tasks.py)时服务端核验片段归属，将任务与来源一起提交。正文替换或资料删除后，[外键置空](database/01_schema.sql#L87-L99)，保留绑定时的标题和段号，界面提示来源失效。只改标题则保留关联。[查看测试](backend/tests/test_task_sources.py#L80-L99) |

追问时，服务端从[签名上下文](backend/app/conversation.py)恢复最近的提问与出处，再读取当前账号的原文。长期回答偏好经用户确认后保存，和临时对话分开管理。

## 评测与局限

> 以下结果来自本地实验版本。本次文档提交仅附逐题记录，未包含相应的算法改动和新增测试。

用 **26 份中英文公开资料、190 道题** 检查回答与证据。首次测试发现，45 道有答案的问题被同名多版本判断拦下，其中 43 道在检索候选中已经找齐了证据。后续改进了年份和版本识别、表格行列匹配与追问处理，再用原题回归。

| 指标 | 首次独立评测 | 优化后同题回归 |
| --- | ---: | ---: |
| 整体正确，含应拒答题 | 105/190（55.26%） | **133/190（70.00%）** |
| 有依据却拒答，越低越好 | 67/170 | 45/170 |
| 无依据时安全拒答 | 19/20 | 20/20 |
| 引齐全部指定证据 | 90/170 | 115/170 |
| 指定证据占全部引用的比例 | 121/167 | 154/195 |
| 接口耗时 P95 | 2.54 秒 | 2.91 秒 |

**70% 是同一题集的回归成绩。** 33 题由错转对，5 题由对转错。表格题仍只答对 4/8，连续追问答对 14/20。一次典型失误是问题限定“农村居民”，正确行已进入上下文，回答却引用了全国数据。这也是界面保留原文入口的原因。

[逐题对照](docs/showcase/comparison.csv) · [如何读评测结果](docs/showcase/README.md#评测怎么读)

## 快速开始

Windows x64 · PowerShell。预览脚本新建一次性数据库，内置 **6 份资料、30 个片段、4 个任务**，不需要准备自己的文件。停止后清理临时库。需要长期保存数据时请使用[持久化部署指南](docs/数据库初始化与部署验收.md)。

| 组件 | 已验证环境 |
| --- | --- |
| 前端 | Vue 3、TypeScript、Vite、Axios，Node.js 24、npm 11 |
| 后端 | Python 3.14 x64、Flask 3、SQLAlchemy、Marshmallow、JWT |
| 存储 | PostgreSQL 18.7、pgvector 1.0.0 |
| 本地问答 | Ollama、Qwen3 Embedding 0.6B、Qwen3 4B |

### 安装依赖

先安装 PostgreSQL 和[匹配的 pgvector 服务端扩展](docs/开发与历轮验证索引.md#向量检索环境)。两种模式都需要 `vector` 扩展及 `initdb`、`pg_ctl`、`postgres`、`psql`。将下方 `PG_BIN` 改为本机路径。

~~~powershell
git clone https://github.com/chentaosss/CiteTask.git
Set-Location CiteTask
py -3.14 -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-test.txt -c backend\constraints-win-py314.txt
.\backend\.venv\Scripts\python.exe -m pip check
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
$env:PG_BIN = 'C:\Program Files\PostgreSQL\18\bin'
~~~

### 选择一种预览模式

**本地问答模式**可复现首页演示。先启动本机 Ollama 服务，默认端口为 11434。下列命令假设 Ollama 已加入 PATH，已有的模型可跳过下载。独立版可按[部署指南](docs/数据库初始化与部署验收.md)配置路径并传入 `-OllamaDir`。

~~~powershell
ollama list
ollama pull qwen3-embedding:0.6b
ollama pull qwen3:4b-instruct-2507-q4_K_M
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\preview-demo.ps1 -Port 15173
~~~

**基础模式**无需 Ollama。可以[检索原文并创建任务](docs/showcase/README.md#无模型演示)，不提供本地生成问答。

~~~powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\preview-demo.ps1 -NoModel -Port 15173
~~~

预览启动后，在本机浏览器打开 http://127.0.0.1:15173/，用 `demo` 和终端打印的随机密码登录。`guest` 有独立密码和空白工作区。按 Ctrl+C 结束预览，API 闲置两小时也会退出。重启后使用新密码。

## 开发与测试

本地第八轮实验版本中，启用本机模型的后端测试 **302/302 通过**，无跳过。测试覆盖账号隔离、来源变更和任务事务等行为。问答质量单独按[证据和答案](#评测与局限)评估。

- **导入**　[浏览器解析](frontend/src/documentImport.ts)支持 TXT、Markdown、DOCX 和文字版 PDF。单文件上限 10 MB、20 万字符、3,000 段，PDF 最多 200 页。扫描件需先做 OCR。[后端分段](backend/app/documents.py)并[异步补算向量](backend/app/embedding_jobs.py)。
- **接口**　预览终端打印的 Flask 地址后追加 `/api/docs` 或 `/api/openapi.json`。登录后在 Authorize 输入 `access_token`。[OpenAPI 文件](docs/openapi.json) · [调试指南](docs/OpenAPI与SwaggerUI验收.md)
- **部署**　参照[环境变量示例](backend/.env.example)与[建库和迁移步骤](docs/数据库初始化与部署验收.md)。导入示例数据使用 `seed-demo`，请勿直接执行 `02_demo.sql`。避免提交密钥、令牌和个人资料。
- **冒烟检查**　给任一预览命令加 `-Verify`，脚本验证服务、登录、示例数据和检索后退出。问答模式同时检查本地模型、引用和账号隔离。

<details>
<summary>运行后端测试与查看历史验证记录</summary>

在仓库根目录设置好 `PG_BIN` 后执行。没有模型时省略第一行，依赖模型的测试会跳过。

~~~powershell
$env:TEST_OLLAMA = '1'
Push-Location backend
try {
    .\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s tests -t . -v
} finally {
    Pop-Location
}
~~~

[后端测试](backend/tests) · [浏览器用例](frontend/tests) · [检索优化](docs/第十轮真实场景RAG优化与统一测试.md) · [分项回答与歧义处理](docs/第十二轮分项回答与歧义处理.md) · [开发记录](docs/开发与历轮验证索引.md)

</details>
