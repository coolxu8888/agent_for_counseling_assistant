# Web Task C 交接

更新时间：2026-09-12

## 交付结论

C 已完成 Web 后端服务边界、受控账号、个案/运行所有权、文档生命周期、产品响应脱敏和兼容迁移。产品侧优先使用 opaque `run_id`；新产品响应不返回 `run_dir`、`run_name`、本地文件路径、原始模型输出或路由诊断。旧接口仍保留必要的 `run_dir` 入参兼容，但服务端先解析当前账号的注册记录并做所有权检查。

## 已交付接口

- 账号：默认管理员环境引导、受控账号创建、一次性邀请兑换、密码恢复；token 消费与账号写入在同一 SQLite 事务内，失败校验不会烧掉 token，重复兑换返回拒绝。
- 权限：管理员只能读取自己工作区内的 case/run usage；跨账号 case 返回 404。`target_user_id` 是唯一显式的管理员目标字段，不会把注入的 `user_id` 当成目标账号。
- 运行：`POST /api/runs` 的 detail 优先接收 `{action:"detail",run_id}`；list/detail 输出仅含安全摘要和正文结果。兼容旧 `run_dir` 作为输入时仍先做注册记录与所有权解析。
- 下载：`GET /api/runs/<run_id>/artifacts/<docx|filled_template>` 由会话和所有权保护，响应为文件内容；不存在或不属于当前账号时统一 404。
- 运行入口：`/api/run` 返回 `run_id`、`case_id`、clean/structured output、检测/请求 workflow、route status/notice、W1/W3 摘要和安全 docx 下载对象；不返回内部路径、raw output、provider、usage 或路由候选/评分。
- 个案活动：仅返回安全 run 摘要和 opaque 下载 URL，不泄露注册目录或诊断路径。
- 模板：`/api/fill-template`、`/api/draft-template` 支持已授权 `run_id`，保留旧 `run_dir` 输入兼容；模板写入现有 run 时保留其 case/workflow/source action。
- 文档：canonical `web-workbench-document/v1`、current document CAS、保存/重新生成/读取/下载/删除/备份/恢复生命周期均做 run/case 所有权检查；运行初始化和历史读取会按需建立 current 文档。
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
- 本文件的交接提交：在上述提交之后单独记录文档与验证结果。

## 验证证据

- PowerShell `$env:NO_PROXY='127.0.0.1,localhost'; $env:no_proxy='127.0.0.1,localhost'; python -m unittest test_workbench_store test_run_agent test_web_workbench test_web_service_contract test_workbench_documents test_mobile_api_contract`：247 tests，129.382s，OK。当前主机设置了 HTTP/HTTPS 代理；HTTP 合同测试必须让回环地址绕过代理，否则请求会被本地 Privoxy 截获而得到伪 500。
- 文档专项（B/C concurrency、schema、lifecycle、backup/restore）：12 tests，6.285s，OK。
- `node --test scripts/test_document_editor.mjs`：1 pass。
- HTTP service contract：5 tests，OK。
- 覆盖跨账号 `/api/run`、`/api/upload` 在模型调用/文件写入前拒绝；管理员 usage 隔离；邀请/恢复 token 事务性消费；run history/artifact safe URL；产品响应字段白名单；case activity 无本地路径。
- E 独立行为探针（`4c18d95`）：new-document-service、new-controlled-accounts、new-usage-operator-export、failure modes、backup/restore 均 PASS。旧 `local-main-flow/isolation` 仅因仍断言已废弃的 `run_dir` 字段失败，已要求 E 迁移到 `run_id`/download URL。

## 已知边界与未包含项

- 当前文档 CAS 锁覆盖同一 Python 解释器内的 `ThreadingHTTPServer`；跨进程/跨主机部署仍需外部锁或事务 CAS 存储。
- 测试只使用临时目录、SQLite、假 DOM 和合成数据；没有真实 DeepSeek 凭据、网络调用、真实病例或生产配置。无代理回归末尾可见的 `Agent run failed: secret provider token` 来自异常路径脱敏测试的预期日志，测试结果仍为 OK。
- 未执行部署、推送或主干合并；A 页面接线属于协调任务后续工作。
- 个别历史模板响应仍包含旧兼容字段（仅在旧模板接口合同范围内）；新 Web 产品 run/history/download 响应不暴露路径。
