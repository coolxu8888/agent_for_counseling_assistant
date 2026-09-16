# Web Task A 交接

更新时间：2026-09-16（审查修复 round 3）

## 交付边界

A 本批收尾了原生 Web 主工作台的前端接线和智能续写交互；没有修改 C 的 Python 服务入口或 store。A 确实修改了 C 文件所有权范围内的 `scripts/test_web_workbench.py` 静态 HTML 合同断言（仅因普通用户 DOM 已移除部署/账号/存储诊断摘要），协调者在 C→A 合并冲突时应保留这组断言；不宣称 Web 全部完成。

- 产品壳：聊天式消息流、材料输入、轻量生成中状态、失败后保留材料与重试。
- 既有能力保留：个案选择/创建/笔记/历史重开、模板扫描/起草/填充、导出、工作台备份与恢复、W1–W6/AUTO 请求。
- 工程 UI：移除结果页签、原始 JSON、dry-run、文件系统 run path 和可见工程诊断；结构化输出固定为产品请求契约。
- 续写：默认开启；支持暂停、过期响应丢弃、中文 composition 抑制、Tab 接受、Esc 忽略（含候选尚未返回时取消请求）和一次性撤销。接受后发生手动编辑时，Ctrl/Cmd+Z 保持原生撤销。
- Word：仅在服务端返回真实 `docx.download_url` 后显示/自动打开一次；接入 B 的 `mountDocumentEditor`、current document、revision 保存/冲突和窄屏覆盖式抽屉。导出/备份/模板下载均消费服务端返回的 `download_url`。

## 提交与文件

- `290a558`：`web-workbench/index.html`、`web-workbench/app.js`、`web-workbench/styles.css`、`web-workbench/completion.js`、`scripts/test_web_workbench_frontend.mjs`、`scripts/test_web_workbench.py`。
- `3df58db`：审查修复 round 1；覆盖登出账号隔离、200/error 运行响应、安全错误映射、运行/Word 状态隔离、pending Escape、文档 CAS `expected_revision`，并更新前端与 Python HTML 合同测试。
- `4b1db7c`：审查修复 round 2；登出先执行可继续的本地账号隔离清理，再 best-effort 请求服务端；网络/401 失败不再阻断清理，且只显示固定安全提示。回归覆盖续写 pending、运行/模板/Word/会话/账号表单 DOM 与状态，以及清理编辑器抛错时仍继续清理。
- `3b95edd`：审查修复 round 3；登出文档清理拆为独立 best-effort 步骤，编辑器 `destroy()` 抛错时仍清空文档内容/下载链接/状态、隐藏面板、禁用文档操作并刷新模板填充按钮。
- 本文件随后作为 A 交接记录提交；代码提交保持 detached worktree，不 push、不部署。

## 接线与依赖

1. 页面加载 `/document-editor.css`、`/document-editor.js` 和 `completion.js`，`app.js` 通过 opaque `run_id` 加载 `/api/documents?run_id=...`，不向产品接口发送 `run_dir` 或文件系统路径。
2. 文档保存/重生成把 `{document, expectedRevision}` 映射到 B/C 文档接口；revision 冲突展示最新 current，不覆盖未保存文本。
3. 续写优先使用 `window.WorkbenchContinuationRequest`，否则使用 `requestContinuation` 内建的 `/api/continue` HTTP fallback；缺失服务或失败时不显示假候选，且不影响主生成。C 的 `docs/contracts/web-service-contract-2026-09-09.md` 不在本 worktree 的 `HEAD 4077ff3`，需要协调任务接收 C 后复核 endpoint、认证、限流/超时和错误响应。
4. 真实浏览器路径由协调任务执行；本批没有读取 `.env`、真实个案、上传产物，也没有调用真实模型或部署。

## 实测结果

- `node scripts/test_web_workbench_frontend.mjs`：通过；`web-workbench frontend DOM contract: PASS`、`continuation interaction contract: PASS`。
- `node scripts/test_document_editor.mjs`：通过；`document editor tests passed`。
- `$env:PYTHONPATH='scripts'; $env:NO_PROXY='127.0.0.1,localhost,::1'; python -m unittest scripts.test_web_workbench`：115 tests，`OK`。输出中的 `Agent run failed: secret provider token` 是既有错误路径测试日志，进程退出码为 0。
- `git diff --check`：通过；仅有 Git 的换行格式提示，无 whitespace error。
- 审查修复 RED/GREEN：普通用户诊断 DOM RED → 移除三个摘要节点 → GREEN；文档保存 CAS RED（缺少 `expected_revision`）→ 增加顶层字段 → GREEN；登出登录字段 RED → 清理账号表单与续写 ghost/撤销 DOM → GREEN。
- 审查修复 round 2 RED/GREEN：合成 logout 网络拒绝时旧实现直接抛出 `C:\\private\\logout-trace.json` 错误、未清理 → `4b1db7c` 将本地清理置于 best-effort 请求前，并隔离清理异常 → GREEN；合成编辑器 `destroy()` 路径错误也不阻断清理，登录提示不回显路径。
- 审查修复 round 3 RED/GREEN：在 round 2 实现上预置旧文档子树/下载链接/状态与启用控件，编辑器 `destroy()` 抛错后断言仍发现旧 DOM（RED）→ 将销毁、内容/状态清空、面板/控件处理和模板刷新拆成独立 best-effort 步骤（GREEN）。

## 尚未验证项与协调任务动作

- 尚未做真实浏览器登录/intro 刷新、桌面与窄屏交互、登录后 C 续写 HTTP、B/C 文档端到端、真实模型或目标部署验证。
- 协调任务合入 C 的服务合同/实现后，应复核续写响应和取消/过期错误格式、文档所有权/CAS、导出/备份下载 URL，并再跑 Web 全链路验收。
- 本批前端测试为移除工程 DOM 后的合同测试；旧的隐藏 intent/W1–W6 摘要节点不再是产品 DOM 依赖，W1–W6 能力仍通过现有 API 请求保留。
- 运行 200/error 响应、跨账号登出清理和 pending 续写均为合成 VM 回归，尚未替代协调者的真实浏览器验证。
