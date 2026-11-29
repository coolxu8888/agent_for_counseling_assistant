import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";

// Run against an already-running local workbench. All APIs are intercepted;
// this regression never reads cases or invokes a model.
const option = (name) => process.argv[process.argv.indexOf(name) + 1];
assert.ok(process.argv.includes("--playwright-module"), "Pass --playwright-module with an installed Playwright package path.");
const { chromium } = createRequire(import.meta.url)(option("--playwright-module"));
const baseUrl = process.argv.includes("--base-url") ? option("--base-url") : "http://127.0.0.1:8766/";
assert.ok(["127.0.0.1", "localhost"].includes(new URL(baseUrl).hostname), "Use a local test server.");
const evidence = fs.mkdtempSync(path.join(os.tmpdir(), "workbench-layout-"));
const browser = await chromium.launch({
  headless: true,
  ...(process.argv.includes("--browser-executable") ? { executablePath: option("--browser-executable") } : {}),
});
const measurements = [];
const json = (data) => ({ status: 200, contentType: "application/json", body: JSON.stringify(data) });

try {
  for (const viewport of [{ width: 900, height: 660 }, { width: 1280, height: 720 }, { width: 390, height: 844 }]) {
    const page = await browser.newPage({ viewport, reducedMotion: "reduce" });
    const errors = [];
    let requests = 0;
    let finishRun;
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("console", (message) => { if (message.type() === "error") errors.push(message.text()); });
    await page.route("**/api/**", (route) => route.fulfill(json({
      status: "success", user: { username: "synthetic-layout" }, cases: [], uploads: [], recent_runs: [], run_artifacts: [], checks: [],
    })));
    await page.route("**/api/run", async (route) => {
      requests += 1;
      await new Promise((resolve) => { finishRun = resolve; });
      await route.fulfill(json({ status: "success", clean_output: "不完整结果不可当作完成", validation: { output_complete: false }, error_code: "output_truncated", retryable: true }));
    });
    await page.route("**/api/runs", (route) => route.fulfill(json({
      status: "success", run_id: "synthetic-history", clean_output: `历史中的合成记录\n${"记录内容可以滚动查看。\n".repeat(40)}`,
      validation: { output_complete: true, structured_status: "PASS", safety_status: "PASS" },
    })));
    await page.goto(baseUrl);
    assert.equal(await page.title(), "Counselor Assistant");
    await page.evaluate(() => {
      hideLogin();
      document.getElementById("introOverlay").classList.add("hidden");
      document.getElementById("completionEnabled").checked = false;
      state.conversation = [];
      appendConversationMessage("assistant", `合成结果\n${"结果可以滚动，发送按钮保持可见。\n".repeat(30)}`);
    });
    const inspect = async (name) => {
      if (viewport.width < 780) await page.evaluate(() => window.scrollTo(0, document.querySelector(".conversation").offsetTop - 10));
      const size = await page.evaluate(() => {
        const rect = (selector) => {
          const element = document.querySelector(selector);
          const box = element.getBoundingClientRect();
          return { top: box.top, bottom: box.bottom, height: element.clientHeight, scrollHeight: element.scrollHeight };
        };
        return { messages: rect("#messageList"), composer: rect(".composer-scroll"), send: rect("#runButton"), conversation: rect(".conversation"), topbar: rect(".topbar"), brandTitle: rect(".brand h1"), pageWidth: document.documentElement.scrollWidth, width: innerWidth, height: innerHeight };
      });
      assert.ok(size.messages.height >= 120, `${name}: the result must retain a readable scroll viewport`);
      if (["result", "running", "history"].includes(name) && viewport.width >= 780) {
        const minimumResultHeight = viewport.width === 900 ? 170 : 200;
        assert.ok(size.messages.height >= minimumResultHeight, `${name}: desktop result should retain at least ${minimumResultHeight}px, got ${size.messages.height}px`);
      }
      assert.ok(size.composer.height > 30, `${name}: the input/review scroll area must remain usable`);
      assert.ok(size.send.top >= 0 && size.send.bottom <= size.height + 1, `${name}: send must remain visible`);
      assert.ok(size.send.bottom <= size.conversation.bottom, `${name}: conversation must not clip send`);
      assert.ok(size.pageWidth <= size.width, `${name}: no horizontal overflow`);
      await page.screenshot({ path: path.join(evidence, `${viewport.width}x${viewport.height}-${name}.png`) });
      measurements.push({ viewport, name, ...size });
    };
    await inspect("result");
    await page.evaluate(() => { document.getElementById("documentReviewPanel").hidden = false; });
    await page.locator("#documentPageText").fill("人工修订的合成资料");
    await page.locator("#documentConfirmButton").scrollIntoViewIfNeeded();
    await inspect("review-expanded");
    await page.locator("#inputText").fill("只用于布局测试的合成材料");
    await inspect("input-editing");
    await page.locator("#runButton").click();
    await page.waitForFunction(() => document.getElementById("runStatus").textContent === "正在生成");
    await inspect("running");
    assert.equal(requests, 1);
    finishRun();
    await page.waitForFunction(() => document.getElementById("runStatus").textContent === "生成失败");
    await inspect("error");
    assert.equal(requests, 1, "validation failure must not trigger an automatic model retry");
    assert.equal(await page.locator("#retryRunButton").isVisible(), true);
    assert.doesNotMatch(await page.locator("#messageList").innerText(), /不完整结果不可当作完成/);
    await page.evaluate(() => {
      document.getElementById("documentReviewPanel").hidden = true;
      return openSavedRun("synthetic-history");
    });
    await inspect("history");
    assert.equal(await page.locator("#runStatus").innerText(), "已重新打开");
    assert.match(await page.locator("#messageList").innerText(), /历史中的合成记录/);
    await page.evaluate(() => {
      setCaseContext({ title: "文件验收 DOCX 合成个案 20261028 超长历史记录标题", client_code: "SYNTHETIC-20261028-LONG" });
      state.lastRequest = null;
      updateRunResult({ status: "error", error_code: "structured_output_invalid", retryable: true });
      setWorkspaceNotice("这条历史记录的生成未完成，请重新提交材料生成。", "error");
    });
    await inspect("long-case-error-notice");
    const longTitleLayout = measurements.at(-1);
    assert.ok(longTitleLayout.brandTitle.height <= 28, "long case names and notices must not wrap the product brand into multiple lines");
    if (viewport.width >= 780) assert.ok(longTitleLayout.topbar.height <= 90, "desktop notices must not grow the topbar and crowd the result");
    assert.deepEqual(errors, []);
    await page.close();
  }
  fs.writeFileSync(path.join(evidence, "measurements.json"), JSON.stringify(measurements, null, 2));
  console.log(`Workbench layout: ${measurements.length} states PASS; evidence ${evidence}`);
} finally {
  await browser.close();
}
