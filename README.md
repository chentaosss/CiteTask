# CiteTask · 有出处的文档问答与任务管理

**从课程资料里查要求，点开原文核对，再把引用保存为任务。** CiteTask 使用 Vue 3、Flask 和 PostgreSQL + pgvector，检索增强生成（RAG）所需的模型由 Ollama 在本机运行。

[3 分钟演示](docs/showcase/README.md) · [系统架构](#系统架构) · [评测与局限](#评测与局限) · [快速开始](#快速开始) · [开发与测试](#开发与测试)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/showcase/night.png">
  <img src="docs/showcase/home.png" alt="CiteTask 工作区。左侧是最近资料与任务进度，右侧可以指定资料、输入问题或选择示例。">
</picture>

[浅色工作区](docs/showcase/home.png) · [深色工作区](docs/showcase/night.png) · [手机端预览](docs/showcase/README.md#手机端)

## 从提问到任务

同一门课里，中期检查的进度摘要要写 **300～500 字**，课程报告的摘要只要 **100～200 字**。[在资料库检索“摘要”](docs/showcase/search.png)就能看到这两条要求。写报告时，可以在提问框中点 **指定资料**，选中《报告要求》。

| ① 问“概要的篇幅有限制吗？” | ② 点“查看原文”核对上下文 |
| --- | --- |
| [![回答给出 100～200 字，引用《报告要求》第 2 段](docs/showcase/answer.png)](docs/showcase/answer.png) | [![第 2 段高亮显示摘要要求，第 3 段说明正文篇幅](docs/showcase/source.png)](docs/showcase/source.png) |
| **③ 从引用创建任务** | **④ 从任务详情回看依据** |
| [![填写任务标题“撰写摘要”，确认选中第 2 段](docs/showcase/create.png)](docs/showcase/create.png) | [![撰写摘要任务保留了关联来源和查看原文入口](docs/showcase/task.png)](docs/showcase/task.png) |

点 **继续追问**，再问“那正文至少要写多少字？”[这次回答](docs/showcase/follow.png)沿用《报告要求》，引用第 3 段，说明正文不少于 3,000 字，附录不计入。再问资料中没写的字体要求时，界面会提示[依据不足](docs/showcase/missing.png)，可以打开候选段落自行核对。

桌面端按 `Ctrl + K` 查找资料，按 `Ctrl + Enter` 提问。右上角可以切换深浅主题，手机端用底部导航切换问答、资料库、任务和回答偏好。

## 系统架构

![CiteTask 架构图。Vue 在浏览器提取正文，Flask 校验账号并组织检索、问答和任务事务，Ollama 在本机推理，PostgreSQL 和 pgvector 存储业务数据与向量](docs/showcase/architecture.svg)

### 三个关键设计

| 用户会遇到的问题 | 实现与代码入口 |
| --- | --- |
| 问的是“概要”，原文写的是“摘要”，怎么找到？ | [检索入口](backend/app/semantic.py)先按账号和资料范围取候选。小库常规问答走向量近邻，较大语料或跨文档分问可结合[关键词、向量和相邻片段](backend/app/hybrid.py)。 |
| 怎样核对模型给出的出处？ | [生成与校验](backend/app/generation.py)将临时编号映射回原文。[引用复核](backend/app/citation_review.py)检查删去重复段落后是否仍能支持结论，保留必要的限制条件。[问答服务](backend/app/rag.py)返回前再次核对来源。 |
| 原文改了，旧任务会指向新的第 2 段吗？ | [创建任务](backend/app/tasks.py)时服务端核验片段归属，将任务与来源一起提交。正文替换或资料删除后，[外键置空](database/01_schema.sql#L87-L99)，保留绑定时的标题和段号，界面提示来源失效。只改标题则保留关联。[查看测试](backend/tests/test_task_sources.py#L80-L99) |

追问时，服务端从[签名上下文](backend/app/conversation.py)恢复最近的提问与出处，再读取当前账号的原文。长期回答偏好经用户确认后保存，和临时对话分开管理。

## 评测与局限

**最新同题回归通过 190/190**，其中 170 道有依据的问题答对，20 道无依据的问题安全拒答。评测使用 26 份中英文公开资料、1,772 个片段。开发过程中已反复使用这组题，成绩不能直接推算到陌生资料。

| 指标 | [首次评测](docs/generalization-round7/README.md) | [上一版](docs/scope-followup/README.md) | [最新回归](docs/precision-followup/README.md) |
| --- | ---: | ---: | ---: |
| 整体正确，含应拒答题 | 105/190 | 189/190 | **190/190** |
| 有依据却拒答 | 67/170 | 1/170 | **0/170** |
| 无依据时安全拒答 | 19/20 | 20/20 | 20/20 |
| 引齐全部首选证据的题目 | 90/170 | 165/170 | 167/170（98.24%） |
| 严格引用精度 | 121/167 | 227/266 | **229/248（92.34%）** |
| 计入等价段的引用精度 | 126/167 | 232/266 | 233/248（93.95%） |
| 中文提问中只读中文就能理解的回答 | 81/97 | 123/159 | 137/160（85.62%） |
| 平均接口耗时 | 1.09 秒 | 1.27 秒 | 1.55 秒 |
| 接口耗时 P95 | 2.54 秒 | 2.71 秒 | 3.54 秒 |

**回答和引用分开计分。** 例如，问 PostgreSQL 16 COPY 的语法选项表有没有列出 `ON_ERROR`，上一版因漏检清单而拒答。现在系统核对[完整选项表](backend/app/option_list.py)后回答“未列出”，并引用清单本身。最新回归的追问、表格、代码题分别通过 20/20、8/8、7/7。

仍有 3 题没有引齐首选段，其中 2 题找到了允许的替代段。23 道中文问题仍需阅读英文原文，主要涉及复合条件、例外和代码示例。增加复核后，平均接口耗时比上一版增加约 286 毫秒。

[190 题逐题对照](docs/showcase/comparison.csv) · [如何读评测结果](docs/showcase/README.md#评测怎么读) · [最新汇总](docs/precision-followup/summary.csv) · [评分规则](docs/generalization-round7/protocol.md)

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

启用本机模型后，[后端全量测试](docs/precision-followup/backend.log) **335/335 通过**，无跳过。[补充场景](docs/precision-followup/holdout.jsonl)通过 8/8，单独统计。Vue 前端已通过 TypeScript 类型检查和 Vite 构建。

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

仅核对已提交的评测结果与当前代码时，在仓库根目录运行以下命令，无需启动数据库和模型。重新提交全部问题的步骤见[复测记录](docs/precision-followup/README.md#实测与重现)。

~~~powershell
.\backend\.venv\Scripts\python.exe -B -X utf8 docs/precision-followup/verify.py --current
~~~

[后端测试](backend/tests) · [浏览器用例](frontend/tests) · [检索优化](docs/第十轮真实场景RAG优化与统一测试.md) · [分项回答与歧义处理](docs/第十二轮分项回答与歧义处理.md) · [开发记录](docs/开发与历轮验证索引.md)

</details>
