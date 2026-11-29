(function (root) {
  "use strict";

  const MAX_BYTES = 8 * 1024 * 1024;
  const WORD_PREVIEW_WARNING = "Word 已在本地转换为页面预览，版式可能与原文不同，请逐页核对。";
  const TYPES = {
    doc: ["application/msword"],
    docx: ["application/vnd.openxmlformats-officedocument.wordprocessingml.document"],
    pdf: ["application/pdf"],
  };
  const byId = (adapter, id) => adapter.getElement(id);
  const safeDownload = (url) => typeof url === "string" && url.startsWith("/") && !url.startsWith("//") && !/[\\\u0000-\u0020\u007f]/.test(url);
  const base64Image = (value) => typeof value === "string" && /^[A-Za-z0-9+/]+={0,2}$/.test(value) && value.length % 4 === 0;
  const safeSourceName = (value, sourceName) => typeof value === "string"
    && value.length > 0 && Array.from(value).length <= 105 && /^[\p{L}\p{N}_ .-]+$/u.test(value)
    && value.split(".").pop().toLowerCase() === sourceName.split(".").pop().toLowerCase();

  function create(adapter) {
    let epoch = 0;
    let requestController = null;
    let draft = null;
    let sourceBase64 = "";
    let saved = null;
    let pageIndex = 0;
    let busy = false;
    let recognizingIndex = -1;
    let attachmentActive = false;
    let attachmentFilename = "";
    let reviewOpen = false;
    let expired = false;

    const el = (id) => byId(adapter, id);
    const setStatus = (message = "", kind = "idle") => { el("documentStatus").textContent = message; el("documentStatus").dataset.state = kind; };
    const pages = () => draft?.pages || saved?.pages || [];
    const isMaterial = () => Boolean(saved);
    const isSaving = () => Boolean(draft && busy && recognizingIndex === -1);
    function canReplace() {
      if (!isSaving()) return true;
      setStatus("文档正在保存，请等待保存结果后再导入或打开其他材料；当前修订仍保留。", "running");
      return false;
    }
    const sameOwner = (value) => value.user_id == null || String(value.user_id) === String(adapter.currentUser()?.id);
    const capture = () => ({ epoch, account: adapter.captureAccountContext(), caseId: String(adapter.currentCaseId()), caseGeneration: adapter.caseGeneration() });
    const current = (context) => context.epoch === epoch
      && adapter.isAccountContextCurrent(context.account)
      && context.caseGeneration === adapter.caseGeneration()
      && String(adapter.currentCaseId()) === context.caseId;
    const abort = () => { if (requestController) requestController.abort(); requestController = null; };
    const controller = () => { abort(); requestController = typeof AbortController === "function" ? new AbortController() : null; return requestController; };
    const signal = (ctl) => ctl ? { signal: ctl.signal } : {};
    const normalizePage = (page, index, readOnly = false) => {
      if (!page || page.page_number !== index + 1 || typeof page.text !== "string"
        || !["native", "ocr_required", "blank", "ocr"].includes(page.method)
        || typeof page.requires_ocr !== "boolean" || !base64Image(page.image_base64)
        || (readOnly && (page.requires_ocr || page.method === "ocr_required"))) {
        throw Error("页面数据无效，请重新导入。");
      }
      return { ...page, text: page.text, recognized: !page.requires_ocr, ocr_receipt: page.ocr_receipt || "" };
    };
    const validFile = (file) => {
      const ext = String(file?.name || "").split(".").pop().toLowerCase();
      return Boolean(TYPES[ext] && (!file.type || TYPES[ext].includes(file.type)) && file.size > 0 && file.size <= MAX_BYTES);
    };
    const canonicalText = (list) => list.filter((page) => page.text.trim())
      .map((page) => `【第 ${page.page_number} 页】\n${page.text}`).join("\n\n");
    const totalText = () => canonicalText(pages());
    const canConfirm = () => Boolean(draft && !busy && !expired && draft.pages.every((page) => page.recognized)
      && totalText().trim() && totalText().length <= 50000);

    function getAttachmentState() {
      if (!attachmentActive) return null;
      const list = pages();
      const pendingPages = list.filter((page) => !page.recognized).map((page) => page.page_number);
      const status = busy ? "processing" : expired || !list.length ? "error" : pendingPages.length ? "needs_ocr"
        : !totalText().trim() || totalText().length > 50000 ? "error" : "ready";
      return { filename: (draft || saved)?.filename || attachmentFilename, status, pageCount: list.length, pendingPages };
    }

    function renderAttachment() {
      const attachment = getAttachmentState();
      el("documentAttachmentCard").hidden = !attachment;
      el("documentAttachmentName").textContent = attachment?.filename || "";
      el("documentAttachmentStatus").textContent = !attachment ? "" : attachment.status === "ready" ? `已附加 · ${attachment.pageCount} 页`
        : attachment.status === "processing" ? "正在处理文档…" : attachment.status === "needs_ocr" ? `${attachment.pendingPages.length} 页待识别` : "附件暂不可用于生成";
      el("documentAttachmentReviewButton").textContent = reviewOpen ? "收起文字" : "查看文字";
      el("documentAttachmentReviewButton").setAttribute("aria-expanded", String(reviewOpen));
      el("documentAttachmentReviewButton").disabled = isSaving() || !pages().length;
      el("documentAttachmentRemoveButton").disabled = isSaving();
      if (adapter.onAttachmentChange) adapter.onAttachmentChange(attachment);
    }

    function render() {
      const list = pages();
      const visible = list.length > 0;
      const confirming = isSaving();
      el("materialFileInput").disabled = confirming;
      el("materialImportButton").disabled = confirming;
      el("documentCancelButton").disabled = confirming;
      el("documentReviewPanel").hidden = !visible || !reviewOpen;
      renderAttachment();
      if (!visible) return;
      const item = list[pageIndex] || list[0];
      const pageNumber = item.page_number;
      el("documentFilename").textContent = (draft || saved).filename;
      el("documentPageCount").textContent = `第 ${pageNumber} / ${list.length} 页`;
      const select = el("documentPageSelect");
      select.replaceChildren(...list.map((page) => {
        const option = adapter.document.createElement("option"); option.value = String(page.page_number);
        option.textContent = `第 ${page.page_number} 页`; return option;
      }));
      select.value = String(pageNumber);
      select.disabled = busy && recognizingIndex === -1;
      el("documentPrevButton").disabled = pageIndex === 0 || (busy && recognizingIndex === -1);
      el("documentNextButton").disabled = pageIndex === list.length - 1 || (busy && recognizingIndex === -1);
      const image = el("documentPreviewImage");
      const link = el("documentOpenImageLink");
      const imageUrl = base64Image(item.image_base64) ? `data:image/webp;base64,${item.image_base64}` : "";
      image.src = imageUrl; image.hidden = !imageUrl;
      link.href = imageUrl || "#"; link.hidden = !imageUrl;
      const text = el("documentPageText");
      text.value = item.text;
      text.readOnly = isMaterial() || busy && (recognizingIndex === -1 || recognizingIndex === pageIndex);
      el("documentPageState").textContent = isMaterial() ? "已保存文字（只读）" : item.requires_ocr && !item.recognized ? "待识别" : item.method === "blank" ? "空白页" : "可编辑文字";
      const material = draft || saved;
      const warnings = [...new Set((material.warnings || []).map((warning) => warning.trim()).filter(Boolean))];
      if (/\.docx?$/i.test(material.filename) && !warnings.includes(WORD_PREVIEW_WARNING)) warnings.push(WORD_PREVIEW_WARNING);
      el("documentWarnings").textContent = warnings.join("；");
      el("documentWarnings").hidden = warnings.length === 0;
      el("documentOcrCount").textContent = isMaterial() ? "" : `${list.filter((page) => page.requires_ocr && !page.recognized).length} 页待识别（需调用模型）`;
      el("documentRecognizeAllButton").hidden = isMaterial() || !list.some((page) => page.requires_ocr && !page.recognized);
      el("documentRecognizeAllButton").disabled = busy;
      el("documentRecognizePageButton").hidden = isMaterial() || !(item.requires_ocr && !item.recognized);
      el("documentRecognizePageButton").disabled = busy;
      el("documentStopButton").hidden = !busy || recognizingIndex === -1;
      el("documentConfirmButton").hidden = isMaterial();
      el("documentConfirmButton").disabled = !canConfirm();
      el("documentAppendButton").hidden = !isMaterial();
      el("documentAppendButton").disabled = attachmentActive || busy;
      const download = el("documentDownloadLink");
      download.hidden = !saved || !safeDownload(saved.download_url);
      download.href = download.hidden ? "#" : saved.download_url;
    }

    function clear({ clearStatus = true } = {}) {
      epoch++; abort(); draft = null; sourceBase64 = ""; saved = null;
      pageIndex = 0; busy = false; recognizingIndex = -1; attachmentActive = false; attachmentFilename = ""; reviewOpen = false; expired = false;
      el("materialFileInput").value = "";
      el("documentPreviewImage").src = ""; el("documentOpenImageLink").href = "#";
      el("documentPageText").value = ""; el("documentReviewPanel").hidden = true;
      el("materialFileInput").disabled = false; el("materialImportButton").disabled = false;
      el("documentCancelButton").disabled = false;
      el("documentWarnings").textContent = ""; el("documentWarnings").hidden = true;
      if (clearStatus) setStatus();
      renderAttachment();
    }

    async function preview(file = el("materialFileInput").files?.[0]) {
      if (!canReplace()) return;
      clear(); adapter.clearImageDraft();
      if (!file) return;
      if (!adapter.currentUser() || !adapter.currentCaseId()) { setStatus("请先登录并选择个案。", "error"); return; }
      if (!validFile(file)) { setStatus("请选择不超过 8 MiB 的单个 .doc、.docx 或 .pdf 文件。", "error"); return; }
      const context = capture(); const ctl = controller(); busy = true;
      attachmentActive = true; attachmentFilename = file.name; render();
      setStatus("正在提取页面并生成预览…", "running");
      try {
        const contentBase64 = await adapter.fileToBase64(file);
        if (!current(context)) return;
        const response = await adapter.postJson("/api/documents/preview", { case_id: Number(context.caseId), filename: file.name, content_base64: contentBase64 }, signal(ctl));
        if (!current(context)) return;
        const incoming = response?.draft;
        if (response?.status !== "success" || !incoming || !safeSourceName(incoming.filename, file.name)
          || !TYPES[file.name.split(".").pop().toLowerCase()]?.includes(incoming.content_type)
          || incoming.size_bytes !== file.size || !/^[0-9a-f]{64}$/.test(incoming.source_sha256)
          || (incoming.case_id != null && String(incoming.case_id) !== context.caseId)
          || !incoming.receipt || !Array.isArray(incoming.pages) || incoming.pages.length < 1 || incoming.pages.length > 12
          || !Array.isArray(incoming.warnings) || !incoming.warnings.every((value) => typeof value === "string")) {
          throw Error("文档预览返回的数据无效，请重新导入。");
        }
        draft = { ...incoming, pages: incoming.pages.map((page, index) => normalizePage(page, index)) };
        sourceBase64 = contentBase64; pageIndex = 0;
        reviewOpen = draft.pages.some((page) => !page.recognized || page.reading_order_uncertain === true);
        setStatus();
      } catch (error) {
        if (current(context) && error?.name !== "AbortError") setStatus(adapter.safeErrorMessage(error, "文档预览失败，请重试。"), "error");
      } finally { if (current(context)) { busy = false; requestController = null; render(); } }
    }

    function selectPage(number) {
      const index = Number(number) - 1;
      if (busy && recognizingIndex === -1) return;
      if (!Number.isInteger(index) || index < 0 || index >= pages().length) return;
      pageIndex = index; render();
    }

    async function recognize(indices) {
      if (!draft || busy || expired) return;
      const context = capture(); const ctl = controller(); busy = true;
      try {
        for (const index of indices) {
          if (!current(context)) return;
          const item = draft.pages[index];
          if (!item?.requires_ocr || item.recognized) continue;
          recognizingIndex = index; pageIndex = index; render();
          setStatus(`正在识别第 ${item.page_number} / ${draft.pages.length} 页；取消后已完成页面会保留。`, "running");
          const response = await adapter.postJson("/api/documents/recognize-page", { case_id: Number(context.caseId), receipt: draft.receipt, page_number: item.page_number, image_base64: item.image_base64 }, signal(ctl));
          if (!current(context)) return;
          if (response?.status !== "success" || response.page?.page_number !== item.page_number
            || typeof response.page.text !== "string" || !response.page.ocr_receipt) throw Error(`第 ${item.page_number} 页识别结果无效，请重试。`);
          item.text = response.page.text; item.ocr_receipt = response.page.ocr_receipt; item.recognized = true;
          render();
        }
        if (current(context)) setStatus(draft.pages.every((page) => page.recognized)
          ? "扫描页已识别，可直接生成；也可查看和修订文字。" : "本页已识别，仍有扫描页待识别。", "success");
      } catch (error) {
        if (current(context) && error?.name !== "AbortError") setStatus(adapter.safeErrorMessage(error, "页面识别失败；已完成页面和修订内容已保留，可重试。"), "error");
      } finally { if (current(context)) { busy = false; recognizingIndex = -1; requestController = null; render(); } }
    }
    const recognizeAll = () => recognize(draft?.pages.map((_, index) => index) || []);
    const recognizePage = () => recognize([pageIndex]);
    function stop() {
      if (!busy || recognizingIndex === -1) return;
      epoch++; abort(); busy = false; recognizingIndex = -1;
      setStatus("已停止后续识别；正在处理的一页可能已发送。已完成页面与修订内容仍在。", "idle"); render();
    }

    const contextChanged = () => Object.assign(Error("材料上下文已切换或取消，请重新选择附件。"), { name: "AbortError" });
    const attachmentResult = () => ({ filename: saved.filename, text: saved.confirmed_text, uploadId: saved.id, pageCount: saved.pages.length });

    async function saveMaterial(manual) {
      if (!draft || busy) throw Error("文档正在处理，请等待材料准备完成。");
      if (expired) throw Error("预览已过期，请重新导入；当前修订仍保留供复制。");
      if (!canConfirm()) throw Error("请先完成全部扫描页识别，并保留非空文字（最多 50000 字）。");
      const context = capture(); const ctl = controller(); busy = true; recognizingIndex = -1; render();
      setStatus(manual ? "正在保存原文件和已核对文字…" : "正在保存附件…", "running");
      try {
        const response = await adapter.postJson(manual ? "/api/documents/confirm" : "/api/documents/attach", {
          case_id: Number(context.caseId), receipt: draft.receipt, content_base64: sourceBase64,
          ...(manual ? { confirm: true } : { use_for_analysis: true }),
          pages: draft.pages.map((page) => ({ page_number: page.page_number, text: page.text, ...(page.ocr_receipt ? { ocr_receipt: page.ocr_receipt } : {}) })),
        }, signal(ctl));
        if (!current(context)) throw contextChanged();
        const upload = response?.upload;
        if (response?.status !== "success" || upload?.purpose !== "document_source" || !Number.isSafeInteger(upload.id) || upload.id <= 0
          || !sameOwner(upload) || String(upload.case_id) !== context.caseId || typeof upload.confirmed_text !== "string"
          || !upload.confirmed_text.trim() || upload.confirmed_text.length > 50000
          || upload.confirmed_text !== totalText()) throw Error("文档保存结果无效，请重试。");
        saved = { ...upload, filename: draft.filename, warnings: draft.warnings,
          pages: draft.pages.map((page) => ({ ...page, requires_ocr: false, method: page.requires_ocr ? "ocr" : page.method })) };
        draft = null; sourceBase64 = "";
        setStatus(manual ? "修订已保存。" : "");
        try { await adapter.loadCaseDetail(context.caseId); }
        catch (_error) { if (current(context)) setStatus("文档已保存；个案历史刷新失败，请稍后刷新历史。", "warning"); }
        if (!current(context)) throw contextChanged();
        return attachmentResult();
      } catch (error) {
        if (!current(context) || error?.name === "AbortError") throw contextChanged();
        if (["receipt_invalid", "receipt_expired", "expired"].includes(error?.code)) {
          expired = true; setStatus("预览已过期，请重新导入；当前修订仍保留供复制。", "error");
        } else setStatus(adapter.safeErrorMessage(error, "保存失败；当前修订仍在，可重试。"), "error");
        throw error;
      } finally { if (current(context)) { busy = false; requestController = null; render(); } }
    }

    async function confirm() {
      if (!draft || busy) return;
      try { await saveMaterial(true); }
      catch (error) {
        if (error?.name !== "AbortError") setStatus(expired ? "预览已过期，请重新导入；当前修订仍保留供复制。"
          : adapter.safeErrorMessage(error, "保存失败；当前修订仍在，可重试。"), "error");
      }
    }

    async function prepareForRun() {
      const attachment = getAttachmentState();
      if (!attachment) throw Error("请先选择文档附件。");
      if (expired) throw Error("预览已过期，请重新导入；当前修订仍保留供复制。");
      if (attachment.status === "needs_ocr") throw Error("附件仍有扫描页待识别，请先启动识别。");
      if (attachment.status !== "ready") throw Error("附件尚未准备完成，请完成处理并检查文字后再生成。");
      if (saved) return attachmentResult();
      return saveMaterial(false);
    }

    async function openMaterial(uploadId) {
      if (!canReplace()) return null;
      clear(); adapter.clearImageDraft();
      if (!adapter.currentUser() || !adapter.currentCaseId()) { setStatus("请先选择个案。", "error"); return null; }
      const context = capture(); const ctl = controller(); busy = true;
      setStatus("正在打开已保存文档…", "running");
      try {
        const response = await adapter.getJson(`/api/documents/materials/${encodeURIComponent(uploadId)}`, signal(ctl));
        if (!current(context)) return null;
        const upload = response?.upload;
        if (response?.status !== "success" || upload?.purpose !== "document_source"
          || String(upload.id) !== String(uploadId) || !sameOwner(upload)
          || String(upload.case_id) !== context.caseId || !safeDownload(upload.download_url)
          || typeof upload.confirmed_text !== "string" || !upload.confirmed_text.trim() || upload.confirmed_text.length > 50000
          || !Array.isArray(response.pages) || !response.pages.length || response.pages.length > 12
          || !Array.isArray(response.warnings) || !response.warnings.every((value) => typeof value === "string")) throw Error("已保存材料返回的数据无效。");
        const savedPages = response.pages.map((page, index) => normalizePage(page, index, true));
        if (canonicalText(savedPages) !== upload.confirmed_text) throw Error("已保存材料的页面文字与确认文本不一致。");
        saved = { ...upload, filename: upload.original_name || upload.filename || "已保存文档", warnings: response.warnings, pages: savedPages };
        pageIndex = 0; reviewOpen = true;
        setStatus("已保存文字只读展示。点击“用作附件”可随下次生成使用。", "success");
        return upload;
      } catch (error) {
        if (current(context) && error?.name !== "AbortError") setStatus(adapter.safeErrorMessage(error, "无法打开材料；仍可从附件列表下载原文件。"), "error");
        return null;
      } finally { if (current(context)) { busy = false; requestController = null; render(); } }
    }
    function appendOpenedMaterial() {
      if (!saved || attachmentActive || busy) return;
      attachmentActive = true; reviewOpen = false; render(); setStatus();
    }
    async function appendSavedMaterial(uploadId) { if (await openMaterial(uploadId)) appendOpenedMaterial(); }

    function bind() {
      el("documentPageSelect").addEventListener("change", () => selectPage(el("documentPageSelect").value));
      el("documentPrevButton").addEventListener("click", () => selectPage(pageIndex));
      el("documentNextButton").addEventListener("click", () => selectPage(pageIndex + 2));
      el("documentPageText").addEventListener("input", () => {
        if (!draft || busy && (recognizingIndex === -1 || recognizingIndex === pageIndex)) return;
        draft.pages[pageIndex].text = el("documentPageText").value;
        el("documentConfirmButton").disabled = !canConfirm();
        renderAttachment();
      });
      el("documentRecognizeAllButton").addEventListener("click", recognizeAll);
      el("documentRecognizePageButton").addEventListener("click", recognizePage);
      el("documentStopButton").addEventListener("click", stop);
      el("documentConfirmButton").addEventListener("click", confirm);
      el("documentCancelButton").addEventListener("click", () => { if (!isSaving()) { reviewOpen = false; render(); } });
      el("documentAttachmentReviewButton").addEventListener("click", () => { if (!isSaving() && pages().length) { reviewOpen = !reviewOpen; render(); } });
      el("documentAttachmentRemoveButton").addEventListener("click", () => { if (canReplace()) clear(); });
      el("documentAppendButton").addEventListener("click", appendOpenedMaterial);
      el("documentZoomButton").addEventListener("click", () => {
        const zoom = el("documentOpenImageLink").classList.toggle("zoomed");
        el("documentZoomButton").textContent = zoom ? "缩小图片" : "放大图片";
      });
      clear();
    }
    return { bind, clear, isSaving, canReplace, preview, openMaterial, appendSavedMaterial, appendOpenedMaterial, recognizeAll, recognizePage, stop, confirm, getAttachmentState, getAttachmentEpoch: () => epoch, prepareForRun };
  }

  root.WorkbenchDocumentImport = { create };
  if (typeof module !== "undefined" && module.exports) module.exports = { create };
})(typeof window !== "undefined" ? window : globalThis);
