import assert from "node:assert/strict";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const { create } = require(path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../web-workbench/document-import.js"));

class Element {
  constructor() {
    this.value = ""; this.textContent = ""; this.hidden = false; this.disabled = false;
    this.readOnly = false; this.href = ""; this.src = ""; this.files = [];
    this.dataset = {}; this.listeners = new Map(); this.children = [];
    this.classList = { toggle() {} };
  }
  addEventListener(type, fn) { this.listeners.set(type, fn); }
  click() { return this.listeners.get("click")?.({ preventDefault() {} }); }
  change() { return this.listeners.get("change")?.({ target: this }); }
  input() { return this.listeners.get("input")?.({ target: this }); }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  setAttribute(name, value) { this[name] = value; }
}

const ids = ["documentFileInput", "documentStatus", "documentReviewPanel", "documentFilename", "documentPageCount", "documentPageSelect", "documentPrevButton", "documentNextButton", "documentPreviewImage", "documentOpenImageLink", "documentZoomButton", "documentPageText", "documentPageState", "documentWarnings", "documentOcrCount", "documentRecognizeAllButton", "documentRecognizePageButton", "documentStopButton", "documentConfirmButton", "documentCancelButton", "documentAppendButton", "documentDownloadLink", "documentWordNotice"];
const page = (number, text, requires_ocr = false) => ({ page_number: number, text, image_base64: "aGVsbG8=", width: 800, height: 1000, requires_ocr, method: requires_ocr ? "ocr_required" : "native" });
const draft = (pages) => ({ status: "success", draft: { filename: "notes.pdf", content_type: "application/pdf", source_sha256: "a".repeat(64), size_bytes: 100, pages, warnings: [], receipt: "signed", expires_at: "2099-01-01T00:00:00Z" } });
function deferred() { let resolve; let reject; const promise = new Promise((yes, no) => { resolve = yes; reject = no; }); return { promise, resolve, reject }; }
function setup(handler = async (url, payload) => url.endsWith("preview") ? draft([page(1, "first"), page(2, "second")]) : ({ status: "success", upload: { id: 7, purpose: "document_source", case_id: 1, confirmed_text: payload.pages.filter(p => p.text.trim()).map(p => `【第 ${p.page_number} 页】\n${p.text}`).join("\n\n"), download_url: "/api/download/7", source_manifest: {} } })) {
  const nodes = Object.fromEntries(ids.map((id) => [id, new Element()]));
  let generation = 1; let caseGeneration = 1; let caseId = "1"; let append = "before"; let appends = 0; let refreshes = 0;
  const adapter = {
    document: { createElement: () => new Element() }, getElement: (id) => nodes[id],
    currentUser: () => ({ id: 3 }), currentCaseId: () => caseId,
    captureAccountContext: () => ({ generation, identity: "3", caseGeneration }),
    isAccountContextCurrent: (ctx) => ctx.generation === generation,
    caseGeneration: () => caseGeneration,
    fileToBase64: async () => "ZmlsZQ==", postJson: handler, getJson: handler,
    appendOcrText: (text) => { append += `\n\n${text}`; appends++; return true; },
    loadCaseDetail: async () => { refreshes++; },
    safeErrorMessage: (err, fallback) => err.message || fallback,
    formatBytes: (bytes) => `${bytes} B`, clearImageDraft() {},
  };
  const controller = create(adapter); controller.bind();
  return { nodes, controller, adapter, get append() { return append; }, get appends() { return appends; }, get refreshes() { return refreshes; }, switchCase(value = "2") { caseId = value; caseGeneration++; }, switchAccount() { generation++; } };
}
function file(name = "notes.pdf", type = "application/pdf", size = 100) { return { name, type, size }; }

// Mutation caught: navigating replaces, rather than retains, an edited physical page.
{
  const x = setup(); x.nodes.documentFileInput.files = [file()]; await x.controller.preview();
  assert.equal(x.nodes.documentPageCount.textContent, "第 1 / 2 页");
  x.nodes.documentPageText.value = "edited first"; x.nodes.documentPageText.input();
  x.nodes.documentNextButton.click(); assert.equal(x.nodes.documentPageText.value, "second");
  x.nodes.documentPrevButton.click(); assert.equal(x.nodes.documentPageText.value, "edited first");
  await x.controller.confirm(); assert.equal(x.append, "before\n\n【第 1 页】\nedited first\n\n【第 2 页】\nsecond"); assert.equal(x.appends, 1); assert.equal(x.refreshes, 1);
  await x.controller.confirm(); assert.equal(x.appends, 1);
}

// Mutation caught: implicit OCR, partial OCR confirmation, or failed-page text loss.
{
  let fail = true; const calls = [];
  const x = setup(async (url, payload) => {
    calls.push(url);
    if (url.endsWith("preview")) return draft([page(1, "native"), page(2, "", true), page(3, "", true)]);
    if (url.endsWith("recognize-page")) {
      if (payload.page_number === 3 && fail) { fail = false; throw Error("provider failed"); }
      return { status: "success", page: { page_number: payload.page_number, text: `ocr ${payload.page_number}`, ocr_receipt: `r${payload.page_number}` } };
    }
    assert.deepEqual(payload.pages.map((p) => p.ocr_receipt || ""), ["", "r2", "r3"]);
    return { status: "success", upload: { purpose: "document_source", case_id: 1, confirmed_text: "【第 1 页】\nnative\n\n【第 2 页】\nocr 2\n\n【第 3 页】\nocr 3" } };
  });
  x.nodes.documentFileInput.files = [file()]; await x.controller.preview();
  assert.equal(calls.length, 1); assert.equal(x.nodes.documentOcrCount.textContent.includes("2"), true);
  await x.controller.confirm(); assert.equal(calls.length, 1);
  await x.controller.recognizeAll(); assert.equal(calls.filter((p) => p.endsWith("recognize-page")).length, 2);
  await x.controller.confirm(); assert.equal(x.appends, 0);
  x.nodes.documentPageSelect.value = "2"; x.nodes.documentPageSelect.change(); assert.equal(x.nodes.documentPageText.value, "ocr 2");
  x.nodes.documentPageSelect.value = "3"; x.nodes.documentPageSelect.change(); await x.controller.recognizePage();
  await x.controller.confirm(); assert.equal(x.appends, 1);
}

// Mutation caught: wrong source/extension, oversize, or malformed server sequence accepted.
{
  const x = setup(async () => draft([page(2, "wrong")]));
  x.nodes.documentFileInput.files = [file()]; await x.controller.preview();
  assert.equal(x.nodes.documentReviewPanel.hidden, true);
  x.nodes.documentFileInput.files = [file("big.pdf", "application/pdf", 8 * 1024 * 1024 + 1)]; await x.controller.preview();
  assert.equal(x.nodes.documentStatus.dataset.state, "error");
}

// Mutation caught: browser-empty MIME rejects a valid legacy Word file.
{
  const x = setup(async () => ({ ...draft([page(1, "legacy")]), draft: { ...draft([page(1, "legacy")]).draft, filename: "legacy.doc", content_type: "application/msword" } }));
  x.nodes.documentFileInput.files = [file("legacy.doc", "", 100)]; await x.controller.preview();
  assert.equal(x.nodes.documentReviewPanel.hidden, false);
  assert.equal(x.nodes.documentWordNotice.hidden, false);
}

// Mutation caught: header text pushes an otherwise short-enough page over the server's 50000-character final-text limit.
{
  const x = setup(async () => draft([page(1, "x".repeat(49999))]));
  x.nodes.documentFileInput.files = [file()]; await x.controller.preview();
  assert.equal(x.nodes.documentConfirmButton.disabled, true);
}

// Mutation caught: an obsolete response crosses a cancel/account/case ABA boundary.
{
  const request = deferred(); const x = setup(async () => request.promise);
  x.nodes.documentFileInput.files = [file()]; const pending = x.controller.preview(); x.controller.clear(); request.resolve(draft([page(1, "late")])); await pending;
  assert.equal(x.nodes.documentReviewPanel.hidden, true);
  const second = deferred(); x.adapter.postJson = async () => second.promise;
  x.nodes.documentFileInput.files = [file()]; const p2 = x.controller.preview(); x.switchCase("2"); x.switchCase("1"); second.resolve(draft([page(1, "late case")])); await p2;
  assert.equal(x.nodes.documentReviewPanel.hidden, true);
}

// Mutation caught: an obsolete account response restores a previous user's draft.
{
  const pending = deferred(); const x = setup(async () => pending.promise);
  x.nodes.documentFileInput.files = [file()]; const operation = x.controller.preview();
  x.switchAccount(); pending.resolve(draft([page(1, "private text")])); await operation;
  assert.equal(x.nodes.documentReviewPanel.hidden, true);
}

// Mutation caught: stop still sends page 3, or a late page-2 response overwrites retained page-1 edits.
{
  const pending = deferred(); const calls = [];
  const x = setup(async (url, payload) => {
    if (url.endsWith("preview")) return draft([page(1, "", true), page(2, "", true), page(3, "", true)]);
    calls.push(payload.page_number);
    if (payload.page_number === 1) return { status: "success", page: { page_number: 1, text: "recognized one", ocr_receipt: "r1" } };
    return pending.promise;
  });
  x.nodes.documentFileInput.files = [file()]; await x.controller.preview();
  const operation = x.controller.recognizeAll();
  await Promise.resolve(); await Promise.resolve();
  x.controller.stop();
  pending.resolve({ status: "success", page: { page_number: 2, text: "late", ocr_receipt: "r2" } });
  await operation;
  assert.deepEqual(calls, [1, 2]);
  x.nodes.documentPageSelect.value = "1"; x.nodes.documentPageSelect.change();
  assert.equal(x.nodes.documentPageText.value, "recognized one");
  x.nodes.documentPageSelect.value = "2"; x.nodes.documentPageSelect.change();
  assert.equal(x.nodes.documentPageText.value, "");
}

// Mutation caught: a failed confirmation erases edits, or an expired receipt clears its preview.
{
  let failure = Object.assign(Error("expired"), { code: "receipt_invalid" });
  const x = setup(async (url) => {
    if (url.endsWith("preview")) return draft([page(1, "original")]);
    throw failure;
  });
  x.nodes.documentFileInput.files = [file()]; await x.controller.preview();
  x.nodes.documentPageText.value = "my correction"; x.nodes.documentPageText.input();
  await x.controller.confirm();
  assert.equal(x.nodes.documentPageText.value, "my correction");
  assert.equal(x.nodes.documentPreviewImage.hidden, false);
  assert.equal(x.nodes.documentStatus.textContent.includes("重新导入"), true);
  assert.equal(x.appends, 0);
}

// Mutation caught: a confirm request allows a second click or edits while awaiting save.
{
  const pending = deferred(); const sent = [];
  const x = setup(async (url, payload) => {
    if (url.endsWith("preview")) return draft([page(1, "original")]);
    sent.push(payload); return pending.promise;
  });
  x.nodes.documentFileInput.files = [file()]; await x.controller.preview();
  const confirming = x.controller.confirm();
  assert.equal(x.nodes.documentPageText.readOnly, true);
  assert.equal(x.nodes.documentStopButton.hidden, true, "saving is not a stoppable OCR operation");
  assert.equal(x.nodes.documentCancelButton.disabled, true, "confirmation locks local discard until the server replies");
  assert.equal(x.nodes.documentFileInput.disabled, true, "confirmation locks replacement selection");
  x.controller.stop();
  x.nodes.documentPageText.value = "too late"; x.nodes.documentPageText.input();
  await x.controller.confirm(); assert.equal(sent.length, 1);
  assert.equal(sent[0].pages[0].text, "original");
  pending.reject(Error("temporary failure")); await confirming;
  assert.equal(x.nodes.documentPageText.value, "original");
  assert.equal(x.nodes.documentPageText.readOnly, false);
  assert.equal(x.nodes.documentCancelButton.disabled, false);
  assert.equal(x.nodes.documentFileInput.disabled, false);
}

// Mutation caught: material text is confused with re-extraction or offered editable review.
{
  const x = setup(async () => ({ status: "success", upload: { id: 9, purpose: "document_source", case_id: 1, original_name: "notes.pdf", confirmed_text: "【第 1 页】\nsaved version", download_url: "/api/uploads/9/download" }, pages: [{ ...page(1, "saved version"), method: "native", preview_text: "re-extracted text", saved_text: "saved version" }], warnings: [] }));
  await x.controller.openMaterial(9);
  assert.equal(x.nodes.documentPageText.value, "saved version");
  assert.equal(x.nodes.documentPageText.readOnly, true);
  assert.equal(x.nodes.documentDownloadLink.href, "/api/uploads/9/download");
  x.controller.appendOpenedMaterial(); x.controller.appendOpenedMaterial();
  assert.equal(x.appends, 1);
  assert.equal(x.append, "before\n\n【第 1 页】\nsaved version");
}

// Mutation caught: unsafe download URLs become clickable on a malformed material response.
{
  const x = setup(async () => ({ status: "success", upload: { id: 9, purpose: "document_source", case_id: 1, original_name: "notes.pdf", confirmed_text: "saved", download_url: "//evil.test/x" }, pages: [page(1, "saved")], warnings: [] }));
  await x.controller.openMaterial(9);
  assert.equal(x.nodes.documentReviewPanel.hidden, true);
  assert.equal(x.nodes.documentStatus.dataset.state, "error");
}

// Mutation caught: malformed saved material is displayed/appended under the wrong owner/id or without confirmed text.
for (const change of [
  { upload: { id: 10 } }, { upload: { user_id: 4 } },
  { upload: { confirmed_text: undefined } }, { upload: { confirmed_text: "" } },
  { upload: { download_url: "/\n/evil.test/x" } },
  { warnings: [{}] }, { pages: [{ ...page(1, "saved"), requires_ocr: true }] },
  { pages: [{ ...page(1, "saved"), image_base64: "invalid" }] },
]) {
  const valid = { status: "success", upload: { id: 9, user_id: 3, purpose: "document_source", case_id: 1, original_name: "notes.pdf", confirmed_text: "【第 1 页】\nsaved", download_url: "/api/uploads/9/download" }, pages: [page(1, "saved")], warnings: [] };
  const x = setup(async () => ({ ...valid, ...change, upload: { ...valid.upload, ...change.upload } }));
  await x.controller.openMaterial(9); x.controller.appendOpenedMaterial();
  assert.equal(x.nodes.documentReviewPanel.hidden, true, `malformed material must not display: ${JSON.stringify(change)}`);
  assert.equal(x.appends, 0);
}

// Mutation caught: a dispatched request reopens or appends across account/case ABA or explicit cancel.
for (const action of ["preview", "confirm", "material"]) {
  for (const transition of ["case", "account", "cancel"]) {
    const pending = deferred(); let sent = false;
    const x = setup(async (url) => {
      if (url.endsWith("preview") && action !== "preview") return draft([page(1, "old private text")]);
      sent = true; return pending.promise;
    });
    x.nodes.documentFileInput.files = [file()];
    if (action === "confirm") await x.controller.preview();
    const work = action === "preview" ? x.controller.preview() : action === "confirm" ? x.controller.confirm() : x.controller.openMaterial(9);
    await Promise.resolve(); await Promise.resolve();
    assert.equal(sent, true, "race must occur after request dispatch");
    if (transition === "case") { x.switchCase("2"); x.switchCase("1"); }
    if (transition === "account") x.switchAccount();
    x.controller.clear();
    pending.resolve(action === "preview" ? draft([page(1, "late")]) : { status: "success", upload: { id: 9, purpose: "document_source", case_id: 1, original_name: "notes.pdf", confirmed_text: "【第 1 页】\nold private text", download_url: "/api/uploads/9/download" }, pages: [page(1, "old private text")], warnings: [] });
    await work;
    assert.equal(x.nodes.documentReviewPanel.hidden, true);
    assert.equal(x.nodes.documentPageText.value, "");
    assert.equal(x.appends, 0);
    assert.equal(x.refreshes, 0);
  }
}

// Mutation caught: OCR overwrites a user edit made on the active page while its response is pending.
{
  const pending = deferred();
  const x = setup(async (url) => url.endsWith("preview") ? draft([page(1, "native"), page(2, "", true)]) : pending.promise);
  x.nodes.documentFileInput.files = [file()]; await x.controller.preview();
  const work = x.controller.recognizeAll();
  assert.equal(x.nodes.documentPageText.readOnly, true);
  x.nodes.documentPageText.value = "blocked edit"; x.nodes.documentPageText.input();
  x.nodes.documentPrevButton.click();
  assert.equal(x.nodes.documentPageText.readOnly, false);
  x.nodes.documentPageText.value = "retained native revision"; x.nodes.documentPageText.input();
  pending.resolve({ status: "success", page: { page_number: 2, text: "recognized", ocr_receipt: "r2" } }); await work;
  assert.equal(x.nodes.documentPageText.value, "retained native revision");
  x.nodes.documentNextButton.click(); assert.equal(x.nodes.documentPageText.value, "recognized");
}

// Mutation caught: reopening saved OCR pages silently invokes a provider or loses retained blank page numbering.
{
  let calls = 0;
  const x = setup(async (url) => {
    assert.equal(url, "/api/documents/materials/9"); calls++;
    return { status: "success", upload: { id: 9, purpose: "document_source", case_id: 1, original_name: "notes.pdf", confirmed_text: "【第 2 页】\nsaved OCR revision", download_url: "/api/uploads/9/download" }, pages: [{ ...page(1, ""), method: "blank" }, { ...page(2, "saved OCR revision"), method: "ocr" }], warnings: ["<script>not executable</script>"] };
  });
  await x.controller.openMaterial(9); await x.controller.recognizeAll();
  assert.equal(x.nodes.documentPageCount.textContent, "第 1 / 2 页");
  x.nodes.documentNextButton.click();
  assert.equal(x.nodes.documentPageText.value, "saved OCR revision");
  assert.equal(x.nodes.documentWarnings.textContent, "<script>not executable</script>");
  x.controller.appendOpenedMaterial(); assert.equal(x.appends, 1); assert.equal(calls, 1);
}

// Mutation caught: owner-mismatched confirmation is appended to the current user's composer.
{
  const x = setup(async (url) => url.endsWith("preview") ? draft([page(1, "text")]) :
    { status: "success", upload: { purpose: "document_source", user_id: 999, case_id: 1, confirmed_text: "other owner" } });
  x.nodes.documentFileInput.files = [file()]; await x.controller.preview(); await x.controller.confirm();
  assert.equal(x.appends, 0);
  assert.equal(x.nodes.documentPageText.value, "text");
}

// Mutation caught: clearing a draft renders an undefined status rather than an empty status.
{
  const x = setup();
  assert.equal(x.nodes.documentStatus.textContent, "");
}

// Mutation caught: a successful response for different text is trusted instead of retaining the pending edits.
for (const confirmedText of ["wrong saved version", "x".repeat(50001)]) {
  const x = setup(async (url) => url.endsWith("preview") ? draft([page(1, "my revision")]) :
    { status: "success", upload: { purpose: "document_source", case_id: 1, confirmed_text: confirmedText } });
  x.nodes.documentFileInput.files = [file()]; await x.controller.preview(); await x.controller.confirm();
  assert.equal(x.appends, 0);
  assert.equal(x.nodes.documentPageText.value, "my revision");
}

// Mutation caught: saved page text and appendable canonical text disagree.
{
  const x = setup(async () => ({ status: "success", upload: { id: 9, purpose: "document_source", case_id: 1, original_name: "notes.pdf", confirmed_text: "【第 1 页】\nother revision", download_url: "/api/uploads/9/download" }, pages: [page(1, "saved version")], warnings: [] }));
  await x.controller.openMaterial(9); x.controller.appendOpenedMaterial();
  assert.equal(x.nodes.documentReviewPanel.hidden, true);
  assert.equal(x.appends, 0);
}

// Mutation caught: valid localized filenames or uppercase extensions are rejected after server sanitization.
for (const [original, sanitized, contentType] of [
  ["咨询记录（第1次）.docx", "咨询记录_第1次_.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"],
  ["SESSION.PDF", "SESSION.pdf", "application/pdf"],
]) {
  const x = setup(async () => ({ ...draft([page(1, "notes")]), draft: { ...draft([page(1, "notes")]).draft, filename: sanitized, content_type: contentType } }));
  x.nodes.documentFileInput.files = [file(original, contentType)]; await x.controller.preview();
  assert.equal(x.nodes.documentReviewPanel.hidden, false);
  assert.equal(x.nodes.documentFilename.textContent, sanitized);
}

// Mutation caught: competing import/material entry points discard edited text while a save can still fail.
for (const entry of ["preview", "openMaterial", "appendSavedMaterial"]) {
  const pending = deferred(); const routes = [];
  const x = setup(async (url) => {
    routes.push(url);
    if (url.endsWith("preview")) return draft([page(1, "original")]);
    if (url.endsWith("confirm")) return pending.promise;
    throw Error("replacement should not be requested");
  });
  x.nodes.documentFileInput.files = [file()]; await x.controller.preview();
  x.nodes.documentPageText.value = "unsaved human correction"; x.nodes.documentPageText.input();
  const confirming = x.controller.confirm();
  x.nodes.documentFileInput.files = [file("replacement.pdf")];
  await x.controller[entry](9);
  assert.equal(x.nodes.documentReviewPanel.hidden, false, `${entry} must keep pending draft visible`);
  assert.equal(x.nodes.documentPageText.value, "unsaved human correction");
  assert.match(x.nodes.documentStatus.textContent, /保存.*等待|等待.*保存/);
  assert.deepEqual(routes, ["/api/documents/preview", "/api/documents/confirm"]);
  pending.reject(Error("temporary save failure")); await confirming;
  assert.equal(x.nodes.documentPageText.value, "unsaved human correction");
  assert.equal(x.nodes.documentPageText.readOnly, false);
  assert.equal(x.nodes.documentConfirmButton.disabled, false);
  assert.equal(x.appends, 0);
}

console.log("document import frontend tests passed");
