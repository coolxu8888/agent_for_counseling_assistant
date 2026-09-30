# Web 当前文档状态契约

版本：2026-09-09
时间线来源扩展更新：2026-09-30（设计合同，未实现）

本契约定义 B 模块向 Web 工作台和服务端提供的单一当前 Word 文档状态。它只描述本地可挂载模块和可持久化数据格式，不代表 A/C 已接通，也不承诺任意 Word 文件的无损往返编辑。

上句及既有接口章节保留 B 初始交付的证据边界；后续 A/C 主干集成状态见 [权威方案](../web-product-authority.md)。下方新增时间线扩展不能当作现有文档模块已经实现的能力。

## 目标和边界

- 一个运行只保留一份 `current_document.json`，表示用户此刻正在编辑的内容。
- 生成后的内容、用户修改、历史重开都读写同一份当前状态；不保存“AI 原稿”和“用户版”两份文档，也不提供恢复 AI 原稿按钮。
- `revision` 是并发冲突控制用的单调整数，不是面向用户的多版本历史。编辑器自己的撤销/重做栈只存在于当前浏览器实例中。
- 文档服务不负责账号或个案鉴权。C 必须先从已授权的 run/case 推导 `run_dir`，再调用本模块；客户端不能凭路径取得文档。
- 文档服务不调用模型，不接收密钥，不记录原始咨询材料或 Authorization 头。

## 浏览器内容格式

浏览器和 Python 之间传输 UTF-8 JSON，根对象使用 `web-workbench-document/v1` schema：

```json
{
  "schema": "web-workbench-document/v1",
  "document_id": "run-123",
  "revision": 3,
  "updated_at": "2026-09-09T12:00:00+00:00",
  "template_ref": "docs/w3-soap-session-note-template.docx",
  "blocks": [
    {"type": "heading", "level": 1, "runs": [{"text": "咨询记录", "marks": ["bold"]}]},
    {"type": "paragraph", "runs": [{"text": "中文内容", "marks": []}, {"text": "重点", "marks": ["bold", "italic"]}]},
    {"type": "list", "ordered": false, "items": [[{"text": "第一项", "marks": []}]]},
    {"type": "table", "rows": [[[{"text": "字段", "marks": ["bold"]}]], [[{"text": "值", "marks": []}]]]}
  ]
}
```

约束如下：

- `schema` 必须精确为 `web-workbench-document/v1`；`document_id` 为非空字符串；`revision` 为非负整数；`updated_at` 为可解析的 ISO 8601 时间。
- `blocks` 按显示顺序排列。支持 `paragraph`、`heading`（`level` 为 1–3）、`list`（`ordered` 布尔值、`items` 为行数组）和 `table`（`rows` 为单元格矩阵）。空文档使用空 `blocks`。
- `runs` 是 inline run 数组；每个 run 必须有字符串 `text`，`marks` 只能包含 `bold`、`italic`，未知标记会被拒绝。换行保留在 `text` 中，不能用 HTML 或脚本作为持久化格式。
- 列表项和表格单元格使用 run 数组；编辑器可以展示已有表格，但本轮不提供表格创建工具。
- 服务端保存时会去掉未知根字段和多余空白结构，返回规范化内容；文本本身不自动改写。超过实现允许的嵌套、未知 block 或坏 JSON 返回可处理的校验错误。

## Python 模块接口

模块路径为 `scripts/workbench_documents.py`。下列签名是 A/C 接线边界；类型使用 Python 术语表示。

```python
class DocumentRevisionConflict(Exception):
    current: dict

def new_document(document_id: str, blocks: list[dict], *, template_ref: str | None = None,
                 revision: int = 0, updated_at: str | None = None) -> dict: ...

def normalize_document(document: dict) -> dict: ...

def load_current_document(run_dir: str | Path) -> dict | None: ...

def save_current_document(run_dir: str | Path, document: dict,
                          *, expected_revision: int | None = None) -> dict: ...

def render_current_document(run_dir: str | Path, *, output_path: str | Path | None = None,
                           template_path: str | Path | None = None) -> dict: ...

def delete_current_document(run_dir: str | Path) -> None: ...
```

行为约定：

1. `new_document` 返回 revision 为 0 的规范文档；`save_current_document` 成功后将 revision 加 1，并原子替换 `current_document.json`。第一次保存因此得到 revision 1。
2. `expected_revision` 不为 `None` 时必须等于磁盘当前 revision；不相等抛出 `DocumentRevisionConflict`，异常携带最新 `current`，原文件不变。冲突不是自动合并，也不产生第二份版本。
   - 同一个 `current_document.json` 的“读取 → 比较 → revision 递增 → 原子替换”在单个 Python 解释器内由同一路径互斥锁完整包围，适用于当前 `ThreadingHTTPServer` 的并发线程。
   - 该锁不跨 Python worker、进程、主机或不共享内存的部署实例。若 C 改为多进程/多实例部署，必须在路由外层提供跨进程锁或把 CAS 迁移到支持条件更新的事务存储；在此之前不得让多个进程并发写同一 `run_dir`。
3. `load_current_document` 只读当前文件；文件不存在返回 `None`。C 可在旧 run 没有当前文件时从已授权的结构化输出构造一次初始当前文档，再调用 `save_current_document`，但不得保留“原稿”副本。
4. `render_current_document` 读取磁盘当前内容，把 canonical block 内容写入 Word。成功时返回 `{"status": "PASS", "revision": n, "output_file": "..."}`；失败时返回 `{"status": "FAIL", "revision": n, "issues": [...]}`，保留 `current_document.json` 和原有可下载文本，不覆盖成功的旧 `output.docx`。
5. `template_path` 只表示可选的既有模板夹具/来源。当前实现只对契约声明的段落、标题、列表、粗体/斜体和简单表格提供可验证保真；复杂页眉页脚、批注、域、浮动对象、任意 Word 样式和未声明 OOXML 不保证无损往返。模板填充若无法安全映射，应返回警告或失败并保留当前文本。
6. `delete_current_document` 只删除当前状态和模块产生的临时/派生文档状态；C 负责先做所有权校验，并在个案删除、工作区清理、备份和恢复流程中把 `current_document.json` 与当前可下载 Word 一起纳入清单。

## 浏览器组件接口

`web-workbench/document-editor.js` 不依赖框架，作为普通 `<script>` 加载并暴露 `window.WorkbenchDocumentEditor`；在 Node 测试环境也可通过 CommonJS `require` 取得同一导出。样式在 `web-workbench/document-editor.css`。

```javascript
const editor = mountDocumentEditor(container, {
  document: documentState,
  autoSaveMs: 800,
  onSave: ({document, expectedRevision}) => Promise.resolve(savedDocument),
  onRegenerate: ({document, expectedRevision, confirm}) => Promise.resolve(result),
  onDownload: ({document, revision}) => Promise.resolve(result),
  onConflict: ({current, attempted}) => {},
  onError: (error) => {}
});

editor.getDocument();
editor.setDocument(nextDocument);
editor.save();
editor.regenerate();
editor.download();
editor.find(query);
editor.undo();
editor.redo();
editor.destroy();
```

组件必须：

- 挂载时只在传入 document 时创建编辑区；工具栏提供粗体、斜体、标题、无序/有序列表、查找、撤销、重做、保存、重新生成和下载。
- 采用 `contenteditable` 的可访问语义并把 DOM 转换为上述 JSON，不把 `innerHTML` 直接当作持久化内容。`setDocument` 替换当前内容并重置浏览器撤销栈。
- 用户输入触发自动保存计时器；手动保存立即调用 `onSave`。回调返回的新 revision 才成为当前 revision。保存失败保留编辑器文本并通过 `onError` 报告。
- 每个编辑器实例同一时间最多有一个 `onSave` 请求。请求期间出现的新输入合并为下一次保存；手动保存会消费尚未触发的自动保存，不能重复提交同一变更。
- 保存响应只同步服务端 revision，不用返回内容重画编辑面，也不能覆盖请求发出后的输入。中文输入法 composition 结束前不触发自动保存。
- 撤销/重做只恢复内容，保留当前最新 revision，并把恢复后的内容作为新编辑触发保存。`setDocument` 重置本地历史；`setDocument` 或 `destroy` 之后到达的旧保存响应不得改变当前状态或触发错误/冲突 UI。
- 重新生成前调用 `confirm`；取消时不调用 `onRegenerate`。覆盖使用编辑器当前内容和 revision，不能从助手消息或旧原稿取内容。
- `onSave`、`onRegenerate`、`onDownload` 都是宿主负责鉴权、持久化、渲染和下载的回调；组件不发 HTTP、不读文件、不显示 token/路由/诊断。
- `destroy()` 清除定时器、事件监听和 DOM 引用；在销毁后不再回调宿主。
- revision 冲突由宿主通过 `onConflict` 返回最新 current；组件不得静默覆盖。历史恢复由 C 先加载 current，再调用 `setDocument`，不另建恢复原稿按钮。

## 回调载荷

- `onSave({document, expectedRevision})`：保存当前 JSON；返回完整保存后的文档。
- `onRegenerate({document, expectedRevision, confirm})`：`confirm` 已为 `true`；服务端应先按 revision 保存/渲染，再返回带整数 `revision` 的 Word 状态，或返回含完整已保存 `document` 的结果。编辑器同步该 revision，但不以响应内容覆盖请求后继续发生的本地编辑。渲染失败仍返回文本保留状态。
- `onDownload({document, revision})`：宿主返回下载 URL 或浏览器可用的结果；组件不推断文件路径。
- `onConflict({current, attempted})`：`current` 是服务端最新当前状态，`attempted` 是未写入的编辑内容。
- `onError(error)`：用于保存、渲染、下载或校验失败的轻量提示；不得把 traceback、密钥、路径或咨询诊断展示给普通用户。

## 与 C 流程的接入点

C 的 HTTP 层应将文档状态绑定到已授权 run/case，至少提供等价于以下操作：读取当前文档、带 `expected_revision` 保存、确认后用当前内容重新生成 Word、下载当前 Word、删除/备份/恢复当前状态。HTTP 错误应区分未授权、找不到文档、schema 校验失败和 revision 冲突；具体路径由 C 的服务合同定义。

模块测试使用临时目录、合成中文、标题/列表/表格/粗斜体和一个仓库内模板夹具。测试通过只证明 B 模块合同和渲染边界成立，不证明 A/C 已完成端到端接线，也不证明真实模型或目标部署。

## 时间线来源扩展（已确认产品规则，待实现）

本节落实 [进展时间线设计](../superpowers/specs/2026-09-09-case-progress-timeline-design.md) 的 2026-09-30 用户确认，不修改上文现有 Python/浏览器接口或 `web-workbench-document/v1` 格式。

- **会谈身份独立于文档身份**：现有文档按 run 存储，Web 服务要求 `document_id == run_id`；它不是稳定会谈 ID。未来服务层新增 `session_ref` 到当前有效 run/document 的关联，同次会谈重传、重试、编辑保持原会谈身份，不能为迁就时间线而直接改写已有文档 ID。
- **以最新保存内容为准**：时间线分析当前有效 `current_document.json` 的规范化 `blocks`，记录 `session_ref`、`source_ref`、`document_id`、`document_revision`、内容 hash 及该 revision 内的 locator。生成稿直接采用时，使用首次成功保存的当前状态；存在用户保存内容后，旧输出不再参与同次会谈的事实提取。
- **保存不等于分析**：成功保存或切换当前来源使旧版本关联判断失效；只有用户点击“更新进展”才重新提取并比较。刷新前应等待当前编辑成功保存，失败/冲突则保留编辑并停止刷新；结果发布前重新校验来源身份、revision 和可用性，避免把处理中已失效的结果发布为最新进展。
- **定位有版本边界**：block 下标只在对应文档 revision 内有效。记录变更后不可用旧下标高亮新内容；提示更新进展，不复制整份旧文档来恢复定位。当前文档 revision 仍是 CAS 版本，不能当成会谈次数或面向用户的文档版本库。
- **本地 Word 不自动同步**：下载文件只反映导出时内容；在系统外修改不进入服务器当前记录，也不改变时间线。重新上传仍需明确归属并走系统整理/保存流程，不承诺任意 DOCX 的无损回读。
- **生命周期由服务层协调**：删除来源时清理依赖它的摘录、结论及相关修订；最后来源删除后连已确认/修正的分析也不独立保留，多来源判断降级待重新核对。删除会谈不能自动回退旧 run 重新生成证据。此能力尚未接入 `delete_current_document`、清理、导出或备份恢复流程，不得声称已有级联保证。

当前缺口是会谈实体/关联、来源版本校验与失效处理、显式进展生成以及派生内容生命周期；不是再保存一份 AI 原稿。本节不新增完整文档快照，也不启动模型调用。
