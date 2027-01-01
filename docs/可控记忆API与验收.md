# 第 79 步　可控记忆管理 API 与验收

本文保留第 79 步的快捷设置验收记录。当前版本新增自定义记忆和只读建议接口 `POST /api/memories/suggest`，见[主动建议与确认保存](自定义记忆与确认保存.md)。

学生先保存“先列待办”，重新登录后暂时停用它，改成“先给结论”。此时管理列表应显示新值，已启用列表应为空。只有学生主动重新启用后，新值才进入已启用列表。

[第 78 步表设计](可控记忆设计与验收.md) · [接口实现](../backend/app/memory_api.py) · [数据存取](../backend/app/memories.py) · [自动化测试](../backend/tests/test_memory_api.py)

## 1. 接口约定

`memories` 表由迁移 `9f4b2c73a8de` 创建。使用自定义记忆前，请按[部署说明](数据库初始化与部署验收.md)升级至 `af173bc2d1ef`。所有管理操作都需要登录。通过 `POST /api/auth/login` 获得 `data.access_token`，随后发送 `Authorization: Bearer <令牌>`。新增、修改使用 `Content-Type: application/json`。

| 方法与路径 | 输入 | 成功 HTTP 状态与 data |
| --- | --- | --- |
| `GET /api/memories` | 可选 `page`、`page_size`、`enabled` | 200，包含 `items` 和筛选后的总数 `total` |
| `POST /api/memories/suggest` | `query`，去掉首尾空白后 1～1,000 字符 | 200，`suggestion` 为建议文本或 null，不写入偏好 |
| `POST /api/memories` | 仅 `preference_key` 和 `value`，均必填 | 201，新记录，默认启用 |
| `GET /api/memories/{id}` | 本人记录编号 | 200，完整偏好 |
| `PUT /api/memories/{id}` | `value`、`enabled` 至少一项 | 200，修改后的完整偏好 |
| `DELETE /api/memories/{id}` | 本人记录编号，无需请求体 | 200，形如 `{"id":1}` |

列表按 `preference_key` 升序，同类按更新时间和编号降序排列，默认包含停用项。页码从 1 开始，最大为 2147483647。每页默认 20 条，可选 1～100 条。超出最后一页时 `items` 为空，`total` 保持实际总数。状态筛选只接受小写 `true` 或 `false`，例如 `GET /api/memories?enabled=false&page=1&page_size=20`。未知或重复的列表参数返回 400。

| 偏好键 | 可用的值 | 含义 |
| --- | --- | --- |
| `answer_order` | `tasks_first`、`conclusion_first` | 先列待办、先给结论 |
| `answer_detail` | `brief`、`expanded` | 简明回答、详细说明 |
| `custom` | 1～200 字符 | 自定义记忆，每个账号最多 10 条，含已停用项 |

快捷设置使用表中固定选项，区分大小写。修改时键和归属保持不变。请求体中的 `enabled` 必须是 JSON 布尔值，字符串 `"false"`、数字 `0` 和 `null` 都会被拒绝。只提交一个字段时，另一个字段保留原值。若两项同时提交且任一项不合法，整次修改失败。

## 2. 用一次实际请求理解保存与停用

本轮使用本机回环地址、随机端口和独立 PostgreSQL，测试账号首次创建记录时发送以下请求。示例省略令牌内容。

```http
POST /api/memories HTTP/1.1
Authorization: Bearer <令牌>
Content-Type: application/json

{"preference_key":"answer_order","value":"tasks_first"}
```

服务返回 HTTP 201。时间包含时区，记录编号由数据库分配。后续请求使用响应中的 `data.id`。

```json
{
  "code": 0,
  "message": "偏好已保存",
  "data": {
    "id": 1,
    "preference_key": "answer_order",
    "value": "tasks_first",
    "enabled": true,
    "created_at": "2026-12-23T20:17:25.578719+08:00",
    "updated_at": "2026-12-23T20:17:25.578719+08:00"
  }
}
```

以下为同一次 HTTP 联调的后续结果，路径省略 `/api`。

| 操作 | 请求 | 实测结果 |
| --- | --- | --- |
| 重复新增 | 再发一次相同 POST | 409，提示修改原记录 |
| 换令牌读回 | 再次登录，使用新令牌 `GET /memories/1` | 200，编号、值、状态、两个时间与首次响应一致 |
| 停用 | `PUT /memories/1` 提交 `{"enabled":false}` | 200，保留 `tasks_first` |
| 查看生效项 | `GET /memories?enabled=true` | 200，`{"items":[],"total":0}` |
| 修改停用项 | `PUT /memories/1` 提交 `{"value":"conclusion_first"}` | 200，新值已保存，仍为停用 |
| 重新启用 | `PUT /memories/1` 提交 `{"enabled":true}` | 200，启用 `conclusion_first` |
| 删除并复查 | `DELETE /memories/1`，随后 `GET /memories/1` | 删除返回 200，复查返回 404 |

后续前端应在用户确认保存后发送 POST 或 PUT，二次确认删除后再发送 DELETE。取消操作无需发请求。接口收到合法请求就会执行，无法从请求本身判断用户是否点击过确认。当前没有网页入口，`/api/qa` 仍按原有流程检索和生成，偏好管理不调用模型。

## 3. 错误处理和账号隔离

成功响应使用 `code: 0`。失败响应中的 `code` 与 HTTP 状态码相同，`data` 为 `null`，`message` 给出提示。

| HTTP 状态 | 触发条件 | 客户端处理 |
| --- | --- | --- |
| 400 | 非法 JSON、未知字段、偏好键值错配、错误的布尔值或分页参数 | 保留输入并提示修正 |
| 401 | 未登录、令牌无效或过期、账号已不存在 | 重新登录 |
| 404 | 本人无此记录，包括编号属于他人 | 统一提示“偏好不可用”，刷新本人列表 |
| 409 | 重复新增同类快捷设置、自定义记忆内容重复或超过 10 条 | 展示原记录，交由本人决定是否修改 |
| 500 | 数据库操作异常 | 后端回滚。客户端重新读取状态，再决定是否重试 |

**如何避免跨账号访问？** 蓝图在处理请求前验证 JWT 并检查用户是否存在。列表、详情、更新和删除都限定当前用户。创建时归属来自登录身份。请求体不能指定 `user_id`。对另一账号的有效编号和不存在的编号，正常格式的详情、修改和删除请求收到相同的 404 响应。

**两个窗口同时操作会怎样？** 快捷设置按账号和类别去重，自定义记忆按账号和内容去重。两个唯一约束冲突均会返回 409。修改先用 `SELECT … FOR UPDATE` 锁定本人记录，再校验和比较值，只更新提交的字段。两个窗口分别改值和停用，最终两项变化都保留。重复设置同一状态不会刷新 `updated_at`。若同时改同一个字段，后执行的有效更新会覆盖前一次。

## 4. 第 79 步快捷设置复测与结果

在项目根目录运行。需要已安装 pgvector 扩展文件的 PostgreSQL。测试用[隔离脚本](../backend/tests/isolated_app.py)创建临时实例，自动运行迁移，结束后清理。无需正式库密码，无需 Ollama。

```powershell
Push-Location backend
$env:PG_BIN = 'D:\PostgreSQL\18\bin'
.\.venv\Scripts\python.exe -B -X utf8 -m unittest -v tests.test_memories tests.test_memory_api
Pop-Location
```

本轮在 PostgreSQL 18.7 上完成 7 项数据库测试和 10 项 API 测试。接口测试使用 Flask 测试客户端，另通过本机 HTTP 服务核对第 2 节的请求。启用本机 Ollama 并设置 `TEST_OLLAMA=1` 后，从 `backend` 运行同一 Python 的 `-m unittest discover -v`，后端 63 项全部通过，未跳过。

| API 测试组 | 结果 |
| --- | --- |
| 登录、重新登录、启停、删除、重新创建 | 新令牌可读回原设置，重复停用时间不变，删除后可重新创建 |
| 分页与筛选、异常查询与编号 | 分页总数和筛选正确，无效参数与越界编号按约定返回 |
| 非法新增及修改 | 拒绝伪造归属、任意文本和错误类型，原记录不变 |
| 重复新增、并发新增、并发编辑 | 启用与停用时均禁止重复新增。并发新增一次 201、一次 409。并发修改不同字段均保留 |
| 双账号、令牌和失效账号 | 两账号可保存同一键。对他人记录不可读写，未认证或已失效身份返回 401 |
| 模拟提交失败 | 分别在新增、修改、删除提交时注入数据库异常，均返回 500，复查原数据未变。响应与传入日志函数的参数均不含异常详情 |
