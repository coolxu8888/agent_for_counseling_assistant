import assert from "node:assert/strict";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const editorModule = require(path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../web-workbench/document-editor.js"));
const { mountDocumentEditor, normalizeDocument, renderDocumentHtml } = editorModule;

class FakeElement {
  constructor(tagName, ownerDocument) {
    this.nodeType = 1;
    this.tagName = tagName.toUpperCase();
    this.ownerDocument = ownerDocument;
    this.children = [];
    this.childNodes = [];
    this.listeners = new Map();
    this.className = "";
    this.textContent = "";
    this._innerHTML = "";
    this.innerHTMLWrites = 0;
    this.hidden = false;
    this.dataset = {};
    this.contentEditable = "false";
    this.value = "";
  }

  append(...nodes) {
    nodes.forEach((node) => this.appendChild(node));
  }

  appendChild(node) {
    this.children.push(node);
    this.childNodes.push(node);
    node.parentNode = this;
    return node;
  }

  removeChild(node) {
    this.children = this.children.filter((item) => item !== node);
    this.childNodes = this.childNodes.filter((item) => item !== node);
    node.parentNode = null;
  }

  replaceChildren(...nodes) {
    this.children = [];
    this.childNodes = [];
    this._innerHTML = "";
    nodes.forEach((node) => this.appendChild(node));
  }

  set innerHTML(value) {
    this._innerHTML = String(value);
    this.innerHTMLWrites += 1;
    this.children = [];
    this.childNodes = [];
  }

  get innerHTML() {
    return this._innerHTML;
  }

  setAttribute(name, value) {
    this[name] = String(value);
  }

  getAttribute(name) {
    return this[name] ?? null;
  }

  addEventListener(type, handler) {
    const handlers = this.listeners.get(type) || [];
    handlers.push(handler);
    this.listeners.set(type, handlers);
  }

  removeEventListener(type, handler) {
    this.listeners.set(type, (this.listeners.get(type) || []).filter((item) => item !== handler));
  }

  dispatchEvent(event) {
    (this.listeners.get(event.type) || []).forEach((handler) => handler(event));
    return true;
  }

  focus() {}

  click() {
    this.dispatchEvent({ type: "click", preventDefault() {} });
  }
}

class FakeTextNode {
  constructor(value, ownerDocument) {
    this.nodeType = 3;
    this.nodeValue = value;
    this.textContent = value;
    this.ownerDocument = ownerDocument;
    this.childNodes = [];
    this.children = [];
  }
}

class FakeDocument {
  createElement(tagName) {
    return new FakeElement(tagName, this);
  }

  createTextNode(value) {
    return new FakeTextNode(value, this);
  }

  execCommand() {
    return true;
  }
}

function documentFixture(revision = 0, text = "初始内容") {
  return {
    schema: "web-workbench-document/v1",
    document_id: "run-editor",
    revision,
    updated_at: "2026-09-09T00:00:00+00:00",
    template_ref: null,
    blocks: [{ type: "paragraph", runs: [{ text, marks: [] }] }],
  };
}

function paragraphNode(doc, text) {
  const paragraph = doc.createElement("p");
  const textNode = doc.createTextNode(text);
  paragraph.appendChild(textNode);
  return paragraph;
}

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((resolvePromise, rejectPromise) => {
    resolve = resolvePromise;
    reject = rejectPromise;
  });
  return { promise, resolve, reject };
}

async function waitFor(predicate, message, timeoutMs = 1000) {
  const started = Date.now();
  while (!predicate()) {
    if (Date.now() - started > timeoutMs) throw new Error(message);
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
}

assert.equal(normalizeDocument({ ...documentFixture(), blocks: [] }).blocks.length, 0);
assert.match(renderDocumentHtml(documentFixture()), /初始内容/);
assert.match(renderDocumentHtml({ ...documentFixture(), blocks: [{ type: "paragraph", runs: [{ text: "重点", marks: ["bold", "italic"] }] }] }), /<strong><em>重点<\/em><\/strong>/);

const documentObject = new FakeDocument();
const container = documentObject.createElement("div");
const saves = [];
const conflicts = [];
const errors = [];
const editor = mountDocumentEditor(container, {
  document: documentFixture(),
  autoSaveMs: 0,
  onSave: ({ document, expectedRevision }) => {
    saves.push({ document, expectedRevision });
    return Promise.resolve({ ...document, revision: expectedRevision + 1 });
  },
  onConflict: (payload) => conflicts.push(payload),
  onError: (error) => errors.push(error),
  confirm: () => true,
  onRegenerate: ({ document, expectedRevision, confirm }) => ({ document, expectedRevision, confirm, status: "PASS" }),
  onDownload: ({ document, revision }) => ({ document, revision, url: "/files/current.docx" }),
});

assert.equal(container.children.length, 1);
const root = container.children[0];
const surface = root.children[1];
assert.equal(surface.contentEditable, "true");
assert.ok(root.children[0].children.length >= 10, "toolbar exposes formatting and document actions");

surface.replaceChildren(paragraphNode(documentObject, "修改后的中文内容"));
surface.dispatchEvent({ type: "input" });
await new Promise((resolve) => setTimeout(resolve, 5));
assert.equal(saves.length, 1, "input schedules an automatic save");
assert.equal(saves[0].document.blocks[0].runs[0].text, "修改后的中文内容");
assert.equal(saves[0].expectedRevision, 0);
assert.equal(editor.getDocument().revision, 1);

surface.replaceChildren(paragraphNode(documentObject, "第二次修改"));
surface.dispatchEvent({ type: "input" });
assert.equal(editor.getDocument().blocks[0].runs[0].text, "第二次修改");
editor.undo();
assert.equal(editor.getDocument().blocks[0].runs[0].text, "修改后的中文内容");
editor.redo();
assert.equal(editor.getDocument().blocks[0].runs[0].text, "第二次修改");
assert.equal(editor.find("修改").count, 1);

const regenerated = await editor.regenerate();
assert.equal(regenerated.confirm, true);
assert.equal(regenerated.document.blocks[0].runs[0].text, "第二次修改");
const downloaded = await editor.download();
assert.equal(downloaded.url, "/files/current.docx");

const conflictEvents = [];
const conflictEditor = mountDocumentEditor(documentObject.createElement("div"), {
  document: documentFixture(),
  onSave: async () => {
    const error = new Error("revision conflict");
    error.current = documentFixture(4, "服务器当前内容");
    throw error;
  },
  onConflict: (payload) => conflictEvents.push(payload),
});
await conflictEditor.save();
assert.equal(conflictEvents.length, 1);
assert.equal(conflictEvents[0].current.revision, 4);
conflictEditor.destroy();

let regenerateCalled = false;
const canceledEditor = mountDocumentEditor(documentObject.createElement("div"), {
  document: documentFixture(),
  confirm: () => false,
  onRegenerate: () => { regenerateCalled = true; },
});
assert.deepEqual(await canceledEditor.regenerate(), { cancelled: true });
assert.equal(regenerateCalled, false);
canceledEditor.destroy();

editor.destroy();
surface.replaceChildren(paragraphNode(documentObject, "销毁后"));
surface.dispatchEvent({ type: "input" });
await new Promise((resolve) => setTimeout(resolve, 5));
assert.equal(saves.length, 1, "destroy clears automatic-save listeners");
assert.equal(conflicts.length, 0);
assert.equal(errors.length, 0);

{
  const firstResponse = deferred();
  const secondResponse = deferred();
  const saveCalls = [];
  const raceContainer = documentObject.createElement("div");
  const raceEditor = mountDocumentEditor(raceContainer, {
    document: documentFixture(),
    autoSaveMs: 100,
    onSave: (payload) => {
      saveCalls.push(payload);
      return saveCalls.length === 1 ? firstResponse.promise : secondResponse.promise;
    },
  });
  const raceSurface = raceContainer.children[0].children[1];
  raceSurface.replaceChildren(paragraphNode(documentObject, "edit-one"));
  raceSurface.dispatchEvent({ type: "input" });
  const saving = raceEditor.save();
  assert.equal(saveCalls.length, 1);
  raceSurface.replaceChildren(paragraphNode(documentObject, "edit-two"));
  raceSurface.dispatchEvent({ type: "input" });
  const renderWritesBeforeResponse = raceSurface.innerHTMLWrites;

  firstResponse.resolve({ ...saveCalls[0].document, revision: 1 });
  await waitFor(() => saveCalls.length === 2, "a changed document should be coalesced behind the active save");

  assert.equal(raceSurface.innerHTMLWrites, renderWritesBeforeResponse, "save responses must not redraw the editing surface");
  assert.equal(raceSurface.childNodes[0].childNodes[0].textContent, "edit-two");
  assert.equal(saveCalls[1].document.blocks[0].runs[0].text, "edit-two");
  assert.equal(saveCalls[1].expectedRevision, 1);
  secondResponse.resolve({ ...saveCalls[1].document, revision: 2 });
  await saving;
  await new Promise((resolve) => setTimeout(resolve, 120));
  assert.equal(saveCalls.length, 2, "the pending auto-save timer must not duplicate the coalesced save");
  assert.equal(raceEditor.getDocument().blocks[0].runs[0].text, "edit-two");
  assert.equal(raceEditor.getDocument().revision, 2);
  raceEditor.destroy();
}

{
  const saveCalls = [];
  const dedupeContainer = documentObject.createElement("div");
  const dedupeEditor = mountDocumentEditor(dedupeContainer, {
    document: documentFixture(),
    autoSaveMs: 20,
    onSave: async (payload) => {
      saveCalls.push(payload);
      return { ...payload.document, revision: payload.expectedRevision + 1 };
    },
  });
  const dedupeSurface = dedupeContainer.children[0].children[1];
  dedupeSurface.replaceChildren(paragraphNode(documentObject, "manual-save"));
  dedupeSurface.dispatchEvent({ type: "input" });
  await dedupeEditor.save();
  await new Promise((resolve) => setTimeout(resolve, 40));
  assert.equal(saveCalls.length, 1, "manual save must consume the pending automatic save");
  dedupeEditor.destroy();
}

{
  const saveCalls = [];
  const historyContainer = documentObject.createElement("div");
  const historyEditor = mountDocumentEditor(historyContainer, {
    document: documentFixture(),
    autoSaveMs: 0,
    onSave: async (payload) => {
      saveCalls.push(payload);
      return { ...payload.document, revision: payload.expectedRevision + 1 };
    },
  });
  const historySurface = historyContainer.children[0].children[1];
  historySurface.replaceChildren(paragraphNode(documentObject, "已保存编辑"));
  historySurface.dispatchEvent({ type: "input" });
  await historyEditor.save();
  assert.equal(saveCalls.length, 1);
  assert.equal(historyEditor.getDocument().revision, 1);

  historyEditor.undo();
  assert.equal(historyEditor.getDocument().blocks[0].runs[0].text, "初始内容");
  assert.equal(historyEditor.getDocument().revision, 1, "undo must preserve the latest server revision");
  await waitFor(() => historyEditor.getDocument().revision === 2, "undo should trigger a save");
  assert.equal(saveCalls[1].expectedRevision, 1);

  historyEditor.redo();
  assert.equal(historyEditor.getDocument().blocks[0].runs[0].text, "已保存编辑");
  assert.equal(historyEditor.getDocument().revision, 2, "redo must preserve the latest server revision");
  await waitFor(() => historyEditor.getDocument().revision === 3, "redo should trigger a save");
  assert.equal(saveCalls[2].expectedRevision, 2);

  historyEditor.setDocument(documentFixture(8, "历史重开内容"));
  historyEditor.undo();
  historyEditor.redo();
  assert.equal(historyEditor.getDocument().blocks[0].runs[0].text, "历史重开内容");
  assert.equal(historyEditor.getDocument().revision, 8, "setDocument must reopen with a fresh local history");
  historyEditor.destroy();
}

{
  const oldResponse = deferred();
  const saveCalls = [];
  const reopenContainer = documentObject.createElement("div");
  const reopenEditor = mountDocumentEditor(reopenContainer, {
    document: documentFixture(),
    autoSaveMs: 100,
    onSave: (payload) => {
      saveCalls.push(payload);
      if (saveCalls.length === 1) return oldResponse.promise;
      return Promise.resolve({ ...payload.document, revision: payload.expectedRevision + 1 });
    },
  });
  const reopenSurface = reopenContainer.children[0].children[1];
  reopenSurface.replaceChildren(paragraphNode(documentObject, "旧请求内容"));
  reopenSurface.dispatchEvent({ type: "input" });
  const oldSaving = reopenEditor.save();
  reopenEditor.setDocument(documentFixture(7, "新载入内容"));
  oldResponse.resolve({ ...saveCalls[0].document, revision: 1 });
  await oldSaving;
  assert.equal(reopenEditor.getDocument().blocks[0].runs[0].text, "新载入内容");
  assert.equal(reopenEditor.getDocument().revision, 7, "a late save response must not replace setDocument state");
  reopenEditor.destroy();
}

{
  const lateResponse = deferred();
  const destroyErrors = [];
  const destroyContainer = documentObject.createElement("div");
  const destroyEditor = mountDocumentEditor(destroyContainer, {
    document: documentFixture(),
    onSave: () => lateResponse.promise,
    onError: (error) => destroyErrors.push(error),
  });
  const destroySurface = destroyContainer.children[0].children[1];
  destroySurface.replaceChildren(paragraphNode(documentObject, "销毁前编辑"));
  destroySurface.dispatchEvent({ type: "input" });
  const lateSaving = destroyEditor.save();
  destroyEditor.destroy();
  lateResponse.resolve(documentFixture(1, "迟到响应"));
  await lateSaving;
  assert.equal(destroyEditor.getDocument().revision, 0);
  assert.equal(destroyEditor.getDocument().blocks[0].runs[0].text, "销毁前编辑");
  assert.equal(destroyErrors.length, 0);
}

{
  const regenerateContainer = documentObject.createElement("div");
  const regenerateEditor = mountDocumentEditor(regenerateContainer, {
    document: documentFixture(2, "重新生成内容"),
    confirm: () => true,
    onRegenerate: async () => ({ status: "PASS", revision: 3 }),
  });
  await regenerateEditor.regenerate();
  assert.equal(regenerateEditor.getDocument().revision, 3, "regenerate must synchronize the returned revision");
  assert.equal(regenerateEditor.getDocument().blocks[0].runs[0].text, "重新生成内容");
  regenerateEditor.destroy();
}

{
  const compositionSaves = [];
  const compositionContainer = documentObject.createElement("div");
  const compositionEditor = mountDocumentEditor(compositionContainer, {
    document: documentFixture(),
    autoSaveMs: 0,
    onSave: async (payload) => {
      compositionSaves.push(payload);
      return { ...payload.document, revision: payload.expectedRevision + 1 };
    },
  });
  const compositionSurface = compositionContainer.children[0].children[1];
  compositionSurface.dispatchEvent({ type: "compositionstart" });
  compositionSurface.replaceChildren(paragraphNode(documentObject, "中文输入中"));
  compositionSurface.dispatchEvent({ type: "input" });
  await new Promise((resolve) => setTimeout(resolve, 5));
  assert.equal(compositionSaves.length, 0, "composition updates must not auto-save before compositionend");
  compositionSurface.dispatchEvent({ type: "compositionend" });
  await waitFor(() => compositionSaves.length === 1, "compositionend should schedule the completed input");
  assert.equal(compositionEditor.getDocument().blocks[0].runs[0].text, "中文输入中");
  compositionEditor.destroy();
}

console.log("document editor tests passed");
