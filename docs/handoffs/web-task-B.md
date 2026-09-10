# Web Task B 交接

更新时间：2026-09-10

## 交付边界

B 提供单一当前文档的 canonical JSON、浏览器编辑器和 DOCX 派生渲染。B 不负责页面入口、HTTP 路由、账号/个案鉴权、持久化目录授权或部署。

- canonical schema：`web-workbench-document/v1`
- 持久化状态：每个已授权 run 仅一份 `current_document.json`
- 正文：`blocks`，支持 paragraph、heading、list、table，以及 bold/italic runs
- 并发字段：`revision`；客户端保存参数为 `expectedRevision`，Python 参数为 `expected_revision`
- Word：由当前 JSON 派生，不保留 AI 原稿或第二份用户版本

权威格式和完整接口见 `docs/contracts/web-document-contract-2026-09-09.md`。

## 提交与文件

- `7c10a4d`：文档合同。
- `a2f7119`：`scripts/workbench_documents.py`、DOCX 模型渲染和 Python 测试。
- `6b52c06`：`web-workbench/document-editor.js`、`.css` 和浏览器模块测试。
- 本文件所在修复提交：位于 `6b52c06` 之后，包含 CAS 并发锁、编辑器保存队列/历史修复和确定性回归；协调任务通知中提供其提交号。

## A 接线要求

1. 加载 `web-workbench/document-editor.css` 和 `document-editor.js`，向 `mountDocumentEditor(container, options)` 传入服务端返回的完整 JSON 文档。
2. `onSave` 必须把 `{document, expectedRevision}` 原样映射到 C 的保存接口。组件会串行保存并合并进行中请求之后的新编辑；A 不要在保存成功后重新挂载编辑器。
3. 保存成功只同步 revision，不重画 contenteditable；中文 composition 结束前不会自动保存。
4. `undo()`、`redo()` 会保留最新服务端 revision，并触发自动保存。`setDocument()` 用于加载/恢复服务端 current，同时清空当前浏览器历史。
5. `onRegenerate` 成功结果必须包含顶层整数 `revision`，或包含完整已保存 `document`；否则组件无法同步下一次 CAS 的基准。
6. revision 冲突交给 `onConflict({current, attempted})` 展示，不自动覆盖用户未保存文本。

## C 接线要求

1. HTTP 正文必须是合同定义的 JSON blocks，不能退回旧 markdown 字符串协议。
2. 浏览器的 `expectedRevision` 映射为 `save_current_document(..., expected_revision=...)`。捕获 `DocumentRevisionConflict`，返回最新 `current` 和冲突状态，不重试覆盖。
3. `save_current_document` 已把同一路径的完整 CAS 临界区锁在单个 Python 解释器内，适配当前 `ThreadingHTTPServer`。
4. 锁不跨进程或主机。若部署多个 Python worker/实例，必须增加外部锁或事务 CAS 存储；否则同一 run 仍可能跨进程静默覆盖。
5. C 必须先做 run/case 所有权检查，再决定 `run_dir`；浏览器不能提交文件系统路径。
6. 重新生成应先按 `expectedRevision` 保存当前 JSON，再渲染 Word，并把最终 revision 返回 A。
7. 删除、备份和恢复必须同时覆盖 `current_document.json` 与当前派生 Word；不能创建 AI 原稿副本。

## 回归覆盖

- 两个线程被确定性同步到同一 revision 后，只有一个 CAS 保存成功，另一个得到 `DocumentRevisionConflict`。
- 保存 `edit-one` 期间继续输入 `edit-two`，旧响应不重画 surface；新内容随后以新 revision 串行保存。
- 手动保存消费待触发的自动保存，不产生重复请求。
- 保存完成后的撤销/重做保留最新 revision 并继续保存；重新载入文档会清空旧历史。
- `setDocument`/`destroy` 隔离迟到响应；composition 结束前不自动保存；重新生成同步返回 revision。

测试只使用临时目录、假 DOM 和合成中文内容，无真实材料、网络或模型调用。

## 已知环境限制

DOCX OOXML、分页尺寸和模板样式复用已有结构化测试。当前主机缺少 LibreOffice `soffice.exe`，因此未宣称视觉 PNG 验证通过；本次恢复任务未安装大型软件。
