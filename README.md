# 课程资料问答与任务管理系统

个人课程设计项目。学生可以导入资料，提问并追溯原文，再用引用创建任务、跟踪进度。每个账号的资料、任务和偏好独立保存。向量化和生成在本机 Ollama 中完成，用户确认后才保存偏好建议。

[选题说明与设计图](docs/选题设计/选题说明.md) · [首版需求](docs/系统需求分析.md) · [持久化部署](docs/数据库初始化与部署验收.md) · [OpenAPI](docs/openapi.json) · [交付核验记录](docs/交付核验与协作记录.md) · [开发与历轮验证](docs/开发与历轮验证索引.md)

## 首次验收

建议先用临时库体验。运行结束后它会清理临时账号和数据，日常使用请按下文选择持久化部署。无需复制开发者的账号、数据库或 `backend/.env`。

| 组件 | 已验证的环境和用途 |
|---|---|
| 前端 | Vue 3、TypeScript、Vite、Axios，Node.js 24、npm 11 |
| 后端 | Python 3.14 x64、Flask 3、SQLAlchemy、Marshmallow、JWT |
| 数据库 | Windows x64，PostgreSQL 18.7，pgvector 1.0.0 |
| 智能问答 | Ollama，Qwen3 4B 与 0.6B 嵌入模型。基础模式可跳过模型 |

**先准备 PostgreSQL 服务端扩展。** 需要 PostgreSQL 安装目录中的 initdb、pg_ctl、postgres、psql 和对应主版本的 vector 扩展。仅用 pip 安装 Python 的 pgvector 包仍缺少数据库扩展。安装方法见[向量检索环境](docs/开发与历轮验证索引.md#向量检索环境)。临时演示自行执行建库、建表、样例 SQL，不用另外创建数据库或启动常驻数据库服务。

### 1. 安装依赖

在 Windows PowerShell 中执行。已经解压完整源码的读者可进入项目根目录后跳过前两行。

~~~powershell
git clone https://github.com/chentaosss/Web-System-Design.git
Set-Location Web-System-Design
py -3.14 -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-test.txt -c backend\constraints-win-py314.txt
.\backend\.venv\Scripts\python.exe -m pip check
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
~~~

[运行依赖](backend/requirements.txt) · [含测试依赖](backend/requirements-test.txt) · [Windows 验证版本](backend/constraints-win-py314.txt) · [前端锁文件](frontend/package-lock.json)。后续命令都从项目根目录执行。

### 2. 用空库自动检查安装

将 PG_BIN 改为实际目录。下例用备用端口，不会接管已在使用的 5173 工作区。检查时不显示密码，不写入已有数据库。

~~~powershell
$env:PG_BIN = 'D:\PostgreSQL\18\bin'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\preview-demo.ps1 -NoModel -Verify -Port 15173
~~~

看到 `PASS` 后程序退出。此步验证临时建库、Vue 入口、Flask、Swagger、双账号登录、资料数量、关键词检索和任务统计。去掉 `-Verify` 可以停留在基础演示界面。若端口被占用，改用其他空闲端口。

### 3. 启用本地问答并打开页面

已有 Ollama 服务监听本机 11434 时脚本会直接复用。使用独立版时可传入 `-OllamaDir`，目录下须有 `bin\ollama.exe`。首次下载模型需要联网。下列命令假设 ollama 在 PATH 中，独立版可按[部署说明](docs/数据库初始化与部署验收.md)使用可执行文件的完整路径。

~~~powershell
ollama list
ollama pull qwen3-embedding:0.6b
ollama pull qwen3:4b-instruct-2507-q4_K_M
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\preview-demo.ps1 -Port 15173
~~~

只需下载本机缺少的模型。等待向量就绪并出现 Local 地址，打开 [http://127.0.0.1:15173/](http://127.0.0.1:15173/)。不传 `-Port` 默认使用 5173。加 `-Verify` 可自动检查 30 条向量、问答引用和空账号隔离，成功后退出。按 Ctrl+C 正常停止交互演示，API 闲置两小时后也会清理临时库。

| 验收操作 | 预期现象 |
|---|---|
| 用 `demo` 登录，密码见本次启动终端 | 6 份资料、30 段、4 个任务、3 条任务来源、2 条偏好 |
| 提问“概要的篇幅有限制吗？” | 回答含 100～200 字，可点击《报告要求》第 2 段 |
| 从引用创建任务、打开详情并标记完成 | 任务关联原文，完成进度更新 |
| 切换到 `guest`，使用终端中对应的另一组随机密码 | 资料和任务均为空，问答提示添加资料 |
| 立即注册新账号 | 自动登录，工作区独立，临时预览结束后不保留 |

**接口文档**　临时演示使用终端打印的 Flask 地址，后接 `/api/docs` 或 `/api/openapi.json`。常规开发端口为 5000 时可直接查看 [Swagger UI](http://127.0.0.1:5000/api/docs) 和 [OpenAPI JSON](http://127.0.0.1:5000/api/openapi.json)。在 Swagger 中登录，复制返回的 access_token 到 Authorize，刷新页面后需重新授权。详见[接口验收](docs/OpenAPI与SwaggerUI验收.md)。

## 持久化部署和测试

全新库依次执行 [00_create.sql](database/00_create.sql) 和 [01_schema.sql](database/01_schema.sql)，配置 [backend/.env.example](backend/.env.example) 的本机副本。当前迁移头为 `af173bc2d1ef`。需要示例时，在空库中使用 `flask --app app seed-demo --database course_demo` 调用 [02_demo.sql](database/02_demo.sql)，不要直接执行该 SQL。再用 [03_check.sql](database/03_check.sql) 只读检查。账号创建、向量补算、双终端启动与已有库升级分别见[完整步骤](docs/数据库初始化与部署验收.md)。已有库请先备份并核对迁移，不要再执行空库脚本。

原开发机器已迁移的工作区可用 [start-workspace.ps1](scripts/start-workspace.ps1) 重新打开，本机入口为 [5173](http://127.0.0.1:5173/)，[接口文档使用 60855](http://127.0.0.1:60855/api/docs)。此脚本需要该机器已有的私有配置与数据，新电脑请使用上方临时演示或持久化部署。

在已设置 PG_BIN 的终端中运行完整隔离测试。没有模型时省略 TEST_OLLAMA 设置，依赖模型的用例会跳过。

~~~powershell
$env:TEST_OLLAMA = '1'
Push-Location backend
try {
    .\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s tests -t . -v
} finally {
    Pop-Location
}
~~~

## 项目结构与证据

- [后端](backend/app) 包括账号、资料、检索、分项核实、对话、任务、偏好、接口定义。[迁移](backend/migrations) 对应 [SQL](database)。
- [前端](frontend/src) 支持 TXT、Markdown、DOCX 和文字版 PDF 导入。单文件上限 10 MB、20 万字符、3000 段、PDF 200 页，扫描件需先做 OCR。
- [后端测试](backend/tests) 与 [浏览器验收](frontend/tests) 仅在隔离实例执行。真实场景和合成题的结果分别记录在[第十轮](docs/第十轮真实场景RAG优化与统一测试.md)、[第十一轮](docs/第十一轮交付前系统综合验收.md)及[第十二轮](docs/第十二轮分项回答与歧义处理.md)。各轮测试集合有重叠，历史结果不能推断任意新资料的正确率。
- **AI 协作**　开发阶段使用 Codex 辅助设计、实现、调试和验证。项目负责人确定方向、质疑不合理的评分要求并逐轮验收。运行时使用本地 Ollama。详见[关键提示、决策与 Git 记录](docs/交付核验与协作记录.md)。

以上面向本机课堂演示。未配置公网生产服务，请勿发布本机 .env、登录令牌、模型文件、数据库目录或个人资料。
