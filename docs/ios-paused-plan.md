# iOS 暂停与保留方案

更新日期：2026-09-08

## 当前定位

iOS 是保留且暂停开发的原生客户端原型，不是当前交付主线，也未达到 Release Candidate 或 App Store 就绪状态。`1.0.0 (1)` 仅保留为现有工程版本配置。

当前优先开发 Web，本地统一目标分支为 `main`。产品方向与目录边界以 [`web-product-authority.md`](web-product-authority.md) 和 [`product-editions-and-directory-contract.md`](product-editions-and-directory-contract.md) 为准。本方案保留已有工作和缺口，不安排暂停期间的 iOS 开发；Loop Engineering 的 `product-loop-state.md` 暂存。

## 保留范围与历史基线

- 保留整个 `ios-app/`：SwiftUI 源码、XcodeGen 定义、工程配置、资源占位、合同测试及包边界检查脚本。
- 保留共享后端 `scripts/web_workbench.py` 中的 `/api/mobile/v1` 接口，以及 `scripts/test_mobile_api_contract.py` 和 `scripts/test_web_workbench.py` 中的移动端合同、bearer 鉴权与 workspace 隔离测试。暂停原生开发不等于删除这些兼容能力。
- 保留快照提交 `cef2e54827feede1fd1bc3904ca42e7c260a83d2`（`codex/pre-single-web-snapshot`）作为历史恢复参考。该提交已包含在统一 Web 分支的历史中；之后的配置已将移动端 API 地址对齐到单一 Web 服务。
- 本次核查时，`ios-app/` 的 21 个文件均已跟踪，无未跟踪或 ignored 的 iOS 文件，stash 为空；现存 Git refs 中未发现尚未进入统一 Web 分支的 iOS 代码提交。

## 已有源码能力与验证边界

已实现源码包括：

- 原生登录、session 恢复/退出和 Keychain token 存储。
- 去标识化个案创建、列表、详情、历史重开和确认删除。
- 服务端 `AUTO` 路由的 Agent 运行、结果与结构/安全检查展示。
- 鉴权后的 DOCX 产物下载、Quick Look 预览与系统 ShareLink。
- 三项 Swift JSON 合同解码测试及共享后端的移动 API 测试。

这些描述代表源码已存在，不代表原生流程已验收。尚无 macOS/Xcode 工程生成、编译、原生测试、模拟器或真机通过证据；Quick Look 和 ShareLink 行为也仍待验证。包边界检查不能替代原生构建或上架验收。

## 保留的未完成事项

- XcodeGen 生成与编译修正、单元/UI 测试、模拟器和真机核心流程验收。
- 原生 Files 模板导入，以及鉴权的模板上传、检查、填充、进度和失败恢复。
- 账户删除、注册/账户政策、token 生命周期强化和生产 HTTPS 验证。
- Agent 运行重试/取消、历史标签/分页，以及原生视觉和无障碍完善。
- 准确的隐私声明、保留控制、政策/支持/审核材料；当前隐私清单仍为空数组占位，AppIcon 仍无图片文件。
- 签名/CI、归档与导出校验、TestFlight 和 App Store Connect 验收。

以上是暂停前已记录的缺口，不构成新的产品要求，也不是当前 Web 完成门槛。

## 恢复条件与步骤

只有用户明确要求重启 iOS 后才恢复；获得 macOS/Xcode 环境本身不代表授权重启。

恢复时先复核本方案与当时的权威产品文档，再按 [`ios-app/README.md`](../ios-app/README.md) 的保留步骤生成工程、执行包边界检查和原生构建验证，更新实际缺口后继续已确认范围内的工作。不得以历史版本号、已有源码或 Windows 检查结果宣称 App Store 就绪。

继续保持原生包隔离：Web 资源、Python 运行时、RAG 源卡、`.env`、私密运行数据和服务密钥不进入 iOS target。
