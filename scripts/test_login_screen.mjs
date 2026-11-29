import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import { test } from "node:test";

const appPath = new URL("../web-workbench/app.js", import.meta.url);
const source = fs.readFileSync(appPath, "utf8");

function loginHarness() {
  const fields = new Map();
  const storage = new Map();
  const element = (id) => {
    if (!fields.has(id)) fields.set(id, {
      value: "", type: "password", checked: false, dataset: {}, hidden: false,
      attributes: new Map(),
      setAttribute(name, value) { this.attributes.set(name, String(value)); },
      getAttribute(name) { return this.attributes.get(name) || null; },
    });
    return fields.get(id);
  };
  const context = vm.createContext({
    console, URLSearchParams,
    document: { getElementById: element, documentElement: { lang: "zh-CN" } },
    window: { location: { search: "" } },
    localStorage: {
      getItem: (key) => storage.get(key) || null,
      setItem: (key, value) => storage.set(key, String(value)),
      removeItem: (key) => storage.delete(key),
    },
  });
  vm.runInContext(source.slice(0, source.indexOf("// Browser bootstrap")), context);
  return { context, element, storage };
}

test("a first visit shows the approved login instead of the old introduction", () => {
  const { context } = loginHarness();
  assert.equal(vm.runInContext("shouldShowIntro()", context), false);
  context.window.location.search = "?intro=1";
  assert.equal(vm.runInContext("shouldShowIntro()", context), true,
    "the existing introduction remains explicitly accessible");
});

test("password visibility toggles without changing the password or submitting it", () => {
  const { context, element } = loginHarness();
  element("loginPassword").value = "Unchanged-Password";
  assert.equal(vm.runInContext("typeof toggleLoginPassword", context), "function",
    "the eye control needs a real visibility action");
  vm.runInContext("toggleLoginPassword()", context);
  assert.equal(element("loginPassword").type, "text");
  assert.equal(element("loginPasswordToggle").getAttribute("aria-pressed"), "true");
  vm.runInContext("toggleLoginPassword()", context);
  assert.equal(element("loginPassword").type, "password");
  assert.equal(element("loginPassword").value, "Unchanged-Password");
  assert.equal(element("loginPasswordToggle").getAttribute("aria-pressed"), "false");
});

test("remember me persists only the opted-in account name, never a password", () => {
  const { context, element, storage } = loginHarness();
  assert.equal(vm.runInContext("typeof rememberLoginAccount", context), "function",
    "the remember control must govern persistence");
  element("loginPassword").value = "Must-not-be-stored";
  element("loginRememberAccount").checked = true;
  vm.runInContext('rememberLoginAccount("counselor-a")', context);
  assert.equal(storage.get("counselor_agent_login_username"), "counselor-a");
  assert.equal([...storage.values()].includes("Must-not-be-stored"), false);
  element("loginRememberAccount").checked = false;
  vm.runInContext('rememberLoginAccount("counselor-b")', context);
  assert.equal(storage.has("counselor_agent_login_username"), false);
});
