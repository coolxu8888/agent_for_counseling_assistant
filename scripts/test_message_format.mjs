import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

class Node {
  constructor(tag, document, text = "") {
    this.tagName = tag.toUpperCase(); this.ownerDocument = document;
    this.children = []; this.attributes = {}; this.style = {}; this._text = text;
  }
  appendChild(child) { this.children.push(child); return child; }
  replaceChildren(...children) { this.children = children; this._text = ""; }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  getAttribute(name) { return this.attributes[name] ?? null; }
  set textContent(text) { this._text = String(text); this.children = []; }
  get textContent() { return this._text + this.children.map(child => child.textContent).join(""); }
  set innerHTML(_) { throw Error("Untrusted model text must never use innerHTML"); }
}
const document = {
  createElement: tag => new Node(tag, document),
  createTextNode: text => new Node("#text", document, text),
};
const context = vm.createContext({ window: {}, document });
const moduleUrl = new URL("../web-workbench/message-format.js", import.meta.url);
vm.runInContext(fs.readFileSync(moduleUrl, "utf8"), context);
const render = context.window.WorkbenchMessageFormat.render;
function formatted(text) { const node = document.createElement("div"); render(node, text); return node; }
function all(node, tag) {
  return node.children.flatMap(child => [...(child.tagName === tag.toUpperCase() ? [child] : []), ...all(child, tag)]);
}

{
  const text = "# 咨询记录\n\n## 基本情况\n正文\n### 情绪\n内容\n### 行为\n内容\n## 后续安排\n### 目标\n内容";
  const node = formatted(text);
  assert.deepEqual(all(node, "h3").map(n => n.textContent), ["咨询记录"]);
  assert.deepEqual(all(node, "h4").map(n => n.textContent), ["1. 基本情况", "2. 后续安排"]);
  assert.deepEqual(all(node, "h5").map(n => n.textContent), ["1.1 情绪", "1.2 行为", "2.1 目标"]);
  assert.equal(text.startsWith("# 咨询记录"), true, "formatting must not rewrite the source");
}
{
  const node = formatted("## 一、现状\n### （一）情绪\n## 2. 下一步\n### 2.1 任务\n## 补充");
  assert.deepEqual(all(node, "h4").map(n => n.textContent), ["一、现状", "2. 下一步", "3. 补充"]);
  assert.deepEqual(all(node, "h5").map(n => n.textContent), ["（一）情绪", "2.1 任务"]);
  const headings = formatted("# 情况\n## 子节\n# 安排\n## 子节");
  assert.deepEqual(all(headings, "h3").map(n => n.textContent), ["1. 情况", "2. 安排"]);
  assert.deepEqual(all(headings, "h4").map(n => n.textContent), ["1.1 子节", "2.1 子节"]);
  const emphasized = formatted("## **一、基本情况**\n## **2. 后续安排**\n## 第三部分：补充");
  assert.deepEqual(all(emphasized, "h4").map(n => n.textContent), ["一、基本情况", "2. 后续安排", "第三部分：补充"]);
}
{
  const node = formatted("- 第一点\n- 第二点\n  - 子项\n  - 子项二\n- 第三点\n\n3. 起始三\n4. 接四\n7. 跳到七\n  5) 子项五\n  6) 子项六");
  const lists = all(node, "ol");
  assert.equal(all(node, "ul").length, 0);
  assert.equal(lists.length, 3, "blank lines keep a list continuous; indentation creates nested lists");
  assert.equal(lists[0].getAttribute("start"), "1");
  assert.equal(lists[1].getAttribute("start"), "1");
  assert.equal(lists[2].getAttribute("start"), "5");
  assert.equal(all(node, "li").some(n => n.getAttribute("value") === "7"), true);
  const standalone = formatted("3. 三\n4. 四");
  assert.equal(all(standalone, "ol")[0].getAttribute("start"), "3");
}
{
  const node = formatted("这里有**重点**、*斜体*、__强调__、_说明_与 `C# <script>`。\n下一行\n\n另一个段落。\n\n***同时强调***");
  assert.equal(all(node, "p").length, 3);
  assert.deepEqual(all(node, "strong").map(n => n.textContent), ["重点", "强调", "同时强调"]);
  assert.deepEqual(all(node, "em").map(n => n.textContent), ["斜体", "说明", "同时强调"]);
  assert.equal(all(node, "code")[0].textContent, "C# <script>");
}
{
  const source = 'C# 与 issue #123，原话是“# 这是引文”。\n"# quoted heading"\n#hashtag 不应变成标题。';
  const node = formatted(source);
  assert.equal(all(node, "h3").length, 0);
  assert.equal(node.textContent, source);
}
{
  const node = formatted("| 项目 | 说明 |\n| :--- | ---: |\n| **情绪** | `a|b` |\n| 行为 | a\\|b |\n\n后续段落");
  assert.equal(all(node, "table").length, 1);
  assert.deepEqual(all(node, "th").map(n => n.textContent), ["项目", "说明"]);
  assert.deepEqual(all(node, "td").map(n => n.textContent), ["情绪", "a|b", "行为", "a|b"]);
  assert.equal(node.children[0].style.overflowX, "auto", "tables need a narrow-screen scroll container");
  assert.equal(all(node, "p")[0].textContent, "后续段落");
}
{
  const source = '<script>alert(1)</script>\n<img src=x onerror=alert(2)>\n\n## **<svg/onload=alert(3)>**\n\n- <iframe src=javascript:alert(4)>\n\n| a | b |\n| --- | --- |\n| <img onerror=x> | [click](javascript:alert(5)) |';
  const node = formatted(source);
  for (const tag of ["script", "img", "svg", "iframe", "a"]) assert.equal(all(node, tag).length, 0, tag);
  assert.equal(node.textContent.includes("<script>alert(1)</script>"), true);
  assert.equal(node.textContent.includes("javascript:alert(5)"), true);
}
{
  const node = formatted("```html\n# literal\n<script>not executable</script>\n```\n\n## 真正标题");
  assert.equal(all(node, "pre")[0].textContent, "# literal\n<script>not executable</script>");
  assert.equal(all(node, "script").length, 0);
  assert.equal(all(node, "h4")[0].textContent, "1. 真正标题");
  render(node, "新的普通文字");
  assert.equal(node.children.length, 1);
  assert.equal(all(node, "h3").length, 0);
  assert.equal(node.textContent, "新的普通文字");
  render(node, "");
  assert.equal(node.children.length, 0);
}
{
  const node = formatted("## 主节\n#### 跳级小节\n###### 深层\n### 返回\n## 新主节");
  const headings = node.children.filter(child => /^H[3-6]$/.test(child.tagName));
  assert.deepEqual(headings.map(n => n.textContent), ["1. 主节", "1.1 跳级小节", "1.1.1 深层", "1.2 返回", "2. 新主节"]);
  assert.equal(headings.every(n => !n.textContent.startsWith("#")), true);
}
console.log("message format tests passed (headings, lists, inline text, tables, literal hashes, safe DOM)");
