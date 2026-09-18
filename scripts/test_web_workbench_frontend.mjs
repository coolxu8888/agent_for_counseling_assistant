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
