# 产品阶段与目录契约

Last updated: 2026-09-08

本文件约束产品阶段、版本语义和目录边界。当前方向与任务顺序以 [Web 产品唯一权威方案](web-product-authority.md) 为准；Loop Engineering 的 `product-loop-state.md` 暂存，不作为执行规则。

## Product Direction

当前唯一优先交付面是 **Web 产品**：浏览器前端与独立 Python Web/API 单服务。iOS 是保留并暂停的原生客户端原型，不是当前主产品，也不作为 Web 首发的上架前提。Web 与后端仍不进入原生应用包。

## Version Semantics

| Name | Meaning | Current value |
|---|---|---|
| Product phase | 面向用户的实际交付状态 | Web 首发开发中；尚未完成全部功能或生产验收 |
| Development trunk | 本地集成基线 | `main`；新任务使用 `codex/` 功能分支 |
| iOS marketing version | 保留的 `CFBundleShortVersionString` | `1.0.0`，仅为工程配置，不代表发布就绪 |
| iOS build number | 保留的 `CFBundleVersion` | `1`；恢复上传流程时再递增 |
| API contract version | Server/client compatibility contract | explicit endpoint/schema version, independent of app version |
| `v0.1` / `0.1.0` / `MVP` | Historical filenames, schemas, eval assets, and compatibility paths | legacy only; not the current product version |

Do not rename a legacy file merely to make its name look current when code reads that exact path. Add a compatibility note instead, and migrate references deliberately with tests.

## Directory Ownership

### `ios-app/` - 保留且暂停的原生客户端目录

它仍是未来唯一 App Store 应用包根目录。恢复路线、已写源码与未验证边界，以及上架缺口统一记录在 [iOS 暂停方案](ios-paused-plan.md)，不在当前 Web 待办中重复维护。以下包边界继续保留。

Allowed:

- Swift/SwiftUI source
- Xcode/XcodeGen project metadata
- app icons, launch assets, localized strings
- `Info.plist`, entitlements, privacy manifest
- iOS unit/UI tests
- App Store metadata and release scripts that contain no credentials

Forbidden:

- `.env` files or API keys
- DeepSeek credentials or direct model-provider calls
- Python runtime and server scripts
- full RAG/source-card content
- Web workbench assets copied as the product UI
- Render deployment files or other server configuration
- real counseling records, uploaded templates, or generated runtime artifacts

### `web-workbench/` - 当前 Web 产品前端

当前产品界面、材料输入、生成结果、文档与历史交互在此推进，复用 HTML/CSS/JS 技术栈。Web 是当前交付主线，不只是 iOS 验证工具；它仍不嵌入原生包。

### `scripts/` - shared service and engineering tools

承载鉴权、个案、单服务 API、Agent、路由、RAG、模型调用、文档生成、评测与 Web host。供应商密钥只在服务端配置，浏览器和原生客户端不直接持有密钥或调用模型供应商。

保留 `/api/mobile/v1` 与合同/所有权测试。暂停 iOS 不等于删除共享后端兼容能力；共享改动仍须检查回归。

### `render.yaml` - 保留的单服务部署参考

只声明 `counselor-agent-web`，不进入 iOS 包。现有 Render 地址/测试合同暂不改写为虚构的中国大陆地址；它不代表首发部署已验收。目标为中国大陆服务与存储，实际配置迁移应在选定资源后独立实施和验证。

### Runtime data directories

`agent-runs/`, `workbench-data/`, `eval-results/api/`, local logs, and uploaded documents are never app resources and must remain ignored or fixture-only.

当前实例本地文件与 SQLite 不构成生产持久性保证。中国大陆上线前需落实数据持久保存、受控访问、备份和实际恢复验证；清理窗口不等于备份。

## 暂停期间保留的原生架构边界

The preserved iOS app is a thin client. The backend must authenticate it and enforce resource ownership on every request; native-client input is not trusted merely because it comes from the app:

1. It collects de-identified counselor input and user intent.
2. It authenticates to the product backend.
3. The backend performs routing, RAG retrieval, model calls, validation, document generation, and audit handling.
4. The app renders structured results and downloads/shares approved artifacts.

No model-provider secret is stored in the app. Server responses must remain reviewable and must not present agent output as diagnosis, final risk classification, or a replacement for professional judgment.

## 当前 Web 交付边界

首发以管理员创建或邀请账号为方向，默认不开放自由注册。账号间个案、运行、上传、文档和导出必须由服务端隔离，不能只隐藏前端入口。手机号和微信绑定作为后续扩展，首期不要求接入邮箱验证、二次验证或外部账号平台。

当前完成标准是 Web 对应切片的界面、后端、测试与端到端体验均有证据；生产发布还需在实际部署验证鉴权、数据持久性、W1–W6、文档和历史。Xcode、签名、TestFlight 与 App Store 元数据是暂停的 iOS 发布门槛，不是 Web 开发门槛；详见 [暂停方案](ios-paused-plan.md)。

## Source Of Truth Order

When documents conflict, use this order:

1. `docs/web-product-authority.md` for current Web work, UI scope, and next priority.
2. This file for product/version/directory boundaries.
3. 活动 Web 界面设计及 2026-09-03 补充描述预期交互；当前 API schemas 和可执行测试证明实际实现，不以设计存在代替交付。
4. `workflow-completion.json` 是 W1–W6 验收状态事实源，不以旧运行日志覆盖。
5. `docs/ios-paused-plan.md` 为 iOS 恢复安排，须用户明确恢复。
6. `docs/product-loop-state.md` 是暂存的 Loop Engineering 历史方案，不执行其中规则。
7. 历史迭代记录、旧 W1–W6 plans/specs、`v0.1`/MVP 文档和证据只供追溯，不授权恢复旧优先级。
