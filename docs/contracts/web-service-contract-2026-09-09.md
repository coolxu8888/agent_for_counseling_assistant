# Web 服务合同（C，2026-09-09）

状态：C 服务切片已实现；以现有 Python 单服务和现有移动 `v1` 合同为兼容基线。本文描述 A/B 可消费的服务边界。

## 1. 共同约束

- 传输使用 JSON UTF-8；成功响应至少包含 `{"status":"success"}`，失败响应为 `{"status":"error","message":"..."}`，可选 `issues` 仅用于面向服务端调试的结构化问题，不向普通用户放 Python traceback、供应商原文、请求头、密钥或文件系统路径。
- 浏览器端优先使用现有 HttpOnly、SameSite=Lax 的 `workbench_session` cookie。现有 `/api/*` 同时识别 `Authorization: Bearer <session-token>` 以兼容服务测试；移动 `/api/mobile/v1/*` 仍只使用 Bearer，本文不改移动合同。
- 除 `/health`、登录、受控邀请注册和恢复 token 交换外，端点都要求有效会话。会话过期、注销或不存在统一返回 `401 Login required.`（移动端保持其既有 `code` 字段）。
- 个案、运行、上传、模板、文档和导出都从当前会话的 `user_id` 解析。客户端给出的路径、文件名和 `user_id` 不具有授权作用。普通账号访问其他账号资源返回不泄露存在性的 `404`；需要管理员权限的操作对已登录非管理员返回 `403`。
- 当前 Web 产品不开放自由注册。没有有效的一次性 `invite_token` 时，`POST /api/signup` 只有在部署显式开启兼容邀请码时才可用；默认 `WORKBENCH_ALLOW_SIGNUP` 关闭。首期不接邮箱验证、短信、微信、MFA 或第三方账号平台。
- 诊断和 usage 只在后端保存。普通用户的登录、运行、历史、文档和下载响应不含 Token、原始 usage、模型路由、校验 JSON 或供应商错误；运营导出另有白名单合同（见第 7 节）。

## 2. 现有兼容端点

以下路径保持现有字段和行为，C 只补所有权校验或在不破坏旧字段的前提下增加非诊断字段。

| 方法与路径 | 鉴权 | 请求要点 | 成功结果 |
| --- | --- | --- | --- |
| `GET /health` | 无 | 无 | `{"status":"ok"}` |
| `GET /api/session` | 可选 | cookie/Bearer 可选 | `authenticated`、`user`（未登录为 `null`）、`auth_config`、`workspace_policy`、部署状态摘要 |
| `POST /api/login` | 无 | `{ "username": "...", "password": "..." }` | 设置 HttpOnly cookie；返回 `user`、`expires_at`、策略。失败 `401`。 |
| `POST /api/logout` | 会话可选 | `{}` | 清除 cookie，返回成功。 |
| `POST /api/signup` | 无，但必须受控 | `{ "username", "password", "password_confirm", "invite_token" }`；静态邀请码仅作已配置部署的兼容路径 | 创建隔离 counselor workspace 并登录；默认未开启返回 `403`，无效/过期/已使用邀请返回 `403`。 |
| `POST /api/account` | 会话 | `{ "action":"change_password", "current_password", "new_password", "new_password_confirm" }` | 轮换当前账号密码；当前密码不正确或确认不匹配返回 `400`。 |
| `POST /api/cases` | 会话 | 现有 `list/create/update/detail/export/delete` action | 个案和个案导出只属于当前账号；删除必须同时清理上传、运行目录、当前文档状态及关联索引。 |
| `POST /api/uploads` | 会话 | `{ "case_id"? }` | 返回当前账号可见上传列表。给出其他账号 `case_id` 返回 `404`。 |
| `POST /api/upload` | 会话 | `{ "filename", "content_base64", "content_type"?, "case_id"? }` | 上传记录和模板引用绑定当前账号；其他账号个案不得写入。 |
| `POST /api/runs` | 会话 | `list` 或 `{ "action":"detail", "run_id":"opaque-id" }`；detail 暂接受旧 `run_dir` 输入回退 | list 每项返回 `run_id`、`case_id`、`workflow`、`created_at`、可见 `available_files` 和安全 `download_files`；detail 增加正文结果。响应不返回 `run_dir`、`run_name`、本地路径或诊断文件。C 先由当前账号的注册记录解析目录。 |
| `POST /api/run` | 会话 | `{ "input", "workflow":"AUTO"?, "case_id"?, "structured"?, "render_docx"?, "dry_run"?, "output_style"? }` | 显式白名单返回 `run_id`、`case_id`、`workflow`、`clean_output`、可选 `structured_output` 和 `docx:{status,filename,download_url}` 等产品字段；`case_id` 必须属于当前账号。成功且有可信 `clean_output.md` 时，服务端同时创建唯一当前文档。普通响应不显示服务器路径、原始模型输出、路由分数、校验 JSON、供应商或 usage 诊断。 |
| `POST /api/render-docx`、`/api/fill-template`、`/api/inspect-template`、`/api/draft-template` | 会话 | fill/draft 对既有运行优先接受 `run_id`，暂保留 `run_dir` 输入兼容；模板使用 `template_ref` | 所有运行、上传模板和输出均做服务端所有权检查；拒绝跨账号或越界路径。fill/draft 成功响应包含 `run_id`。 |
| `GET /api/runs/<run_id>/artifacts/<docx\|filled_template>` | 会话 | 仅接受合同列出的 artifact key | 服务端按当前账号解析运行并返回文件；不存在、跨账号或非法 key 统一 `404`，URL 不含本地路径。 |
| `GET /files/<encoded path>` | 会话 | 仅使用服务端生成的下载链接 | 只下载已注册且属于当前账号的文件；不返回未授权路径。 |
| `POST /api/audit`、`POST /api/demo-catalog`、`POST /api/workspace` | 会话 | 现有 action | 审计、演练目录和工作区状态/备份/恢复/清理保留现有形状；备份必须含当前文档状态，不得只含旧 DOCX。 |

`/api/run` 的工作流仍是 W1–W6 并列能力，`AUTO` 一次只选择一个；本合同不引入 W3+W5 自动串联。移动端 `/api/mobile/v1` 的登录、个案、运行和 artifact 路径不改动。

## 3. 受控管理员与恢复

管理员是服务端用户记录中 `role=admin` 的账号；角色不能由浏览器注册 payload 自行提升。部署需通过受控环境配置或离线初始化把至少一个账号标为管理员。C 不建立运营前端。

### 3.1 查询和最小操作

`GET /api/admin/users`（管理员）返回不含密码、会话 token 或恢复 token 的用户摘要：

```json
{
  "status": "success",
  "users": [
    {"id": 7, "username": "counselor_a", "role": "counselor", "created_at": "2026-09-09T10:00:00+08:00"}
  ]
}
```

`POST /api/admin/users` 支持最小 action；按用户名选择目标，也可用显式 `target_user_id`，会话注入的操作者 `user_id` 绝不解释为目标账号：

```json
{"action":"create", "username":"counselor_a", "password":"至少8位"}
```

直接创建账号但不自动把密码写入响应；重复用户名或非法密码为 `400`。

```json
{"action":"invite", "username":"counselor_b", "role":"counselor", "expires_in_hours":72}
```

返回一次性邀请凭据（仅返回 token 的这次响应可见）：

```json
{"status":"success", "invite":{"username":"counselor_b", "role":"counselor", "invite_token":"opaque-token","expires_at":"2026-09-12T10:00:00+08:00"}}
```

邀请 token 只能用于 `/api/signup` 一次，服务端只保存 token 摘要；响应、审计和日志不记录明文 token。用户名和密码先完成校验，账号创建与 token 消费再在同一 SQLite 写事务中完成；校验或写入失败不消费 token。无效、过期、已消费、用户名不匹配（包括用同一用户名重放）的 token 统一 `403 Invite is invalid or expired.`。

```json
{"action":"issue_recovery", "username":"counselor_b", "expires_in_hours":24}
```

返回一次性 `recovery_token`，由管理员通过受控渠道交给账号持有人；响应只含 token、用户名和过期时间，不含原密码。持有人使用第 3.2 节交换新密码。

```json
{"action":"reset_password", "username":"counselor_b", "new_password":"新的至少8位"}
```

管理员也可在已确认身份的受控操作中直接重置密码；不会返回密码。不存在的账号、非 counselor 角色或无效密码均为 `400`，并不泄露其他账号数据。

### 3.2 无第三方验证的恢复交换

`POST /api/recover` 不要求登录，但必须提供管理员签发的未过期一次性 token：

```json
{"recovery_token":"opaque-token", "new_password":"新的至少8位", "new_password_confirm":"新的至少8位"}
```

成功返回新会话 cookie 和 `user`；密码先校验，密码轮换、旧会话删除和 token 消费在同一 SQLite 写事务中完成。无效/过期/已消费 token 返回 `403`；确认不一致或密码不合规返回 `400`，且不消费 token。这是首期唯一的无邮箱/短信/MFA 恢复路径，不应在 UI 中暗示外部验证已接通。

管理员端点的审计只保存 action、目标用户 ID、操作者 ID、时间和结果类别，不保存密码、token、咨询材料或文件路径。

## 4. 智能续写服务

`POST /api/continue` 复用现有 `run_agent` 使用的 DeepSeek 配置、`build_chat_payload`、URL、超时和服务端 `DEEPSEEK_API_KEY`。浏览器永远不直连供应商。

请求：

```json
{
  "request_id":"client-generated-opaque-id",
  "case_id":12,
  "prefix":"当前输入框已有的脱敏文本",
  "context":"可选的短上下文",
  "enabled":true
}
```

约束：`prefix` 和 `context` 总长度受服务端上限（默认 4,000 个 Unicode 字符）限制；空输入或 `enabled=false` 返回 `400`。按账号节流（默认同一账号每秒最多一次，超过返回 `429`，可由环境变量调小/调大）；供应商请求沿用配置 timeout 并设置续写专用较小 `max_tokens`，不可因续写阻塞主运行。

成功：

```json
{
  "status":"success",
  "request_id":"client-generated-opaque-id",
  "completion":"建议先记录本次变化，再决定下一步……"
}
```

服务端不把 `prefix`、`context` 或 completion 写入普通审计/日志；仅保留供应商、模型、延迟、usage 状态等运营元数据。usage 缺失时字段为 `null`/`unavailable`，不写成 0。

失败：

- 缺少服务端 key：`503`，消息为 `Continuation service unavailable.`；不得泄露配置值。
- DeepSeek 超时：`504`，消息为 `Continuation timed out; try again.`。
- 供应商或响应格式错误：`502`，消息为 `Continuation failed; try again.`。
- 违反长度/参数：`400`；节流：`429` 并可带 `Retry-After`。

取消和过期由客户端控制：A 为每次请求保留 `request_id`，取消时调用 `AbortController.abort()`；服务端若已开始供应商调用，不承诺回滚。客户端必须丢弃与当前输入不匹配的迟到响应（`request_id` 不同、候选已被接受/忽略或输入版本已变化），不能把迟到候选插回输入框。服务器可在请求开始前对同账号较旧序号返回 `409` 和 `code:"continuation_stale"`；这不是主流程失败。

## 5. 文档 HTTP 适配（B 模块接线边界）

C 负责 HTTP、会话和所有权；B 负责 `workbench_documents.py` 的当前文档存储/编辑状态、revision、渲染和下载回调。C 不复制 B 的编辑器或第二份文档版本。所有请求使用不透明 `run_id`，由 C 从当前用户可访问的 `run_artifacts` 解析真实目录；客户端不得提交真实路径。

### 5.1 读取当前状态

`GET /api/documents?run_id=<opaque-run-id>`

成功响应中的 `document` 是 B 模块的 canonical JSON；`blocks` 是当前唯一可编辑状态，不另存“AI 原稿”：

```json
{
  "status":"success",
  "document": {
    "schema":"web-workbench-document/v1",
    "document_id":"2026-09-09-110000-W3",
    "revision":4,
    "updated_at":"2026-09-09T11:20:00+00:00",
    "template_ref":null,
    "blocks":[
      {"type":"heading","level":1,"runs":[{"text":"本次咨询记录","marks":["bold"]}]},
      {"type":"paragraph","runs":[{"text":"当前文本","marks":[]}]}
    ],
    "run_id":"run-opaque-12",
    "case_id":12,
    "docx_available":true,
    "download_url":"/api/documents/download?run_id=run-opaque-12"
  }
}
```

成功运行若有可信 `clean_output.md`，C 会把 Markdown 标题、段落和列表映射为 canonical blocks，并通过 B 首次保存为 revision 1；A 不负责做首次格式转换。历史 run 第一次 GET 也执行同一幂等初始化。只有旧 `output.docx`、没有可信文本源时不得反解析或猜测 Word 内容，返回 `404 document_not_found`。跨账号、已删个案和未注册 run 同样返回 `404`，不得泄露路径。

### 5.2 保存、重新生成和下载

`POST /api/documents` 请求：

```json
{
  "action":"save",
  "run_id":"run-opaque-12",
  "revision":4,
  "document":{
    "schema":"web-workbench-document/v1",
    "document_id":"run-opaque-12",
    "revision":4,
    "updated_at":"2026-09-09T11:20:00+00:00",
    "template_ref":null,
    "blocks":[{"type":"paragraph","runs":[{"text":"修改后的当前文档","marks":[]}]}]
  }
}
```

请求可用 `expected_revision` 代替顶层 `revision`；若两者同时存在，以 `revision` 为准。它们都映射为 B 的 `expected_revision` CAS 参数，`document.revision` 本身不替代该前置条件。成功返回新的 `revision` 和完整当前状态。`revision` 只用于并发冲突控制，不代表另一个“原始版”。schema/block 校验失败返回 `400 document_invalid`；revision 过期返回 `409`：

```json
{"status":"error", "code":"document_revision_conflict", "message":"Document changed; reload before saving.", "document":{"revision":5,"blocks":[...]}}
```

重新生成：

```json
{"action":"regenerate", "run_id":"run-opaque-12", "revision":5, "confirm_overwrite":true, "document":{ "schema":"web-workbench-document/v1", "document_id":"run-opaque-12", "revision":5, "updated_at":"2026-09-09T11:20:00+00:00", "template_ref":null, "blocks":[...] }}
```

没有 `confirm_overwrite=true` 时返回 `409 document_overwrite_confirmation_required`；服务端在覆盖前必须确认，失败时保留现有当前内容。B 模块负责重生成/渲染失败时保留文本，C 只转译安全错误。

下载：`GET /api/documents/download?run_id=<opaque-run-id>`，只在当前文档确实有 DOCX 输出时返回 `application/vnd.openxmlformats-officedocument.wordprocessingml.document` 和安全 `Content-Disposition`；否则 `404`。下载仍可由旧 `/files/...` 路径兼容，但新前端不拼服务器路径。

## 6. 运行与文档所有权检查

服务端在以下步骤都使用同一条检查链：会话 → `user_id` → `run_artifacts` 注册记录 → 可选 `case_id` 必须与注册记录和个案拥有者一致 → 路径必须在服务根目录内。不能只靠隐藏前端入口或检查路径前缀。

- 删除个案：删除该个案的 uploads、run_artifacts、当前文档状态、生成目录和个案审计；不能留下可读的文档状态。
- 工作区清空/过期清理：清理当前文档状态以及对应文件，并保留其他账号数据。
- 个案导出和工作区备份：在清单中包含当前文档状态及 revision；恢复时重建为目标账号的新 ID/新路径，不接受备份内原始绝对路径作为授权依据。
- 旧数据兼容：没有 `current_document.json` 时，只能从同一已授权 run 的 `clean_output.md` 做一次 canonical 初始化；不能把旧 `output.docx` 二进制伪装成已编辑状态。
- 生命周期互斥：同一 run 的读取、保存、重生成、下载、删除和备份使用同一 C 层互斥键；删除/工作区清理取得锁后再次确认授权和记录。B 模块仍负责文件级 CAS，C 层锁不替代 B 对并发 `expected_revision` 的校验。两层锁都只覆盖同一 Python 解释器；若改成多 worker、进程或主机，必须先增加外部锁或事务型条件更新存储。

## 7. Usage 标准化与单个案运营导出

唯一用量来源是 DeepSeek 响应的 `usage` 对象。后端保留脱敏原始 usage（现有 `metadata.json` 的 `usage` 键）并增加标准化对象：

```json
{
  "usage": {"prompt_tokens":120,"completion_tokens":35,"total_tokens":155},
  "usage_normalized": {
    "input_tokens":120,
    "output_tokens":35,
    "total_tokens":155,
    "status":"available"
  }
}
```

兼容 `prompt_tokens`/`input_tokens`、`completion_tokens`/`output_tokens` 和 `total_tokens`。只有数值为非负整数才能作为对应字段；缺失或格式异常为 `null`，不得转换成 0。若 input/output 均可用而 provider 未给 total，可记录可审计的加和并标记 `total_source:"derived"`；任一必需值不可用则汇总不纳入累计。模型已成功但结构化校验或 DOCX 失败，仍必须保留 raw usage、标准化结果和延迟。

仅管理员可查询自己 workspace 内、自己拥有的单个案运营 usage；管理员角色本身不授予跨账号读取权。当前没有跨 workspace 授权模型，其他账号的 `case_id` 返回不泄露存在性的 `404`：

`GET /api/admin/cases/<case_id>/usage`

这是单个案、白名单字段的摘要，不返回咨询材料、模型输出、原始 prompt、路径、密钥、Authorization 或任意诊断 JSON：

```json
{
  "status":"success",
  "scope":"single_case",
  "case_id":12,
  "records":[
    {
      "run_id":"run-opaque-12",
      "timestamp":"2026-09-09T11:20:00+08:00",
      "provider":"deepseek",
      "model":"deepseek-v4-flash",
      "workflow":"W3",
      "input_tokens":120,
      "output_tokens":35,
      "total_tokens":155,
      "usage_status":"available",
      "status":"success",
      "latency_seconds":2.41
    }
  ],
  "totals":{"input_tokens":120,"output_tokens":35,"total_tokens":155,"run_count":1}
}
```

`GET /api/admin/cases/<case_id>/usage/export?format=json|csv` 使用同一白名单。JSON 返回上述对象并加 `exported_at`；CSV 首行固定为：

```text
run_id,timestamp,provider,model,workflow,input_tokens,output_tokens,total_tokens,usage_status,status,latency_seconds
```

`case_id` 不存在或管理员无权访问返回 `404`；非管理员 `403`；`format` 不在 `json,csv` 返回 `400`。只允许一个 `case_id`，不提供全工作区/跨个案汇总。导出标记为演练统计，不等同正式账单。

## 8. 错误与脱敏矩阵

| HTTP | `code`（如提供） | 适用情形 | 必须避免 |
| --- | --- | --- | --- |
| `400` | `invalid_request` | 缺字段、格式、密码确认、长度、非法 action | 回显敏感 payload |
| `401` | `authentication_required` | 缺失/过期会话 | 暗示资源是否存在 |
| `403` | `forbidden` / `invite_invalid` | 非管理员、无效邀请、无效恢复 token | 返回 token 摘要或其他账号信息 |
| `404` | `not_found` | 跨账号、已删个案、未注册运行/文档 | 文件绝对路径、跨账号线索 |
| `409` | `document_revision_conflict` / `continuation_stale` | 文档并发冲突、迟到续写 | 覆盖当前文档或阻断主运行 |
| `429` | `rate_limited` | 续写节流 | 记录输入全文 |
| `502` | `provider_error` | 供应商错误/响应畸形 | DeepSeek 原文、API key |
| `503` | `service_unavailable` | 未配置服务端 key | 配置值、环境文件 |
| `504` | `provider_timeout` | 供应商超时 | traceback、请求内容 |

普通用户响应的错误消息保持短、可行动和脱敏；详细错误类别、usage、路由、校验和延迟仅进入受控后端元数据。

## 9. 兼容性验收

- 现有 `scripts/test_web_workbench.py`、`test_workbench_store.py`、`test_run_agent.py` 与 `test_mobile_api_contract.py` 必须继续通过；`/api/mobile/v1` 默认不改。
- 新测试使用临时目录、合成账号和合成材料；导入 `web_workbench` 只能在当前独立 worktree，不读取主检出 `.env`、真实个案或运行产物。
- 续写测试覆盖：成功、缺 key、超时、畸形响应、节流、`request_id` 回显和迟到响应丢弃。usage 测试覆盖：别名、缺失/异常、不为零、模型成功后校验/DOCX 失败仍保留。
- 管理员/隔离测试逐项覆盖匿名、非管理员、跨账号个案/运行/文档/导出拒绝；文档模块接入前可用明确的 `document_module_unavailable` 失败，不以模拟成功冒充端到端完成。
