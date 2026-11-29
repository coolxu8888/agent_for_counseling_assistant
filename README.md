# 咨询师助理 Agent

当前优先开发 **Web 端咨询师产品**：`web-workbench/` 与 `scripts/web_workbench.py` 组成独立的 Web/API 单服务。当前阶段为“本地可演示、发布准备中”，尚未部署到中国大陆目标环境。`ios-app/` 的原生客户端代码与方案保留，暂停开发和上架工作。

2026-11-29 的已确认功能与远端首访修复在 `codex/confirmed-web-integration-20261129` 分支整合；原本地工作区和远端 `main` 保留。方向、优先级和当前状态统一以 [Web 产品唯一权威方案](docs/web-product-authority.md) 为准；交互按 [Web 界面设计](docs/superpowers/specs/2026-07-28-web-agent-rehearsal-ui-design.md) 推进。Loop Engineering 方案暂存，不作为执行规则。聊天式工作台、可编辑文档区和智能续写已有实现；个案进展时间线尚未实现，W3→W5 衔接和防御性生成框架仍在方案阶段。

文件名、路径、schema 或 API 中的 `v0.1` / `0.1.0` / `MVP` 仅为历史兼容标识。版本与目录边界以 [目录契约](docs/product-editions-and-directory-contract.md) 为准；iOS 的 `1.0.0 (1)` 仅是保留的工程配置，不代表发布就绪。

> 安全提示：仅使用去标识化材料；所有模型输出都必须由具备相应资质的专业人员人工复核，不能替代诊断、风险评估、危机处置或临床决策。

## 产品目录

| 目录 | 当前定位 | 是否进入恢复后的 App Store 包 |
|---|---|---|
| `ios-app/` | 暂停的原生 SwiftUI 原型、测试与上架元数据 | 是，且仅限该 target 声明的资源 |
| `scripts/` | 共享后端、Agent、RAG、评测与独立 Web/API host | 否 |
| `web-workbench/` | 当前优先开发的 Web 产品前端 | 否 |
| `render.yaml` | 保留的单服务 Render 部署参考，不代表已落实中国大陆部署 | 否 |
| `rag/`、`eval-*` | 服务端知识与工程评测 | 否 |

## 本地 Web 运行

从 `.env.example` 复制创建本地 `.env`，至少配置 `DEEPSEEK_API_KEY`；不要提交 `.env`。

```powershell
python -m pip install -r requirements.txt
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run-web-workbench.ps1
```

默认地址：`http://127.0.0.1:8765`

结构化生成默认输出额度为 32768 tokens，可通过进程环境或 `.env` 中的 `DEEPSEEK_MAX_OUTPUT_TOKENS` 调整（整数 1–131072，进程环境优先）。运行记录的 `max_tokens` 保存实际请求额度；额度达到上限而截断的内容仍会被拒收，不会自动付费重试。独立评测和智能续写分别保持 4096、512 tokens。W1 Word 导出包含逐条建议提问（保留原文及中英文）、字段来源、已知线索和备注，采用整页段落布局。

材料输入区统一使用“导入材料”按钮，按文件类型进入图片转写或文档附件流程。

图片笔记：登录并选择个案后导入单张 JPG/PNG/WebP（最大 4 MiB）。对照压缩图片修订转写，再“确认并保存”；系统保存压缩图片和确认文字，并追加到原有输入。已保存内容可从关联文件重新打开。OCR 使用服务端配置的 DeepSeek，图片处理依赖 Pillow；更改代码或依赖后需重启本地服务。图片确认不会自动开始分析，不支持批量图片。

Word/PDF 咨询记录：导入旧版 `.doc`、`.docx` 或 `.pdf`（每次一个文件，最大 8 MiB、12 页，提取或修订后的文字最多 50000 字符）。原生正文先本地提取，随后直接显示附件卡片；输入要求并点击“生成结果”即可随请求提交全文，无需再次加入输入框。扫描、图片混排或可见批注页先手动启动识别，完成后可生成；查看文字和核对后保存是可选操作。生成前自动保存原件和页文字，保存失败会保留附件供重试。导入仍与 Word 模板上传分开，选择文件不会自动生成分析或更新时间线。

- Word 转换依赖服务器安装 LibreOffice；页面预览可能因字体、分页而不同，请核对正文。可设置进程环境变量 `WORKBENCH_LIBREOFFICE` 为 `soffice` 可执行文件的绝对路径；未设置时尝试 PATH 与常见安装目录。本机已验证 `D:/Program Files/LibreOffice/program/soffice.com`。PDF 解析依赖 `requirements.txt` 中的 `pypdfium2`。
- 自动挂载保存与人工核对保存均保留原文件和逐页文字，并分别记录“未人工核对”或“已核对”状态；同版自动保存可重试，修订另存新版本。转换 PDF 和压缩页面预览不长期存储。重新打开时沿用保存文字，可直接“用作附件”；材料随个案导出、工作区备份恢复和删除，不可用作生成模板。
- 超限、加密、损坏文件或缺少转换组件会明确报错，不截断后冒充完整导入。普通可填写 PDF（AcroForm）的已填内容包含在页面预览中，需 OCR 后复核；不支持的 XFA 动态表单明确拒绝，请先导出/打印为普通 PDF。预览凭据约 30 分钟有效，失效须重新导入；失败不会主动清空当前核对文字。
- 目标服务器也必须安装 LibreOffice、所需字体和 Python 依赖，并在受限、无外网访问的转换运行环境中验收。当前转换的超时、独立临时配置和宏禁用不等于操作系统安全沙箱；现有 `render.yaml` 不负责安装这些组件，也不是中国大陆上线完成的证据。

## iOS（保留并暂停）

iOS 的已有能力、缺口与恢复条件见 [暂停方案](docs/ios-paused-plan.md)。工程与移动 API 合同见 [`ios-app/README.md`](ios-app/README.md)。保留源码及共享 `/api/mobile/v1`，不把原生上架作为当前 Web 的完成门槛。包边界仍可独立检查：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File ios-app\scripts\validate-package-boundary.ps1
```

原生客户端通过 `/api/mobile/v1` 使用 bearer session 调用登录、会话、个案、Agent 运行、历史重开和受控产物下载接口；workspace token 存储在 iOS Keychain，模型供应商密钥始终留在服务端。

用户明确恢复 iOS 后，再在 macOS/Xcode 环境进行生成、编译、单元/UI 测试、模拟器与设备验收、签名归档、TestFlight 和 App Store Connect 校验；目前这些原生发布验证尚未完成。

## W1–W6 完成度

`workflow-completion.json` 是 W1–W6 五道验收门的机器可读事实源；可读矩阵位于 [`docs/web-product-authority.md`](docs/web-product-authority.md#w1-w6-unified-completion-matrix)。Loop Engineering 的 [`product-loop-state.md`](docs/product-loop-state.md) 暂存，不作为当前开发规则。运行以下命令检查状态文件和进度文档是否一致：

```powershell
python scripts/workflow_completion.py --check
```

## Web 部署状态

首发目标为中国大陆服务与存储，实际服务器、域名、持久存储与恢复验收尚待落实。本次只整合并同步独立 GitHub 分支，暂不合入远端 `main`，不部署。

现有 `render.yaml` 只声明 `counselor-agent-web`。现有代码合同中的参考地址为 `https://counselor-agent-web.onrender.com`，不是已完成验收的中国大陆生产地址；W1–W6 托管证据仍标记为过期、待重验。下列命令保留用于该参考环境，实际首发需替换目标地址并重新验收。

> 存储警告：当前服务把上传文件、运行历史和生成产物保存在实例本地文件系统；实例重建、迁移或清理可能导致数据丢失，`WORKBENCH_RETENTION_DAYS` 只是清理窗口，不是持久性或备份保证。运营方必须按保留策略定期导出/备份；进入真实试点或生产前，应迁移到具备访问控制、备份和恢复能力的持久存储。即使在试用环境，也只应处理去标识化材料。

启动命令：

```text
python scripts/web_workbench.py --host 0.0.0.0 --port $PORT
```

健康检查：`/health`

托管 smoke 依次检查 `/health`、`/api/session` 和认证；未使用 `--skip-run` 时还会检查可选的 `/api/run` 模型调用。先把凭据放入环境变量，再运行不触发模型调用的产品接口检查：

```powershell
python scripts/hosted_smoke.py --base-url https://counselor-agent-web.onrender.com --username $env:WORKBENCH_USER --password $env:WORKBENCH_PASSWORD --skip-run
```

需要验证真实 Agent 运行时，再显式执行：

```powershell
python scripts/hosted_smoke.py --base-url https://counselor-agent-web.onrender.com --username $env:WORKBENCH_USER --password $env:WORKBENCH_PASSWORD --workflow AUTO --real-run
```

公开部署必要变量：

- `DEEPSEEK_API_KEY`
- `WORKBENCH_USER`
- `WORKBENCH_PASSWORD`

按需变量：

- `WORKBENCH_ALLOW_SIGNUP`
- `WORKBENCH_SIGNUP_INVITE_CODE`
- `WORKBENCH_MAX_UPLOAD_BYTES`
- `WORKBENCH_RETENTION_DAYS`
- `DEEPSEEK_BASE_URL`
- `DEEPSEEK_MODEL`
- `DEEPSEEK_TIMEOUT_SECONDS`
- `DEEPSEEK_MAX_OUTPUT_TOKENS`（结构化输出默认 32768）

首发按“管理员创建或邀请账号”配置并验收，不开放自由注册。`WORKBENCH_ALLOW_SIGNUP` 与 `WORKBENCH_SIGNUP_INVITE_CODE` 是现有配置入口，不代表完整管理员后台已完成；不得无邀请码直接开放注册。邮箱验证、二次验证和手机号/微信接入不作为当前前置功能。

## 运行时 Prompt 清单

- `scripts/run_agent.py` 内置的角色、安全边界、Workflow 固定输出合同与工作流补充指令。
- `rag/**/*.md` 中带非空 `chunk_id` 的检索片段，由 retrieval map 按工作流装配。
- 当前用户输入；启用结构化输出时同时装配对应 schema 合同。
- `counselor-agent-v0.1-system-prompt.md` 用于兼容离线评测和三个基础工作流 prompt；完整能力由运行时组装，文件名中的 `v0.1` 仅为兼容标识。

## 工程证据

来源追溯、安全边界、评测依据和关键产品决策保存在 [`docs/evidence/`](docs/evidence/README.md)。这些文件不进入运行时 prompt。
