(function installWorkbenchCompletion(root) {
  "use strict";

  function createAbortController() {
    if (typeof AbortController === "function") {
      return new AbortController();
    }
    return { signal: undefined, abort() {} };
  }

  function createContinuationController(options = {}) {
    const input = options.input;
    const ghost = options.ghost;
    const status = options.status;
    const enabledControl = options.enabled;
    const pauseMs = Number.isFinite(Number(options.delay)) ? Math.max(0, Number(options.delay)) : 650;
    const onChange = typeof options.onChange === "function" ? options.onChange : () => {};
    const request = typeof options.request === "function"
      ? options.request
      : typeof root.WorkbenchContinuationRequest === "function"
        ? root.WorkbenchContinuationRequest
        : null;

    if (!input) {
      throw new Error("A continuation input is required.");
    }

    let enabled = enabledControl && typeof enabledControl === "object"
      ? enabledControl.checked !== false
      : options.enabled !== false;
    let composing = false;
    let timer = null;
    let sequence = 0;
    let controller = null;
    let suggestion = "";
    let lastAcceptance = null;

    function setStatus(message, kind = "idle") {
      if (!status) {
        return;
      }
      status.textContent = message || "";
      if (status.dataset) {
        status.dataset.state = kind;
      }
    }

    function setGhost(value) {
      suggestion = String(value || "");
      if (!ghost) {
        return;
      }
      ghost.textContent = suggestion;
      ghost.hidden = !suggestion;
      if (ghost.dataset) {
        ghost.dataset.visible = suggestion ? "true" : "false";
      }
    }

    function abortPending() {
      if (controller && typeof controller.abort === "function") {
        controller.abort();
      }
      controller = null;
    }

    function invalidate() {
      sequence += 1;
      abortPending();
      if (timer !== null) {
        clearTimeout(timer);
        timer = null;
      }
    }

    function dismiss(message = "") {
      invalidate();
      setGhost("");
      if (message) {
        setStatus(message, "idle");
      }
    }

    async function requestSuggestion(requestId, value) {
      if (!request || requestId !== sequence || !enabled || composing || !String(value || "").trim()) {
        return;
      }
      controller = createAbortController();
      try {
        const result = await request(value, { signal: controller.signal, requestId });
        if (requestId !== sequence || composing || !enabled) {
          return;
        }
        const text = typeof result === "string" ? result : result && result.text;
        if (text) {
          setGhost(text);
          setStatus("续写候选已准备", "ready");
        } else {
          setGhost("");
          setStatus("", "idle");
        }
      } catch (error) {
        if (requestId !== sequence || error && error.name === "AbortError") {
          return;
        }
        setGhost("");
        setStatus("续写暂时不可用", "error");
      } finally {
        if (requestId === sequence) {
          controller = null;
        }
      }
    }

    function schedule() {
      invalidate();
      setGhost("");
      if (!enabled || composing || !String(input.value || "").trim() || !request) {
        if (enabled && !request) {
          setStatus("续写服务尚未接通", "idle");
        } else if (!enabled) {
          setStatus("续写已关闭", "idle");
        } else {
          setStatus("", "idle");
        }
        return;
      }
      const requestId = sequence;
      const value = String(input.value || "");
      timer = setTimeout(() => {
        timer = null;
        requestSuggestion(requestId, value);
      }, pauseMs);
    }

    function accept() {
      if (!suggestion) {
        return false;
      }
      const beforeValue = String(input.value || "");
      const start = Number.isFinite(input.selectionStart) ? input.selectionStart : beforeValue.length;
      const end = Number.isFinite(input.selectionEnd) ? input.selectionEnd : start;
      const afterValue = `${beforeValue.slice(0, start)}${suggestion}${beforeValue.slice(end)}`;
      input.value = afterValue;
      const caret = start + suggestion.length;
      if (typeof input.setSelectionRange === "function") {
        input.setSelectionRange(caret, caret);
      } else {
        input.selectionStart = caret;
        input.selectionEnd = caret;
      }
      lastAcceptance = { beforeValue, afterValue, start, end };
      dismiss();
      setStatus("已接受续写", "accepted");
      onChange({ type: "continuation-accepted", value: afterValue });
      return true;
    }

    function undo() {
      if (!lastAcceptance || String(input.value || "") !== lastAcceptance.afterValue) {
        return false;
      }
      input.value = lastAcceptance.beforeValue;
      if (typeof input.setSelectionRange === "function") {
        input.setSelectionRange(lastAcceptance.start, lastAcceptance.end);
      } else {
        input.selectionStart = lastAcceptance.start;
        input.selectionEnd = lastAcceptance.end;
      }
      lastAcceptance = null;
      setStatus("已撤销续写", "idle");
      onChange({ type: "continuation-undone", value: input.value });
      return true;
    }

    function setEnabled(next) {
      enabled = Boolean(next);
      if (enabledControl && typeof enabledControl === "object") {
        enabledControl.checked = enabled;
      }
      if (enabled) {
        schedule();
      } else {
        dismiss("续写已关闭");
      }
    }

    function onInput() {
      if (!composing) {
        schedule();
      }
      onChange({ type: "input", value: input.value });
    }

    function onCompositionStart() {
      composing = true;
      dismiss();
    }

    function onCompositionEnd() {
      composing = false;
      schedule();
    }

    function onKeyDown(event) {
      if (composing) {
        return;
      }
      if (event.key === "Tab" && suggestion) {
        event.preventDefault();
        accept();
        return;
      }
      if (event.key === "Escape") {
        const hadContinuation = Boolean(suggestion || timer !== null || controller);
        dismiss();
        if (hadContinuation) {
          event.preventDefault();
        }
        return;
      }
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "z" && lastAcceptance) {
        if (undo()) {
          event.preventDefault();
        }
      }
    }

    function onEnabledChange() {
      setEnabled(enabledControl.checked);
    }

    input.addEventListener("input", onInput);
    input.addEventListener("compositionstart", onCompositionStart);
    input.addEventListener("compositionend", onCompositionEnd);
    input.addEventListener("keydown", onKeyDown);
    if (enabledControl && typeof enabledControl.addEventListener === "function") {
      enabledControl.addEventListener("change", onEnabledChange);
    }
    if (ghost) {
      ghost.hidden = true;
    }

    return {
      accept,
      dismiss,
      undo,
      setEnabled,
      clear(message = "") {
        lastAcceptance = null;
        dismiss(message);
      },
      isEnabled: () => enabled,
      getSuggestion: () => suggestion,
      destroy() {
        invalidate();
        lastAcceptance = null;
        input.removeEventListener("input", onInput);
        input.removeEventListener("compositionstart", onCompositionStart);
        input.removeEventListener("compositionend", onCompositionEnd);
        input.removeEventListener("keydown", onKeyDown);
        if (enabledControl && typeof enabledControl.removeEventListener === "function") {
          enabledControl.removeEventListener("change", onEnabledChange);
        }
        setGhost("");
      },
    };
  }

  root.WorkbenchCompletion = { createContinuationController };
})(typeof window !== "undefined" ? window : globalThis);
