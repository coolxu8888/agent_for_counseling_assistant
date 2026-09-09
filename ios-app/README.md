# Counselor Assistant iOS（暂停）

`ios-app/` 是保留且暂停开发的原生客户端原型。当前开发主线是 Web，本地统一目标分支为 `main`；只有用户明确要求重启 iOS 后，才恢复原生功能开发与上架验收。

产品方向以 [`docs/web-product-authority.md`](../docs/web-product-authority.md) 和 [`docs/product-editions-and-directory-contract.md`](../docs/product-editions-and-directory-contract.md) 为准。Loop Engineering 的 [`docs/product-loop-state.md`](../docs/product-loop-state.md) 暂存。保留范围、未完成事项和恢复条件见 [`docs/ios-paused-plan.md`](../docs/ios-paused-plan.md)。

## 保留的工程配置

- Marketing version：`1.0.0`
- Build number：`1`
- Bundle identifier 占位值：`com.counselorassistant.app`

`1.0.0 (1)` 仅是现有工程配置，不代表已发布、Release Candidate 或 App Store 就绪。恢复签名工作时，在 `Config/Release.xcconfig` 或签名环境中设置最终 Apple Developer team 与 bundle identifier。不得把服务或模型 API 密钥放入 xcconfig、plist、Swift 源码或资源目录。

## 恢复后：生成工程

`project.yml` 保留可重现的 XcodeGen 工程定义。在已安装 XcodeGen 的 macOS 上执行：

```bash
cd ios-app
xcodegen generate
open CounselorAssistant.xcodeproj
```

现有配置指向 `https://counselor-agent-web.onrender.com` 的托管 API。Web 资源、Python 代码、RAG 源卡、`.env` 和本地运行数据不进入原生 target。

## 保留的 Mobile API 合同

原生客户端使用 `/api/mobile/v1`：

- `POST /login`
- `GET /session`
- `POST /logout`
- `GET /cases`
- `POST /cases`
- `GET /cases/{id}`
- `POST /runs`（服务端始终使用 `AUTO` 路由）
- `GET /runs/{run_id}`（通过不透明标识重开历史）
- `GET /runs/{run_id}/artifacts/{artifact_key}`（鉴权后的白名单下载）

已有源码使用存储于 iOS Keychain 的 workspace bearer session；模型供应商密钥留在服务端。浏览器 cookie 接口与原生 bearer 接口由同一 Web/API 服务提供。暂停 iOS 不删除共享移动 API 及其合同、鉴权和隔离测试。

## 恢复后：验证与验收

从仓库根目录，在装有 PowerShell 的 Windows 或 macOS 上执行包边界检查：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File ios-app/scripts/validate-package-boundary.ps1
```

随后在 macOS/Xcode 环境生成并编译工程，执行单元/UI 测试、模拟器与真机核心流程验收，再完成签名归档和 TestFlight/App Store Connect 校验。现有 Swift 源码及 Quick Look/ShareLink 行为尚未经过这些原生验证；Windows 包边界检查通过也不能证明 App Store 就绪。
