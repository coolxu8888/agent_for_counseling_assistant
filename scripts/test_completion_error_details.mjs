import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const source = fs.readFileSync(new URL("../web-workbench/completion.js", import.meta.url), "utf8");
class Element {
  constructor() { this.value = ""; this.checked = true; this.textContent = ""; this.hidden = true; this.dataset = {}; this.events = new Map(); }
  addEventListener(name, fn) { this.events.set(name, fn); }
  removeEventListener(name) { this.events.delete(name); }
  dispatch(name, extra = {}) { const event = { preventDefault() { this.prevented = true; }, ...extra }; this.events.get(name)?.(event); return event; }
}
let checks = 0;
function setup(request, { statusNode = true } = {}) {
  const timers = new Map(); let serial = 0; let requests = 0;
  const input = new Element(), ghost = new Element(), status = new Element(), updates = [];
  const context = vm.createContext({ window: {}, AbortController, setTimeout(fn) { timers.set(++serial, fn); return serial; }, clearTimeout(id) { timers.delete(id); } });
  vm.runInContext(source, context, { filename: fileURLToPath(new URL("../web-workbench/completion.js", import.meta.url)) });
  const controller = context.window.WorkbenchCompletion.createContinuationController({ input, ghost,
    ...(statusNode ? { status } : {}), delay: 0,
    ...(request ? { request: (...args) => { requests++; return request(...args); } } : {}),
    onStatus(update) { updates.push(JSON.parse(JSON.stringify(update))); },
  });
  const flush = async () => { const tasks = [...timers.values()]; timers.clear(); tasks.forEach(fn => fn()); await Promise.resolve(); await Promise.resolve(); await Promise.resolve(); };
  const trigger = async () => { input.value = "合成续写输入"; input.dispatch("input"); await flush(); };
  return { input, ghost, status, updates, controller, flush, trigger, get requests() { return requests; }, get last() { return updates.at(-1); } };
}
const sensitive = "Bearer synthetic-secret-token trace=/private/provider";
for (const [status, reason] of [
  [401, "尚未登录，请先登录。"], [403, "当前账号无权使用续写。"],
  [404, "当前个案不存在或无法访问。"], [429, "续写请求过于频繁，请稍后再试。"],
  [400, "输入内容不符合续写要求。"], [503, "尚未配置续写服务。"],
  [504, "等待续写服务响应超时。"], [502, "续写服务未成功返回内容。"],
]) {
  const x = setup(async () => { throw Object.assign(Error(sensitive), { status, data: { message: sensitive } }); });
  await x.trigger();
  assert.deepEqual(x.last, { message: "续写暂时不可用", kind: "error", reason });
  assert.equal(x.status.textContent, "续写暂时不可用");
  await x.flush(); assert.equal(x.requests, 1, "an error never schedules a paid retry");
  assert.doesNotMatch(JSON.stringify(x.updates), /Bearer|secret|private|trace/); checks++;
}
for (const [error, reason] of [
  [new TypeError(sensitive), "连接续写服务失败。"],
  [Object.assign(Error(sensitive), { code: "request_timeout" }), "等待续写服务响应超时。"],
  [Object.assign(Error(sensitive), { data: { code: "authentication_required" } }), "尚未登录，请先登录。"],
  [Object.assign(Error(sensitive), { status: 500, code: sensitive }), "服务未提供具体原因。"],
  [Error("timeout " + sensitive), "服务未提供具体原因。"],
]) {
  const x = setup(async () => { throw error; }, { statusNode: false });
  await x.trigger(); assert.equal(x.last.reason, reason);
  assert.doesNotMatch(JSON.stringify(x.updates), /Bearer|secret|private|trace/); checks++;
}
for (const action of ["clear", "dismiss", "disable", "composition", "escape", "empty", "destroy"]) {
  const x = setup(async () => { throw Object.assign(Error(sensitive), { status: 503 }); });
  await x.trigger(); assert.ok(x.last.reason);
  if (action === "disable") x.controller.setEnabled(false);
  else if (action === "composition") {
    x.input.dispatch("compositionstart");
    for (const key of ["Tab", "Escape", "z"]) assert.equal(x.input.dispatch("keydown", { key, ctrlKey: key === "z" }).prevented, undefined);
  } else if (action === "escape") assert.equal(x.input.dispatch("keydown", { key: "Escape" }).prevented, undefined);
  else if (action === "empty") { x.input.value = ""; x.input.dispatch("input"); }
  else x.controller[action]();
  assert.equal(x.last.reason, "", `${action} clears stale error details`);
  assert.notEqual(x.last.kind, "error");
  await x.flush(); assert.equal(x.requests, 1); checks++;
}
{
  let fail = true;
  const x = setup(async () => { if (fail) throw Object.assign(Error(sensitive), { status: 429 }); return { text: "候选" }; });
  await x.trigger(); fail = false;
  x.input.dispatch("input"); assert.equal(x.last.reason, "", "new editing clears the old cause before the next response");
  await x.flush(); assert.deepEqual(x.last, { message: "续写候选已准备", kind: "ready", reason: "" });
  assert.equal(x.ghost.textContent, "候选"); assert.equal(x.requests, 2); checks++;
}
{
  const x = setup(null, { statusNode: false });
  assert.deepEqual(x.last, { message: "续写服务尚未接通", kind: "idle", reason: "尚未连接续写请求接口。" });
  x.controller.clear(); assert.equal(x.last.reason, ""); checks++;
}
{
  let reject;
  const x = setup(() => new Promise((_resolve, no) => { reject = no; }));
  await x.trigger(); x.input.dispatch("compositionstart");
  reject(Object.assign(Error(sensitive), { status: 502 })); await x.flush();
  assert.deepEqual(x.last, { message: "", kind: "idle", reason: "" }); checks++;
}
console.log(`completion error details: ${checks} checks PASS`);
