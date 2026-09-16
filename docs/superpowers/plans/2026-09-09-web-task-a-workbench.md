# Web Task A Workbench Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将既有原生 Web Workbench 改造成聊天式咨询师主工作台，并交付可独立测试、默认开启的输入区智能续写交互。

**Architecture:** 保留 Python API 与现有浏览器原生 HTML/CSS/JS 栈。`completion.js` 负责暂停请求、中文 composition、过期响应和编辑撤销；`app.js` 负责会话、个案/模板/历史能力及消息流；Word 抽屉只由真实 `docx.download_url` 驱动，并通过可选文档模块适配器接线，不伪造尚未交付的编辑器能力。

**Tech Stack:** 原生 HTML、CSS、JavaScript、Node VM DOM 合同测试、现有 Python Web API；不迁移 React/Next.js，不新增模型供应商。

**Spec:** `docs/superpowers/specs/2026-07-28-web-agent-rehearsal-ui-design.md`（2026-09-03 补充优先），并受 `docs/web-product-authority.md` 与 `docs/product-editions-and-directory-contract.md` 约束。

## Global Constraints

- 使用当前 `16d476d` 独立 worktree；不修改主检出目录、切换 `main`、push、部署或自行合并。
- 仅修改 A 所有范围：`web-workbench/index.html`、`web-workbench/app.js`、`web-workbench/styles.css`、`scripts/test_web_workbench_frontend.mjs`，以及本任务新增的 `web-workbench/completion.js`、专属文档和测试辅助。
- 保留个案、模板、历史重开、下载和工作台备份等既有用户能力；普通界面不呈现内部路由、校验、Token、原始 JSON、文件路径或工程诊断。
- W1–W6 仍由 AUTO 每次选择一个工作流；不增加 W3+W5 自动串联，不引入短信、微信、邮箱验证、MFA 或授权采集。
- 续写默认开启，但没有服务合同时不调用不存在的端点、不显示假候选；通过注入 request 函数等待 C 合同接入。
- 测试只使用合成材料和临时运行环境；不读取或复制主工作区 `.env`、真实个案、上传文件或产物。

### Task 1: Add failing front-end contracts

**Files:**
- Modify: `scripts/test_web_workbench_frontend.mjs`
- Test: `web-workbench/completion.js` (loaded by the test before it exists)

**Interfaces:**
- Consumes: existing `index.html`/`app.js` source and a small fake event target.
- Produces: executable assertions for the new message/workbench DOM contract and `WorkbenchCompletion.createContinuationController` behavior.

- [x] **Step 1: Add assertions for the new visible shell and failure behavior.** Assert that the index has a message list, composer continuation toggle, retry control, document panel, no visible result tabs, and no visible raw JSON/diagnostic controls. Add a synthetic `updateRunResult` assertion that an assistant message is rendered and a failed run leaves the composer value unchanged.
- [x] **Step 2: Add completion-controller tests.** Cover default enabled state, pause-before-request, composition suppression until `compositionend`, stale response discard, Tab acceptance, Esc dismissal, and one-step undo.
- [x] **Step 3: Run `node scripts/test_web_workbench_frontend.mjs` and confirm it fails because the new module/DOM do not exist yet.** The baseline was recorded before implementation; the final contract now passes.

### Task 2: Implement the standalone continuation controller

**Files:**
- Create: `web-workbench/completion.js`
- Modify: `scripts/test_web_workbench_frontend.mjs` only for any harness helpers required by Task 1

**Interfaces:**
- Produces: `window.WorkbenchCompletion.createContinuationController({ input, ghost, status, enabled, request, delay, onChange })` with `accept()`, `dismiss()`, `undo()`, `setEnabled()`, `clear()`, and `destroy()` methods.
- Request contract: `request(value, { signal, requestId })` may return a string or `{ text }`; absent/throwing requests clear the candidate and report a lightweight unavailable state.

- [x] **Step 1: Implement the smallest timer and sequence state needed for the failing tests.**
- [x] **Step 2: Add compositionstart/compositionend, input, keydown, and toggle listeners; ignore Tab/Esc while composing and prevent stale responses from mutating the ghost text.
- [x] **Step 3: Store the pre-accept value and selection so one explicit undo or Ctrl/Cmd+Z restores the accepted candidate exactly.
- [x] **Step 4: Run the completion-focused test command and confirm all new continuation assertions pass.**

### Task 3: Replace the control-console markup with the product workbench shell

**Files:**
- Modify: `web-workbench/index.html`
- Modify: `web-workbench/styles.css`

**Interfaces:**
- Consumes: existing element IDs used by `app.js` for authentication, cases, templates, runs, uploads, exports and backups.
- Produces: semantic left case/history rail, central message stream/composer, and hidden-until-real-output document drawer; legacy result/telemetry nodes remain non-visible only where existing code/tests need them.

- [x] **Step 1: Move existing auth/intro overlays into the new shell without changing the login API.**
- [x] **Step 2: Add message stream, composer controls, continuation ghost layer/status, retry button, and document drawer markup with accessible labels.**
- [x] **Step 3: Re-home case, template, demo, history/reopen, upload/download and workspace controls into user-facing sections; remove result tabs and operational summary sidebar from the visible DOM.**
- [x] **Step 4: Add responsive CSS for a wide three-region workspace and a narrow overlay document drawer, with deliberate control typography and reduced-motion handling.**

### Task 4: Wire the existing API flow into messages, retry, continuation and Word visibility

**Files:**
- Modify: `web-workbench/app.js`
- Modify: `web-workbench/index.html`
- Modify: `web-workbench/styles.css`

**Interfaces:**
- Consumes: `/api/run`, `/api/runs`, `/api/cases`, `/api/upload`, `/api/draft-template`, `/api/fill-template`, `/api/inspect-template`, `/api/workspace` and current response payloads.
- Produces: user/assistant conversation rendering, friendly loading/error states, retained input and retry, history reopen, optional `WorkbenchContinuationRequest` adapter, and one-time Word drawer auto-open that respects manual close.

- [x] **Step 1: Add conversation state and rendering helpers; keep diagnostic payload rendering in hidden compatibility nodes only.**
- [x] **Step 2: Update `runAgent` to append the user message, show lightweight waiting, preserve the input on failure, expose retry, and render assistant output on success without leaking provider/route/check data.**
- [x] **Step 3: Update saved-run reopening and template actions to render product messages while preserving existing downloads and case refreshes.**
- [x] **Step 4: Add Word drawer state: show only when a real artifact path/download URL is present, auto-open once per run, close manually without reopening on locale or unrelated renders, and show a clear pending-module notice when B’s editor adapter is absent.**
- [x] **Step 5: Instantiate `WorkbenchCompletion` against the composer; default on, allow off, and only use an injected C-service request function when present.**
- [x] **Step 6: Run the frontend test command and fix regressions without deleting existing assertions.**

### Task 5: Browser validation and handoff

**Files:**
- Create: `docs/handoffs/web-task-A.md`
- Modify: `scripts/test_web_workbench_frontend.mjs` only for final reliable harness adjustments

**Interfaces:**
- Consumes: local server on an isolated temporary data root and synthetic browser inputs.
- Produces: exact test commands/results, screenshots or browser evidence, known unconnected B/C dependencies, and the commit hash for the coordinator.

- [x] **Step 1: Start the existing web server with a temporary synthetic data directory and no real model calls.**
- [x] **Step 2: Use the available browser/UI automation path to verify page identity, non-blank product shell, no framework/console errors, user message -> waiting -> failure/retry behavior, and the no-Word hidden drawer state.**
- [x] **Step 3: Exercise desktop and narrow viewport layout; record any intentional limitation where B/C contracts are not yet connected.** Desktop was verified; the current browser control surface did not expose viewport resizing, so narrow-layout validation is represented by the responsive CSS and frontend contract checks.
- [x] **Step 4: Run frontend tests, `git diff --check`, and the required Python regression command as feasible in this worktree; write the handoff with precise outputs.**
- [x] **Step 5: Commit only this task’s files and report the commit and unresolved dependencies to the coordination task.**
