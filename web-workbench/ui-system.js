/* Lucide icon paths, ISC/MIT licensed. See licenses/lucide.txt. */
(function () {
  "use strict";

  const paths = {
    "arrow-up": '<path d="m5 12 7-7 7 7"/><path d="M12 19V5"/>',
    "chevron-left": '<path d="m15 18-6-6 6-6"/>',
    "chevron-down": '<path d="m6 9 6 6 6-6"/>',
    "x": '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    "plus": '<path d="M5 12h14"/><path d="M12 5v14"/>',
    "file-text": '<path d="M6 22a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8a2.4 2.4 0 0 1 1.704.706l3.588 3.588A2.4 2.4 0 0 1 20 8v12a2 2 0 0 1-2 2z"/><path d="M14 2v5a1 1 0 0 0 1 1h5"/><path d="M10 9H8"/><path d="M16 13H8"/><path d="M16 17H8"/>',
    "download": '<path d="M12 15V3"/><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/>',
    "save": '<path d="M15.2 3a2 2 0 0 1 1.4.6l3.8 3.8a2 2 0 0 1 .6 1.4V19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M17 21v-7a1 1 0 0 0-1-1H8a1 1 0 0 0-1 1v7"/><path d="M7 3v4a1 1 0 0 0 1 1h7"/>',
    "undo-2": '<path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 5.5 5.5a5.5 5.5 0 0 1-5.5 5.5H11"/>',
    "redo-2": '<path d="m15 14 5-5-5-5"/><path d="M20 9H9.5A5.5 5.5 0 0 0 4 14.5A5.5 5.5 0 0 0 9.5 20H13"/>',
    "bold": '<path d="M6 12h9a4 4 0 0 1 0 8H7a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h7a4 4 0 0 1 0 8"/>',
    "italic": '<path d="M19 4h-9M14 20H5M15 4 9 20"/>',
    "heading-1": '<path d="M4 12h8M4 18V6M12 18V6m5 6 3-2v8"/>',
    "heading-2": '<path d="M4 12h8M4 18V6M12 18V6M21 18h-4c0-4 4-3 4-6 0-1.5-2-2.5-4-1"/>',
    "list": '<path d="M3 5h.01M3 12h.01M3 19h.01M8 5h13M8 12h13M8 19h13"/>',
    "list-ordered": '<path d="M11 5h10M11 12h10M11 19h10M4 4h1v5M4 9h2M6.5 20H3.4c0-1 2.6-1.925 2.6-3.5a1.5 1.5 0 0 0-2.6-1.02"/>',
    "log-out": '<path d="m16 17 5-5-5-5M21 12H9M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/>',
    "refresh-cw": '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8M21 3v5h-5M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16M8 16H3v5"/>',
    "image-plus": '<path d="M16 5h6M19 2v6M21 11.5V19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h7.5M21 15l-3.086-3.086a2 2 0 0 0-2.828 0L6 21"/><circle cx="9" cy="9" r="2"/>',
    "panel-right-open": '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M15 3v18m-5-6-3-3 3-3"/>',
    "panel-left-open": '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M9 3v18m5-12 3 3-3 3"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "loader-circle": '<path d="M21 12a9 9 0 1 1-6.219-8.56"/>',
    "message-square": '<path d="M22 17a2 2 0 0 1-2 2H6.828a2 2 0 0 0-1.414.586l-2.202 2.202A.71.71 0 0 1 2 21.286V5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2z"/>',
    "user-round": '<circle cx="12" cy="8" r="5"/><path d="M20 21a8 8 0 0 0-16 0"/>',
  };

  const controlIcons = {
    runButton: "arrow-up", retryRunButton: "refresh-cw", createCaseButton: "plus",
    saveCaseButton: "save", exportCaseButton: "download", documentOpenButton: "panel-right-open",
    documentSaveButton: "save", documentRegenerateButton: "refresh-cw", documentReloadButton: "refresh-cw",
    logoutButton: "log-out", undoContinuationButton: "undo-2", inspectTemplateButton: "file-text",
    draftTemplateButton: "file-text", fillTemplateButton: "file-text", ocrConfirmButton: "check",
    ocrCancelButton: "x", ocrStopButton: "x", ocrAppendButton: "plus", ocrZoomButton: "plus",
  };
  const editorIcons = {
    bold: "bold", italic: "italic", heading1: "heading-1", heading2: "heading-2",
    bullet: "list", ordered: "list-ordered", undo: "undo-2", redo: "redo-2",
    save: "save", regenerate: "refresh-cw", download: "download",
  };

  function icon(name) {
    if (!paths[name]) return null;
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    Object.entries({ viewBox: "0 0 24 24", width: "16", height: "16", fill: "none", stroke: "currentColor",
      "stroke-width": "1.8", "stroke-linecap": "round", "stroke-linejoin": "round",
      "aria-hidden": "true", focusable: "false", class: "ui-icon", "data-icon": name,
    }).forEach(([key, value]) => svg.setAttribute(key, value));
    // Paths above are vendored static assets, never model or user-provided HTML.
    svg.innerHTML = paths[name];
    return svg;
  }

  function decorate(node, name, iconOnly = false) {
    if (!node || !name) return;
    const existing = node.querySelector(":scope > .ui-icon");
    if (existing && existing.dataset.icon === name) return;
    if (existing) existing.remove();
    const svg = icon(name);
    if (!svg) return;
    if (iconOnly) {
      const label = node.getAttribute("aria-label") || node.textContent.trim();
      node.textContent = "";
      node.setAttribute("aria-label", label);
      node.setAttribute("data-tooltip", label);
      node.setAttribute("data-ui-icon-only", "");
    }
    node.setAttribute("data-ui-with-icon", "");
    node.prepend(svg);
  }

  function hydrate(root) {
    if (!(root instanceof Element)) return;
    const nodes = [root, ...root.querySelectorAll("button, .accordion-trigger b, .message-avatar, .ocr-file-label, a.download-link")];
    nodes.forEach(node => {
      if (node.closest(".document-editor__surface")) return;
      const action = Object.keys(editorIcons).find(key => node.classList.contains(`document-editor__button--${key}`));
      if (action) decorate(node, editorIcons[action], !["save", "regenerate", "download"].includes(action));
      else if (node.id === "sideCollapseButton") decorate(node, "chevron-left", true);
      else if (node.id === "sideExpandButton") decorate(node, "panel-left-open", true);
      else if (node.id === "documentPanelCloseButton") decorate(node, "x", true);
      else if (controlIcons[node.id]) decorate(node, controlIcons[node.id]);
      else if (node.matches(".accordion-trigger b")) {
        decorate(node, "chevron-down", true);
        node.setAttribute("aria-hidden", "true");
      } else if (node.matches(".message-avatar")) decorate(node, node.closest(".message-user") ? "user-round" : "message-square", true);
      else if (node.matches(".ocr-file-label")) decorate(node, "image-plus");
      else if (node.matches("a.download-link")) decorate(node, "download");
    });
  }

  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const animations = new Set();
  let resetTimer;
  function animate(node, keyframes, duration = 220) {
    if (!node || !node.animate || reduceMotion.matches || document.body.classList.contains("ui-instant")) return;
    const animation = node.animate(keyframes, { duration, easing: "cubic-bezier(.22, 1, .36, 1)" });
    animations.add(animation);
    animation.finished.catch(() => {}).finally(() => animations.delete(animation));
    return animation;
  }
  function resize(node, update) {
    const before = node && node.getBoundingClientRect ? node.getBoundingClientRect().height : 0;
    update();
    const after = node && node.getBoundingClientRect ? node.getBoundingClientRect().height : 0;
    if (before && after && Math.abs(before - after) > 2) {
      animate(node, [{ height: `${before}px`, overflow: "clip" }, { height: `${after}px`, overflow: "clip" }], 300);
    }
  }
  function reset() {
    animations.forEach(animation => animation.cancel());
    document.body.classList.add("ui-instant");
    clearTimeout(resetTimer);
    // Flush transitions before switching an account or a case; old content must disappear immediately.
    void document.body.offsetHeight;
    resetTimer = setTimeout(() => document.body.classList.remove("ui-instant"), 40);
  }
  function revealShell() {
    document.querySelectorAll(".topbar, .side-panel, .conversation-header, .message-list, .composer").forEach((node, index) => {
      animate(node, [{ opacity: 0, translate: "0 8px" }, { opacity: 1, translate: "0 0" }], 260 + index * 25);
    });
  }
  const completionInput = document.getElementById("inputText");
  const completionGhost = document.getElementById("completionGhost");
  function syncCompletionGhost() {
    if (!completionInput || !completionGhost) return;
    const style = getComputedStyle(completionInput);
    const caret = completionInput.selectionStart ?? completionInput.value.length;
    completionGhost.dataset.prefix = completionInput.value.slice(0, caret);
    ["fontFamily", "fontSize", "fontWeight", "lineHeight", "letterSpacing", "padding", "tabSize"].forEach(key => {
      completionGhost.style[key] = style[key];
    });
    completionGhost.style.width = `${completionInput.clientWidth}px`;
    completionGhost.style.height = `${completionInput.clientHeight}px`;
    completionGhost.scrollTop = completionInput.scrollTop;
    completionGhost.scrollLeft = completionInput.scrollLeft;
  }
  function bindContinuation(controller) {
    if (!completionInput || !controller) return;
    const dismissAtMiddle = () => {
      if (completionInput.selectionStart !== completionInput.value.length || completionInput.selectionEnd !== completionInput.value.length) {
        controller.dismiss();
      }
      syncCompletionGhost();
    };
    completionInput.addEventListener("select", dismissAtMiddle);
    completionInput.addEventListener("pointerup", dismissAtMiddle);
    completionInput.addEventListener("input", dismissAtMiddle);
    completionInput.addEventListener("compositionend", dismissAtMiddle);
    completionInput.addEventListener("keyup", event => {
      if (["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End", "PageUp", "PageDown"].includes(event.key)) dismissAtMiddle();
    });
    completionInput.addEventListener("scroll", syncCompletionGhost, { passive: true });
    if (typeof ResizeObserver === "function") new ResizeObserver(syncCompletionGhost).observe(completionInput);
    syncCompletionGhost();
  }
  window.WorkbenchMotion = { resize, reset, revealShell, bindContinuation };
  window.WorkbenchIcons = { icon, decorate };

  const statusSelector = ".workspace-notice, .document-panel-status, .completion-status, .ocr-status, .login-message";
  let pending = new Set();
  let scheduled = false;
  function flushHydration() {
    scheduled = false;
    const batch = [...pending];
    pending.clear();
    batch.filter(node => node.isConnected).forEach(hydrate);
  }
  const observer = new MutationObserver(records => {
    const statuses = new Set();
    records.forEach(record => {
      if (record.target.parentElement?.closest(".document-editor__surface")) return;
      const target = record.target.nodeType === 1 ? record.target : record.target.parentElement;
      if (!target || target.closest("svg")) return;
      if (target === completionGhost) syncCompletionGhost();
      if (record.type === "childList") {
        if (target.matches("button, .message-avatar, .accordion-trigger b")) pending.add(target);
        record.addedNodes.forEach(node => { if (node.nodeType === 1 && !node.matches("svg, path")) pending.add(node); });
      }
      const status = target.closest(statusSelector);
      if (status && status.textContent) statuses.add(status);
      if (target.id === "runStatus") {
        const name = target.classList.contains("running") ? "loader-circle" : target.classList.contains("success") ? "check" : null;
        if (name) decorate(target, name);
        else target.querySelector(".ui-icon")?.remove();
      }
    });
    statuses.forEach(node => animate(node, [{ opacity: .3, translate: "0 2px" }, { opacity: 1, translate: "0 0" }], 180));
    if (pending.size && !scheduled) { scheduled = true; queueMicrotask(flushHydration); }
  });
  hydrate(document.body);
  observer.observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ["class"] });
  reduceMotion.addEventListener("change", () => { if (reduceMotion.matches) animations.forEach(animation => animation.cancel()); });
})();
