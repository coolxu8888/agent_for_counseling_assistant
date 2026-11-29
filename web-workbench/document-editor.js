(function attachWorkbenchDocumentEditor(root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.WorkbenchDocumentEditor = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function createWorkbenchDocumentEditor() {
  "use strict";

  const SCHEMA = "web-workbench-document/v1";
  const MARKS = new Set(["bold", "italic"]);

  function clone(value) {
    return JSON.parse(JSON.stringify(value));
  }

  function nowIso() {
    return new Date().toISOString();
  }

  function requiredString(value, field) {
    if (typeof value !== "string" || !value.trim()) {
      throw new Error(`${field} must be a non-empty string.`);
    }
    return value;
  }

  function normalizeRuns(value) {
    if (!Array.isArray(value)) throw new Error("runs must be a list.");
    const runs = [];
    value.forEach((run) => {
      if (!run || typeof run !== "object" || typeof run.text !== "string") {
        throw new Error("Each run must contain string text.");
      }
      const marks = Array.isArray(run.marks) ? [...new Set(run.marks)] : [];
      if (marks.some((mark) => !MARKS.has(mark))) {
        throw new Error("Inline marks must contain only bold or italic.");
      }
      marks.sort();
      if (runs.length && JSON.stringify(runs[runs.length - 1].marks) === JSON.stringify(marks)) {
        runs[runs.length - 1].text += run.text;
      } else {
        runs.push({ text: run.text, marks });
      }
    });
    return runs;
  }

  function normalizeBlock(block) {
    if (!block || typeof block !== "object") throw new Error("Each block must be an object.");
    if (block.type === "paragraph" || block.type === "heading") {
      const result = { type: block.type, runs: normalizeRuns(block.runs || []) };
      if (block.type === "heading") {
        if (![1, 2, 3].includes(block.level)) throw new Error("Heading level must be 1, 2, or 3.");
        result.level = block.level;
      }
      return result;
    }
    if (block.type === "list") {
      if (typeof block.ordered !== "boolean" || !Array.isArray(block.items)) {
        throw new Error("List requires ordered and items.");
      }
      return { type: "list", ordered: block.ordered, items: block.items.map(normalizeRuns) };
    }
    if (block.type === "table") {
      if (!Array.isArray(block.rows)) throw new Error("Table rows must be a list.");
      return { type: "table", rows: block.rows.map((row) => {
        if (!Array.isArray(row)) throw new Error("Each table row must be a list.");
        return row.map(normalizeRuns);
      }) };
    }
    throw new Error(`Unsupported document block type: ${String(block.type)}.`);
  }

  function normalizeDocument(document) {
    if (!document || typeof document !== "object") throw new Error("Document must be an object.");
    if (document.schema !== SCHEMA) throw new Error(`Document schema must be ${SCHEMA}.`);
    const documentId = requiredString(document.document_id, "document_id");
    if (!Number.isInteger(document.revision) || document.revision < 0) {
      throw new Error("revision must be a non-negative integer.");
    }
    const updatedAt = requiredString(document.updated_at, "updated_at");
    if (Number.isNaN(Date.parse(updatedAt))) throw new Error("updated_at must be ISO 8601.");
    if (document.template_ref !== null && document.template_ref !== undefined && typeof document.template_ref !== "string") {
      throw new Error("template_ref must be a string or null.");
    }
    if (!Array.isArray(document.blocks)) throw new Error("blocks must be a list.");
    return {
      schema: SCHEMA,
      document_id: documentId,
      revision: document.revision,
      updated_at: updatedAt,
      template_ref: document.template_ref ?? null,
      blocks: document.blocks.map(normalizeBlock),
    };
  }

  function escapeHtml(value) {
    return String(value)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function runsToHtml(runs) {
    return runs.map((run) => {
      let content = escapeHtml(run.text).replaceAll("\n", "<br>");
      if (run.marks.includes("italic")) content = `<em>${content}</em>`;
      if (run.marks.includes("bold")) content = `<strong>${content}</strong>`;
      return content;
    }).join("");
  }

  function renderDocumentHtml(document) {
    const normalized = normalizeDocument(document);
    return normalized.blocks.map((block) => {
      if (block.type === "paragraph") return `<p>${runsToHtml(block.runs)}</p>`;
      if (block.type === "heading") return `<h${block.level}>${runsToHtml(block.runs)}</h${block.level}>`;
      if (block.type === "list") {
        const tag = block.ordered ? "ol" : "ul";
        return `<${tag}>${block.items.map((item) => `<li>${runsToHtml(item)}</li>`).join("")}</${tag}>`;
      }
      return `<table><tbody>${block.rows.map((row) => `<tr>${row.map((cell) => `<td>${runsToHtml(cell)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
    }).join("");
  }

  function childElements(node) {
    return Array.from(node && node.childNodes ? node.childNodes : []).filter((child) => child.nodeType === 1);
  }

  function inlineRuns(node, inheritedMarks = []) {
    if (!node) return [];
    if (node.nodeType === 3) return node.nodeValue ? [{ text: node.nodeValue, marks: [...inheritedMarks].sort() }] : [];
    const tag = String(node.tagName || "").toLowerCase();
    if (tag === "br") return [{ text: "\n", marks: [...new Set(inheritedMarks)].sort() }];
    const marks = [...inheritedMarks];
    if (tag === "strong" || tag === "b") marks.push("bold");
    if (tag === "em" || tag === "i") marks.push("italic");
    const children = Array.from(node.childNodes || []);
    if (!children.length && typeof node.textContent === "string" && node.textContent) {
      return [{ text: node.textContent, marks: [...new Set(marks)].sort() }];
    }
    return children.flatMap((child) => inlineRuns(child, marks));
  }

  function descendantsByTag(node, tagName) {
    const wanted = String(tagName).toLowerCase();
    const result = [];
    childElements(node).forEach((child) => {
      if (String(child.tagName || "").toLowerCase() === wanted) result.push(child);
      result.push(...descendantsByTag(child, wanted));
    });
    return result;
  }

  function documentFromHtml(surface, baseDocument) {
    const base = normalizeDocument(baseDocument);
    const blocks = [];
    Array.from(surface && surface.childNodes ? surface.childNodes : []).forEach((node) => {
      if (node.nodeType === 3) {
        if (node.nodeValue) blocks.push({ type: "paragraph", runs: inlineRuns(node) });
        return;
      }
      const tag = String(node.tagName || "").toLowerCase();
      if (["h1", "h2", "h3"].includes(tag)) {
        blocks.push({ type: "heading", level: Number(tag.slice(1)), runs: inlineRuns(node) });
      } else if (tag === "p" || tag === "div") {
        blocks.push({ type: "paragraph", runs: inlineRuns(node) });
      } else if (tag === "ul" || tag === "ol") {
        blocks.push({ type: "list", ordered: tag === "ol", items: childElements(node)
          .filter((item) => String(item.tagName || "").toLowerCase() === "li")
          .map((item) => inlineRuns(item)) });
      } else if (tag === "table") {
        const rows = descendantsByTag(node, "tr").map((row) => childElements(row)
          .filter((cell) => ["td", "th"].includes(String(cell.tagName || "").toLowerCase()))
          .map((cell) => inlineRuns(cell)));
        blocks.push({ type: "table", rows });
      } else {
        const runs = inlineRuns(node);
        if (runs.length) blocks.push({ type: "paragraph", runs });
      }
    });
    return normalizeDocument({ ...base, updated_at: nowIso(), blocks });
  }

  function mountDocumentEditor(container, options = {}) {
    if (!container || typeof container.appendChild !== "function") throw new Error("An editor container is required.");
    const ownerDocument = container.ownerDocument || (typeof document !== "undefined" ? document : null);
    if (!ownerDocument) throw new Error("The editor requires a DOM document.");
    let current = normalizeDocument(options.document);
    let history = [];
    let future = [];
    let saveTimer = null;
    let destroyed = false;
    let composing = false;
    let compositionChanged = false;
    let lifecycleEpoch = 0;
    let changeVersion = 0;
    let saveRequested = false;
    let saveLoopPromise = null;
    let inFlightSave = null;
    const listeners = [];
    const actionButtons = {};

    const root = ownerDocument.createElement("section");
    root.className = "document-editor";
    const toolbar = ownerDocument.createElement("div");
    toolbar.className = "document-editor__toolbar";
    const surface = ownerDocument.createElement("div");
    surface.className = "document-editor__surface";
    surface.contentEditable = "true";
    surface.setAttribute("role", "textbox");
    surface.setAttribute("aria-multiline", "true");
    const searchInput = ownerDocument.createElement("input");
    searchInput.type = "search";
    searchInput.placeholder = "查找";
    searchInput.setAttribute("aria-label", "查找文档");
    const searchStatus = ownerDocument.createElement("span");
    searchStatus.className = "document-editor__search-status";
    toolbar.appendChild(searchInput);
    toolbar.appendChild(searchStatus);
    root.appendChild(toolbar);
    root.appendChild(surface);
    container.appendChild(root);

    function addListener(target, type, handler) {
      target.addEventListener(type, handler);
      listeners.push(() => target.removeEventListener(type, handler));
    }

    function render() {
      surface.innerHTML = renderDocumentHtml(current);
      syncHistoryControls();
    }

    function syncHistoryControls() {
      if (actionButtons.undo) actionButtons.undo.disabled = !history.length;
      if (actionButtons.redo) actionButtons.redo.disabled = !future.length;
    }

    function reportError(error) {
      if (typeof options.onError === "function" && !destroyed) options.onError(error);
    }

    function cancelAutoSave() {
      if (saveTimer !== null) {
        clearTimeout(saveTimer);
        saveTimer = null;
      }
    }

    function scheduleAutoSave() {
      if (destroyed || composing || typeof options.onSave !== "function") return;
      cancelAutoSave();
      const delay = Number.isFinite(options.autoSaveMs) ? Math.max(0, options.autoSaveMs) : 800;
      saveTimer = setTimeout(() => {
        saveTimer = null;
        api.save();
      }, delay);
    }

    function contentSnapshot(document) {
      return {
        schema: document.schema,
        document_id: document.document_id,
        template_ref: document.template_ref,
        blocks: clone(document.blocks),
      };
    }

    function restoreContent(snapshot) {
      return normalizeDocument({
        ...snapshot,
        revision: current.revision,
        updated_at: nowIso(),
      });
    }

    function commit(next, { record = true, renderSurface = true, autosave = true } = {}) {
      const normalized = normalizeDocument({ ...next, updated_at: nowIso() });
      if (record) {
        history.push(contentSnapshot(current));
        if (history.length > 100) history.shift();
        future = [];
      }
      current = normalized;
      changeVersion += 1;
      if (renderSurface) render();
      else syncHistoryControls();
      if (autosave) scheduleAutoSave();
      return clone(current);
    }

    async function drainSaveRequests() {
      let lastSaved = null;
      while (!destroyed && saveRequested) {
        saveRequested = false;
        const attemptEpoch = lifecycleEpoch;
        const attemptVersion = changeVersion;
        const attempted = clone(current);
        inFlightSave = { epoch: attemptEpoch, version: attemptVersion };
        try {
          const saved = await options.onSave({ document: attempted, expectedRevision: attempted.revision });
          if (destroyed) break;
          if (attemptEpoch !== lifecycleEpoch) continue;
          if (!saved) throw new Error("onSave must return the saved document.");
          const normalizedSaved = normalizeDocument(saved);
          if (normalizedSaved.document_id !== current.document_id) {
            throw new Error("Saved document_id does not match the active document.");
          }
          current = normalizeDocument({ ...current, revision: normalizedSaved.revision });
          lastSaved = saved;
          if (changeVersion > attemptVersion) {
            cancelAutoSave();
            saveRequested = true;
          }
        } catch (error) {
          if (destroyed) break;
          if (attemptEpoch !== lifecycleEpoch) continue;
          saveRequested = false;
          if (error && error.current && typeof options.onConflict === "function") {
            options.onConflict({ current: clone(error.current), attempted });
          } else {
            reportError(error);
          }
          break;
        } finally {
          inFlightSave = null;
        }
      }
      return lastSaved;
    }

    function ensureSaveLoop() {
      if (saveLoopPromise) return saveLoopPromise;
      const running = drainSaveRequests();
      saveLoopPromise = running.finally(() => {
        saveLoopPromise = null;
        if (!destroyed && saveRequested) ensureSaveLoop();
      });
      return saveLoopPromise;
    }

    function save() {
      if (destroyed || typeof options.onSave !== "function") return Promise.resolve(null);
      cancelAutoSave();
      if (!saveLoopPromise
        || !inFlightSave
        || inFlightSave.epoch !== lifecycleEpoch
        || changeVersion > inFlightSave.version) {
        saveRequested = true;
      }
      if (!saveLoopPromise) return ensureSaveLoop();
      return saveLoopPromise.then((saved) => {
        if (!destroyed && saveRequested) return ensureSaveLoop();
        return saved;
      });
    }

    function synchronizeResultRevision(result, attemptEpoch) {
      if (destroyed || attemptEpoch !== lifecycleEpoch || !result || typeof result !== "object") return;
      let revision = result.revision;
      if (result.document && typeof result.document === "object") {
        const savedDocument = normalizeDocument(result.document);
        if (savedDocument.document_id !== current.document_id) {
          throw new Error("Regenerated document_id does not match the active document.");
        }
        revision = savedDocument.revision;
      }
      if (Number.isInteger(revision) && revision >= 0) {
        current = normalizeDocument({ ...current, revision });
      }
    }

    function inputHandler() {
      if (destroyed) return;
      try {
        commit(documentFromHtml(surface, current), { renderSurface: false, autosave: !composing });
        if (composing) compositionChanged = true;
      } catch (error) {
        reportError(error);
      }
    }

    function undo() {
      if (destroyed || !history.length) return clone(current);
      future.push(contentSnapshot(current));
      current = restoreContent(history.pop());
      changeVersion += 1;
      render();
      scheduleAutoSave();
      return clone(current);
    }

    function redo() {
      if (destroyed || !future.length) return clone(current);
      history.push(contentSnapshot(current));
      current = restoreContent(future.pop());
      changeVersion += 1;
      render();
      scheduleAutoSave();
      return clone(current);
    }

    function runCommand(command, value = null) {
      if (destroyed) return false;
      const before = surface.innerHTML;
      if (typeof ownerDocument.execCommand === "function") {
        ownerDocument.execCommand(command, false, value);
      }
      if (surface.innerHTML !== before) inputHandler();
      return true;
    }

    function find(query) {
      const needle = String(query || "");
      if (!needle) {
        searchStatus.textContent = "";
        return { query: needle, count: 0 };
      }
      const text = current.blocks.map((block) => {
        if (block.type === "list") return block.items.map((item) => item.map((run) => run.text).join("")).join("\n");
        if (block.type === "table") return block.rows.flat().map((cell) => cell.map((run) => run.text).join("")).join("\n");
        return block.runs.map((run) => run.text).join("");
      }).join("\n");
      const count = text.split(needle).length - 1;
      searchStatus.textContent = `${count} 个匹配`;
      return { query: needle, count };
    }

    const buttons = [
      ["bold", "粗体", () => runCommand("bold")],
      ["italic", "斜体", () => runCommand("italic")],
      ["heading1", "标题 1", () => runCommand("formatBlock", "h1")],
      ["heading2", "标题 2", () => runCommand("formatBlock", "h2")],
      ["bullet", "项目符号", () => runCommand("insertUnorderedList")],
      ["ordered", "编号列表", () => runCommand("insertOrderedList")],
      ["undo", "撤销", undo],
      ["redo", "重做", redo],
      ["save", "保存", () => api.save()],
      ["regenerate", "重新生成", () => api.regenerate()],
      ["download", "下载", () => api.download()],
    ];
    buttons.forEach(([action, label, handler]) => {
      const button = ownerDocument.createElement("button");
      button.type = "button";
      button.className = `document-editor__button document-editor__button--${action}`;
      button.textContent = label;
      button.setAttribute("aria-label", label);
      actionButtons[action] = button;
      addListener(button, "click", (event) => {
        event.preventDefault();
        handler();
      });
      toolbar.appendChild(button);
    });

    const api = {
      getDocument() {
        return clone(current);
      },
      setDocument(nextDocument) {
        if (destroyed) return;
        cancelAutoSave();
        lifecycleEpoch += 1;
        saveRequested = false;
        current = normalizeDocument(nextDocument);
        history = [];
        future = [];
        changeVersion = 0;
        composing = false;
        compositionChanged = false;
        render();
      },
      save,
      undo,
      redo,
      find,
      async regenerate() {
        if (destroyed) return null;
        const requestEpoch = lifecycleEpoch;
        const confirm = typeof options.confirm === "function"
          ? options.confirm(clone(current))
          : (typeof window !== "undefined" && typeof window.confirm === "function" ? window.confirm("覆盖当前 Word 内容？") : true);
        if (!confirm) return { cancelled: true };
        if (typeof options.onRegenerate !== "function") return null;
        cancelAutoSave();
        if (saveLoopPromise) await saveLoopPromise;
        if (destroyed || requestEpoch !== lifecycleEpoch) return null;
        const attempted = clone(current);
        try {
          const result = await options.onRegenerate({ document: attempted, expectedRevision: attempted.revision, confirm: true });
          synchronizeResultRevision(result, requestEpoch);
          return result;
        } catch (error) {
          if (!destroyed && requestEpoch === lifecycleEpoch) reportError(error);
          return null;
        }
      },
      async download() {
        if (destroyed || typeof options.onDownload !== "function") return null;
        return options.onDownload({ document: clone(current), revision: current.revision });
      },
      destroy() {
        if (destroyed) return;
        destroyed = true;
        lifecycleEpoch += 1;
        saveRequested = false;
        cancelAutoSave();
        listeners.splice(0).forEach((remove) => remove());
        if (root.parentNode && typeof root.parentNode.removeChild === "function") root.parentNode.removeChild(root);
      },
    };

    addListener(surface, "input", inputHandler);
    addListener(surface, "compositionstart", () => {
      composing = true;
      compositionChanged = false;
      cancelAutoSave();
    });
    addListener(surface, "compositionend", () => {
      composing = false;
      if (compositionChanged) scheduleAutoSave();
      compositionChanged = false;
    });
    addListener(surface, "keydown", (event) => {
      if (!(event.ctrlKey || event.metaKey)) return;
      if (event.key.toLowerCase() === "z" && !event.shiftKey) {
        event.preventDefault();
        undo();
      } else if (event.key.toLowerCase() === "y" || (event.key.toLowerCase() === "z" && event.shiftKey)) {
        event.preventDefault();
        redo();
      }
    });
    addListener(searchInput, "input", () => find(searchInput.value));
    render();
    return api;
  }

  return {
    SCHEMA,
    normalizeDocument,
    renderDocumentHtml,
    documentFromHtml,
    mountDocumentEditor,
  };
});
