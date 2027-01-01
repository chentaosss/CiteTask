# OpenAPI 与 Swagger UI 调试

## 一、从浏览器发起一次真实问答

按[快速开始](../README.md#快速开始)启动本地问答模式。基础模式也能检查登录和接口文档，无法复现第 6 步的模型回答。打开终端显示的 Flask 地址加 `/api/docs`。首次打开无需登录，展开带锁的操作后，仍需有效的 JWT 才能访问数据。预览停止后临时数据会丢弃。

[第 84 步 Swagger 历史截图 · 桌面](swagger/swagger-ui.png) · [手机](swagger/swagger-mobile.png)。当前可用操作和输入字段见[接口规范](openapi.json)。

| 顺序 | 在 Swagger UI 中操作 | 成功标志 |
| --- | --- | --- |
| 1 | 展开 `GET /api/health`，点击 Try it out 和 Execute | HTTP 200，顶层 status 和 data.status 都为 ok |
| 2 | 未授权时执行 `GET /api/auth/me` | HTTP 401，提示重新登录，data 为 null |
| 3 | 展开 `POST /api/auth/login`，点击 Try it out，用终端的 demo 和本轮临时密码替换示例，点击 Execute | 在 Server response 下的 Response body 中找到 data.access_token |
| 4 | 点击上方 Authorize，粘贴令牌值，点击弹窗内的 Authorize 和 Close | 无需复制双引号，也无需手动添加 Bearer |
| 5 | 再次执行 `GET /api/auth/me` | HTTP 200，data.username 为 demo |
| 6 | 在 `POST /api/qa` 使用默认问题“概要的篇幅有限制吗？” | 示例库返回 answered，引用《报告要求》第 2 段，原文含 100～200 字 |
| 7 | 刷新页面，再次执行 `GET /api/auth/me` | 页面不再自动携带令牌，返回 401 |

刷新只清除页面本轮授权，已签发的令牌仍按后端有效期管理。Swagger 的请求正文、响应和生成的 curl 命令可能包含密码或令牌，录屏和截图前请遮挡。界面下方 Responses 区的 Example Value 是示例，实际结果以 Execute 后的 Server response 为准。

检查偏好时先执行 `GET /api/memories`。SQL 演示中的 `demo` 已启用 `answer_detail=brief`，重复创建同一快捷设置会返回 409。可以直接查看成功回答的 `data.applied_preferences`。要练习新增，请使用临时实例的空白账号。

检查追问时，第一次提交 `{"query":"《报告要求》规定的摘要篇幅是多少？","context":""}`。将返回的 `data.context` 原样填入下一次请求的 `context`，再问“那正文呢？”。查看 [问答接口](RAG问答接口设计与验收.md)中的状态、问题补全和引用规则。

## 二、自动生成的内容

| 分组 | 主要内容 | 操作数 |
| --- | --- | ---: |
| system | 服务状态 | 1 |
| auth | 注册、登录与当前用户 | 3 |
| tasks | 任务、来源关联、统计 | 8 |
| documents | 资料管理与关键词检索 | 6 |
| semantic | 语义检索 | 1 |
| rag | 资料问答 | 1 |
| memories | 快捷设置、自定义记忆和只读建议 | 6 |

共 17 条路径、26 个 HTTP 操作、41 个可复用的 Schema。健康检查、注册和登录公开，其余 23 个操作需要授权。以 `/api/tasks` 为例，GET 查询列表、POST 创建任务，两者共用一个路径，分别拥有查询参数和请求体。文档自身和静态文件路由不计入业务操作。

可以直接在 `POST /api/auth/register` 提交新的用户名和密码。成功时返回 HTTP 201，使用 `data.access_token` 授权后即可查看新账号的空工作区。重复使用同一用户名返回 409。检查初始演示资料时仍需使用 demo 登录。

[应用工厂](../backend/app/__init__.py) 为每个 Flask 应用创建独立的 Flask-Smorest Api，并通过 `api.register_blueprint` 注册各模块。启动时生成 OpenAPI 3.0.3，浏览器从同源 `/api/openapi.json` 读取。运行时无需访问仓库中的快照。

以 [任务列表](../backend/app/tasks.py) 为例，阅读装饰器时可先看各行承担的职责。

```python
@tasks.get("/tasks")
@jwt_required()
@tasks.operation("分页查询任务", TaskPage, description="按标题和完成状态筛选，按任务编号倒序排列。")
@tasks.arguments(TaskQuery, location="query")
def list_tasks(args):
    ...
```

- `get` 记录路径和方法。Flask-Smorest 从实际路由提取路径变量。
- `jwt_required` 在读取受保护操作的请求参数前检查令牌。回答偏好沿用整个蓝图的身份检查。规范里的锁标志描述授权方式，实际拦截由 Flask-JWT-Extended 完成。
- `operation` 是项目在 [ApiBlueprint](../backend/app/openapi.py) 上封装的文档装饰器。它通过 Flask-Smorest 的 `doc` 声明中文摘要、操作编号、授权要求、响应状态码及统一的 code、message、data 结构。成功时 data 指向业务输出 Schema。原有业务代码继续负责 dump，避免再次转换已序列化的日期。
- `arguments` 用同一份 [TaskQuery](../backend/app/schemas/tasks.py) 生成参数说明并执行实际校验。原有公共读取逻辑迁入 RequestParser。重复参数和未知字段仍返回中文 HTTP 400，错误响应仍由[统一错误处理器](../backend/app/errors.py)生成。

**维护方法**　添加接口时同时声明输入 Schema、成功输出、状态码和可能的业务错误。修改字段约束后重启 Flask，再读取规范。查询默认值、必填字段、日期格式、长度与取值范围会随 Schema 更新。偏好键值配对、来源归属、事务冲突等跨字段或查库规则仍由服务检查，需要在说明和测试中覆盖。

## 三、部署与导出

- 普通部署安装 [requirements.txt](../backend/requirements.txt)。本机验证使用 Flask-Smorest 0.47.0、Marshmallow 4.4.0、webargs 8.7.1 和 swagger-ui-bundle 1.1.0。Swagger 的脚本、样式和图标由 Flask 从已安装的包提供，关闭外部规范校验和授权持久化。
- 文档默认可访问。若服务对外开放且不需要在线调试，在 `backend/.env` 或环境变量中设置 `API_DOCS_ENABLED=false` 并重启。UI、规范及静态资源地址都会返回 404。业务接口与本地命令行导出仍可用。
- [当前规范快照](openapi.json) 供报告和离线阅读使用。网页实时使用当前应用生成的规范。接口变化后，若也要更新报告附件，可在已配置后端环境的项目根目录执行以下命令。导出不需要执行数据库迁移。

```powershell
Push-Location backend
.\.venv\Scripts\python.exe -B -X utf8 -m flask --app app openapi write ..\docs\openapi.json
Pop-Location
```

## 四、第 84 步自动验证记录

下文保留当时的测试规模。当前全量结果见[后端验收日志](precision-followup/backend.log)。

当时全量 **94 项通过，0 跳过**，用时 34.676 秒。新增的 [7 项 OpenAPI 测试](../backend/tests/test_openapi.py) 覆盖规范合法性、路由与响应、JWT、参数与示例、离线资源、关闭文档和命令行导出、临时库真实响应校验。22 个受保护操作逐一验证了无令牌返回 401。登录、任务、资料、偏好等代表性请求还用 OpenAPI 3.0 校验器比对了真实响应。规范验证与真实响应比对需要额外的测试依赖。

按 README 启动本机模型服务后，从项目根目录执行。

```powershell
.\backend\.venv\Scripts\python.exe -m pip install -r .\backend\requirements-test.txt
Push-Location backend
$env:PG_BIN = 'D:\PostgreSQL\18\bin'
.\.venv\Scripts\python.exe -B -X utf8 -m unittest -v tests.test_openapi
$env:TEST_OLLAMA = '1'
.\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -v
Pop-Location
```

[Playwright 浏览器复测脚本](../frontend/tests/swagger.browser.js) 使用本机 Chrome 和预览账号。打开 Swagger UI，展开登录操作，点击 Try it out，填写临时账号与密码，暂不点 Execute。用已连接该页面的 Playwright CLI 执行 `run-code --filename=frontend/tests/swagger.browser.js`（路径相对项目根目录）。脚本操作登录、授权、当前用户、真实问答和刷新后重新请求，仅返回验收摘要。

实测返回 demo、answered、《报告要求》第 2 段，刷新后 HTTP 401。初次检查还发现默认错误示例会把整数推断成 0，因此为 400、401、404、409、500、503 分别提供了状态码一致、data 为 null 的中文示例。修正后已在浏览器复查。所有写入均使用一次性测试库，本步无需新增数据库迁移。
