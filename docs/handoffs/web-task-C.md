# Web Task C 交接

更新时间：2026-09-16 13:11 (+08:00)

## 交付结论

C 已完成 Web 后端服务边界、受控账号、个案/运行所有权、文档生命周期、产品响应脱敏和兼容迁移。产品侧优先使用 opaque `run_id`；新产品响应不返回 `run_dir`、`run_name`、本地文件路径、原始模型输出或路由诊断。旧接口仍保留必要的 `run_dir` 入参兼容，但服务端先解析当前账号的注册记录并做所有权检查。

## 已交付接口

- 账号：默认管理员环境引导、受控账号创建、一次性邀请兑换、密码恢复；token 消费与账号写入在同一 SQLite 事务内，失败校验不会烧掉 token，重复兑换返回拒绝。
- 权限：管理员只能读取自己工作区内的 case/run usage；跨账号 case 返回 404。`target_user_id` 是唯一显式的管理员目标字段，不会把注入的 `user_id` 当成目标账号。
- 运行：`POST /api/runs` 的 detail 优先接收 `{action:"detail",run_id}`；list/detail 输出仅含安全摘要和正文结果。兼容旧 `run_dir` 作为输入时仍先做注册记录与所有权解析。
- 下载与导出：`GET /api/runs/<run_id>/artifacts/<docx|filled_template|case_export|workspace_backup>` 和 `GET /api/uploads/<upload_id>/download` 均由会话与所有权保护，响应为文件内容；不存在、不属于当前账号或非法产物时统一 404。case/workspace export、upload、render/fill/draft template、document 下载响应只返回产品白名单字段、opaque `run_id`、文件名和安全 `download_url`，不返回本地路径；case export 文件名只使用 case ID 并在写入前做 run 目录 containment 校验。
- 运行入口：`/api/run` 返回 `run_id`、`case_id`、clean/structured output、检测/请求 workflow、route status/notice、W1/W3 摘要和安全 docx 下载对象；不返回内部路径、raw output、provider、usage 或路由候选/评分。
- 个案活动：仅返回安全 run 摘要和 opaque 下载 URL，不泄露注册目录或诊断路径；activity details 复用 audit allowlist，嵌套对象只保留安全 counts 标量。
- 审计：`/api/audit` 与 case detail 的 `audit_logs` 使用产品字段/详情 allowlist，过滤 `run_dir`、`output_path`、template/path 字段和原始诊断。
- 运行过滤：`/api/runs` 携带 `case_id` 时先验证当前用户个案归属；跨账号个案与不存在个案统一返回 404，不以 `200 []` 代替。
- 模板：`/api/fill-template`、`/api/draft-template` 支持已授权 `run_id`，保留旧 `run_dir` 输入兼容；模板写入现有 run 时保留其 case/workflow/source action。
- 文档：canonical `web-workbench-document/v1`、current document CAS、保存/重新生成/读取/下载/删除/备份/恢复生命周期均做 run/case 所有权检查；运行初始化和历史读取会按需建立 current 文档。
- 备份恢复：在删除旧工作区前完整读取并预校验 manifest/workspace 的 cases、uploads、audit_logs、run_artifacts、recent_activity 列表、引用关系、所有 expected ZIP 条目及 `current_document.json` schema；CRC/BadZipFile、缺失/不可读成员、非法名、重复或大小写/分隔符归一化碰撞、`cases:[null]` 等确定性损坏包均在校验阶段失败并保留原工作区。新 workspace backup 的 upload archive path 使用 `upload_id + safe filename`，可恢复同名上传，并兼容安全 legacy path；恢复设置了 base64、压缩字节、条目数、单条解压大小和累计解压大小上限（`WORKBENCH_BACKUP_MAX_*`），不复用上传文件上限。
- 移动端：保留 `/api/mobile/v1` 合同；移动适配从内部保存 payload 读取结果，不把 Web 脱敏响应重新扩大为内部字段。

## C 接线要点

1. A 的编辑器 `onSave({document, expectedRevision})` 映射为 `POST /api/documents` 顶层 `document` 与 `revision` 或 `expected_revision`；成功响应的 `body.document` 传回编辑器，不要用完整重挂载覆盖正在输入的 surface。
2. `onRegenerate` 需要使用响应中的完整 `document` 或顶层整数 `revision`；revision 冲突展示当前文档，不自动覆盖用户编辑。
3. 列表/详情使用 `run_id`，下载使用 `/api/runs/<run_id>/artifacts/...`；A 不应让浏览器提交文件系统路径。
4. usage totals 只消费 `input_tokens`、`output_tokens`、`total_tokens`、`run_count`；不能再依赖旧的 `usage_run_count`。

## 提交链

- `65b245b`：定义 Web service contract。
- `3b32fa3`：账号、邀请/恢复、case/run 所有权和服务 API 基础实现。
- `8a8714d`：合入 B 的 canonical document 模块。
- `5f3bf87`：接入 current document 生命周期与 run 初始化。
- `dc2471a`：合入文档 CAS 并发修复。
- `a490c43`：完成 Web 产品边界、响应白名单、opaque run_id 下载和跨账号/事务边界修复。
- `089d108`：补齐安全 export/upload/template/document 下载响应、audit allowlist、`/api/runs` `case_id` 归属 404，以及备份恢复 schema/引用/current document 删除前预校验。
- `d5bd625`：补齐 case export 文件名/containment、workspace upload 唯一 archive path 与同名恢复、ZIP 成员全量预读及重复/非法名/CRC/限额删除前拒绝、activity/template/restore 产品响应脱敏，以及 detail 的 case/run 一致性 404。
- `6e1728e`：补齐 workspace backup upload `archive_path` 的精确 canonical 校验与大小写/路径变体拒绝；删除前缓存并复用所有 expected ZIP 成员字节；校验 `size_bytes` 的有符号 64 位范围与实际字节数并以实际长度写入 SQLite；统一可移植文件名生成/验证/恢复，确保特殊显示名安全 round-trip，拒绝非法 legacy 设备名及安全目标路径穿越。
- 本文件的交接提交：紧随 `6e1728e`，单独记录本轮文档与验证结果。

## 验证证据

- 历史基线（本轮新增测试前）：PowerShell `$env:NO_PROXY='127.0.0.1,localhost'; $env:no_proxy='127.0.0.1,localhost'; python -m unittest test_workbench_store test_run_agent test_web_workbench test_web_service_contract test_workbench_documents test_mobile_api_contract`：247 tests，129.382s，OK。当前主机设置了 HTTP/HTTPS 代理；HTTP 合同测试必须让回环地址绕过代理，否则请求会被本地 Privoxy 截获而得到伪 500。
- 历史基线（本轮新增测试前）：`NO_PROXY/no_proxy=127.0.0.1,localhost,::1; DEEPSEEK_API_KEY=''`，`C:/Users/win/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe -m unittest scripts.test_web_service_contract scripts.test_web_workbench`：153 tests，83.726s，OK。
- 上一轮（`d5bd625`）可靠分项回归：同样的 `NO_PROXY/no_proxy` 与 Python runtime 下，`-m unittest -q scripts.test_web_service_contract`：11 tests，18.598s，OK（exit 0）；`-m unittest -q scripts.test_web_workbench`：155 tests，77.558s，OK（exit 0）。合计 166 tests；workbench 输出末尾的 `Agent run failed: secret provider token` 来自预期异常路径，进程退出码仍为 0。
- C fix round 2 先行 RED：旧实现运行 4 个专项方法得到 `EEFFF`（2 errors、3 failures，含 size subtests），覆盖尾随空格 `archive_path`、超界/负值/不匹配 `size_bytes`、特殊显示名 round-trip 和 legacy 保留设备名；修复后同一命令 `-m unittest -q scripts.test_web_workbench.WebWorkbenchTest.test_restore_rejects_noncanonical_upload_archive_path_before_deleting scripts.test_web_workbench.WebWorkbenchTest.test_restore_rejects_invalid_upload_sizes_before_deleting scripts.test_web_workbench.WebWorkbenchTest.test_workspace_backup_roundtrip_sanitizes_special_upload_name scripts.test_web_workbench.WebWorkbenchTest.test_restore_rejects_legacy_reserved_device_name_before_deleting`：4 tests，5.438s，OK（exit 0）。
- 本轮最终专项与汇总：`-m unittest -q scripts.test_web_workbench`：159 tests，84.506s，OK（exit 0）；`-m unittest -q scripts.test_web_service_contract`：11 tests，17.748s，OK（exit 0），合计 170 tests。workbench 末尾的 `Agent run failed: secret provider token` 仍来自预期异常路径，不能视为测试失败。
- 本轮静态校验：`python -m py_compile scripts/web_workbench.py scripts/test_web_workbench.py scripts/test_web_service_contract.py` 与 `git diff --check` 均通过。
- 文档专项（B/C concurrency、schema、lifecycle、backup/restore）：12 tests，6.285s，OK。
- `node --test scripts/test_document_editor.mjs`：1 pass。
- HTTP service contract：本轮 11 tests，OK；覆盖安全下载/产品响应、恶意 client code export、审计 allowlist 与 `/api/runs` case ownership 404。
- 覆盖跨账号 `/api/run`、`/api/upload` 在模型调用/文件写入前拒绝；管理员 usage 隔离；邀请/恢复 token 事务性消费；run history/artifact safe URL；产品响应字段白名单；case activity 无本地路径。
- 当前验证不采用旧 E 探针（`4c18d95`）的旧字段断言；`run_dir` 仅保留为兼容输入，产品下载合同以 `run_id`、白名单字段和安全 `download_url` 为准。

## 已知边界与未包含项

- 当前文档 CAS 锁覆盖同一 Python 解释器内的 `ThreadingHTTPServer`；跨进程/跨主机部署仍需外部锁或事务 CAS 存储。
- 恢复流程目前仍非 DB+文件系统完整事务；即使备份 schema/引用/current document 已在删除前通过校验，校验后的未预期 I/O 或 DB 故障理论上仍可能造成部分恢复。
- 测试只使用临时目录、SQLite、假 DOM 和合成数据；没有真实 DeepSeek 凭据、网络调用、真实病例或生产配置。无代理回归末尾可见的 `Agent run failed: secret provider token` 来自异常路径脱敏测试的预期日志，测试结果仍为 OK。
- 未执行部署、推送或主干合并；A 页面接线属于协调任务后续工作。
- 旧 `run_dir` 仅是兼容输入，不是产品下载响应字段；新 Web 产品 run/history/download、inspect-template 与 restore 响应不暴露本地路径或诊断。
