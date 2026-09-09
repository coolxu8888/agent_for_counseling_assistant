# Web 发布就绪核查（2026-09-09）

负责人：分工 E（本地验收与大陆部署准备）
核查基线：应用管理的独立 worktree，`HEAD=16d476d186de1d0ce55e7232f00e6ddc08cc79e1`（detached，干净），与本地 `main` 的分工提交一致。
范围：只核查现有 Web 基线、准备独立验收和运行/恢复方案；不部署、不购买云资源、不调用真实模型、不修改业务入口。

## 结论

当前不能标记为 Web 发布就绪。

- 既有本地合成主线、超时/渲染失败保留、逻辑备份恢复通过。
- 既有桌面 API 的跨账号个案绑定仍有安全缺口：合成第二账号可以让 `/api/run` 和 `/api/upload` 接受另一个账号的 `case_id`，两个响应均为 `200`。这不是通过，已列为阻断项交给 C/协调任务。
- 聊天式工作台、Word 当前文档编辑/自动保存/撤销重做、智能续写/中文输入法处理和运营 usage 导出在该基线尚未接通；脚本将它们标为 `MISSING`，不会用跳过或 `expectedFailure` 伪装通过。
- 中国大陆服务器、域名、HTTPS、持久存储、监测和生产恢复均未选定或验证。现有 Render 配置只是参考，不是目标环境证据。

本报告的“通过”只表示在本 worktree 的合成数据上通过；不代表真实 DeepSeek、浏览器新 UI 或目标部署通过。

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

状态语义：`PASS` 是已在本地合成环境验证；`FAIL` 是已有路径实际违反验收要求；`MISSING` 是接口/模块尚未集成；`UNVERIFIED` 是已有线索但尚未完成规定的端到端或目标环境验证；`ERROR` 是验收工具本身未能完成。基线模式只对本地 `FAIL/ERROR` 返回 `1`，完整模式对所有必需的非 `PASS` 返回 `2`。

## 权威验收场景矩阵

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

## 本轮实测命令与结果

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

## 中国大陆部署操作清单（不执行）

以下是资源确定并获得单独授权后的操作顺序；E 本轮不选择供应商、不购买资源、不配置真实域名，也不把清单写成部署证据。

### 目标事实先确认

- [ ] 记录大陆区域服务器/容器、磁盘或托管卷、备份存储、域名和证书服务的具体拥有者与区域；在资源未选定前保持“待确认”。
- [ ] 固定要发布的 Git commit 和 Python 依赖，确认单服务只启动 `counselor-agent-web`；不从旧 W1–W6 分支部署。
- [ ] 确认 `WORKBENCH_USER`/`WORKBENCH_PASSWORD` 为受控管理员发放的非默认凭据；`WORKBENCH_ALLOW_SIGNUP=false`，若启用邀请则必须配置不可公开猜测的 `WORKBENCH_SIGNUP_INVITE_CODE`。
- [ ] 通过环境变量或密钥管理器注入 `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL`、`DEEPSEEK_TIMEOUT_SECONDS`；不上传 `.env`，不在日志或浏览器输出密钥。
- [ ] 明确 `workbench-data/workbench.sqlite3`、`workbench-data/uploads/`、`agent-runs/` 和 `workbench-run-log.jsonl` 的同卷/同备份组关系；运行与上传路径必须与服务实际配置一致。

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
- [ ] 恢复 SQLite 快照、`agent-runs/`、`uploads/` 和日志；将环境变量指向新卷，启动临时端口和临时域名。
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

协调任务接收 A/B/C 后，应在同一合并结果上重新运行本脚本，并另行安排一次仅使用合成材料的真实 DeepSeek 冒烟和浏览器验收。只有跨账号缺口修复、B 文档合同/HTTP 接线、A 聊天与续写交互均有实测证据，且目标资源完成独立部署/恢复验证，才可把相应门槛从 `MISSING/UNVERIFIED` 更新为通过；本报告不修改 `workflow-completion.json` 或 hosted 证据。
