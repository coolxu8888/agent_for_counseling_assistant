# Web task E 交接（2026-09-09）

## 交付范围

本任务只做本地基线核查、独立合成验收和中国大陆部署/恢复准备；没有部署、购买资源、修改业务入口、修改共享测试、调用真实 DeepSeek 或更新 `workflow-completion.json`。

当前 worktree 为应用管理的独立 detached worktree，起点是干净的 `16d476d186de1d0ce55e7232f00e6ddc08cc79e1`，已包含分工要求的 `d37e0ab`，没有执行 merge。

## 文件与提交

- `scripts/test_web_release_acceptance.py`：独立门禁脚本。每次把服务 SQLite、上传、运行和日志根目录重定向到临时目录；`--mode baseline` 检查既有切片，`--mode release --json` 将新功能未接通和目标环境未验明确输出为 `MISSING/UNVERIFIED`，非零退出。
- `docs/web-release-readiness-2026-09-09.md`：权威验收场景矩阵、实测证据、依赖缺口，以及大陆服务器/HTTPS/受控账号/监测/一致性备份/独立恢复/回滚清单。
- 本交接文件：协调任务接入说明和未完成依赖。

实现与报告提交：`02f59b5`（`docs: add web release readiness acceptance gate`）。本交接元数据随后单独提交；两次提交都只包含上述 E 自有文件，不包含临时数据、上传物、运行目录或密钥。

## 实测命令与结果

环境：`PYTHONPATH=scripts`、`NO_PROXY=127.0.0.1,localhost,::1`、`DEEPSEEK_API_KEY=''`；均在本 worktree 执行。

1. `python -m unittest discover -s scripts -p 'test_*.py'`（Codex Python runtime）：`517` 项，`125.020s`，`OK`。
2. `node scripts/test_web_workbench_frontend.mjs`：`web-workbench frontend DOM contract: PASS`。
3. `python scripts/workflow_completion.py --check`：退出 `0`；未改动统一完成矩阵，hosted 仍为待重验/过期。
4. `python -m unittest scripts.test_web_release_acceptance -v`：`2` 项，`OK`。
5. `python scripts/test_web_release_acceptance.py --mode baseline`：退出 `1`，`PASS=3, FAIL=1`。失败是实测的桌面 `/api/run` 和 `/api/upload` 接受外账号 `case_id`（均返回 `200`），不是跳过测试。
6. `python scripts/test_web_release_acceptance.py --mode release --json`：`$LASTEXITCODE=2`，`PASS=3, FAIL=1, MISSING=5, UNVERIFIED=2`。
7. `git diff --check`：退出 `0`。

脚本中的模型、账号、个案、上传和文件均为合成数据；超时测试的 `synthetic provider timeout` 只用于验证脱敏，不是真实供应商错误。

## 协调任务接入顺序

- 先请 C 修复并补测试：桌面 `/api/run`、`/api/upload` 在绑定 `case_id` 前必须由服务端确认当前用户拥有该个案；同一边界要覆盖文档读写、历史、导出和下载。修复后重新运行 `--mode baseline`，期望 `FAIL=0`。
- B 交付 `docs/contracts/web-document-contract-2026-09-09.md`、`web-workbench/document-editor.js`、`scripts/workbench_documents.py` 及其测试后，A/C 完成 HTTP/前端接线；E 再把文档保存、revision 冲突、重生成覆盖确认、下载和历史恢复走一遍。
- A 交付聊天式工作台和续写模块后，E 重新验证材料保留/重试、中文 `compositionstart/compositionend`、Tab/Esc、取消/过期响应和无诊断 UI；当前静态页面仍有 `jsonPane`、`checksPane`、`dryRunToggle`。
- C 的 usage 标准化、单一个案脱敏 JSON/CSV 导出和受控账号生命周期完成后，再消除脚本对应 `MISSING`；普通用户响应不得带诊断数据。
- A/B/C 合并结果稳定后，协调任务安排一次真实 DeepSeek 合成材料冒烟和浏览器验收；本任务本轮没有重复付费调用。
- 目标云资源、域名、HTTPS 证书、模型数据处理区域和监测端点确定并获准后，按报告中的生产备份/独立空目录恢复清单执行；在此之前保留 `UNVERIFIED`，不改 Render 证据。

## 已知风险

当前已有基线的跨账号绑定缺口是发布阻断项。Render 单服务配置、工作区本地 SQLite/文件和现有 hosted smoke 不证明中国大陆生产持久性或恢复能力。报告明确区分“文件/SQLite 存储位置”和“服务调用 DeepSeek 的模型处理数据流”，没有新增法律或条款结论。

## 2026-09-10 验收准备补充

- 新增 `--mode integration`：未来在协调任务的 A/B/C 集成 worktree 运行，只纳入 `baseline + new`，不因尚未选择大陆目标环境而混淆本地集成结果。
- `AcceptanceResult.evidence_type` 区分 `behavior`、`static-readiness` 和 `target-evidence`；静态准备度被代码禁止产生 `PASS`。
- 报告已列出 A 真实浏览器、B 文档编辑/保存/下载/历史、C HTTP/账号/隔离/usage/续写/备份恢复必须增加或替换的行为探针。现有 Node `vm`/DOM stub 和源码字符串只保留为快速回归，不能作为浏览器完成证据。
- 本补充只运行 E 的 4 个纯工具单元测试和语法/差异检查；没有重复 517 项全量基线、没有运行尚不存在的集成版本、没有真实模型调用或部署。

## 2026-09-10 后端行为探针补充

- 新增 `new-document-service` 行为项，与仍为 `static-readiness` 的 `new-document-editor` 分开：后端可独立验证初始化、真实 DOCX、并发 CAS、确认重生成、历史、备份恢复、删除和跨账号 404；这不代表浏览器编辑器、IME、视觉或无障碍已经通过。
- `new-controlled-accounts` 改为真实 cookie HTTP 流程，覆盖邀请失败后重试、成功后一次性消费、恢复 token 一次性消费、旧密码和旧 session 失效、非管理员 403。
- `new-usage-operator-export` 改为真实 HTTP 摘要及 JSON/CSV 导出，覆盖两套 usage 别名、异常值保持 null、admin 只能读取自己拥有的 case、严格字段白名单和敏感值/路径脱敏。
- 缺少模块或 handler 时仍返回 `static-readiness/MISSING`；只有实际请求、文件副作用及下载内容断言全部成立才返回 `behavior/PASS`。供应商数据为合成 metadata，不调用真实模型；文档保存和 DOCX 渲染不 mock B 模块。
