"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const base = process.argv[2];
const outputDir = path.resolve(process.argv[3] || process.env.WEB_BROWSER_ACCEPTANCE_OUTPUT_DIR || process.cwd());
const resultPath = path.resolve(
  process.env.WEB_BROWSER_ACCEPTANCE_RESULT_PATH || path.join(outputDir, "browser_result.json"),
);
const playwrightModule = process.env.WEB_BROWSER_ACCEPTANCE_PLAYWRIGHT_MODULE;
const browserExecutable = process.env.WEB_BROWSER_ACCEPTANCE_BROWSER_EXECUTABLE;

const result = {
  status: "ERROR",
  browser: {name: "unknown", version: "unknown"},
  viewports: [{width: 1440, height: 1000}, {width: 390, height: 844}],
  scenarios: [],
  console_errors: [],
  api_status_summary: [],
  screenshots: [],
  screenshot_failures: [],
  edited_docx: null,
  provider_error_events: [],
};

function writeResult() {
  try {
    fs.mkdirSync(path.dirname(resultPath), {recursive: true});
    fs.writeFileSync(resultPath, JSON.stringify(result, null, 2), {encoding: "utf8", flag: "w"});
  } catch (error) {
    // The Python launcher treats a missing/malformed result as ERROR.  Keep
    // this message out of the JSON because it can contain an absolute path.
    process.stderr.write("Unable to write browser result.\n");
  }
}

function safeMessage(error) {
  if (!error) return "Unknown browser error.";
  return String(error.message || error).slice(0, 1000);
}

function isLoopback(url) {
  try {
    const parsed = new URL(url);
    return (parsed.protocol === "http:" || parsed.protocol === "https:") &&
      (parsed.hostname === "127.0.0.1" || parsed.hostname === "localhost");
  } catch (_error) {
    return false;
  }
}

function endpointOf(url) {
  try {
    const parsed = new URL(url);
    return parsed.pathname.startsWith("/api/") ? parsed.pathname : null;
  } catch (_error) {
    return null;
  }
}

function installObservers(page) {
  const observer = {consoleErrors: [], requests: [], responses: [], screenshots: [], screenshotFailures: [], expectedHttpFailures: []};
  page.on("pageerror", error => observer.consoleErrors.push(String(error.message || error)));
  page.on("console", message => {
    if (message.type() === "error") observer.consoleErrors.push(message.text());
  });
  page.on("request", request => {
    const endpoint = endpointOf(request.url());
    if (endpoint) observer.requests.push({endpoint, method: request.method()});
  });
  page.on("response", response => {
    const endpoint = endpointOf(response.url());
    if (endpoint) {
      observer.responses.push({endpoint, method: response.request().method(), status: response.status()});
    }
  });
  return observer;
}

async function protectLoopback(context) {
  await context.route("**/*", route => {
    if (!isLoopback(route.request().url())) return route.abort();
    return route.continue();
  });
}

async function capture(page, observer, name) {
  const filename = path.basename(name);
  try {
    await page.screenshot({path: path.join(outputDir, filename), fullPage: true});
    observer.screenshots.push(filename);
    result.screenshots.push(filename);
    return filename;
  } catch (_error) {
    observer.screenshotFailures.push(filename);
    result.screenshot_failures.push(filename);
    return null;
  }
}

function mergeObserver(observer) {
  const expectedCounts = new Map();
  for (const endpoint of observer.expectedHttpFailures) {
    expectedCounts.set(endpoint, (expectedCounts.get(endpoint) || 0) + 1);
  }
  const actualFailureCounts = new Map();
  for (const response of observer.responses) {
    if (response.status >= 500 && response.status <= 599) {
      actualFailureCounts.set(response.endpoint, (actualFailureCounts.get(response.endpoint) || 0) + 1);
    }
  }
  const onlyExpectedFailures = [...actualFailureCounts.entries()].every(([endpoint, count]) => {
    return expectedCounts.get(endpoint) === count;
  }) && [...expectedCounts.entries()].every(([endpoint, count]) => {
    return actualFailureCounts.get(endpoint) === count;
  });
  let remainingExpectedNetworkErrors = onlyExpectedFailures
    ? [...expectedCounts.values()].reduce((total, count) => total + count, 0)
    : 0;
  observer.unexpectedConsoleErrors = observer.consoleErrors.filter(message => {
    const isGenericNetworkError = message === "Failed to load resource: the server responded with a status of 500 (Internal Server Error)";
    if (isGenericNetworkError && remainingExpectedNetworkErrors > 0) {
      remainingExpectedNetworkErrors -= 1;
      return false;
    }
    return true;
  });
  for (const message of observer.unexpectedConsoleErrors) {
    if (!result.console_errors.includes(message)) result.console_errors.push(message);
  }
  const counts = new Map();
  for (const item of result.api_status_summary) {
    counts.set(`${item.method} ${item.endpoint} ${item.status}`, item);
  }
  for (const response of observer.responses) {
    const key = `${response.method} ${response.endpoint} ${response.status}`;
    const existing = counts.get(key);
    if (existing) existing.count += 1;
    else {
      const row = {...response, count: 1};
      result.api_status_summary.push(row);
      counts.set(key, row);
    }
  }
}

function buildMainFlowScenarios({desktopDone, mobileDone, continuationDone, failure, unexpectedConsoleErrors, screenshotFailures, screenshots}) {
  const failureDetail = failure || "A dependent step was not reached.";
  const failed = Boolean(failure);
  return [
    scenario("desktop-main-flow", failed ? "FAIL" : desktopDone ? "PASS" : "FAIL", failed || !desktopDone ? failureDetail : null, screenshots),
    scenario("mobile-document-layout", failed ? "FAIL" : mobileDone ? "PASS" : "FAIL", failed || !mobileDone ? failureDetail : null, screenshots),
    scenario("synthetic-continuation-and-failure-retry", failed ? "FAIL" : continuationDone ? "PASS" : "FAIL", failed || !continuationDone ? failureDetail : null, screenshots),
    scenario(
      "identity-and-console-health",
      failed || unexpectedConsoleErrors.length || screenshotFailures.length ? "FAIL" : "PASS",
      failed || unexpectedConsoleErrors.length || screenshotFailures.length ? "Console, screenshot, or flow errors were observed." : null,
      screenshots,
    ),
  ];
}

function scenario(name, status, detail, screenshots = []) {
  const item = {name, status};
  if (detail) item.detail = safeMessage({message: detail});
  if (screenshots.length) item.screenshots = [...new Set(screenshots.map(file => path.basename(file)))];
  return item;
}

async function runMainBrowserFlow(browser) {
  const context = await browser.newContext({
    viewport: {width: 1440, height: 1000},
    acceptDownloads: true,
  });
  await protectLoopback(context);
  const page = await context.newPage();
  const observer = installObservers(page);
  const screenshots = [];
  let desktopDone = false;
  let mobileDone = false;
  let continuationDone = false;
  let failure = null;
  try {
    await page.goto(base, {waitUntil: "networkidle"});
    assert.equal(await page.title(), "Counselor Assistant");
    await page.locator("#loginOverlay").waitFor({state: "visible"});
    await page.locator("#loginUsername").fill("syntheticqa");
    await page.locator("#loginPassword").fill("SyntheticQa123!");
    await page.locator("#loginSubmitButton").click();
    await page.locator("#loginOverlay").waitFor({state: "hidden"});
    assert.equal(await page.locator("#caseTitleInput").isVisible(), true);

    await page.locator("#caseTitleInput").fill("合成个案 QA001");
    await page.locator("#clientCodeInput").fill("QA001");
    await page.locator("#createCaseButton").click();
    await page.waitForFunction(() => document.querySelector("#caseSelect").value !== "");
    const selectedCase = await page.locator("#caseSelect").inputValue();
    assert.ok(selectedCase, "case identity must be nonblank");
    await page.locator("#completionEnabled").uncheck();
    await page.locator("#inputText").fill("请整理这次会谈的咨询记录。合成材料：本周睡眠有所改善，工作压力仍需进一步核实。");
    assert.ok((await page.locator("#inputText").inputValue()).trim().length > 0);
    await page.locator("#docxToggle").check();
    const runResponse = page.waitForResponse(response => response.url().endsWith("/api/run"));
    await page.locator("#runButton").click();
    assert.equal((await runResponse).status(), 200);
    await page.locator("#documentPanel").waitFor({state: "visible", timeout: 15000});
    await page.locator(".document-editor__surface").waitFor({state: "visible", timeout: 15000});
    await capture(page, observer, "desktop-initial.png");

    const surface = page.locator(".document-editor__surface");
    const saveResponse = page.waitForResponse(response => response.url().endsWith("/api/documents") && response.request().method() === "POST");
    await surface.fill("合成编辑后的会谈记录：工作压力变化需要下次复核。");
    assert.equal((await saveResponse).status(), 200);
    await capture(page, observer, "desktop-edited.png");
    const regeneration = page.waitForResponse(response => response.url().endsWith("/api/documents") && response.request().method() === "POST");
    page.once("dialog", dialog => dialog.accept());
    await page.locator(".document-editor__button--regenerate").click();
    assert.equal((await regeneration).status(), 200);
    const downloaded = page.waitForEvent("download");
    await page.locator(".document-editor__button--download").click();
    const download = await downloaded;
    const editedDocx = path.join(outputDir, "edited-current.docx");
    await download.saveAs(editedDocx);
    result.edited_docx = path.basename(editedDocx);
    assert.equal(fs.existsSync(editedDocx), true);
    await page.locator("#documentPanelCloseButton").click();
    await page.locator("#documentPanel").waitFor({state: "hidden"});
    await page.locator("#documentOpenButton").click();
    await page.locator("#documentPanel").waitFor({state: "visible"});
    assert.match(await surface.innerText(), /合成编辑后的会谈记录/);
    await page.reload({waitUntil: "networkidle"});
    await page.locator("#introOverlay").waitFor({state: "hidden", timeout: 8000});
    await page.locator("#loginOverlay").waitFor({state: "hidden"});
    await page.locator("#caseSelect").selectOption(selectedCase);
    await page.locator("#runArtifactList").getByRole("button", {name: "打开结果", exact: true}).first().click();
    await page.locator("#documentOpenButton").waitFor({state: "visible"});
    if (!(await page.locator("#documentPanel").isVisible())) await page.locator("#documentOpenButton").click();
    await page.waitForFunction(() => document.querySelector(".document-editor__surface")?.innerText.includes("合成编辑后的会谈记录"));
    assert.equal(await page.locator("#caseSelect").inputValue(), selectedCase);
    desktopDone = true;
    await page.setViewportSize({width: 390, height: 844});
    await capture(page, observer, "mobile-document.png");
    await page.locator("#documentPanelCloseButton").click({timeout: 4000});
    await page.locator("#documentPanel").waitFor({state: "hidden"});
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), "narrow viewport must not overflow horizontally");
    await capture(page, observer, "mobile-conversation.png");
    mobileDone = true;

    await page.setViewportSize({width: 1440, height: 1000});
    await page.locator("#completionEnabled").check();
    const input = page.locator("#inputText");
    await input.fill("");
    await input.focus();
    const countContinuation = () => observer.requests.filter(item => item.endpoint === "/api/continue").length;
    const beforeComposition = countContinuation();
    await input.dispatchEvent("compositionstart", {data: "合成"});
    await input.fill("合成输入测试");
    await page.waitForTimeout(1200);
    assert.equal(countContinuation(), beforeComposition, "composition must suppress continuation requests");
    await input.dispatchEvent("compositionend", {data: "合成输入测试"});
    await page.locator("#completionGhost").waitFor({state: "visible"});
    assert.equal(countContinuation(), beforeComposition + 1, "composition end schedules one continuation request");
    const prefix = await input.inputValue();
    await input.press("End");
    await input.press("Tab");
    assert.ok((await input.inputValue()).length > prefix.length);
    await input.press("Control+z");
    assert.equal(await input.inputValue(), prefix);
    await input.fill("另一个合成输入");
    await page.locator("#completionGhost").waitFor({state: "visible"});
    const dismissedPrefix = await input.inputValue();
    await input.press("Escape");
    await page.locator("#completionGhost").waitFor({state: "hidden"});
    assert.equal(await input.inputValue(), dismissedPrefix);
    await input.fill("接受后继续手动输入");
    await page.locator("#completionGhost").waitFor({state: "visible"});
    await input.press("End");
    await input.press("Tab");
    const accepted = await input.inputValue();
    await page.keyboard.insertText("额外编辑");
    await input.press("Control+z");
    assert.equal(await input.inputValue(), accepted);

    await page.locator("#completionEnabled").uncheck();
    const failedInput = "[QA_FAIL] 合成失败材料，请保留以便重试。";
    observer.expectedHttpFailures.push("/api/run");
    await input.fill(failedInput);
    const failedResponse = page.waitForResponse(response => response.url().endsWith("/api/run"));
    await page.locator("#runButton").click();
    assert.equal((await failedResponse).status(), 500);
    result.provider_error_events.push("synthetic provider timeout");
    await page.locator("#retryRunButton").waitFor({state: "visible"});
    assert.equal(await input.inputValue(), failedInput);
    observer.expectedHttpFailures.push("/api/run");
    const retryResponse = page.waitForResponse(response => response.url().endsWith("/api/run"));
    await page.locator("#retryRunButton").click();
    assert.equal((await retryResponse).status(), 500);
    result.provider_error_events.push("synthetic provider timeout");
    assert.equal(await input.inputValue(), failedInput);
    await input.fill("已修正合成材料，请整理本次会谈记录。");
    const retried = page.waitForResponse(response => response.url().endsWith("/api/run"));
    await page.locator("#runButton").click();
    assert.equal((await retried).status(), 200);
    continuationDone = true;

    await page.route("**/api/logout", route => route.fulfill({
      status: 500,
      contentType: "application/json",
      body: JSON.stringify({status: "error", message: "synthetic logout failure"}),
    }));
    observer.expectedHttpFailures.push("/api/logout");
    await input.fill("退出前的合成敏感材料");
    await page.locator("#templatePath").evaluate(element => {
      element.value = "upload:synthetic-private-template";
      element.dispatchEvent(new Event("input", {bubbles: true}));
    });
    await page.locator("#logoutButton").click();
    await page.locator("#loginOverlay").waitFor({state: "visible"});
    assert.equal(await input.inputValue(), "");
    assert.equal(await page.locator("#templatePath").inputValue(), "");
    assert.equal(await page.locator("#documentPanel").isVisible(), false);
    assert.equal((await page.locator("#documentPanelContent").innerText()).trim(), "");
    assert.equal(await page.locator("#documentSaveButton").isEnabled(), false);
    assert.doesNotMatch(await page.locator("#loginMessage").innerText(), /synthetic logout failure/);
    await capture(page, observer, "logout-failed-local-clean.png");
  } catch (error) {
    failure = safeMessage(error);
    await capture(page, observer, "failure.png");
  } finally {
    mergeObserver(observer);
    await context.close();
  }

  return buildMainFlowScenarios({
    desktopDone,
    mobileDone,
    continuationDone,
    failure,
    unexpectedConsoleErrors: observer.unexpectedConsoleErrors,
    screenshotFailures: observer.screenshotFailures,
    screenshots,
  });
}

async function runAccountAndCaseRaces(browser) {
  const context = await browser.newContext({viewport: {width: 1440, height: 1000}});
  await protectLoopback(context);
  const page = await context.newPage();
  const observer = installObservers(page);
    const screenshots = [];
  let failure = null;
  try {
    const post = async (url, data) => {
      const response = await context.request.post(base + url, {data, maxRedirects: 0});
      const status = response.status();
      assert.equal(status >= 300 && status < 400, false, `${url} unexpectedly redirected (${status})`);
      assert.equal(response.ok(), true, `${url} status ${status}`);
      return response.json();
    };
    const login = async (user, password) => {
      await page.locator("#loginUsername").fill(user);
      await page.locator("#loginPassword").fill(password);
      await page.locator("#loginSubmitButton").click();
      await page.waitForFunction(userName => state.user?.username === userName && document.querySelector("#loginOverlay").classList.contains("hidden"), user);
      await page.waitForFunction(() => state.caseListLoadController === null);
    };
    await page.goto(base, {waitUntil: "networkidle"});
    assert.equal(await page.title(), "Counselor Assistant");
    await page.locator("#loginOverlay").waitFor({state: "visible"});
    await login("syntheticqa", "SyntheticQa123!");
    const suffix = Date.now();
    const accountB = `second${suffix}`;
    await post("/api/admin/users", {action: "create", username: accountB, password: "SyntheticB123!"});
    const first = (await post("/api/cases", {action: "create", title: `合成迟到个案 ${suffix}`, client_code: "RACE-A"})).case;
    const second = (await post("/api/cases", {action: "create", title: `合成当前个案 ${suffix}`, client_code: "RACE-B"})).case;
    for (const [record, notes] of [[first, "旧个案私密笔记"], [second, "当前个案笔记"]]) {
      await post("/api/cases", {action: "update", case_id: record.id, title: record.title, client_code: record.client_code, notes});
    }
    await page.evaluate(() => loadCases());
    await page.locator("#caseSelect").selectOption(String(first.id));
    await page.waitForFunction(id => String(state.caseDetail?.case.id) === String(id), first.id);
    await page.evaluate(() => {
      const original = window.fetch.bind(window);
      window.__holds = [];
      window.fetch = async (url, options = {}) => {
        const request = options.body ? JSON.parse(options.body) : {};
        const hold = window.__holds.find(item => !item.used && url === item.url && (item.action === undefined || request.action === item.action));
        if (!hold) return original(url, options);
        hold.used = true;
        const response = await original(url, {...options, signal: undefined});
        hold.ready = true;
        await new Promise(resolve => {hold.release = resolve;});
        return response;
      };
    });
    await page.evaluate(id => {
      window.__holds = [{url: "/api/cases", action: "detail"}];
      window.__pendingDetail = loadCaseDetail(String(id));
    }, first.id);
    await page.waitForFunction(() => window.__holds[0].ready);
    await page.locator("#caseSelect").selectOption(String(second.id));
    await page.waitForFunction(() => document.querySelector("#caseNotesInput").value === "当前个案笔记");
    await page.evaluate(async () => {window.__holds[0].release(); await window.__pendingDetail;});
    assert.equal(await page.locator("#caseNotesInput").inputValue(), "当前个案笔记");
    await page.evaluate(async () => {document.querySelector("#caseNotesInput").value = "当前个案更新笔记"; await saveCaseNotes();});
    assert.equal((await post("/api/cases", {action: "detail", case_id: first.id})).case.notes, "旧个案私密笔记");
    assert.equal((await post("/api/cases", {action: "detail", case_id: second.id})).case.notes, "当前个案更新笔记");

    await page.locator("#completionEnabled").uncheck();
    await page.locator("#inputText").fill("合成生成期间切换个案");
    await page.evaluate(() => {window.__holds = [{url: "/api/run"}]; window.__pendingRun = runAgent();});
    await page.waitForFunction(() => window.__holds[0].ready);
    await page.locator("#caseSelect").selectOption(String(first.id));
    await page.waitForFunction(id => String(state.caseDetail?.case.id) === String(id), first.id);
    await page.evaluate(async () => {window.__holds[0].release(); await window.__pendingRun;});
    assert.deepEqual(await page.evaluate(() => ({run: state.runId, retry: state.lastRequest, disabled: document.querySelector("#runButton").disabled})), {run: null, retry: null, disabled: false});
    await capture(page, observer, "case-switch-safe.png");

    await page.evaluate(id => {
      window.__holds = [
        {url: "/api/cases", action: undefined},
        {url: "/api/cases", action: "detail"},
        {url: "/api/cases", action: "demo_catalog"},
        {url: "/api/workspace", action: "status"},
      ];
      window.__pendingAccount = Promise.all([loadCases(), loadCaseDetail(String(id)), loadDemoCatalog(), refreshWorkspaceGovernance()]);
    }, first.id);
    await page.waitForFunction(() => window.__holds.every(item => item.ready));
    await page.locator("#logoutButton").click();
    await page.locator("#loginOverlay").waitFor({state: "visible"});
    await login(accountB, "SyntheticB123!");
    await page.evaluate(async () => {window.__holds.forEach(item => item.release()); await window.__pendingAccount;});
    assert.equal(await page.evaluate(() => state.user.username), accountB);
    assert.equal(await page.evaluate(() => state.caseDetail), null);
    assert.equal(await page.locator("#caseNotesInput").inputValue(), "");
    assert.equal(await page.locator("#caseSelect option").count(), 1);
    assert.doesNotMatch(await page.locator("body").innerText(), /旧个案私密笔记|RACE-A|RACE-B/);
    await capture(page, observer, "account-switch-safe.png");
  } catch (error) {
    failure = safeMessage(error);
    await capture(page, observer, "race-failure.png");
  } finally {
    mergeObserver(observer);
    await context.close();
  }
  const raceFailure = failure || (observer.screenshotFailures.length ? "Screenshot evidence could not be captured." : null);
  return [scenario("account-and-case-races", raceFailure ? "FAIL" : "PASS", raceFailure, screenshots)];
}

async function main() {
  if (!base || !isLoopback(base)) throw new Error("A loopback fixture URL is required.");
  if (!playwrightModule || !browserExecutable) throw new Error("Playwright and browser executable paths are required.");
  fs.mkdirSync(outputDir, {recursive: true});
  let chromium;
  try {
    ({chromium} = require(playwrightModule));
  } catch (error) {
    throw new Error(`Unable to load Playwright module: ${safeMessage(error)}`);
  }

  let browser = null;
  try {
    browser = await chromium.launch({executablePath: browserExecutable, headless: true});
    result.browser = {name: "Microsoft Edge", version: browser.version()};
    result.scenarios.push(...await runMainBrowserFlow(browser));
    result.scenarios.push(...await runAccountAndCaseRaces(browser));
  } catch (error) {
    result.scenarios.push(scenario("browser-launch-and-report", "ERROR", safeMessage(error)));
  } finally {
    if (browser) await browser.close().catch(() => {});
  }

  const hasError = result.scenarios.some(item => item.status === "ERROR");
  const hasFailure = result.scenarios.some(item => item.status === "FAIL");
  result.status = hasError ? "ERROR" : hasFailure || result.console_errors.length ? "FAIL" : "PASS";
}

if (require.main === module) {
  main()
    .catch(error => {
      result.status = "ERROR";
      result.scenarios.push(scenario("browser-launch-and-report", "ERROR", safeMessage(error)));
    })
    .finally(() => {
      writeResult();
      process.exitCode = result.status === "PASS" ? 0 : 1;
    });
}

module.exports = {buildMainFlowScenarios};
