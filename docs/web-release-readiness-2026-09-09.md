# Web 发布就绪核查（2026-09-09）

负责人：分工 E（本地验收与大陆部署准备）
初始核查基线：应用管理的独立 worktree，`HEAD=16d476d186de1d0ce55e7232f00e6ddc08cc79e1`（detached，干净），与当时本地 `main` 的分工提交一致。A/C 集成基线为 `5cf0e3a`；2026-09-19 续接基线为包含异步隔离修复的 `d606e16`。
初始范围（9 月）：只核查当时 Web 基线、准备独立验收和运行/恢复方案。10 月接手范围及实际动作以紧接的当前核查节为准。

## 2026-10-28 接手审查与本地验收边界

本节补充当前事实；后文 9 月结论保留为历史证据。当前 `main @ 850d353`，工作区另有用户 UI 修改和 Word/PDF 修复补丁，尚未固定发布候选。用户确认大陆服务器、域名、存储尚未选定，先完成本地验收。真实模型仅允许已授权的合成材料测试；总控独立审查后已实施本地修复，测试使用临时数据。没有购买、推送或部署。

| 项目 | 当前证据与缺口 | 验收要求 |
|---|---|---|
| Word/PDF 全链路 | 专门修复已交付，四格式真实复验通过；总控另修双重否定、W2 标题、失败运行旧下载门禁、不可重试提示和复杂 PDF 提醒；当前候选自动回归通过 | 保留 PDF rubric WARN、真实 IME 及目标环境边界 |
| 工作区备份完整性 | 501 条只导出 500 条的缺陷已独立复现；已改为当前账号全集，活动/审计亦完整枚举。临时 ZIP 经 v1 恢复结构和五类资源限额校验后发布；缺失登记来源或明确生成产物则整体失败，不返回下载 | 1001 条、隔离、显式缺源、无 DOCX 失败运行、不递归旧 ZIP、恢复/reset 全集清理回归均通过。资源超限仍明确失败 |
| 其他完整枚举 | 已修旧记录三种查找、个案删除/导出、管理员用量、存储字节和过期清理锁范围的分页截断；新增 11 项先失败后通过，独立交叉审查及统一回归通过 | 界面最近列表保持分页 |
| 整站恢复 | 当前 ZIP 是单用户逻辑备份，含上传和部分运行/当前文档；不含完整 SQLite、用户角色、登录会话、邀请及恢复令牌。已有逻辑恢复测试预先创建目标用户 | 单用户恢复与整站恢复分开；目标部署仍须一致性 SQLite/文件快照及独立卷恢复，不能用逻辑 ZIP 代替 |
| 账号配置 | 缺失配置仍可创建本地默认账户；readiness 失败不拒绝启动。静态邀请码非空会开启兼容注册，即使 `WORKBENCH_ALLOW_SIGNUP=false`；管理员另由 `WORKBENCH_ADMIN_USER` 匹配 | 本地测试账户只用于本地；发布前明确管理员与非默认凭据，关闭自由注册及旧静态邀请码，并验证目标启动配置；不能假定改环境密码会重置已有用户 |
| 持久路径 | 仍从代码根目录推导 SQLite/上传、`agent-runs/`、`workbench-run-log.jsonl`；没有统一数据根环境变量，Render 参考也未声明卷 | 逐项验证实际路径及同一备份组，不能只挂载 `workbench-data` 或填写不存在的配置变量 |
| LibreOffice | 本机 26.8.0.3：两份真实生成记录各 2 页、合成 65 行表格 4 页均已渲染逐页核查；另对当前浏览器实际 HTTP 下载的编辑后 DOCX 渲染 1 页核查，通过且源哈希不变 | 共检查 9 页，未见缺字/遮挡/多余空白页；多页表格无边框、不重复表头，允许跨页拆行。不等同 Microsoft Word 或目标环境。Python requirements/Render pip 不安装 LibreOffice/字体；临时 profile、禁宏和超时不构成 OS/网络隔离 |

源码入口：`scripts/web_workbench.py` 的路径常量、`auth_config()`、`deployment_readiness()`、`build_workspace_backup_bundle()` 与恢复入口；`scripts/workbench_store.py:ensure_default_user()`；`scripts/workbench_document_parser.py`；`render.yaml`。本轮修复按文件串行交接，保留用户已有改动；生产账号启动、数据根目录和整站恢复尚未实施。

备份复现证据：`C:/Users/win/AppData/Local/Temp/backup-limit-repro-a31ffa475ec44d12bec24de82755afff/reproduce.py` 与同目录 `report.json`。脚本调用真实 `build_workspace_backup_bundle()`，临时 SQLite/上传/运行目录，禁止网络、子进程、`.env`/真实数据访问及仓库写入；审计守卫阻止项计数为 0。两次执行均退出 0，表示“截断缺陷复现断言成立”，不表示备份通过；源码前后 SHA256 均为 `9932d936171ad30a68cecb8fddb5ea6113f91ce7d18f520e89311e6b2bedfa27`。

当前实物证据：四格式真实调用及独立字节/确认文本核对见 `C:/Users/win/AppData/Local/Temp/counselor-upload-qa-20261028/retest/real-browser-result.json`、`independent-verification.json`；四个生成均为结束标记存在、`finish_reason=stop`、结构 PASS、安全 PASS，原生 PDF rubric WARN。下载前的 8 页排版核查见 `C:/Users/win/AppData/Local/Temp/counselor-layout-qa-58380df5a2c745aeb21b1aaafd0b43a1/report.json`。这两组只使用合成材料，不代表任意真实个案质量。

当前浏览器行为验收：Edge 156.0.4314.42，1440×1000 / 390×844；桌面生成→编辑保存→重生成→HTTP 下载→历史恢复、窄屏、合成续写/失败重试、页面状态及切案/跨账号迟到响应五组均 PASS，控制台错误为 0。证据为 `C:/Users/win/AppData/Local/Temp/controller-local-qa-20261028-01a180ac/web-browser-acceptance-y3c0ynvq/report.json`。已查看桌面及窄屏截图。模型和续写 transport 为合成替身，两次 `synthetic provider timeout` 为预设失败与重试场景；不表示当前跑了真实模型。测试脚本仅将两处旧“跳过介绍”点击改为等待当前登录页，未修改产品页面。

实际下载的 `edited-current.docx` 已经技能 renderer 和本机 LibreOffice 渲染，唯一页面逐页视觉核查 PASS；编辑句完整可读，源 SHA256 前后一致。报告为同验收目录上层的 `download-render-qa-qcdqnfzj/render-report.json`。这份产物是短文本，不能用它单独证明多页表格或 Microsoft Word 一致性。

Python 统一回归合计 **773 项通过、0 跳过、0 未解决错误**：完整 discovery 中 755 项通过，另一个模块因临时验收入口缺少仓库根导入路径而未加载；修正验收脚本的 `sys.path` 后，该模块 18 项全部通过。两次业务 Python/前端源码哈希一致，不能把它写成单次无错误的 discovery。完整记录、初次 loader 错误和补跑记录保留于 `C:/Users/win/AppData/Local/Temp/controller-local-qa-20261028-01a180ac/regression-summary.json`、`full.log`、`missing-workflow.log`。首次探索还修正了测试临时目录、静态文件默认路径和 Windows NUL 守卫误报；没有为通过测试放开真实个案或 `.env` 读取。最终两批的隔离阻止项均为 0；父 Python 的审计守卫不传播到既有 CLI 子进程，这些子进程仍保留其只读/临时输出测试边界。

四组前端回归 `test_web_workbench_frontend.mjs`、`test_document_import_frontend.mjs`、`test_document_editor.mjs`、`test_login_screen.mjs` 均通过。代码交叉审查未留本轮新增阻断问题。真实中文输入法人工反馈仍待确认，不能用合成 composition 事件替代。`workflow_completion.py --check` 本轮通过仅证明文档矩阵一致，hosted 继续保持 `stale`。

演示 `http://127.0.0.1:8766/` 已重新加载本轮补丁，直连 `/health` 为 200；8765 仍由原 PID 55876 监听。初次健康探针被系统代理转发而失败，改用直连本机探针后通过，没有修改系统代理。证据为同临时验收目录的 `demo-reload.json`。当前补丁未提交；目标部署和进展时间线均未实施。

## 结论

截至 2026-09-19，Web 本地产品闭环已经集成并通过合成 HTTP 与真实浏览器引擎验收，但仍不能标记为生产发布就绪：真实模型、下载 DOCX 的 Word/LibreOffice 视觉、中国大陆目标环境、生产持久存储恢复和最终域名/HTTPS 尚未验证。

最新证据：

- A/C 分别通过 `5cf0e3a`、`2e8e8a7` 合入本地 `main`；跨账号绑定、产品响应路径泄漏、受控账号生命周期、当前文档服务、聊天界面与智能续写问题已完成修复和审查。
- `python scripts/test_web_release_acceptance.py --mode integration --json` 在临时数据根目录中得到 `PASS=7, FAIL=0, ERROR=0, MISSING=0, UNVERIFIED=3`。三个 `UNVERIFIED` 都是刻意保持为非行为证据的前端静态检查，因此门禁退出 `2`；不能把源码标记扫描写成浏览器通过。
- 同一集成主干另用 Microsoft Edge `152.0.4191.66` + Playwright 跑完合成浏览器流程：登录、建案、运行、当前文档自动打开、编辑/自动保存、重生成确认、下载、关闭/重开、刷新后会话恢复、历史重开、390×844 窄屏关闭与无横向溢出、composition 抑制、Tab/Esc、单步撤销、失败输入保留/重提，以及登出接口失败时的本地敏感状态清理均通过；页面错误和警告均为 0。
- 该浏览器探针只使用合成模型响应和临时数据。composition 是浏览器事件合成，不等于真实中文输入法人工验证；下载文件已通过 OOXML 结构断言。9 月 16 日环境缺少 LibreOffice/Word；9 月 19 日已检测到系统 LibreOffice `26.8.0.3`，尚未执行最终版面渲染，不能因软件存在就标记视觉通过。

以下为 2026-09-09 初始基线发现，保留用于追溯；其中跨账号和新增功能缺口已经在上述集成提交中关闭：

- 既有本地合成主线、超时/渲染失败保留、逻辑备份恢复通过。
- 既有桌面 API 的跨账号个案绑定仍有安全缺口：合成第二账号可以让 `/api/run` 和 `/api/upload` 接受另一个账号的 `case_id`，两个响应均为 `200`。这不是通过，已列为阻断项交给 C/协调任务。
- 聊天式工作台、Word 当前文档编辑/自动保存/撤销重做、智能续写/中文输入法处理和运营 usage 导出在该基线尚未接通；脚本将它们标为 `MISSING`，不会用跳过或 `expectedFailure` 伪装通过。
- 中国大陆服务器、域名、HTTPS、持久存储、监测和生产恢复均未选定或验证。现有 Render 配置只是参考，不是目标环境证据。

本报告的“通过”只表示对应证据层已经通过：合成 HTTP 和本地浏览器可以分别通过，但它们都不代表真实 DeepSeek 或目标部署通过。

## 验收脚本与隔离方式

独立门禁脚本为 [`scripts/test_web_release_acceptance.py`](../scripts/test_web_release_acceptance.py)。脚本动态加载现有服务源码，并把 SQLite、上传目录、运行目录和运行日志重定向到每次运行新建的临时根目录；不会读取主检出目录的 `.env`、真实个案或运行产物。模型调用由合成 runner 替代。

```powershell
$env:PYTHONPATH = 'scripts'
$env:NO_PROXY = '127.0.0.1,localhost,::1'
$env:DEEPSEEK_API_KEY = ''

# 只验证当前已有基线；发现安全缺口时返回非零
& 'C:/Users/win/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe' `
  scripts/test_web_release_acceptance.py --mode baseline

# 完整发布门禁；任何 MISSING、FAIL、ERROR 或 UNVERIFIED 都返回 2
& 'C:/Users/win/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe' `
  scripts/test_web_release_acceptance.py --mode release --json
```

状态语义：`PASS` 是已在本地合成环境验证；`FAIL` 是已有路径实际违反验收要求；`MISSING` 是接口/模块尚未集成；`UNVERIFIED` 是已有线索但尚未完成规定的端到端或目标环境验证；`ERROR` 是验收工具本身未能完成。基线模式只对本地 `FAIL/ERROR` 返回 `1`，集成和完整模式对所有必需的非 `PASS` 返回 `2`。

### 可重复的浏览器验收入口

2026-09-19 增加 [`scripts/web_browser_acceptance.py`](../scripts/web_browser_acceptance.py) 与 [Playwright 行为脚本](../scripts/web_browser_acceptance.cjs)。这项工作落实前述 E 验收计划，不修改业务代码。启动器在导入服务之前设置临时 `__file__` 和合成环境，初次 SQLite 初始化即落在临时目录；模型与续写使用合成 transport，认证、个案、历史和文档 HTTP 使用实际实现。

本机复现命令如下；其他机器需传入其实际 Node、Playwright 和浏览器位置，脚本不自动安装依赖：

```powershell
& 'C:/Users/win/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe' `
  scripts/web_browser_acceptance.py `
  --node 'C:/Users/win/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe' `
  --playwright-module 'C:/Users/win/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright' `
  --browser-executable 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
```

启动器自行创建仅监听本机的临时服务，结束时关闭；浏览器仅允许请求该本地服务。证据默认保存在系统临时目录的新子目录，可用 `--output-dir` 指定父目录，始终新建子目录而不覆盖旧报告。输出 `REPORT` 路径及 `VERDICT`；`report.json` 记录源码提交、浏览器版本、场景结果、脱敏 API 状态计数和截图文件名，不保存 cookie、密码、请求正文或服务端数据路径。截图与下载 DOCX 不提交到仓库。

协调任务在修订提交 `4e66b3a` 上从此入口独立实跑：Edge `153.0.4234.32`，1440×1000 和 390×844，退出 `0`、`VERDICT PASS`。五组场景均通过：桌面主流程及 Word 保存/重生成/下载/历史恢复；窄屏文档布局；合成续写组合态、键盘与失败重试；页面身份与异常检查；跨账号和切案迟到响应。报告的 `console_errors=[]`，桌面和窄屏截图已查看，7 张截图与下载文件均存在。运行中两条 `synthetic provider timeout` 分别对应故意失败和实际点击“重试”的同材料重放，不是实际模型调用。

报告校验强制五个场景和必需证据，主流程末尾断言失败、截图失败或进程异常均不能返回成功；报告缺字段、重复场景和非零退出码有针对性测试。浏览器 API 请求禁止自动重定向，超时清理仅针对本次启动的进程树。Windows 已实测父进程仍在运行时的后代清理；父进程提前退出、后代仍占用管道的 Windows 边界未覆盖。POSIX 清理规则目前只有模拟测试，仍需目标 Linux 环境实跑。不把 Windows 验收推定为跨平台验收。

这是独立浏览器行为报告，不直接替换 `test_web_release_acceptance.py` 中的三项静态 `UNVERIFIED`，也不更新 hosted 门槛。真实系统输入法、Word/LibreOffice 最终版面、真实 DeepSeek 和目标环境仍须分别验收。

## 2026-09-10 集成验收准备补充

### 在未来集成 worktree 中运行

必须从协调任务形成的 A/B/C 集成 worktree 执行，不能从本 E worktree 或主检出目录推断集成结果。脚本始终读取它所在 worktree 的 `scripts/web_workbench.py` 和 `web-workbench/`；每项动态服务检查会创建新的系统临时目录，并将 `DATA_ROOT`、SQLite、上传、运行和运行日志重定向到该目录。退出上下文后临时目录自动删除。

```powershell
$integrationRoot = (git rev-parse --show-toplevel).Trim()
Set-Location -LiteralPath $integrationRoot
$env:PYTHONPATH = (Resolve-Path 'scripts').Path
$env:NO_PROXY = '127.0.0.1,localhost,::1'
$env:DEEPSEEK_API_KEY = ''
$pythonRuntime = 'C:/Users/win/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe'

# 本地集成门禁：包含 baseline + A/B/C，不要求大陆目标环境
& $pythonRuntime scripts/test_web_release_acceptance.py --mode integration --json
$integrationExit = $LASTEXITCODE
Write-Output "integration_exit=$integrationExit"

# 目标资源落实并获准验证后才运行完整发布门禁
& $pythonRuntime scripts/test_web_release_acceptance.py --mode release --json
$releaseExit = $LASTEXITCODE
Write-Output "release_exit=$releaseExit"
```

退出码约定：`baseline=0` 表示本地行为项没有 `FAIL/ERROR`，`baseline=1` 表示实际失败或工具错误；`integration/release=0` 只在各自范围内所有必需项均为真实行为证据 `PASS` 时出现，任何 `FAIL/ERROR/MISSING/UNVERIFIED` 均为 `2`。参数解析错误也由 Python argparse 返回 `2`；未捕获的脚本异常返回 `1`。当前没有集成版本，本补充没有执行 `integration` 或 `release` 场景，也没有重复全量基线测试。

### 静态准备度不能成为通过证据

`check_document_editor_integration`、`check_smart_continuation_integration` 和 `check_chat_ui_boundary` 仍只检查模块/合同/源码准备度，证据类型为 `static-readiness`。它们只能输出 `MISSING` 或 `UNVERIFIED`；`AcceptanceResult` 会拒绝把 `static-readiness` 构造成 `PASS`。这类检查的用途只是告诉协调任务“可以开始接真实浏览器探针”，不能证明浏览器行为完成。

### 2026-09-10 后端集成行为探针

以下项目在依赖模块和合同存在时会启动隔离的临时 HTTP 服务，并且只有真实请求及副作用断言全部成立才输出 `behavior/PASS`；端点尚未集成时仍输出 `static-readiness/MISSING`：

- `new-document-service`：两个同账号 cookie 会话并发保存同一 revision，必须恰好一个成功、一个 `409 document_revision_conflict`；首次 GET 从可信 `clean_output.md` 幂等初始化 revision 1。随后保存包含中文标题、段落、列表、表格和粗斜体的当前状态，验证重新生成必须确认、真实 B 模块渲染 DOCX、下载并解析 `word/document.xml` 确为修改后文本。还覆盖历史重开、工作区备份恢复后 revision/文本/DOCX、个案删除，以及外账号读/写/下载均为 404。
- `new-controlled-accounts`：管理员通过 HTTP 签发邀请；密码校验失败不得消费 token，修正后可重试一次成功，成功后的同 token 重放必须为 403。管理员签发恢复 token 后，交换新密码会建立新会话、使旧 cookie 会话和旧密码失效，并拒绝恢复 token 重放；非管理员访问管理端点为 403。
- `new-usage-operator-export`：由 admin 自己创建 case，并注册三个合成 metadata 运行；验证 `prompt/completion` 与 `input/output` 两套别名、派生 total，以及异常/未知值保持 `null/unavailable` 而非 0。另一个 admin 的 case 对当前 admin 的摘要及 JSON/CSV 导出都必须为 404；JSON 顶层、record、totals 和 CSV 列严格使用合同白名单，输出不得包含合成密钥、材料、原始输出、未知 usage 字段或临时路径。

供应商层不发真实请求：usage 使用完整的合成 metadata，文档存储、CAS、渲染、下载、删除和备份恢复均走集成版本真实代码。真实浏览器中的文档编辑器、中文 IME、可见性/无障碍树和窄屏抽屉仍未验，不能因 `new-document-service` 通过而升级为完成。

现有 `scripts/test_web_workbench_frontend.mjs` 会在 Node `vm` 与 `ElementStub` 中运行部分函数，也包含 HTML 源码断言；它是快速组件/DOM 合同回归，不是完整浏览器验收。A/B/C 集成后必须新增或替换以下探针，静态检查才可移除：

1. **A：真实浏览器主流程**
   - 启动连接临时 SQLite/上传/运行根目录的本地服务，用真实浏览器引擎填写登录表单、创建/选择合成个案、提交中文材料，确认用户消息和助手结果按对话显示。
   - 让合成 transport 分别返回成功、超时、校验失败和 Word 失败；从页面可见状态验证输入保留、轻量生成中提示、重试只重放当前消息，页面不显示 traceback、路由、Token、原始 JSON 或绝对路径。
   - 用可见性/无障碍树断言诊断控件不可见且不可聚焦，不能用源码中是否出现字符串代替。
   - 真实派发 `compositionstart`/`input`/`compositionend`、Tab、Esc 和撤销键；记录网络请求，验证组合期间零请求、结束后只请求一次、Tab 一次接受且一次撤销、Esc/关闭不改正文、新输入会取消或淘汰旧响应、失败不阻断主发送。

2. **B：当前 Word 文档行为**
   - 无 DOCX 时断言抽屉不存在/不展开；有 DOCX 时首次自动展开一次，用户关闭后刷新同一运行不强开，窄屏为覆盖式面板。
   - 在真实编辑器中改中文标题、段落、列表和表格；等待自动保存并重新打开历史，确认只恢复同一当前状态。验证工具栏和 `Ctrl+Z`、`Ctrl+Y`/`Ctrl+Shift+Z`，接受续写可一步撤销。
   - 制造 revision 冲突和渲染失败，验证冲突提示、文本不丢失；重新生成必须确认。下载保存后的 DOCX，再用文档解析/渲染检查内容来自当前状态，而非旧 AI 初稿。

3. **C：真实 HTTP、所有权和运营接口**
   - 按最终服务合同用两个 cookie 会话逐项请求个案、运行、上传、文档读取/保存/渲染、下载、case export 和 usage export；外账号必须得到合同定义的 `403/404`，响应不得泄露路径或资源存在性。
   - 验证默认关闭 signup、管理员创建/邀请、无效/过期/重复邀请和账号恢复的实际状态变化；不能只查环境变量或函数名。
   - 用完整供应商响应夹具验证 prompt/input、completion/output、total 标准化；缺失/异常 usage 为不可用而非零，模型成功后校验或 DOCX 失败仍保留 usage。
   - 对单一个案 JSON/CSV 导出校验字段白名单与账号范围，明确排除材料、模型正文、密钥、Authorization 和路径；普通产品响应不带运营诊断。
   - 续写 HTTP 探针覆盖鉴权、限流、超时、取消/过期请求和脱敏错误，并确认不改变 AUTO 一次只选一个 W1–W6 工作流。
   - 将当前文档状态纳入备份、恢复和个案删除，再恢复到另一个空临时根目录，复验历史、下载和跨账号拒绝。

真实浏览器探针应产出可复现命令、浏览器版本、页面截图或 trace、请求/响应摘要和退出码；所有证据只含合成材料。接口名称、错误码和 revision 格式以 B/C 最终合同为准，E 不在合同发布前发明第二套接口。

## 2026-09-09 初始基线验收场景矩阵

| 场景 | 权威要求 | 当前状态 | 本地证据或缺口 |
|---|---|---|---|
| 未登录与登录 | 先登录；会话由服务端校验 | 本地已验：`PASS` | 临时 HTTP 服务的匿名 `/api/session` 返回未认证；合成账号 `/api/login` 成功。 |
| 首发账号策略 | 默认不开放自由注册；管理员创建/邀请，首期不接邮箱/短信/微信/MFA | 部分已有，新增流程 `MISSING` | 在环境覆盖为关闭 signup 时 `/api/signup` 返回 `403`；当前没有已验证的管理员创建/邀请生命周期入口。 |
| 选案和材料 | 创建/选择脱敏个案，输入咨询材料 | 本地已验：`PASS` | `/api/cases` 创建与 detail 成功，只使用合成标题、代码和材料。 |
| AUTO 与结果 | 服务端自动识别任务，返回可复核结果 | 本地已验：`PASS` | 合成 runner 返回 `AUTO` 路由结果和清理后的文本；没有真实模型调用。 |
| Word 生成与下载 | 成功产出 Word 后可下载 | 本地已验：`PASS`（既有能力） | 合成 DOCX 通过 `/files/<encoded path>` 下载，字节内容与夹具一致。 |
| Word 当前文档 | 右侧编辑、单一当前状态、自动保存、撤销/前进、覆盖确认、历史恢复 | 新功能未集成：`MISSING` | `docs/contracts/web-document-contract-2026-09-09.md`、`web-workbench/document-editor.js`、`scripts/workbench_documents.py` 在基线不存在；当前只有生成后下载。 |
| 历史重开 | 从个案历史恢复本次运行结果和当前文档状态 | 基线结果部分本地已验 | `/api/runs` detail 恢复合成运行文本；当前没有可恢复的编辑文档状态，因此完整文档闭环仍是 `MISSING`。 |
| 跨账号隔离 | 个案、运行、上传、文档和下载都必须由服务端校验所有权 | 本地已验：`FAIL` | 第二账号读取个案/运行详情和下载被拒；但第二账号把第一账号的 `case_id` 发给桌面 `/api/run` 和 `/api/upload` 均得到 `200`，说明绑定前缺少所有权校验。 |
| 超时与模型错误 | 前端保留材料，可重试；后端脱敏错误 | 基线后端部分本地已验：`PASS` | 合成超时返回 `500` 且响应体不泄露异常文本；A 的“保留用户消息/轻量重试”尚未集成。 |
| Word 渲染失败 | 已生成文本和 usage 不能丢失 | 本地已验：`PASS` | 合成渲染失败后文本和 metadata usage 仍在运行目录。 |
| 续写与中文输入法 | 默认开启、停顿节流、Tab 接受、Esc 忽略、composition 期间不请求、取消/过期丢弃 | 新功能未集成：`MISSING` | `app.js`/`index.html` 基线没有 `compositionstart`、`compositionend`、`keydown`、`Tab`、`Escape` 续写实现或服务接线。 |
| 普通 UI 可见性 | 中间区只显示对话和结果；不显示 JSON、Checks、Token、路由、内部诊断 | 新功能未集成：`MISSING` | 基线仍有 `jsonPane`、`checksPane`、`dryRunToggle` 等工程控件。 |
| usage 与运营导出 | 后端保留原始 usage，标准化 input/output/total；仅允许的单一个案 JSON/CSV 导出 | 新功能未集成：`MISSING` | 现有 runner 保留供应商原始 usage，但未发现标准化及受控单个案 JSON/CSV 导出闭环；不在普通 UI 展示。 |
| 本地逻辑备份恢复 | SQLite 注册信息与运行/上传文件一致，独立空目录可恢复 | 本地已验：`PASS` | 合成 workspace export 在第二个临时根目录恢复 case、upload、run；这不是生产卷快照验证。 |
| 中国大陆目标环境 | 服务器、域名、HTTPS、账号、监测和实际 Web/W1–W6 验收 | 目标环境未验：`UNVERIFIED` | 没有选定资源、域名或证书；未部署，Render 不代替目标环境。 |
| 生产持久存储恢复 | 生产 SQLite + 运行/上传目录一致性快照，恢复后再走登录/隔离/下载/历史 | 目标环境未验：`UNVERIFIED` | 仅有本地逻辑导出恢复；生产快照、校验和独立卷恢复尚未执行。 |

## 2026-09-09 初始基线实测命令与结果

以下命令均在本 worktree 执行，普通测试没有真实模型调用。

| 命令 | 结果 |
|---|---|
| `$env:PYTHONPATH='scripts'; $env:NO_PROXY='127.0.0.1,localhost,::1'; $env:DEEPSEEK_API_KEY=''; & 'C:/Users/win/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe' -m unittest discover -s scripts -p 'test_*.py'` | `Ran 517 tests in 125.020s — OK`；包含 E 脚本的 2 个报告工具测试，未调用真实模型。 |
| `node scripts/test_web_workbench_frontend.mjs` | `web-workbench frontend DOM contract: PASS` |
| `& 'C:/Users/win/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe' scripts/workflow_completion.py --check` | 退出 `0`；没有改动 `workflow-completion.json`，hosted 状态仍按权威文档为过期/待重验。 |
| `& 'C:/Users/win/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe' -m unittest scripts.test_web_release_acceptance -v` | `Ran 2 tests — OK`；覆盖报告状态/退出码和证据可见性。 |
| `... scripts/test_web_release_acceptance.py --mode baseline` | 退出 `1`；`PASS=3, FAIL=1`。失败项是桌面 `/api/run`、`/api/upload` 跨账号接受 `case_id`，不是脚本跳过。 |
| `... scripts/test_web_release_acceptance.py --mode release --json` | 发布门禁非零（PowerShell `$LASTEXITCODE=2`）；当前摘要 `PASS=3, FAIL=1, MISSING=5, UNVERIFIED=2`。 |
| `git diff --check` | 退出 `0`。 |

脚本的失败场景会故意让现有 handler 打印一行合成超时诊断；内容为 `synthetic provider timeout`，不含任何真实密钥、Authorization、个案或上传资料。

## 2026-09-16 主干集成复验

本轮在本地 `main` 的 `5cf0e3a` 上执行；A/C 已分别完成多轮独立审查。测试数据根目录、SQLite、上传、运行和日志全部指向系统临时目录，runner 与续写使用合成响应，未读取 `.env`、真实个案或真实模型。

| 检查 | 结果 |
|---|---|
| `python -m unittest scripts.test_web_release_acceptance.ReleaseAcceptanceUtilityTest` | `Ran 11 tests — OK`；包括拆分后的 `completion.js` 静态准备度回归。 |
| `python scripts/test_web_release_acceptance.py --mode integration --json` | `PASS=7, FAIL=0, ERROR=0, MISSING=0, UNVERIFIED=3`；显式传递 PowerShell `$LASTEXITCODE` 后退出 `2`，符合非行为证据不能通过门禁的约定。 |
| Edge `152.0.4191.66` + Playwright，1440×1000 与 390×844 | 产品主流程、当前文档、历史恢复、窄屏关闭、无横向溢出、续写键盘规则、合成 composition、失败重试、失败登出本地清理全部通过；26 个 API 请求，页面错误与警告均为 0。 |
| 下载 DOCX | HTTP 下载和 OOXML 全块文字、标题、列表、表格结构断言通过；当前环境无打包/系统 LibreOffice 或 Word，视觉渲染仍为 `UNVERIFIED`。 |

浏览器行为证据与脚本中的三个静态检查分开记录。后者继续输出 `UNVERIFIED` 是门禁设计，不表示已经执行的浏览器流程失败；浏览器探针也不改变真实模型和目标环境的未验证状态。

## 中国大陆部署操作清单（不执行）

2026-09-19 补充：前端迟到响应隔离修复已通过 Node 回归和 Edge `153.0.4234.32` 实浏览器复验，包括快速切案后的笔记保存、生成中切案、真实切换账号后旧资料响应回填。完整主流程和 390×844 窄屏回归通过；隔离集成门禁保持 7 项行为通过、3 项静态 `UNVERIFIED`。细节见 [恢复记录](reviews/2026-09-10-web-task-recovery.md)。这次修复不改变以下目标环境待办。

以下是资源确定并获得单独授权后的操作顺序；E 本轮不选择供应商、不购买资源、不配置真实域名，也不把清单写成部署证据。

### 本地人工验收步骤

仅使用合成账号和材料，不在当前真实数据目录中演练。浏览器自动化合成 `composition` 事件不能勾选下面的真实输入法项目。

| 检查 | 操作 | 通过条件 | 当前状态 |
|---|---|---|---|
| 中文候选组合 | 开启续写，用系统中文输入法输入“本次记录睡眠变化”，候选框打开时停顿，再按数字或空格选词 | 候选框打开时不出现续写、不改变文字；选词后才可出现续写建议；不得提交主消息 | 待人工核验 |
| 中文组词键冲突 | 在系统候选框打开时使用 Tab、Esc、方向键；随后退出组词再测试续写的 Tab 和 Esc | 组词期间按键由输入法处理；结束组词后 Tab 只接受一次续写，Esc 只忽略建议 | 待人工核验 |
| 接受与撤销 | 接受一条续写后立即撤销；再接受一次、手动追加文字，再逐步撤销 | 第一次撤销完整移除接受的建议；追加文字与续写分步撤销，不丢原材料 | 待人工核验 |
| Word 短文 | 打开从真实文档服务下载的合成文件，检查中文标题、粗斜体、列表、表格；与编辑后的当前内容比对 | 无缺字、重叠、裁切或旧稿回填；保存和备份恢复后的文件内容一致 | HTTP/OOXML 已验；版面待验 |
| Word 多页 | 用包含长中文段落和跨页表格的合成文件核对每页 | 无文字截断、表格越界或异常空页；分页后内容完整 | 待版面核验 |

记录浏览器、输入法、操作系统或 Word/LibreOffice 版本、日期与实际结果；失败必须记具体步骤，不用自动化通过代替人工结论。

### 目标事实先确认

- [ ] 记录大陆区域服务器/容器、磁盘或托管卷、备份存储、域名和证书服务的具体拥有者与区域；在资源未选定前保持“待确认”。
- [ ] 固定要发布的 Git commit 和 Python 依赖，确认单服务只启动 `counselor-agent-web`；不从旧 W1–W6 分支部署。当前文档并发控制只覆盖单 Python 进程，首发不自行增加多 worker 或多副本。
- [ ] 确认 `WORKBENCH_USER`/`WORKBENCH_PASSWORD` 为非默认凭据，并按服务合同配置管理员；首发保持 `WORKBENCH_ALLOW_SIGNUP=false`、`WORKBENCH_SIGNUP_INVITE_CODE` 为空。管理员创建账号或签发一次性 `invite_token` 不需要启用旧的静态邀请码注册。静态邀请码非空本身就会开启兼容注册入口，不能误当成首发必配项。
- [ ] 通过环境变量或密钥管理器注入 `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL`、`DEEPSEEK_TIMEOUT_SECONDS`；不上传 `.env`，不在日志或浏览器输出密钥。
- [ ] 明确 `workbench-data/workbench.sqlite3`、`workbench-data/uploads/`、`agent-runs/` 和 `workbench-run-log.jsonl` 的同卷/同备份组关系；运行与上传路径必须与服务实际配置一致。当前生产入口从代码根目录推导这些路径，尚无可直接配置数据根目录的环境变量；目标部署必须把持久卷正确挂载到实际路径，或先另行实现并验证路径配置，不能只填写一个未被代码读取的变量。

### 服务器、反向代理与 HTTPS

- [ ] 应用只监听本机或受控内网端口，反向代理才暴露公网；代理将 `/health`、静态 Web 和 `/api/*` 转发到同一服务，禁止把 SQLite/上传目录作为静态目录。
- [ ] 绑定已确认的域名和大陆可用的 TLS 证书，启用自动续期、HTTP→HTTPS 跳转和安全响应头；证书、私钥和代理配置单独受控。
- [ ] 首次部署先在无真实个案的独立数据卷启动，检查 `/health`、登录 cookie 的 `Secure` 属性、会话过期和服务重启后的数据可见性。
- [ ] 通过受控账号完成登录、选案、AUTO、结果、Word 下载、历史重开；逐项重跑匿名/跨账号拒绝、上传边界和失败重试。没有证据的项保持未验。

### 存储、备份和一致性

1. 在固定维护窗口暂停写入或启用只读/排空流量，记录应用 commit、配置版本和备份时间。
2. 用 SQLite 官方 backup API 或等价的事务一致性快照复制 `workbench.sqlite3`；不要在在线写入时只拷贝一个可能不一致的文件。
3. 在同一快照点归档 `agent-runs/`、`workbench-data/uploads/` 和运行日志；归档内路径保持相对同一数据根目录，不能只备份旧 DOCX 而遗漏当前文档状态或注册表。
4. 为 SQLite、运行目录、上传目录和归档清单生成校验和；备份存储使用独立访问控制和加密，记录保留窗口、最近成功时间和恢复负责人。
5. 备份结束后解除维护窗口，抽查数据库中的 case/run/upload 计数与归档 manifest 一致；失败时告警并保留上一份可恢复备份。

### 独立空目录恢复演练

- [ ] 创建与生产路径完全不同的新空目录/卷，安装同一 commit 和依赖，不覆盖当前生产目录。
- [ ] 恢复 SQLite 快照、`agent-runs/`、`uploads/` 和日志；按应用实际路径挂载独立恢复卷，启动临时端口和临时域名。未实现数据根目录配置前，不使用假定存在的环境变量指向新卷。
- [ ] 运行 `/health`，再用合成受控账号完成登录→选案→材料→AUTO→结果→Word 下载→历史重开；检查恢复后的 URL 不包含旧绝对路径。
- [ ] 用第二个合成账号验证外账号个案、运行、上传、文档和下载均返回现有所有权错误；删除/清理演练数据后确认没有残留文件。
- [ ] 记录恢复耗时、恢复点（RPO）、可接受中断时间（RTO）、校验和、命令输出和未恢复字段；演练不等于生产发布通过，直到目标环境证据归档。

### 监测、告警与回滚

- [ ] 监测 `/health` 可用性、HTTP 5xx、登录失败突增、AUTO/Word 延迟、DeepSeek 超时、SQLite 锁/写入错误、磁盘空间和上传目录增长。
- [ ] 监测备份年龄、快照校验失败、恢复演练到期；日志只保留脱敏错误类别、运行 ID 和必要状态，不记录 API Key、Authorization、咨询材料或绝对路径。
- [ ] 回滚前排空流量并保存当前故障快照；切换到上一份已审查 commit/依赖，恢复最近一次一致快照，再按 `/health`、登录、隔离、下载、历史和失败场景复验。
- [ ] 回滚验证完成前不宣布恢复；保留事件时间线、影响范围、使用的快照和恢复责任人。

## 存储位置与模型处理数据流必须分开记录

“数据存储在中国大陆”只描述 SQLite、运行文件、上传文件、备份和日志的物理/托管位置，不自动说明模型处理发生在哪里。浏览器材料先到服务端，再由服务端按 `DEEPSEEK_BASE_URL` 调用模型；模型供应商端点、跨境网络路径、供应商侧保留策略和实际区域必须在选定资源后单独确认并留证。本轮不新增法律或条款调研，也不把未确认的数据流写成已满足大陆要求。

## 集成后的下一步门槛

A/B/C 已完成主干接收；跨账号缺口、文档合同/HTTP 接线、聊天与续写交互已有本地实测证据。下一步按顺序是：真实中文输入法与 DOCX 版面人工核验、仅使用合成材料的真实 DeepSeek 冒烟、确定中国大陆资源后完成实际部署/恢复验收。目标资源完成前不得更新 hosted 门槛；本报告不修改 `workflow-completion.json` 或旧 hosted 证据。

## 2026 年 11 月 24 日本地复验

工作区当前版本以全合成材料通过了六个 AUTO 路由的真实 DeepSeek 调用、结构校验和 Word 交付。W4 首轮曾因框架名称不符合枚举而失败，提示词已与校验器共用四个合法值，随后真实调用通过。W6 评分器曾把自带边界句中明确否定的疗效保证判为承诺，同次真实回包复评通过。中英文结构标题和范围措辞同步对齐，肯定承诺或缺失风险陈述的对照测试仍会报警。6 条案例代表本次冒烟的覆盖范围。

用 Edge 157.0.4341.46 的 Windows 系统输入法在本地测试页加载工作台的 `completion.js`，记录到受信的拼音组合事件。输入 ni 后停顿，组词期间发起 0 次续写请求。数字选词提交“你”后发起 1 次，Tab 一次接受，Ctrl+Z 恢复为“你”。另一轮按 Esc 取消组词，已提交的文字保留。工作台整页另通过桌面、窄屏、失败重试和身份切换的合成浏览器回归。

短文与长表通过工作台 HTTP 接口保存、重生成、下载，并用 LibreOffice 26.8.0.3 渲染为 1 页与 5 页。初次渲染有短表行在两页间断开，修复后 50 行全部在各自页面完整显示。文档和 HTTP 合同 34 项、生成与评分 125 项回归通过。详细结果见[本地验收记录](../audit-output/2026-11-24-local-release/acceptance.json)。

后续大陆部署验收需要确定目标主机、域名和持久化存储。个案进展时间线实施仍按已审阅计划等待产品方确认启动。
