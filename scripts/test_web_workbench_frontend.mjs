import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

class ElementStub {
  constructor(tagName = "div", { hidden = false } = {}) {
    this.tagName = tagName.toUpperCase();
    this.children = [];
    this.textContent = "";
    this._innerHTML = "";
    this.className = "";
    this.hidden = hidden;
    this.value = "";
    this.checked = false;
    this.disabled = false;
    this.dataset = {};
    this.style = {};
    this.attributes = new Map();
    this.listeners = new Map();
    this.selectionStart = 0;
    this.selectionEnd = 0;
    this.classList = {
      contains: (name) => this.className.split(/\s+/).includes(name),
      toggle: (name, force) => {
        const names = new Set(this.className.split(/\s+/).filter(Boolean));
        const next = force === undefined ? !names.has(name) : Boolean(force);
        if (next) names.add(name);
        else names.delete(name);
        this.className = [...names].join(" ");
      },
      add: (name) => this.classList.toggle(name, true),
      remove: (name) => this.classList.toggle(name, false),
    };
  }

  append(...children) {
    this.children.push(...children);
  }

  appendChild(child) {
    this.children.push(child);
    return child;
  }

  removeChild(child) {
    this.children = this.children.filter((item) => item !== child);
  }

  addEventListener(type, listener) {
    const listeners = this.listeners.get(type) || [];
    listeners.push(listener);
    this.listeners.set(type, listeners);
  }

  removeEventListener(type, listener) {
    this.listeners.set(type, (this.listeners.get(type) || []).filter((item) => item !== listener));
  }

  dispatchEvent(event) {
    const next = event || {};
    next.target = next.target || this;
    (this.listeners.get(next.type) || []).forEach((listener) => listener(next));
    return true;
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }

  getAttribute(name) {
    return this.attributes.get(name) || null;
  }

  setSelectionRange(start, end) {
    this.selectionStart = start;
    this.selectionEnd = end;
  }

  focus() {}

  insertAdjacentElement(_position, element) {
    this.parentNode?.appendChild(element);
    return element;
  }

  closest() {
    return null;
  }

  get firstChild() {
    return this.children[0] || null;
  }

  get options() {
    return this.tagName === "SELECT" ? this.children : undefined;
  }

  set innerHTML(value) {
    this._innerHTML = value;
    this.children = [];
    if (this.tagName === "SELECT") this.value = "";
  }

  get innerHTML() {
    return this._innerHTML;
  }
}

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const appPath = path.resolve(scriptDir, "../web-workbench/app.js");
const source = fs.readFileSync(appPath, "utf8");
const bootstrapStart = source.indexOf('// Browser bootstrap');
assert.ok(bootstrapStart > 0, "frontend function definitions must load before browser bootstrap");

const elements = new Map();
elements.set("docxDownloadAction", new ElementStub("div", { hidden: true }));
elements.set("messageList", new ElementStub("section"));
elements.set("inputText", new ElementStub("textarea"));
elements.set("retryRunButton", new ElementStub("button", { hidden: true }));
elements.set("documentPanel", new ElementStub("aside", { hidden: true }));
elements.set("workspace", new ElementStub("section"));
elements.set("globalLocaleSwitch", new ElementStub("div"));
elements.set("workspaceLocaleSwitch", new ElementStub("div"));
elements.set("caseSelect", new ElementStub("select"));
const getElement = (id) => {
  if (!elements.has(id)) elements.set(id, new ElementStub());
  return elements.get(id);
};
const documentStub = {
  documentElement: { lang: "" },
  body: new ElementStub("body"),
  getElementById: getElement,
  createElement: (tagName) => new ElementStub(tagName),
  querySelectorAll: () => [],
  querySelector: (selector) => selector === ".workspace" ? getElement("workspace") : null,
  addEventListener: () => {},
};
const localStorageState = new Map();
const context = vm.createContext({
  console,
  document: documentStub,
  window: { location: { search: "" }, addEventListener: () => {} },
  localStorage: {
    setItem: (key, value) => localStorageState.set(String(key), String(value)),
    getItem: (key) => localStorageState.get(String(key)) || null,
    removeItem: (key) => localStorageState.delete(String(key)),
  },
});
vm.runInContext(source.slice(0, bootstrapStart), context, { filename: appPath });

const indexSource = fs.readFileSync(path.resolve(scriptDir, "../web-workbench/index.html"), "utf8");
assert.match(indexSource, /id="messageList"/, "the workbench must render a conversation message list");
assert.match(indexSource, /id="completionEnabled"/, "the composer must expose the continuation toggle");
assert.match(indexSource, /id="retryRunButton"/, "failed runs must expose an explicit retry action");
assert.match(indexSource, /id="documentPanel"/, "the workbench must include a hidden document drawer");
assert.match(indexSource, /id="workspaceLocaleSwitch"/, "the authenticated workspace must keep language controls in the topbar");
assert.match(indexSource, /href="\/document-editor\.css"/, "the document editor stylesheet must load in the product shell");
assert.match(indexSource, /src="\/document-editor\.js"/, "the document editor module must load before the app bootstrap");
assert.doesNotMatch(indexSource, /class="result-tabs"/, "engineering result tabs must not be visible in the product shell");
assert.doesNotMatch(indexSource, /data-tab="json"/, "raw JSON must not be exposed as a product tab");
assert.match(source, /\$\("runButton"\)\.addEventListener\("click", \(\) => runAgent\(\)\)/, "the run click handler must not pass the click event as a request override");
assert.match(source, /fetch\("\/api\/continue"/, "continuation must use the authenticated Web service endpoint");
assert.match(source, /\/api\/documents\?run_id=/, "the Word drawer must load canonical current-document state");
assert.doesNotMatch(source, /action:\s*"detail",\s*\n\s*run_dir:/, "saved-run detail requests must prefer opaque run ids");
assert.doesNotMatch(indexSource, /id="legacyUiState"|id="jsonPane"|id="checksPane"|id="markdownPane"|id="dryRunToggle"|id="structuredToggle"/, "engineering-only hidden compatibility state must be removed");
assert.doesNotMatch(indexSource, /id="deploymentReadinessSummary"|id="workspaceGovernanceSummary"|id="accountSummary"/, "ordinary users must not see deployment, account, or storage diagnostic summaries");
assert.doesNotMatch(source, /jsonPane|checksPane|markdownPane|dryRunToggle|structuredToggle|run_dir/, "the product client must not depend on hidden diagnostic panes or filesystem run paths");
assert.doesNotMatch(source, /setWorkspaceNotice\(error\.message\)|setTemplateStatus\(error\.message\)|loginMessage"\)\.textContent = error\.message/, "unknown service errors must not be copied into ordinary-user UI");

const requestDefaults = vm.runInContext('currentRunRequest("材料")', context);
assert.equal(requestDefaults.structured, true, "structured output is a product contract, not a hidden toggle");
assert.equal(requestDefaults.dry_run, false, "the product client must not expose dry-run mode");
assert.equal(JSON.stringify(vm.runInContext('runLocatorPayload("agent-runs/run-legacy")', context)), "{}", "filesystem run paths must never be sent to the product API");
context.__unsafePathError = new Error(String.raw`C:\\private\\run\\traceback`);
assert.equal(
  vm.runInContext('safeErrorMessage(__unsafePathError, "安全备用提示")', context),
  "安全备用提示",
  "unknown errors containing absolute paths must map to a safe fallback",
);

vm.runInContext('setDocumentPanelVisibility(true)', context);
assert.equal(getElement("documentPanel").hidden, false, "opening the document drawer must reveal it");
assert.equal(documentStub.body.classList.contains("document-modal-open"), true, "the narrow document drawer must lock background scrolling");
vm.runInContext('setDocumentPanelVisibility(false)', context);
assert.equal(documentStub.body.classList.contains("document-modal-open"), false, "closing the document drawer must restore background scrolling");
vm.runInContext('showLogin();', context);
assert.equal(getElement("globalLocaleSwitch").hidden, false, "pre-auth users must keep the language switch available");
assert.equal(getElement("workspaceLocaleSwitch").hidden, true, "workspace language controls stay hidden behind the login surface");
vm.runInContext('hideLogin();', context);
assert.equal(getElement("globalLocaleSwitch").hidden, true, "the floating language switch must leave the authenticated viewport");
assert.equal(getElement("workspaceLocaleSwitch").hidden, false, "authenticated users must get a stable topbar language switch");
context.__customReadiness = { checks: [{ id: "operator_auth", status: "pass" }] };
vm.runInContext('renderDeploymentReadiness(__customReadiness);', context);
assert.equal(getElement("loginCredentialHint").hidden, true, "formal operator credentials must not show demo passwords");
context.__demoReadiness = { checks: [{ id: "operator_auth", status: "fail" }] };
vm.runInContext('renderDeploymentReadiness(__demoReadiness);', context);
assert.equal(getElement("loginCredentialHint").hidden, false, "demo credentials may be shown only for the demo operator configuration");
vm.runInContext('state.user = { username: "controlled" }; showIntro(); completeIntro();', context);
assert.equal(getElement("introOverlay").classList.contains("hidden"), true, "continuing past the intro must hide it");
assert.equal(getElement("loginOverlay").classList.contains("hidden"), true, "an already authenticated session must not reopen login after intro completion");

let continuationCall = null;
context.fetch = async (url, options) => {
  const request = JSON.parse(options.body);
  continuationCall = { url, options, request };
  return {
    ok: true,
    status: 200,
    json: async () => ({ status: "success", request_id: request.request_id, completion: "继续核实风险变化" }),
  };
};
getElement("caseSelect").value = "12";
const serviceContinuation = await vm.runInContext('requestContinuation("已输入材料", { requestId: 7 })', context);
assert.equal(serviceContinuation.text, "继续核实风险变化");
assert.equal(continuationCall.url, "/api/continue");
assert.equal(continuationCall.request.prefix, "已输入材料");
assert.equal(continuationCall.request.context, "");
assert.equal(continuationCall.request.enabled, true);
assert.equal(continuationCall.request.case_id, 12);
assert.match(continuationCall.request.request_id, /^wb-/);
getElement("caseSelect").value = "";

assert.equal(
  JSON.stringify(vm.runInContext('runLocatorPayload("run-opaque-1")', context)),
  JSON.stringify({ run_id: "run-opaque-1" }),
  "new workbench requests must address runs by opaque run id",
);
assert.equal(
  vm.runInContext('createDownloadLink("/api/runs/run-opaque-1/artifacts/docx", "下载 Word").href', context),
  "/api/runs/run-opaque-1/artifacts/docx",
  "opaque artifact endpoints must remain direct authenticated URLs",
);

const payload = {
  status: "success",
  workflow: "W1",
  detected_workflow: "W1",
  workflow_mode: "intake_prep",
  workflow_mode_label: "Initial interview prep",
  workflow_mode_notice: "Using the pre-interview intake guide mode.",
  run_dir: "agent-runs/run-1",
  clean_output: "结构化首访提纲",
  structured_output: { workflow: "W1" },
  docx: {
    status: "PASS",
    path: "agent-runs/run-1/output.docx",
    filename: "output.docx",
    download_url: "/files/agent-runs%2Frun-1%2Foutput.docx",
  },
};

getElement("inputText").value = "保留这段材料";
context.showRunError("模型暂时不可用");
assert.equal(getElement("inputText").value, "保留这段材料", "a failed run must preserve the submitted material");
vm.runInContext('state.lastRequest = { input: "保留这段材料" }; showRunError("synthetic failure");', context);
assert.equal(getElement("retryRunButton").hidden, false, "a failed run with a request must expose retry");

context.__payload = payload;
vm.runInContext('applyLocale("zh-CN"); updateRunResult(__payload);', context);

assert.ok(
  getElement("messageList").children.some((item) => /结构化首访提纲/.test(item.dataset?.message || "")),
  "successful runs must render assistant output as a conversation message",
);

const docxBox = getElement("docxDownloadAction");
assert.equal(docxBox.hidden, false, "Word result actions must live in a visible region");
assert.equal(docxBox.children.length, 1, "successful Word output must render one visible download anchor");
const anchor = docxBox.children[0];
assert.equal(anchor.tagName, "A");
assert.equal(anchor.hidden, false);
assert.equal(anchor.href, payload.docx.download_url);
assert.match(anchor.textContent, /下载可编辑 Word 文档/);
assert.match(anchor.textContent, /output\.docx/);

context.__exportPayload = {
  download_url: "/api/cases/12/export",
  manifest: { artifacts: { run_count: 1, upload_count: 2, audit_log_count: 3 } },
};
vm.runInContext("renderCaseExportSummary(__exportPayload);", context);
assert.equal(getElement("caseExportSummary").children.at(-1).href, context.__exportPayload.download_url, "case exports must use the server-provided download URL");
context.__backupPayload = {
  download_url: "/api/workspace/backup/download",
  manifest: { counts: { cases: 1, uploads: 2, runs: 3 } },
};
vm.runInContext("renderWorkspaceBackupSummary(__backupPayload);", context);
assert.equal(getElement("workspaceBackupSummary").children.at(-1).href, context.__backupPayload.download_url, "workspace backups must use the server-provided download URL");

const w2Payload = {
  status: "success",
  workflow: "W2",
  detected_workflow: "W2",
  run_dir: "agent-runs/run-2",
  clean_output: "已生成个案背景整理。",
  structured_output: { workflow: "W2", document_type: "case_summary" },
  docx: {
    status: "PASS",
    path: "agent-runs/run-2/output.docx",
    filename: "output.docx",
    download_url: "/files/agent-runs%2Frun-2%2Foutput.docx",
  },
};

context.__payload = w2Payload;
vm.runInContext('applyLocale("zh-CN"); updateRunResult(__payload);', context);

assert.equal(docxBox.hidden, false, "W2 Word output must render in the visible action region");
assert.equal(docxBox.children.length, 1, "W2 successful Word output must render one visible download anchor");
assert.equal(docxBox.children[0].href, w2Payload.docx.download_url);
assert.match(docxBox.children[0].textContent, /Word/);

const w3Payload = {
  status: "success",
  workflow: "W3",
  detected_workflow: "W3",
  run_dir: "agent-runs/run-3",
  clean_output: "已生成本次咨询记录。",
  structured_output: {
    workflow: "W3",
    document_type: "session_note",
    record_format: "SOAP",
  },
  w3_record_brief: {
    record_format: "SOAP",
    behavior_highlight: "来访者报告惊恐较上周下降。",
    intervention_highlight: "咨询师回顾了 grounding 练习。",
    risk_highlight: "否认当前自杀计划或意图。",
    next_focus: "下次继续回顾风险变化和支持资源。",
  },
  docx: {
    status: "PASS",
    path: "agent-runs/run-3/output.docx",
    filename: "output.docx",
    download_url: "/files/agent-runs%2Frun-3%2Foutput.docx",
  },
};

context.__payload = w3Payload;
vm.runInContext('applyLocale("zh-CN"); updateRunResult(__payload);', context);

assert.equal(docxBox.hidden, false, "W3 Word output must render in the visible action region");
assert.equal(docxBox.children.length, 1, "W3 successful Word output must render one visible download anchor");
assert.equal(docxBox.children[0].href, w3Payload.docx.download_url);
assert.match(docxBox.children[0].textContent, /Word/);

const w4Payload = {
  status: "success",
  workflow: "W4",
  detected_workflow: "W4",
  run_dir: "agent-runs/run-4",
  clean_output: "已生成个案概念化草稿。",
  structured_output: {
    workflow: "W4",
    document_type: "case_conceptualization",
    selected_framework: "CBT",
  },
  docx: {
    status: "PASS",
    path: "agent-runs/run-4/output.docx",
    filename: "output.docx",
    download_url: "/files/agent-runs%2Frun-4%2Foutput.docx",
  },
};

context.__payload = w4Payload;
vm.runInContext('applyLocale("zh-CN"); updateRunResult(__payload);', context);

assert.equal(docxBox.hidden, false, "W4 Word output must render in the visible action region");
assert.equal(docxBox.children.length, 1, "W4 successful Word output must render one visible download anchor");
assert.equal(docxBox.children[0].href, w4Payload.docx.download_url);
assert.match(docxBox.children[0].textContent, /Word/);

const w5Payload = {
  status: "success",
  workflow: "W5",
  detected_workflow: "W5",
  run_dir: "agent-runs/run-5",
  clean_output: "已生成下次会谈计划。",
  structured_output: {
    workflow: "W5",
    document_type: "next_session_plan",
    selected_framework: "CBT",
  },
  docx: {
    status: "PASS",
    path: "agent-runs/run-5/output.docx",
    filename: "output.docx",
    download_url: "/files/agent-runs%2Frun-5%2Foutput.docx",
  },
};

context.__payload = w5Payload;
vm.runInContext('applyLocale("zh-CN"); updateRunResult(__payload);', context);

assert.equal(docxBox.hidden, false, "W5 Word output must render in the visible action region");
assert.equal(docxBox.children.length, 1, "W5 successful Word output must render one visible download anchor");
assert.equal(docxBox.children[0].href, w5Payload.docx.download_url);
assert.match(docxBox.children[0].textContent, /Word/);

const w6Payload = {
  status: "success",
  workflow: "W6",
  detected_workflow: "W6",
  run_dir: "agent-runs/run-6",
  clean_output: "\u5df2\u751f\u6210\u54a8\u8be2\u8def\u7ebf\u56fe\u3002",
  structured_output: {
    workflow: "W6",
    document_type: "counseling_roadmap",
    selected_framework: "INTEGRATIVE",
  },
  docx: {
    status: "PASS",
    path: "agent-runs/run-6/output.docx",
    filename: "output.docx",
    download_url: "/files/agent-runs%2Frun-6%2Foutput.docx",
  },
};

context.__payload = w6Payload;
vm.runInContext('applyLocale("zh-CN"); updateRunResult(__payload);', context);

assert.equal(docxBox.hidden, false, "W6 Word output must render in the visible action region");
assert.equal(docxBox.children.length, 1, "W6 successful Word output must render one visible download anchor");
assert.equal(docxBox.children[0].href, w6Payload.docx.download_url);
assert.match(docxBox.children[0].textContent, /Word/);

const opaqueRunPayload = {
  status: "success",
  workflow: "W3",
  detected_workflow: "W3",
  run_id: "run-product-safe",
  clean_output: "只包含产品字段的历史结果。",
  structured_output: { workflow: "W3" },
  docx: {
    status: "PASS",
    filename: "output.docx",
    download_url: "/api/runs/run-product-safe/artifacts/docx",
  },
};
context.__payload = opaqueRunPayload;
vm.runInContext("updateRunResult(__payload);", context);
assert.equal(vm.runInContext("state.runId", context), "run-product-safe");
assert.equal(docxBox.children[0].href, opaqueRunPayload.docx.download_url);

const savedRunRequests = [];
let resolveFirstSavedRun;
let resolveSecondSavedRun;
context.fetch = (_url, options) => {
  const request = JSON.parse(options.body);
  savedRunRequests.push(request);
  return new Promise((resolve) => {
    if (request.run_id === "saved-one") resolveFirstSavedRun = resolve;
    else resolveSecondSavedRun = resolve;
  });
};
const firstSavedRunPromise = vm.runInContext('openSavedRun("saved-one")', context);
const secondSavedRunPromise = vm.runInContext('openSavedRun("saved-two")', context);
resolveSecondSavedRun({
  ok: true,
  status: 200,
  json: async () => ({ status: "success", run_id: "saved-two", workflow: "W2", clean_output: "new saved output" }),
});
await secondSavedRunPromise;
resolveFirstSavedRun({
  ok: true,
  status: 200,
  json: async () => ({ status: "success", run_id: "saved-one", workflow: "W1", clean_output: "stale saved output" }),
});
await firstSavedRunPromise;
assert.equal(vm.runInContext("state.runId", context), "saved-two", "a stale history response must not replace the newer run");
assert.deepEqual(
  savedRunRequests.map(({ action, run_id, run_dir }) => ({ action, run_id, run_dir })),
  [
    { action: "detail", run_id: "saved-one", run_dir: undefined },
    { action: "detail", run_id: "saved-two", run_dir: undefined },
  ],
  "history requests must use opaque run ids without local paths",
);

const mountedDocuments = [];
let mountedDocumentOptions = null;
let resolveFirstDocument;
let resolveSecondDocument;
context.window.WorkbenchDocumentEditor = {
  mountDocumentEditor(_container, options) {
    mountedDocumentOptions = options;
    mountedDocuments.push(options.document.document_id);
    return { destroy() {}, save() {}, regenerate() {}, setDocument() {} };
  },
};
context.fetch = (url) => new Promise((resolve) => {
  if (String(url).includes("run-one")) resolveFirstDocument = resolve;
  else resolveSecondDocument = resolve;
});
context.__firstDocumentRun = {
  run_id: "run-one",
  run_dir: "agent-runs/run-one",
  docx: { path: "agent-runs/run-one/output.docx", filename: "one.docx", download_url: "/files/one.docx" },
};
context.__secondDocumentRun = {
  run_id: "run-two",
  run_dir: "agent-runs/run-two",
  docx: { path: "agent-runs/run-two/output.docx", filename: "two.docx", download_url: "/files/two.docx" },
};
vm.runInContext("renderWordDownloadAction(__firstDocumentRun); renderWordDownloadAction(__secondDocumentRun);", context);
const documentFixture = (documentId) => ({
  schema: "web-workbench-document/v1",
  document_id: documentId,
  revision: 1,
  updated_at: "2026-09-09T00:00:00+00:00",
  template_ref: null,
  blocks: [{ type: "paragraph", runs: [{ text: documentId, marks: [] }] }],
  download_url: `/api/documents/download?run_id=${documentId}`,
});
resolveSecondDocument({
  ok: true,
  status: 200,
  json: async () => ({ status: "success", document: documentFixture("run-two") }),
});
await new Promise((resolve) => setTimeout(resolve, 0));
resolveFirstDocument({
  ok: true,
  status: 200,
  json: async () => ({ status: "success", document: documentFixture("run-one") }),
});
await new Promise((resolve) => setTimeout(resolve, 0));
assert.deepEqual(mountedDocuments, ["run-two"], "a stale document response must not replace the newer run drawer");

let documentSaveRequest = null;
context.fetch = async (url, options) => {
  documentSaveRequest = { url, request: JSON.parse(options.body) };
  return {
    ok: true,
    status: 200,
    json: async () => ({ status: "success", document: documentFixture("run-two") }),
  };
};
assert.equal(typeof mountedDocumentOptions?.onSave, "function", "the document host must expose the save transport");
await mountedDocumentOptions.onSave({ document: documentFixture("run-two"), expectedRevision: 1 });
assert.equal(documentSaveRequest.url, "/api/documents");
assert.equal(documentSaveRequest.request.revision, 1, "document save must preserve the CAS revision field");
assert.equal(documentSaveRequest.request.expected_revision, 1, "document save must send expectedRevision as a top-level CAS precondition");

const runErrorInput = getElement("inputText");
runErrorInput.value = "新运行材料";
getElement("caseSelect").value = "";
context.__runErrorResponse = null;
context.fetch = () => new Promise((resolve) => {
  context.__runErrorResponse = resolve;
});
vm.runInContext(`
  state.lastRunData = { status: "success", run_id: "old-run", docx: { download_url: "/old.docx" } };
  state.runId = "old-run";
  state.structuredOutput = { workflow: "W3" };
  state.pendingRun = false;
  state.documentArtifactKey = "old-run|/old.docx";
  state.documentRunId = "old-run";
  state.documentDownloadUrl = "/old.docx";
  state.lastRequest = null;
  state.conversation = [];
`, context);
const pendingRunPromise = vm.runInContext("runAgent()", context);
await new Promise((resolve) => setTimeout(resolve, 0));
assert.equal(vm.runInContext("state.lastRunData", context), null, "a new run must isolate the previous result while pending");
assert.equal(vm.runInContext("state.runId", context), null, "a new run must clear the previous run id while pending");
assert.equal(vm.runInContext("state.structuredOutput", context), null, "a new run must clear the previous structured output while pending");
assert.equal(getElement("docxDownloadAction").hidden, true, "a new run must hide the previous Word artifact while pending");
vm.runInContext('applyLocale("en")', context);
assert.equal(getElement("docxDownloadAction").hidden, true, "locale refresh must not reopen a previous Word artifact");
context.__runErrorResponse({
  ok: true,
  status: 200,
  json: async () => ({ status: "error", code: "run_failed", message: String.raw`C:\\private\\trace\\secret` }),
});
await pendingRunPromise;
assert.equal(vm.runInContext("state.pendingRun", context), false, "a 200/error response must leave generation idle");
assert.equal(vm.runInContext("state.lastRunData", context), null, "a 200/error response must not become a successful run result");
assert.equal(vm.runInContext("state.runId", context), null, "a 200/error response must not restore an old run id");
assert.equal(vm.runInContext("state.structuredOutput", context), null, "a 200/error response must not restore old structured output");
assert.equal(getElement("retryRunButton").hidden, false, "a 200/error response must expose retry");
assert.equal(getElement("docxDownloadAction").hidden, true, "a 200/error response must not expose an old Word artifact");
assert.equal(getElement("inputText").value, "新运行材料", "a 200/error response must preserve the submitted material");
assert.equal(getElement("runErrorNotice").textContent, "这次生成没有完成。请检查材料后重试，已输入的内容仍保留在输入区。", "run failures must use a stable safe message");

console.log("web-workbench frontend DOM contract: PASS");

class EventTargetStub {
  constructor() {
    this.listeners = new Map();
    this.value = "";
    this.checked = true;
    this.selectionStart = 0;
    this.selectionEnd = 0;
  }

  addEventListener(type, listener) {
    const listeners = this.listeners.get(type) || [];
    listeners.push(listener);
    this.listeners.set(type, listeners);
  }

  removeEventListener(type, listener) {
    this.listeners.set(type, (this.listeners.get(type) || []).filter((item) => item !== listener));
  }

  dispatch(type, extra = {}) {
    const event = {
      type,
      target: this,
      preventDefault() {
        this.defaultPrevented = true;
      },
      ...extra,
    };
    (this.listeners.get(type) || []).forEach((listener) => listener(event));
    return event;
  }

  setSelectionRange(start, end) {
    this.selectionStart = start;
    this.selectionEnd = end;
  }

  focus() {}
}

const completionPath = path.resolve(scriptDir, "../web-workbench/completion.js");
const completionSource = fs.readFileSync(completionPath, "utf8");
const completionContext = vm.createContext({
  console,
  Promise,
  AbortController,
  setTimeout,
  clearTimeout,
  window: {},
});
vm.runInContext(completionSource, completionContext, { filename: completionPath });
const createContinuationController = completionContext.window.WorkbenchCompletion?.createContinuationController;
assert.equal(typeof createContinuationController, "function", "continuation module must expose a controller factory");

const completionInput = new EventTargetStub();
const completionGhost = new EventTargetStub();
const completionStatus = new EventTargetStub();
let requestCount = 0;
const continuation = createContinuationController({
  input: completionInput,
  ghost: completionGhost,
  status: completionStatus,
  delay: 0,
  request: async () => {
    requestCount += 1;
    return { text: "候选" };
  },
});
assert.equal(completionInput.checked, true, "continuation is enabled by default");
completionInput.value = "材料";
completionInput.dispatch("input");
await new Promise((resolve) => setTimeout(resolve, 0));
assert.equal(requestCount, 1, "continuation waits for a pause before requesting");
assert.equal(completionGhost.textContent, "候选", "resolved continuation is rendered as ghost text");

continuation.clear();
requestCount = 0;
completionInput.dispatch("compositionstart");
completionInput.value = "中文组合";
completionInput.dispatch("input");
await new Promise((resolve) => setTimeout(resolve, 0));
assert.equal(requestCount, 0, "composition input must not request continuation");
completionInput.dispatch("compositionend");
await new Promise((resolve) => setTimeout(resolve, 0));
assert.equal(requestCount, 1, "compositionend resumes the pause timer");

let resolveFirst;
let resolveSecond;
const staleInput = new EventTargetStub();
const staleGhost = new EventTargetStub();
const staleStatus = new EventTargetStub();
const stale = createContinuationController({
  input: staleInput,
  ghost: staleGhost,
  status: staleStatus,
  delay: 0,
  request: (value) => new Promise((resolve) => {
    if (value === "first") resolveFirst = resolve;
    else resolveSecond = resolve;
  }),
});
staleInput.value = "first";
staleInput.dispatch("input");
await new Promise((resolve) => setTimeout(resolve, 0));
staleInput.value = "second";
staleInput.dispatch("input");
await new Promise((resolve) => setTimeout(resolve, 0));
resolveSecond({ text: "new" });
await new Promise((resolve) => setTimeout(resolve, 0));
resolveFirst({ text: "old" });
await new Promise((resolve) => setTimeout(resolve, 0));
assert.equal(staleGhost.textContent, "new", "stale continuation responses must be discarded");

const acceptInput = new EventTargetStub();
const acceptGhost = new EventTargetStub();
const acceptStatus = new EventTargetStub();
const accept = createContinuationController({
  input: acceptInput,
  ghost: acceptGhost,
  status: acceptStatus,
  delay: 0,
  request: async () => "续写",
});
acceptInput.value = "已有";
acceptInput.selectionStart = 2;
acceptInput.selectionEnd = 2;
acceptInput.dispatch("input");
await new Promise((resolve) => setTimeout(resolve, 0));
const tabEvent = acceptInput.dispatch("keydown", { key: "Tab" });
assert.equal(tabEvent.defaultPrevented, true, "Tab accepts a visible continuation candidate");
assert.equal(acceptInput.value, "已有续写", "Tab inserts the candidate at the caret");
acceptInput.dispatch("keydown", { key: "Escape" });
assert.equal(acceptGhost.textContent, "", "Escape dismisses a continuation candidate");
assert.equal(accept.undo(), true, "the accepted candidate can be undone once");
assert.equal(acceptInput.value, "已有", "undo restores the pre-accept input exactly");

let resolvePendingEscape;
let pendingEscapeAborted = false;
const pendingEscapeInput = new EventTargetStub();
const pendingEscapeGhost = new EventTargetStub();
const pendingEscapeStatus = new EventTargetStub();
const pendingEscape = createContinuationController({
  input: pendingEscapeInput,
  ghost: pendingEscapeGhost,
  status: pendingEscapeStatus,
  delay: 0,
  request: async (_value, { signal }) => {
    signal?.addEventListener("abort", () => {
      pendingEscapeAborted = true;
    });
    return new Promise((resolve) => {
      resolvePendingEscape = resolve;
    });
  },
});
pendingEscapeInput.value = "等待返回";
pendingEscapeInput.dispatch("input");
await new Promise((resolve) => setTimeout(resolve, 0));
const pendingEscapeEvent = pendingEscapeInput.dispatch("keydown", { key: "Escape" });
assert.equal(pendingEscapeEvent.defaultPrevented, true, "Escape must cancel a pending continuation request");
assert.equal(pendingEscapeAborted, true, "Escape must abort an in-flight continuation request");
resolvePendingEscape({ text: "迟到候选" });
await new Promise((resolve) => setTimeout(resolve, 0));
assert.equal(pendingEscapeGhost.textContent, "", "a candidate resolving after Escape must stay dismissed");

const nativeUndoInput = new EventTargetStub();
const nativeUndoGhost = new EventTargetStub();
const nativeUndoStatus = new EventTargetStub();
const nativeUndo = createContinuationController({
  input: nativeUndoInput,
  ghost: nativeUndoGhost,
  status: nativeUndoStatus,
  delay: 0,
  request: async () => "续写",
});
nativeUndoInput.value = "已有";
nativeUndoInput.selectionStart = 2;
nativeUndoInput.selectionEnd = 2;
nativeUndoInput.dispatch("input");
await new Promise((resolve) => setTimeout(resolve, 0));
nativeUndoInput.dispatch("keydown", { key: "Tab" });
nativeUndoInput.value += "手动";
nativeUndoInput.selectionStart = nativeUndoInput.value.length;
nativeUndoInput.selectionEnd = nativeUndoInput.value.length;
const nativeUndoEvent = nativeUndoInput.dispatch("keydown", { key: "z", ctrlKey: true });
assert.notEqual(nativeUndoEvent.defaultPrevented, true, "Ctrl+Z must stay native after manual edits invalidate continuation undo");
assert.equal(nativeUndoInput.value, "已有续写手动", "native Ctrl+Z must not be replaced by a stale continuation undo");

const deferredResponse = () => {
  let resolve;
  const promise = new Promise((next) => {
    resolve = next;
  });
  return { promise, resolve };
};
const jsonResponse = (payload, status = 200) => ({
  ok: status >= 200 && status < 300,
  status,
  json: async () => payload,
});
const staleCaseListResponse = deferredResponse();
const staleAccountDetailResponse = deferredResponse();
const staleDemoResponse = deferredResponse();
const staleGovernanceResponse = deferredResponse();
context.fetch = async (url, options = {}) => {
  const request = options.body ? JSON.parse(options.body) : {};
  if (url === "/api/cases" && !request.action) return staleCaseListResponse.promise;
  if (url === "/api/cases" && request.action === "detail") return staleAccountDetailResponse.promise;
  if (url === "/api/cases" && request.action === "demo_catalog") return staleDemoResponse.promise;
  if (url === "/api/workspace" && request.action === "status") return staleGovernanceResponse.promise;
  throw new Error(`Unexpected stale account request: ${url}`);
};
vm.runInContext('state.user = { id: 1, username: "account-a" }; state.caseId = "1";', context);
getElement("caseSelect").value = "1";
const staleCaseListPromise = vm.runInContext("loadCases()", context);
const staleAccountDetailPromise = vm.runInContext('loadCaseDetail("1")', context);
const staleDemoPromise = vm.runInContext("loadDemoCatalog()", context);
const staleGovernancePromise = vm.runInContext("refreshWorkspaceGovernance()", context);

vm.runInContext("clearLogoutLocalState()", context);
vm.runInContext(`
  state.user = { id: 2, username: "account-b" };
  renderCases([{ id: 2, title: "账号 B 个案", client_code: "B-002" }]);
  document.getElementById("caseSelect").value = "2";
  state.caseId = "2";
  renderCaseDetail({
    case: { id: 2, title: "账号 B 个案", client_code: "B-002", notes: "账号 B 笔记" },
    uploads: [],
    recent_runs: [],
    run_artifacts: [],
  });
  renderDemoCatalog({ scenarios: [{ id: "account-b", title: "账号 B 示例", workflow: "W2", summary: "B" }], templates: [] });
  renderWorkspaceGovernance({ policy: {}, summary: { counts: { cases: 1 }, account: "B" } });
  hideLogin();
`, context);
staleCaseListResponse.resolve(jsonResponse({ cases: [{ id: 1, title: "账号 A 个案", client_code: "A-001" }] }));
staleAccountDetailResponse.resolve(jsonResponse({
  case: { id: 1, title: "账号 A 个案", client_code: "A-001", notes: "账号 A 私密笔记" },
  uploads: [{ id: 1, name: "账号 A 私密上传.docx" }],
  recent_runs: [],
  run_artifacts: [],
}));
staleDemoResponse.resolve(jsonResponse({ message: "old session" }, 401));
staleGovernanceResponse.resolve(jsonResponse({ policy: {}, summary: { counts: { cases: 99 }, account: "A" } }));
await Promise.all([staleCaseListPromise, staleAccountDetailPromise, staleDemoPromise, staleGovernancePromise]);
assert.equal(vm.runInContext("state.user.username", context), "account-b", "stale account loaders must not replace the active user context");
assert.equal(vm.runInContext("state.caseDetail.case.id", context), 2, "old-account case detail must not enter the new account state");
assert.equal(getElement("caseNotesInput").value, "账号 B 笔记", "old-account notes must not reappear after account change");
assert.deepEqual(getElement("caseSelect").options.map((option) => option.value), ["2"], "old-account case lists must not replace the new account list");
assert.equal(vm.runInContext("state.demoCatalog.scenarios[0].id", context), "account-b", "old-account demo results must not replace the new catalog");
assert.equal(vm.runInContext("state.workspaceGovernance.summary.account", context), "B", "old-account governance must not replace the new account state");
assert.equal(getElement("loginOverlay").classList.contains("hidden"), true, "a stale 401 must not reopen login over a newer account");

const firstCaseDetailResponse = deferredResponse();
const secondCaseDetailResponse = deferredResponse();
context.fetch = async (_url, options = {}) => {
  const request = JSON.parse(options.body);
  if (String(request.case_id) === "1") return firstCaseDetailResponse.promise;
  if (String(request.case_id) === "2") return secondCaseDetailResponse.promise;
  throw new Error(`Unexpected case detail request: ${request.case_id}`);
};
getElement("caseSelect").value = "1";
vm.runInContext('state.caseId = "1";', context);
const firstCaseDetailPromise = vm.runInContext('loadCaseDetail("1")', context);
getElement("caseSelect").value = "2";
vm.runInContext('state.caseId = "2";', context);
const secondCaseDetailPromise = vm.runInContext('loadCaseDetail("2")', context);
secondCaseDetailResponse.resolve(jsonResponse({
  case: { id: 2, title: "当前个案 B", client_code: "B", notes: "当前笔记 B" },
  uploads: [],
  recent_runs: [],
  run_artifacts: [],
}));
await secondCaseDetailPromise;
firstCaseDetailResponse.resolve(jsonResponse({
  case: { id: 1, title: "迟到个案 A", client_code: "A", notes: "迟到笔记 A" },
  uploads: [],
  recent_runs: [],
  run_artifacts: [],
}));
await firstCaseDetailPromise;
assert.equal(vm.runInContext("state.caseDetail.case.id", context), 2, "a late detail response must not overwrite a newer case selection");
assert.equal(getElement("caseNotesInput").value, "当前笔记 B", "late case notes must not overwrite the selected case");

let mismatchedCaseUpdates = 0;
context.fetch = async (_url, options = {}) => {
  const request = JSON.parse(options.body);
  if (request.action === "update") mismatchedCaseUpdates += 1;
  return jsonResponse({
    case: { id: 2, title: "当前个案 B", client_code: "B", notes: "输入笔记" },
    uploads: [],
    recent_runs: [],
    run_artifacts: [],
  });
};
getElement("caseSelect").value = "2";
getElement("caseNotesInput").value = "输入笔记";
vm.runInContext(`
  state.caseId = "2";
  state.caseDetail = { case: { id: 1, title: "旧个案 A", client_code: "A", notes: "旧笔记" } };
`, context);
await vm.runInContext("saveCaseNotes()", context);
assert.equal(mismatchedCaseUpdates, 0, "saving must stop when the loaded detail does not match the selected case");

const oldCaseRunResponse = deferredResponse();
context.fetch = async (url, options = {}) => {
  if (url === "/api/run") return oldCaseRunResponse.promise;
  const request = JSON.parse(options.body);
  return jsonResponse({case: {id: request.case_id, title: "selected", notes: "current"}, uploads: [], recent_runs: [], run_artifacts: []});
};
getElement("caseSelect").value = "1";
getElement("inputText").value = "case one material";
vm.runInContext('state.caseId = "1";', context);
const oldCaseRun = vm.runInContext("runAgent()", context);
getElement("caseSelect").value = "2";
await vm.runInContext("changeSelectedCase()", context);
oldCaseRunResponse.resolve(jsonResponse({status: "success", run_id: "case-one-run", clean_output: "case one result", docx: {download_url: "/old.docx"}}));
await oldCaseRun;
assert.equal(vm.runInContext("state.runId", context), null, "a run resolving after case change must not populate the selected case");
assert.equal(vm.runInContext("state.lastRequest", context), null, "case change must clear retry targeting a previous case");
assert.equal(getElement("runButton").disabled, false, "case change must allow a new run immediately");
assert.equal(getElement("documentPanel").hidden, true, "old case Word output must stay closed");

for (const [operation, invoke, response] of [
  ["run", 'runAgent()', {status: "success", run_id: "old-run", clean_output: "old account output"}],
  ["history", 'openSavedRun("old-run")', {status: "success", run_id: "old-run", clean_output: "old account output"}],
]) {
  const pending = deferredResponse();
  context.fetch = async () => pending.promise;
  getElement("inputText").value = "old account input";
  getElement("caseSelect").value = "";
  const work = vm.runInContext(invoke, context);
  vm.runInContext('clearLogoutLocalState(); state.user = {id: 3, username: "new-account"}; hideLogin();', context);
  pending.resolve(jsonResponse(response));
  await work;
  assert.equal(vm.runInContext("state.runId", context), null, `${operation} must be invalidated on every account transition`);
  assert.equal(getElement("runButton").disabled, false, "account reset must re-enable generation");
}

const pendingLogout = deferredResponse();
context.fetch = async () => pendingLogout.promise;
const delayedLogout = vm.runInContext("logout()", context);
vm.runInContext('clearLogoutLocalState(); state.user = {id: 4, username: "new-login"}; hideLogin();', context);
pendingLogout.resolve(jsonResponse({message: "old logout failure"}, 500));
await delayedLogout;
assert.equal(getElement("loginOverlay").classList.contains("hidden"), true, "late logout failure must not cover a newer login");

context.window.confirm = () => true;
context.window.prompt = () => "DELETE WORKSPACE";
for (const action of ["createCase", "deleteCase", "exportCasePackage", "exportWorkspaceBackup", "inspectTemplate", "draftTemplate", "fillTemplateFromStructured", "changeWorkspacePassword", "pruneWorkspaceRetention", "resetWorkspace"]) {
  const pending = deferredResponse();
  let calls = 0;
  context.fetch = async () => {
    calls += 1;
    return calls === 1 ? pending.promise : jsonResponse({cases: [], case: {id: 77, title: "old"}, uploads: [], recent_runs: []});
  };
  vm.runInContext(`
    state.user = {id: 1, username: "old"}; state.caseId = "77";
    state.caseDetail = {case: {id: 77, title: "old", notes: "old"}};
    state.runId = "old"; state.structuredOutput = {workflow: "W3"};
    state.workspacePolicy.retention_days = 7;
  `, context);
  for (const [id, value] of Object.entries({caseSelect: "77", caseTitleInput: "old title", inputText: "old material", templatePath: "old template", accountCurrentPassword: "oldpass1", accountNewPassword: "newpass1", accountNewPasswordConfirm: "newpass1"})) getElement(id).value = value;
  const operation = vm.runInContext(`${action}()`, context);
  vm.runInContext('clearLogoutLocalState(); state.user = {id: 2, username: "new"}; hideLogin();', context);
  pending.resolve(jsonResponse({
    status: "success", user: {id: 1, username: "old"}, case: {id: 77, title: "old"},
    deleted_case: {id: 77, title: "old"}, cases: [{id: 77, title: "old"}],
    run_id: "old-run", clean_output: "old content", slots: [{name: "old slot"}],
    download_url: "/files/old", summary: {counts: {cases: 77}},
  }));
  await operation;
  assert.equal(calls, 1, `${action} must not start follow-up requests under a new account`);
  assert.equal(vm.runInContext("state.user.username", context), "new", `${action} must not restore the old user`);
  assert.equal(vm.runInContext("state.runId", context), null, `${action} must not restore old results`);
  assert.equal(vm.runInContext("state.templateSlots.length", context), 0, `${action} must not restore old template data`);
  assert.equal(getElement("caseSelect").value, "", `${action} must not restore old case selection`);
  assert.equal(getElement("workspaceNotice").textContent, "", `${action} must not publish stale notices`);
}

const originalFileToBase64 = vm.runInContext("fileToBase64", context);
for (const action of ["uploadTemplate", "restoreWorkspaceBackup"]) {
  const fileRead = deferredResponse();
  context.__readFile = () => fileRead.promise;
  vm.runInContext('fileToBase64 = __readFile; state.user = {id: 1, username: "old"};', context);
  getElement(action === "uploadTemplate" ? "templateUpload" : "workspaceBackupUpload").files = [{name: "synthetic.docx", type: "application/octet-stream"}];
  let calls = 0;
  context.fetch = async () => { calls += 1; return jsonResponse({upload: {}, cases: []}); };
  const operation = vm.runInContext(`${action}()`, context);
  vm.runInContext('clearLogoutLocalState(); state.user = {id: 2, username: "new"};', context);
  fileRead.resolve("synthetic-base64");
  await operation;
  assert.equal(calls, 0, `${action} must not submit an old account file after a local read completes`);
}
context.__originalFileToBase64 = originalFileToBase64;
vm.runInContext("fileToBase64 = __originalFileToBase64", context);

let logoutContinuationClears = 0;
let logoutDocumentDestroys = 0;
context.__logoutController = { clear: () => { logoutContinuationClears += 1; } };
context.__logoutEditor = { destroy: () => { logoutDocumentDestroys += 1; } };
context.fetch = async () => ({
  ok: true,
  status: 200,
  json: async () => ({ status: "success" }),
});
localStorageState.set("counselor_agent_login_username", "previous-account");
getElement("inputText").value = "上一账号材料";
getElement("templatePath").value = "上一账号模板";
getElement("templateUpload").value = "C:\\private\\previous.docx";
getElement("workspaceBackupUpload").value = "previous-backup.zip";
getElement("caseTitleInput").value = "上一账号个案";
getElement("clientCodeInput").value = "OLD-001";
getElement("outputCustomStyle").value = "上一账号风格";
getElement("customStyle").value = "上一账号模板风格";
getElement("accountCurrentPassword").value = "old-current";
getElement("accountNewPassword").value = "old-new";
getElement("accountNewPasswordConfirm").value = "old-new";
getElement("loginUsername").value = "previous-account";
getElement("loginPassword").value = "old-login-secret";
getElement("signupPasswordConfirm").value = "old-signup-secret";
getElement("signupInviteCode").value = "old-invite";
getElement("completionGhost").textContent = "上一账号候选";
getElement("completionGhost").hidden = false;
getElement("undoContinuationButton").hidden = false;
getElement("runErrorNotice").hidden = false;
getElement("retryRunButton").hidden = false;
vm.runInContext(`
  state.user = { username: "previous-account" };
  state.caseId = "12";
  state.runId = "previous-run";
  state.structuredOutput = { workflow: "W3" };
  state.lastRunData = { status: "success", run_id: "previous-run", docx: { download_url: "/previous.docx" } };
  state.pendingRun = true;
  state.lastRequest = { input: "上一账号材料" };
  state.templateSlots = [{ name: "private" }];
  state.selectedTemplateRef = "previous-template-ref";
  state.selectedTemplateLabel = "上一账号模板";
  state.caseDetail = { case: { id: 12, title: "上一账号个案" } };
  state.workspaceGovernance = { summary: { counts: { cases: 1 } } };
  state.workspacePolicy = { max_upload_bytes: 1, retention_days: 7, reset_enabled: true };
  state.deploymentReadiness = { checks: [{ id: "operator_auth", status: "fail" }] };
  state.demoCatalog = { scenarios: [{ id: "private" }] };
  state.documentArtifactKey = "previous-run|/previous.docx";
  state.documentRunId = "previous-run";
  state.documentCaseId = "12";
  state.documentDownloadUrl = "/previous.docx";
  state.documentEditor = __logoutEditor;
  state.continuationController = __logoutController;
`, context);
await vm.runInContext("logout()", context);
assert.equal(logoutContinuationClears, 1, "logout must clear the continuation controller and its in-flight state");
assert.equal(logoutDocumentDestroys, 1, "logout must destroy the active document editor");
assert.equal(vm.runInContext("state.user", context), null, "logout must clear the previous account");
assert.equal(vm.runInContext("state.runId", context), null, "logout must clear the previous run id");
assert.equal(vm.runInContext("state.structuredOutput", context), null, "logout must clear structured output");
assert.equal(vm.runInContext("state.lastRunData", context), null, "logout must clear the previous run result");
assert.equal(vm.runInContext("state.pendingRun", context), false, "logout must clear pending generation state");
assert.equal(vm.runInContext("state.lastRequest", context), null, "logout must clear the previous retry request");
assert.equal(vm.runInContext("state.templateSlots.length", context), 0, "logout must clear template slot state");
assert.equal(vm.runInContext("state.selectedTemplateRef", context), "", "logout must clear selected template refs");
assert.equal(vm.runInContext("state.selectedTemplateLabel", context), "", "logout must clear selected template labels");
assert.equal(vm.runInContext("state.documentEditor", context), null, "logout must clear document editor state");
assert.equal(vm.runInContext("state.documentArtifactKey", context), "", "logout must clear document artifact state");
assert.equal(getElement("inputText").value, "", "logout must clear the previous account's material input");
assert.equal(getElement("templatePath").value, "", "logout must clear the selected template input");
assert.equal(getElement("templateUpload").value, "", "logout must clear the selected template file");
assert.equal(getElement("workspaceBackupUpload").value, "", "logout must clear the selected backup file");
assert.equal(getElement("loginUsername").value, "", "logout must clear the previous account username field");
assert.equal(getElement("loginPassword").value, "", "logout must clear the previous account password field");
assert.equal(getElement("signupPasswordConfirm").value, "", "logout must clear the previous signup password field");
assert.equal(getElement("signupInviteCode").value, "", "logout must clear the previous invite field");
assert.equal(getElement("caseSelect").value, "", "logout must clear the selected case");
assert.equal(getElement("retryRunButton").hidden, true, "logout must hide retry for the previous account");
assert.equal(getElement("undoContinuationButton").hidden, true, "logout must hide continuation undo for the previous account");
assert.equal(getElement("completionGhost").hidden, true, "logout must hide the previous continuation candidate");
assert.equal(getElement("completionGhost").textContent, "", "logout must clear the previous continuation candidate");
assert.equal(getElement("runErrorNotice").hidden, true, "logout must clear the previous run error notice");
assert.equal(getElement("docxDownloadAction").hidden, true, "logout must hide the previous Word artifact");
assert.equal(getElement("documentPanel").hidden, true, "logout must close the previous document panel");
assert.equal(localStorageState.has("counselor_agent_login_username"), false, "logout must clear the remembered account username");
assert.equal(getElement("messageList").children.some((item) => /上一账号材料/.test(item.dataset?.message || "")), false, "logout must not leave the previous account's conversation in the DOM");

let rejectedLogoutContinuationClears = 0;
let rejectedLogoutDocumentDestroys = 0;
context.__rejectedLogoutController = { clear: () => { rejectedLogoutContinuationClears += 1; } };
context.__rejectedLogoutEditor = {
  destroy: () => {
    rejectedLogoutDocumentDestroys += 1;
    throw new Error(String.raw`editor cleanup failed at C:\private\editor-trace.json`);
  },
};
context.fetch = async () => {
  throw new Error(String.raw`logout request failed at C:\private\logout-trace.json`);
};
getElement("inputText").value = "拒绝登出账号材料";
getElement("templatePath").value = "拒绝登出账号模板";
getElement("templateUpload").value = "C:\\private\\rejected.docx";
getElement("workspaceBackupUpload").value = "rejected-backup.zip";
getElement("caseTitleInput").value = "拒绝登出个案";
getElement("loginUsername").value = "rejected-account";
getElement("loginPassword").value = "rejected-secret";
getElement("accountCurrentPassword").value = "rejected-current";
getElement("accountNewPassword").value = "rejected-new";
getElement("accountNewPasswordConfirm").value = "rejected-new";
getElement("signupPasswordConfirm").value = "rejected-signup";
getElement("signupInviteCode").value = "rejected-invite";
getElement("caseSelect").value = "21";
getElement("completionGhost").textContent = "迟到候选";
getElement("completionGhost").hidden = false;
getElement("undoContinuationButton").hidden = false;
getElement("runErrorNotice").hidden = false;
getElement("retryRunButton").hidden = false;
getElement("documentPanel").hidden = false;
const staleDocumentNode = new ElementStub("p");
staleDocumentNode.textContent = "旧文档编辑器 DOM";
getElement("documentPanelContent").appendChild(staleDocumentNode);
const staleDownloadLink = new ElementStub("a");
staleDownloadLink.href = "/private/old.docx";
staleDownloadLink.textContent = "旧文档下载";
getElement("docxDownloadAction").appendChild(staleDownloadLink);
getElement("docxDownloadAction").hidden = false;
getElement("documentPanelStatus").textContent = "旧文档状态";
getElement("documentOpenButton").hidden = false;
getElement("documentReloadButton").hidden = false;
getElement("documentSaveButton").disabled = false;
getElement("documentRegenerateButton").disabled = false;
getElement("fillTemplateButton").disabled = false;
vm.runInContext(`
  state.user = { username: "rejected-account" };
  state.caseId = "21";
  state.runId = "rejected-run";
  state.structuredOutput = { workflow: "W4" };
  state.lastRunData = { status: "success", run_id: "rejected-run", docx: { download_url: "/rejected.docx" } };
  state.pendingRun = true;
  state.lastRequest = { input: "拒绝登出账号材料" };
  state.templateSlots = [{ name: "private" }];
  state.selectedTemplateRef = "rejected-template-ref";
  state.selectedTemplateLabel = "拒绝登出账号模板";
  state.conversation = [{ role: "user", text: "拒绝登出账号材料" }];
  state.documentArtifactKey = "rejected-run|/rejected.docx";
  state.documentRunId = "rejected-run";
  state.documentCaseId = "21";
  state.documentDownloadUrl = "/rejected.docx";
  state.documentEditor = __rejectedLogoutEditor;
  state.continuationController = __rejectedLogoutController;
  renderConversation();
`, context);
await vm.runInContext("logout()", context);
assert.equal(rejectedLogoutContinuationClears, 1, "logout must cancel pending continuation before handling a rejected request");
assert.equal(rejectedLogoutDocumentDestroys, 1, "logout must destroy the active document even when the request is rejected");
assert.equal(vm.runInContext("state.user", context), null, "rejected logout must clear the previous account");
assert.equal(vm.runInContext("state.runId", context), null, "rejected logout must clear the previous run id");
assert.equal(vm.runInContext("state.structuredOutput", context), null, "rejected logout must clear structured output");
assert.equal(vm.runInContext("state.lastRunData", context), null, "rejected logout must clear the previous run result");
assert.equal(vm.runInContext("state.pendingRun", context), false, "rejected logout must clear pending generation state");
assert.equal(vm.runInContext("state.lastRequest", context), null, "rejected logout must clear the previous retry request");
assert.equal(vm.runInContext("state.templateSlots.length", context), 0, "rejected logout must clear template slots");
assert.equal(vm.runInContext("state.selectedTemplateRef", context), "", "rejected logout must clear the selected template ref");
assert.equal(vm.runInContext("state.selectedTemplateLabel", context), "", "rejected logout must clear the selected template label");
assert.equal(vm.runInContext("state.documentArtifactKey", context), "", "rejected logout must clear document state");
assert.equal(vm.runInContext("state.conversation.length", context), 0, "rejected logout must clear the previous conversation");
assert.equal(getElement("loginOverlay").classList.contains("hidden"), false, "rejected logout must return to the login state");
assert.equal(getElement("inputText").value, "", "rejected logout must clear the previous material input");
assert.equal(getElement("templatePath").value, "", "rejected logout must clear the previous template input");
assert.equal(getElement("templateUpload").value, "", "rejected logout must clear the selected template file");
assert.equal(getElement("workspaceBackupUpload").value, "", "rejected logout must clear the selected backup file");
assert.equal(getElement("loginUsername").value, "", "rejected logout must clear the account username field");
assert.equal(getElement("loginPassword").value, "", "rejected logout must clear the account password field");
assert.equal(getElement("accountCurrentPassword").value, "", "rejected logout must clear the current password field");
assert.equal(getElement("signupPasswordConfirm").value, "", "rejected logout must clear the signup confirmation field");
assert.equal(getElement("caseSelect").value, "", "rejected logout must clear the selected case");
assert.equal(getElement("completionGhost").hidden, true, "rejected logout must hide the continuation candidate");
assert.equal(getElement("completionGhost").textContent, "", "rejected logout must clear the continuation candidate");
assert.equal(getElement("undoContinuationButton").hidden, true, "rejected logout must hide continuation undo");
assert.equal(getElement("runErrorNotice").hidden, true, "rejected logout must clear the old run error");
assert.equal(getElement("retryRunButton").hidden, true, "rejected logout must hide retry for the previous account");
assert.equal(getElement("documentPanel").hidden, true, "rejected logout must close the previous document panel");
assert.equal(getElement("documentPanelContent").children.some((item) => /旧文档编辑器 DOM/.test(item.textContent || "")), false, "rejected logout must clear stale document editor DOM");
assert.equal(getElement("docxDownloadAction").children.some((item) => /旧文档下载/.test(item.textContent || "")), false, "rejected logout must clear the stale document download link");
assert.equal(getElement("docxDownloadAction").hidden, true, "rejected logout must hide the stale document download action");
assert.equal(getElement("documentPanelStatus").textContent, "", "rejected logout must clear the stale document status");
assert.equal(getElement("documentOpenButton").hidden, true, "rejected logout must hide the stale document open button");
assert.equal(getElement("documentReloadButton").hidden, true, "rejected logout must hide the stale document reload button");
assert.equal(getElement("documentSaveButton").disabled, true, "rejected logout must disable document save");
assert.equal(getElement("documentRegenerateButton").disabled, true, "rejected logout must disable document regeneration");
assert.equal(getElement("fillTemplateButton").disabled, true, "rejected logout must disable filling from cleared results");
assert.equal(getElement("messageList").children.some((item) => /拒绝登出账号材料/.test(item.dataset?.message || "")), false, "rejected logout must clear the previous conversation DOM");
assert.equal(getElement("loginMessage").textContent, "退出登录请求未完成，本地工作台已清理。", "rejected logout must show a stable safe message");
assert.doesNotMatch(getElement("loginMessage").textContent, /C:\\private|logout-trace/, "rejected logout must not expose request diagnostics");
console.log("continuation interaction contract: PASS");

// OCR changes that should break these checks: skip explicit confirmation,
// append the model draft, lose user edits, or allow a stale case to own text.
vm.runInContext('state.user = {id: 41, username: "ocr-a"}; state.caseId = "41";', context);
getElement("caseSelect").value = "41";
getElement("inputText").value = "现有材料";
getElement("ocrImageInput").files = [{name: "notes.png", type: "image/png", size: 12}];
const ocrCalls = [];
context.__ocrRead = async () => "original-base64";
vm.runInContext('fileToBase64 = __ocrRead', context);
context.fetch = async (url, options = {}) => {
  const body = options.body ? JSON.parse(options.body) : {};
  ocrCalls.push({url, body});
  if (url === "/api/ocr/preview") return jsonResponse({status: "success", draft: {receipt: "signed-r1", text: "机器初稿", image_base64: "webp-base64", content_type: "image/webp", filename: "notes.webp", size_bytes: 8, original_size_bytes: 12, width: 100, height: 80, expires_at: "2099-01-01T00:00:00Z"}});
  if (url === "/api/ocr/confirm") return jsonResponse({status: "success", upload: {id: 71, case_id: 41, purpose: "ocr_source", original_name: "notes.webp", confirmed_text: "人工修订稿", image_sha256: "abc", download_url: "/api/uploads/71/download", size_bytes: 8}});
  if (url === "/api/cases") return jsonResponse({case: {id: 41, title: "OCR 个案", notes: ""}, uploads: [{id: 71, purpose: "ocr_source", original_name: "notes.webp", download_url: "/api/uploads/71/download", size_bytes: 8}], recent_runs: [], run_artifacts: []});
  if (url === "/api/ocr/materials/71") return jsonResponse({status: "success", upload: {id: 71, case_id: 41, purpose: "ocr_source", original_name: "notes.webp", confirmed_text: "人工修订稿", image_sha256: "abc", download_url: "/api/uploads/71/download", size_bytes: 8}});
  throw new Error(`Unexpected OCR route ${url}`);
};
await vm.runInContext('previewOcrImage()', context);
assert.equal(getElement("ocrTranscript").value, "机器初稿", "the actual preview must put model text in the editable transcript");
assert.equal(getElement("ocrPreviewImage").src, "data:image/webp;base64,webp-base64", "the review image must be the backend-sanitized WebP");
vm.runInContext('toggleOcrImageZoom()', context);
assert.equal(getElement("ocrOpenImageLink").classList.contains("zoomed"), true, "preview image must have a usable in-place zoom affordance");
vm.runInContext('toggleOcrImageZoom()', context);
assert.equal(getElement("ocrOpenImageLink").classList.contains("zoomed"), false, "zoom should be reversible without altering image bytes");
assert.equal(getElement("inputText").value, "现有材料", "preview must not append unconfirmed text");
assert.equal(ocrCalls.find(call => call.url === "/api/ocr/preview").body.case_id, 41, "preview sends numeric case_id required by the backend");
getElement("ocrTranscript").value = "人工修订稿";
await vm.runInContext('confirmOcrDraft()', context);
assert.equal(getElement("inputText").value, "现有材料\n\n人工修订稿", "confirmation appends the final saved text without replacing prior input");
assert.deepEqual(ocrCalls.filter(call => call.url === "/api/ocr/confirm").map(call => call.body), [{case_id: 41, receipt: "signed-r1", image_base64: "webp-base64", text: "人工修订稿", confirm: true}], "confirm must send numeric case ID, exact compressed bytes and edited text");
assert.equal(ocrCalls.some(call => call.url === "/api/run" || call.url === "/api/continue"), false, "OCR append must not trigger generation or continuation");
await vm.runInContext('confirmOcrDraft()', context);
assert.equal(ocrCalls.filter(call => call.url === "/api/ocr/confirm").length, 1, "repeat confirmation must not submit or append twice");
assert.equal(getElement("caseUploadsList").children[0].children.some(child => child.textContent === "用作模板"), false, "an OCR material must not be offered as a Word template");
await vm.runInContext('openOcrMaterial(71)', context);
assert.equal(getElement("ocrTranscript").value, "人工修订稿", "reopening an OCR material must show exact saved text");
assert.equal(getElement("ocrTranscript").readOnly, true, "reopened text must be read-only");
assert.equal(getElement("ocrPreviewImage").src, "/api/uploads/71/download", "reopened image must use authenticated saved download");
getElement("inputText").value += "，继续手工编辑";
getElement("caseSelect").value = "42";
vm.runInContext('resetSelectedCaseContext()', context);
assert.equal(getElement("inputText").value, "", "OCR-owned composer text must not carry to another case");
getElement("caseSelect").value = "41";
vm.runInContext('resetSelectedCaseContext()', context);
assert.equal(getElement("inputText").value, "现有材料\n\n人工修订稿，继续手工编辑", "returning to the same case restores subsequent user edits");
getElement("caseSelect").value = "";
vm.runInContext('resetSelectedCaseContext()', context);
getElement("caseSelect").value = "42";
vm.runInContext('resetSelectedCaseContext()', context);
getElement("inputText").value = "B 个案手写材料";
getElement("caseSelect").value = "41";
vm.runInContext('resetSelectedCaseContext()', context);
assert.equal(getElement("inputText").value, "现有材料\n\n人工修订稿，继续手工编辑", "an empty selection between cases must not allow the next case's text to replace OCR-owned text");
getElement("ocrImageInput").files = [{name: "notes.png", type: "image/png", size: 12}];
const pendingOcrPreview = deferredResponse();
context.fetch = async (url) => url === "/api/ocr/preview" ? pendingOcrPreview.promise : jsonResponse({});
getElement("ocrStopButton").hidden = true;
const pendingPreviewWork = vm.runInContext('previewOcrImage()', context);
await Promise.resolve();
assert.equal(getElement("ocrStopButton").hidden, false, "a preview in progress must expose a reachable cancellation control");
vm.runInContext('clearOcrDraft()', context);
pendingOcrPreview.resolve(jsonResponse({status: "success", draft: {receipt: "stale", text: "旧草稿", image_base64: "old", content_type: "image/webp"}}));
await pendingPreviewWork;
assert.equal(getElement("ocrReviewPanel").hidden, true, "a cancelled late preview cannot recreate the review panel");
assert.equal(getElement("ocrTranscript").value, "", "a cancelled late preview cannot restore old text");
console.log("OCR preview, save, reopen, and case ownership: PASS");

// Failure and race cases: a failed transport never saves draft material, and
// a late response never crosses an account or case boundary.
getElement("ocrImageInput").files = [{name: "notes.png", type: "image/png", size: 12}];
context.fetch = async (url) => {
  if (url === "/api/ocr/preview") return jsonResponse({status: "error", code: "ocr_unavailable", message: "provider private trace"}, 502);
  throw new Error(`Unexpected route ${url}`);
};
await vm.runInContext('previewOcrImage()', context);
assert.equal(getElement("ocrReviewPanel").hidden, true, "an upstream OCR failure must not open a savable draft");
assert.equal(vm.runInContext('state.ocrDraft', context), null, "failed preview leaves no receipt");
assert.doesNotMatch(getElement("ocrStatus").textContent, /provider private trace/, "provider details must not reach the UI");

context.fetch = async (url) => {
  if (url === "/api/ocr/preview") return jsonResponse({status: "success", draft: {receipt: "retry-r", text: "机器草稿", image_base64: "webp-retry", content_type: "image/webp", filename: "notes.webp", size_bytes: 8, original_size_bytes: 12, width: 100, height: 80, expires_at: "2099-01-01T00:00:00Z"}});
  if (url === "/api/ocr/confirm") return jsonResponse({status: "error", code: "save_failed", message: "private path"}, 502);
  throw new Error(`Unexpected route ${url}`);
};
await vm.runInContext('previewOcrImage()', context);
getElement("ocrTranscript").value = "仍需保存的人工修订";
await vm.runInContext('confirmOcrDraft()', context);
assert.equal(getElement("ocrReviewPanel").hidden, false, "save failure retains the comparison panel");
assert.equal(getElement("ocrTranscript").value, "仍需保存的人工修订", "save failure retains edits for a same-receipt retry");
assert.equal(vm.runInContext('state.ocrDraft.receipt', context), "retry-r", "save failure retains the exact original receipt");
assert.equal(getElement("ocrConfirmButton").disabled, false, "save failure permits explicit retry");
vm.runInContext('clearOcrDraft()', context);
assert.equal(vm.runInContext('state.ocrDraft', context), null, "cancel destroys the unsaved receipt");
assert.equal(getElement("ocrPreviewImage").src, "", "cancel releases the preview image");
assert.equal(getElement("ocrTranscript").value, "", "cancel clears the unsaved transcript");

let staleFileNetworkCalls = 0;
const staleFileRead = deferredResponse();
context.__ocrRead = () => staleFileRead.promise;
vm.runInContext('fileToBase64 = __ocrRead;', context);
context.fetch = async () => { staleFileNetworkCalls += 1; return jsonResponse({}); };
getElement("ocrImageInput").files = [{name: "old.png", type: "image/png", size: 12}];
const staleFileWork = vm.runInContext('previewOcrImage()', context);
vm.runInContext('clearLogoutLocalState(); state.user = {id: 99, username: "new-account"};', context);
staleFileRead.resolve("old-account-image");
await staleFileWork;
assert.equal(staleFileNetworkCalls, 0, "an old account file read cannot begin OCR after account transition");
assert.equal(getElement("ocrReviewPanel").hidden, true, "account transition removes private OCR preview");
assert.equal(vm.runInContext('state.ocrComposerDrafts.size', context), 0, "account transition clears per-case OCR composer drafts");

vm.runInContext('state.caseId = "41";', context);
getElement("caseSelect").value = "41";
const staleDetail = deferredResponse();
context.fetch = async (url) => url === "/api/ocr/materials/71" ? staleDetail.promise : jsonResponse({});
const staleDetailWork = vm.runInContext('openOcrMaterial(71)', context);
getElement("caseSelect").value = "42";
vm.runInContext('resetSelectedCaseContext()', context);
staleDetail.resolve(jsonResponse({status: "success", upload: {id: 71, case_id: 41, purpose: "ocr_source", confirmed_text: "旧个案私密转写", download_url: "/api/uploads/71/download", size_bytes: 8}}));
await staleDetailWork;
assert.equal(getElement("ocrReviewPanel").hidden, true, "late detail cannot reopen under another case");
assert.equal(getElement("ocrTranscript").value, "", "late detail cannot leak old-case text");
console.log("OCR failures, cancellation, and stale contexts: PASS");

// Deletion succeeded on the server while the user changed cases: the old
// case's in-memory OCR draft and option must still disappear in this account.
context.window.confirm = () => true;
vm.runInContext('state.user = {id: 99, username: "new-account"}; renderCases([{id: 41, title: "A"}, {id: 42, title: "B"}]); state.caseId = "41"; state.ocrComposerDrafts.set("41", "A 已保存的OCR文字"); state.ocrComposerCaseId = "41";', context);
getElement("caseSelect").value = "41";
getElement("inputText").value = "A 已保存的OCR文字";
const lateDelete = deferredResponse();
const listPredatingDelete = deferredResponse();
context.fetch = async (url, options = {}) => {
  const request = options.body ? JSON.parse(options.body) : {};
  if (url === "/api/cases" && request.action === "delete") return lateDelete.promise;
  if (url === "/api/cases" && !request.action) return listPredatingDelete.promise;
  if (url === "/api/cases" && request.action === "detail") return jsonResponse({case: {id: 42, title: "B", notes: ""}, uploads: [], recent_runs: [], run_artifacts: []});
  throw new Error(`Unexpected delete route ${url}`);
};
const oldListWork = vm.runInContext('loadCases()', context);
const lateDeleteWork = vm.runInContext('deleteCase()', context);
getElement("caseSelect").value = "42";
vm.runInContext('resetSelectedCaseContext()', context);
getElement("inputText").value = "B 仍在编辑";
lateDelete.resolve(jsonResponse({cases: [{id: 42, title: "B"}], deleted_case: {id: 41, title: "A"}}));
await lateDeleteWork;
assert.equal(vm.runInContext('state.ocrComposerDrafts.has("41")', context), false, "a confirmed deletion must discard A draft even after switching to B");
assert.deepEqual(getElement("caseSelect").options.map(option => option.value), ["42"], "late successful deletion must remove A from this account's selector");
assert.equal(getElement("caseSelect").value, "42", "late deletion must not change current B selection");
assert.equal(getElement("inputText").value, "B 仍在编辑", "late deletion must not clear current B composition");
listPredatingDelete.resolve(jsonResponse({cases: [{id: 41, title: "A"}, {id: 42, title: "B"}]}));
await oldListWork;
assert.deepEqual(getElement("caseSelect").options.map(option => option.value), ["42"], "a list started before deletion cannot resurrect A after successful deletion");
console.log("OCR late case deletion cleanup: PASS");

// Confirm freezes the user's text while the saved revision is in flight;
// ordinary transport failure unfreezes it without replacing the draft.
vm.runInContext('state.user = {id: 99, username: "new-account"}; state.caseId = "42"; state.ocrDraft = {receipt: "freeze-r", image_base64: "freeze-webp"}; showOcrReview({imageUrl: "data:image/webp;base64,freeze-webp", text: "待确认人工修订", originalBytes: 12, compressedBytes: 8});', context);
getElement("caseSelect").value = "42";
const frozenConfirm = deferredResponse();
context.fetch = async (url) => url === "/api/ocr/confirm" ? frozenConfirm.promise : jsonResponse({});
const frozenConfirmWork = vm.runInContext('confirmOcrDraft()', context);
assert.equal(getElement("ocrTranscript").readOnly, true, "editing must be frozen once confirmation starts");
assert.equal(getElement("ocrConfirmButton").disabled, true, "repeat confirm must be disabled while awaiting response");
frozenConfirm.resolve(jsonResponse({status: "error", code: "save_failed", message: "private path"}, 502));
await frozenConfirmWork;
assert.equal(getElement("ocrTranscript").readOnly, false, "ordinary save failure unlocks the text for correction and retry");
assert.equal(getElement("ocrTranscript").value, "待确认人工修订", "ordinary save failure retains the exact submitted revision");
assert.equal(vm.runInContext('state.ocrDraft.receipt', context), "freeze-r", "ordinary save failure retains the receipt for retry");
console.log("OCR confirm editing freeze and retry: PASS");

context.fetch = async (url) => url === "/api/ocr/confirm"
  ? jsonResponse({status: "error", code: "receipt_invalid", message: "expired receipt"}, 409)
  : jsonResponse({});
await vm.runInContext('confirmOcrDraft()', context);
assert.equal(getElement("ocrReviewPanel").hidden, false, "expired receipt must keep the image and transcript visible for copying");
assert.equal(getElement("ocrPreviewImage").src, "data:image/webp;base64,freeze-webp", "expired receipt must retain compressed image for review");
assert.equal(getElement("ocrTranscript").value, "待确认人工修订", "expired receipt must not discard human edits");
assert.equal(vm.runInContext('state.ocrDraft', context), null, "expired receipt must not remain reusable for confirmation");
assert.equal(getElement("ocrConfirmButton").disabled, true, "expired receipt must disable an impossible retry");
assert.match(getElement("ocrStatus").textContent, /重新导入/, "expired receipt must clearly prompt manual reimport");
console.log("OCR expired receipt retains review without save: PASS");

const transcriptLabel = new ElementStub("strong");
getElement("ocrTranscript").closest = () => ({querySelector: () => transcriptLabel});
vm.runInContext('showOcrReview({imageUrl: "/api/uploads/71/download", text: "已保存文本", compressedBytes: 8, readOnly: true})', context);
assert.equal(transcriptLabel.textContent, "已保存转写（只读）", "reopened material label must not promise editing");
vm.runInContext('showOcrReview({imageUrl: "data:image/webp;base64,webp", text: "草稿", compressedBytes: 8, readOnly: false})', context);
assert.equal(transcriptLabel.textContent, "可编辑转写", "new preview label must correctly describe editable draft");
console.log("OCR review labels reflect editability: PASS");

for (const transition of ["case", "account"]) {
  vm.runInContext('state.user = {id: 99, username: "owner-99"}; state.caseId = "42"; state.ocrDraft = {receipt: "late-confirm", image_base64: "late-webp"}; showOcrReview({imageUrl: "data:image/webp;base64,late-webp", text: "旧上下文文本", compressedBytes: 8});', context);
  getElement("caseSelect").value = "42";
  const lateConfirm = deferredResponse();
  context.fetch = async (url) => url === "/api/ocr/confirm" ? lateConfirm.promise : jsonResponse({});
  const lateConfirmWork = vm.runInContext('confirmOcrDraft()', context);
  if (transition === "case") {
    getElement("caseSelect").value = "41";
    vm.runInContext('resetSelectedCaseContext()', context);
  } else {
    vm.runInContext('clearLogoutLocalState(); state.user = {id: 100, username: "owner-100"};', context);
    getElement("caseSelect").value = "41";
    vm.runInContext('state.caseId = "41";', context);
  }
  const currentText = getElement("inputText").value;
  lateConfirm.resolve(jsonResponse({status: "success", upload: {id: 72, case_id: 42, purpose: "ocr_source", confirmed_text: "旧上下文文本", download_url: "/api/uploads/72/download"}}));
  await lateConfirmWork;
  assert.equal(getElement("inputText").value, currentText, `late ${transition} confirmation cannot append old-case text`);
  assert.equal(getElement("ocrReviewPanel").hidden, true, `late ${transition} confirmation cannot reopen prior review`);
}

// An old account's late case-deletion response must not remove a same-ID case
// or OCR draft belonging to the newly signed-in account.
vm.runInContext('state.user = {id: 99, username: "owner-99"}; renderCases([{id: 41, title: "Old A"}]); state.caseId = "41";', context);
getElement("caseSelect").value = "41";
const oldAccountDelete = deferredResponse();
context.fetch = async (url, options = {}) => {
  const body = options.body ? JSON.parse(options.body) : {};
  if (url === "/api/cases" && body.action === "delete") return oldAccountDelete.promise;
  throw new Error(`Unexpected route ${url}`);
};
const oldAccountDeleteWork = vm.runInContext('deleteCase()', context);
vm.runInContext('clearLogoutLocalState(); state.user = {id: 100, username: "owner-100"}; renderCases([{id: 41, title: "New A"}]); state.ocrComposerDrafts.set("41", "新账号草稿"); state.caseId = "41";', context);
getElement("caseSelect").value = "41";
oldAccountDelete.resolve(jsonResponse({cases: [], deleted_case: {id: 41, title: "Old A"}}));
await oldAccountDeleteWork;
assert.equal(vm.runInContext('state.ocrComposerDrafts.get("41")', context), "新账号草稿", "old account deletion cannot clear a new account draft with same case ID");
assert.deepEqual(getElement("caseSelect").options.map(option => option.value), ["41"], "old account deletion cannot remove new account's same-ID case option");
console.log("OCR stale confirms and cross-account deletion: PASS");

// A -> B -> A while deletion is pending changes the case generation, but A is
// still the selected composer owner when the successful response arrives.
vm.runInContext('state.user = {id: 100, username: "owner-100"}; renderCases([{id: 41, title: "A"}, {id: 42, title: "B"}]); state.caseId = "41"; state.ocrComposerDrafts.set("41", "A 待删除草稿"); state.ocrComposerCaseId = "41";', context);
getElement("caseSelect").value = "41";
getElement("inputText").value = "A 待删除草稿";
const abaDelete = deferredResponse();
context.fetch = async (url, options = {}) => {
  const body = options.body ? JSON.parse(options.body) : {};
  if (url === "/api/cases" && body.action === "delete") return abaDelete.promise;
  throw new Error(`Unexpected ABA delete route ${url}`);
};
const abaDeleteWork = vm.runInContext('deleteCase()', context);
getElement("caseSelect").value = "42";
vm.runInContext('resetSelectedCaseContext()', context);
getElement("caseSelect").value = "41";
vm.runInContext('resetSelectedCaseContext()', context);
assert.equal(getElement("inputText").value, "A 待删除草稿", "A composer is active again before deletion resolves");
abaDelete.resolve(jsonResponse({cases: [{id: 42, title: "B"}], deleted_case: {id: 41, title: "A"}}));
await abaDeleteWork;
assert.equal(vm.runInContext('state.ocrComposerDrafts.has("41")', context), false, "A -> B -> A must not recreate a deleted OCR draft");
assert.equal(getElement("inputText").value, "", "deleted A composer must clear even when case generation changed");
assert.equal(getElement("caseSelect").value, "", "deleted A must no longer be selected");
console.log("OCR A-B-A deletion cleanup: PASS");

// Two successful deletes can resolve out of order. Each response may carry a
// stale full-case snapshot, so it must remove only its own confirmed target.
vm.runInContext('state.user = {id: 100, username: "owner-100"}; state.deletedCaseIds.clear(); renderCases([{id: 41, title: "A"}, {id: 42, title: "B"}, {id: 43, title: "C"}]); state.caseId = "41";', context);
getElement("caseSelect").value = "41";
const deleteAFirst = deferredResponse();
const deleteBSecond = deferredResponse();
context.fetch = async (url, options = {}) => {
  const body = options.body ? JSON.parse(options.body) : {};
  if (url === "/api/cases" && body.action === "delete") return String(body.case_id) === "41" ? deleteAFirst.promise : deleteBSecond.promise;
  throw new Error(`Unexpected two-delete route ${url}`);
};
const workAFirst = vm.runInContext('deleteCase()', context);
getElement("caseSelect").value = "42";
vm.runInContext('resetSelectedCaseContext()', context);
const workBSecond = vm.runInContext('deleteCase()', context);
deleteBSecond.resolve(jsonResponse({cases: [{id: 43, title: "C"}], deleted_case: {id: 42, title: "B"}}));
await workBSecond;
getElement("caseSelect").value = "43";
vm.runInContext('resetSelectedCaseContext()', context);
getElement("inputText").value = "C 新材料";
deleteAFirst.resolve(jsonResponse({cases: [{id: 42, title: "B"}, {id: 43, title: "C"}], deleted_case: {id: 41, title: "A"}}));
await workAFirst;
assert.deepEqual(getElement("caseSelect").options.map(option => option.value), ["43"], "late A delete must not resurrect already-deleted B from its stale case snapshot");
assert.equal(getElement("caseSelect").value, "43", "late A delete must retain C selection");
assert.equal(getElement("inputText").value, "C 新材料", "late A delete must retain C input");

// A newly created C must survive an earlier A delete response whose case list
// predates C's creation.
vm.runInContext('state.deletedCaseIds.clear(); renderCases([{id: 41, title: "A"}, {id: 42, title: "B"}]); state.caseId = "41";', context);
getElement("caseSelect").value = "41";
const oldDeleteA = deferredResponse();
context.fetch = async (url, options = {}) => {
  const body = options.body ? JSON.parse(options.body) : {};
  if (url === "/api/cases" && body.action === "delete") return oldDeleteA.promise;
  if (url === "/api/cases" && body.action === "create") return jsonResponse({case: {id: 43, title: "New C", notes: ""}});
  if (url === "/api/cases" && !body.action) return jsonResponse({cases: [{id: 41, title: "A"}, {id: 42, title: "B"}, {id: 43, title: "New C"}]});
  if (url === "/api/cases" && body.action === "detail") return jsonResponse({case: {id: 43, title: "New C", notes: ""}, uploads: [], recent_runs: [], run_artifacts: []});
  throw new Error(`Unexpected create-and-delete route ${url}`);
};
const oldDeleteAWork = vm.runInContext('deleteCase()', context);
getElement("caseTitleInput").value = "New C";
await vm.runInContext('createCase()', context);
assert.equal(getElement("caseSelect").value, "43", "new C is selected before old A delete resolves");
getElement("inputText").value = "C 新建后输入";
oldDeleteA.resolve(jsonResponse({cases: [{id: 42, title: "B"}], deleted_case: {id: 41, title: "A"}}));
await oldDeleteAWork;
assert.deepEqual(getElement("caseSelect").options.map(option => option.value), ["42", "43"], "late A delete must not remove newly created C absent from stale response");
assert.equal(getElement("caseSelect").value, "43", "late A delete must retain newly created C selection");
assert.equal(getElement("inputText").value, "C 新建后输入", "late A delete must retain newly created C input");
console.log("OCR concurrent deletions and new-case preservation: PASS");

// A create response can already be waiting on its fresh list when an older
// deletion finishes. Keep C visible while filtering A from that list.
vm.runInContext('state.deletedCaseIds.clear(); renderCases([{id: 41, title: "A"}, {id: 42, title: "B"}]); state.caseId = "41";', context);
getElement("caseSelect").value = "41";
const deleteDuringCreateList = deferredResponse();
const createList = deferredResponse();
let createListStarted = false;
context.fetch = async (url, options = {}) => {
  const body = options.body ? JSON.parse(options.body) : {};
  if (url === "/api/cases" && body.action === "delete") return deleteDuringCreateList.promise;
  if (url === "/api/cases" && body.action === "create") return jsonResponse({case: {id: 44, title: "Concurrent C", notes: ""}});
  if (url === "/api/cases" && !body.action) { createListStarted = true; return createList.promise; }
  if (url === "/api/cases" && body.action === "detail") return jsonResponse({case: {id: 44, title: "Concurrent C", notes: ""}, uploads: [], recent_runs: [], run_artifacts: []});
  throw new Error(`Unexpected concurrent create route ${url}`);
};
const deleteDuringCreateWork = vm.runInContext('deleteCase()', context);
getElement("caseTitleInput").value = "Concurrent C";
const createDuringDeleteWork = vm.runInContext('createCase()', context);
for (let i = 0; i < 5 && !createListStarted; i += 1) await new Promise(resolve => setTimeout(resolve, 0));
assert.equal(createListStarted, true, "new C must have started loading its post-create case list");
deleteDuringCreateList.resolve(jsonResponse({cases: [{id: 42, title: "B"}, {id: 44, title: "Concurrent C"}], deleted_case: {id: 41, title: "A"}}));
await deleteDuringCreateWork;
createList.resolve(jsonResponse({cases: [{id: 41, title: "A"}, {id: 42, title: "B"}, {id: 44, title: "Concurrent C"}]}));
await createDuringDeleteWork;
assert.deepEqual(getElement("caseSelect").options.map(option => option.value), ["42", "44"], "fresh create list may add C but cannot resurrect deleted A");
assert.equal(getElement("caseSelect").value, "44", "new C remains selected after overlapping deletion");
console.log("OCR create-list and delete overlap: PASS");

// Document source attachments remain materials: original download + review/append,
// never a template selector. This exercises the real attachment renderer.
vm.runInContext('renderCaseUploads([{id: 91, purpose: "document_source", original_name: "review.docx", download_url: "/api/uploads/91/download", size_bytes: 100}, {id: 92, purpose: "template", original_name: "template.docx", download_url: "/api/uploads/92/download", size_bytes: 100}])', context);
const documentAttachment = getElement("caseUploadsList").children[0];
const templateAttachment = getElement("caseUploadsList").children[1];
assert.ok(documentAttachment.children.some(node => node.dataset.documentOpenId === "91"));
assert.ok(documentAttachment.children.some(node => node.dataset.documentAppendId === "91"));
assert.ok(documentAttachment.children.some(node => node.href === "/api/uploads/91/download"), "original remains downloadable independently of preview availability");
assert.equal(documentAttachment.children.some(node => node.textContent === "用作模板"), false);
assert.equal(templateAttachment.children.some(node => node.textContent === "用作模板"), true);

// Controller lifecycle boundary: case/account transitions invalidate the import,
// while ordinary image draft clearing does not recursively clear documents.
context.documentClearCalls = 0;
vm.runInContext('documentImportController = {clear() { documentClearCalls += 1; }}; clearOcrDraft();', context);
assert.equal(context.documentClearCalls, 0);
vm.runInContext('resetSelectedCaseContext();', context);
assert.equal(context.documentClearCalls, 1);
vm.runInContext('beginAccountTransition();', context);
assert.equal(context.documentClearCalls, 2);
vm.runInContext('documentImportController = null;', context);
console.log("Document material classification and lifecycle wiring: PASS");

// Competing image entry points must consult the pending-document-save guard
// before clearing either panel or requesting another material/provider.
context.documentClearCalls = 0;
context.documentReplaceChecks = 0;
vm.runInContext('documentImportController = {clear() { documentClearCalls += 1; }, canReplace() { documentReplaceChecks += 1; return false; }};', context);
context.fetch = async (url) => { throw new Error(`No request allowed during document save: ${url}`); };
getElement("ocrImageInput").files = [{name: "replacement.png", type: "image/png", size: 10}];
vm.runInContext('state.ocrDraft = {receipt: "existing-image-draft"};', context);
await vm.runInContext('previewOcrImage()', context);
await vm.runInContext('openOcrMaterial(91)', context);
await vm.runInContext('appendSavedOcrMaterial(91)', context);
assert.equal(context.documentReplaceChecks, 3, "image selection, material opening and attachment append must consult the guard");
assert.equal(context.documentClearCalls, 0, "competing image actions must not discard pending document edits");
assert.equal(vm.runInContext('state.ocrDraft.receipt', context), "existing-image-draft", "rejected action has no image-panel side effects either");
vm.runInContext('resetSelectedCaseContext(); beginAccountTransition();', context);
assert.equal(context.documentClearCalls, 2, "case/account lifecycle invalidation remains unconditional during save");
vm.runInContext('documentImportController = null;', context);
console.log("Document save guards competing image imports: PASS");
