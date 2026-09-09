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
    this.innerHTML = "";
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
    nodes.forEach((node) => this.appendChild(node));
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

console.log("document editor tests passed");
