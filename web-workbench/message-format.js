(function (root) {
  "use strict";

  const heading = (line) => /^ {0,3}(#{1,6})\s+(.+?)\s*$/.exec(line);
  const fence = (line) => /^ {0,3}(`{3,}|~{3,})[^`]*$/.exec(line);
  const listItem = (line) => /^(\s*)([-+*]|\d{1,9}[.)、．])\s+(.+)$/.exec(line);
  const indentation = (space) => space.replace(/\t/g, "    ").length;

  function inline(parent, text, doc, depth = 0) {
    let plain = "";
    const flush = () => { if (plain) parent.appendChild(doc.createTextNode(plain)); plain = ""; };
    for (let index = 0; index < text.length;) {
      if (text[index] === "\\" && /[\\`*_{}\[\]()#+.!|>-]/.test(text[index + 1] || "")) {
        plain += text[index + 1]; index += 2; continue;
      }
      const marker = ["`", "***", "___", "**", "__", "*", "_"].find(value => text.startsWith(value, index));
      if (!marker || depth >= 12 || (marker.includes("_") && /[A-Za-z0-9]/.test(text[index - 1] || ""))) {
        plain += text[index++]; continue;
      }
      const end = text.indexOf(marker, index + marker.length);
      const content = end < 0 ? "" : text.slice(index + marker.length, end);
      if (!content || (marker !== "`" && (content.trim() !== content || text[end - 1] === "\\"))) {
        plain += marker; index += marker.length; continue;
      }
      flush();
      const tag = marker === "`" ? "code" : marker.length > 1 ? "strong" : "em";
      const node = doc.createElement(tag);
      if (marker === "`") node.textContent = content;
      else if (marker.length === 3) {
        const emphasis = doc.createElement("em"); inline(emphasis, content, doc, depth + 1); node.appendChild(emphasis);
      } else inline(node, content, doc, depth + 1);
      parent.appendChild(node); index = end + marker.length;
    }
    flush();
  }

  function tableCells(line) {
    const value = line.trim().replace(/^\|/, "").replace(/(?<!\\)\|$/, "");
    const cells = []; let cell = ""; let inCode = false;
    for (let index = 0; index < value.length; index++) {
      const char = value[index];
      if (char === "\\" && value[index + 1] === "|") { cell += "|"; index++; }
      else if (char === "`") { inCode = !inCode; cell += char; }
      else if (char === "|" && !inCode) { cells.push(cell.trim()); cell = ""; }
      else cell += char;
    }
    cells.push(cell.trim()); return cells;
  }

  function tableStart(lines, index) {
    if (!lines[index]?.includes("|") || !lines[index + 1]?.includes("|")) return null;
    const columns = tableCells(lines[index]); const separators = tableCells(lines[index + 1]);
    return columns.length > 1 && columns.length === separators.length && separators.every(cell => /^:?-{3,}:?$/.test(cell))
      ? { columns, separators } : null;
  }

  function numberedHeading(text) {
    text = text.replace(/^(?:\*{1,3}|_{1,3}|`)/, "");
    const arabic = /^(\d+(?:\.\d+)*)(?:[.．、)）]\s*|\s+|$)/.exec(text);
    if (arabic) return { numbered: true, ordinal: Number(arabic[1].split(".").pop()) };
    const chinese = /^(?:[（(])?([一二三四五六七八九十百零〇两\d]+)(?:[、．.]|[）)])/.exec(text);
    if (chinese) return { numbered: true };
    return { numbered: /^第[一二三四五六七八九十百零〇两\d]+(?:章|节|部分|篇|段|条)/.test(text) };
  }

  function render(container, text) {
    const doc = container.ownerDocument || root.document;
    const lines = String(text ?? "").replace(/\r\n?/g, "\n").split("\n");
    container.replaceChildren();
    const headings = []; let insideFence = null;
    for (let index = 0; index < lines.length; index++) {
      const code = fence(lines[index]);
      if (code) {
        if (!insideFence) insideFence = code[1];
        else if (code[1][0] === insideFence[0] && code[1].length >= insideFence.length) insideFence = null;
      } else if (!insideFence) {
        const found = heading(lines[index]); if (found) headings.push({ index, level: found[1].length });
      }
    }
    const titleIndex = headings[0]?.level === 1 && headings.filter(item => item.level === 1).length === 1 ? headings[0].index : -1;
    const levels = []; const counts = []; let previousLevel = 0;

    function addHeading(match, index) {
      const level = match[1].length; const content = match[2].replace(/\s+#+\s*$/, "");
      if (index === titleIndex) {
        const title = doc.createElement("h3"); title.className = "message-document-title";
        inline(title, content, doc); container.appendChild(title); return;
      }
      while (levels.length && levels[levels.length - 1] > level) levels.pop();
      let depth;
      if (levels[levels.length - 1] === level) {
        depth = levels.length - 1; counts[depth]++;
      } else {
        depth = levels.length; levels.push(level);
        counts[depth] = previousLevel > level ? (counts[depth] || 0) + 1 : 1;
      }
      counts.length = depth + 1; previousLevel = level;
      const existing = numberedHeading(content);
      if (Number.isSafeInteger(existing.ordinal) && existing.ordinal > 0) counts[depth] = existing.ordinal;
      const prefix = counts.join(".") + (depth === 0 ? ". " : " ");
      const node = doc.createElement(`h${Math.min(6, level + 2)}`);
      inline(node, existing.numbered ? content : prefix + content, doc); container.appendChild(node);
    }

    function addList(start) {
      const stack = []; const base = indentation(listItem(lines[start])[1]); let index = start;
      while (index < lines.length) {
        const item = listItem(lines[index]);
        if (!item) {
          if (!lines[index].trim()) {
            let next = index + 1; while (next < lines.length && !lines[next].trim()) next++;
            const following = listItem(lines[next] || "");
            if (following && indentation(following[1]) >= base) { index = next; continue; }
          }
          const tail = stack[stack.length - 1];
          if (lines[index].trim() && indentation(/^\s*/.exec(lines[index])[0]) > tail.indent
              && !heading(lines[index]) && !fence(lines[index]) && !tableStart(lines, index)) {
            inline(tail.last, "\n" + lines[index].trim(), doc); index++; continue;
          }
          break;
        }
        const indent = indentation(item[1]); if (indent < base) break;
        const ordinal = /^\d/.test(item[2]) ? parseInt(item[2], 10) : null;
        while (stack.length && stack[stack.length - 1].indent > indent) stack.pop();
        if (!stack.length || stack[stack.length - 1].indent < indent) {
          const list = doc.createElement("ol"); list.setAttribute("start", String(ordinal ?? 1));
          (stack.length ? stack[stack.length - 1].last : container).appendChild(list);
          stack.push({ indent, list, next: ordinal ?? 1, last: null });
        }
        const current = stack[stack.length - 1]; const node = doc.createElement("li");
        if (ordinal !== null && ordinal !== current.next) node.setAttribute("value", String(ordinal));
        current.next = (ordinal ?? current.next) + 1;
        inline(node, item[3], doc); current.list.appendChild(node); current.last = node; index++;
      }
      return index;
    }

    for (let index = 0; index < lines.length;) {
      if (!lines[index].trim()) { index++; continue; }
      const code = fence(lines[index]);
      if (code) {
        const body = []; index++;
        while (index < lines.length) {
          const close = fence(lines[index]);
          if (close && close[1][0] === code[1][0] && close[1].length >= code[1].length) { index++; break; }
          body.push(lines[index++]);
        }
        const pre = doc.createElement("pre"); const node = doc.createElement("code");
        node.textContent = body.join("\n"); pre.appendChild(node); container.appendChild(pre); continue;
      }
      const match = heading(lines[index]);
      if (match) { addHeading(match, index++); continue; }
      if (listItem(lines[index])) { index = addList(index); continue; }
      const table = tableStart(lines, index);
      if (table) {
        const wrap = doc.createElement("div"); wrap.className = "message-table-scroll";
        wrap.style.overflowX = "auto"; wrap.style.maxWidth = "100%";
        const node = doc.createElement("table"); node.style.minWidth = "100%";
        const head = doc.createElement("thead"); const body = doc.createElement("tbody");
        const row = (cells, tag) => {
          const tr = doc.createElement("tr");
          cells.forEach((cell, column) => {
            const td = doc.createElement(tag); const separator = table.separators[column];
            td.style.textAlign = separator.endsWith(":") ? separator.startsWith(":") ? "center" : "right" : "left";
            inline(td, cell, doc); tr.appendChild(td);
          }); return tr;
        };
        head.appendChild(row(table.columns, "th")); index += 2;
        while (index < lines.length && lines[index].includes("|") && lines[index].trim()) {
          const cells = tableCells(lines[index]); if (cells.length !== table.columns.length) break;
          body.appendChild(row(cells, "td")); index++;
        }
        node.appendChild(head); node.appendChild(body); wrap.appendChild(node); container.appendChild(wrap); continue;
      }
      const paragraph = [lines[index++]];
      while (index < lines.length && lines[index].trim() && !heading(lines[index])
          && !fence(lines[index]) && !listItem(lines[index]) && !tableStart(lines, index)) paragraph.push(lines[index++]);
      const node = doc.createElement("p"); inline(node, paragraph.join("\n"), doc); container.appendChild(node);
    }
    return container;
  }

  root.WorkbenchMessageFormat = { render };
  if (typeof module !== "undefined" && module.exports) module.exports = { render };
})(typeof window !== "undefined" ? window : globalThis);
