// The Markdown that skills are written in, turned into elements. Text stays text: nothing in a skill can become HTML.
import { html } from "/preact-htm.js";

const MARKS = /(`[^`\n]+`|\*\*[^*\n]+\*\*|\[[^\]\n]+\]\([^)\s]+\))/;
const words = (text) => text.split(MARKS).map((part) => {
  if (/^`.+`$/.test(part)) return html`<code>${part.slice(1, -1)}</code>`;
  if (/^\*\*.+\*\*$/.test(part)) return html`<b>${part.slice(2, -2)}</b>`;
  const link = /^\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)$/.exec(part);
  return link ? html`<a href=${link[2]} target="_blank" rel="noreferrer noopener">${link[1]}</a>` : part.replace(/^\[([^\]]+)\]\([^)\s]+\)$/, "$1");
});
const cells = (row) => row.trim().replace(/^\||\|$/g, "").split(/(?<!\\)\|/).map((c) => words(c.trim().replaceAll("\\|", "|")));
const ITEM = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/;

export function Markdown({ text }) {
  const lines = text.replace(/<!--[\s\S]*?-->/g, "").split("\n"), out = [];
  for (let i = 0; i < lines.length;) {
    const line = lines[i], fence = /^\s*(`{3,}|~{3,})/.exec(line), title = /^(#{1,6})\s+(.*)$/.exec(line), item = ITEM.exec(line);
    if (fence) {
      const code = [];
      for (i += 1; i < lines.length && !lines[i].trim().startsWith(fence[1]); i += 1) code.push(lines[i]);
      i += 1;
      out.push(html`<pre class="scroll" tabindex="0">${code.join("\n")}</pre>`);
    } else if (title) {
      const size = Math.min(4, title[1].length + 1);
      out.push(html`<${`h${size}`}>${words(title[2])}<//>`);
      i += 1;
    } else if (item) {
      const items = [], ordered = /\d/.test(item[2]);
      for (; i < lines.length; i += 1) {
        const next = ITEM.exec(lines[i]);
        if (next && /\d/.test(next[2]) !== ordered && next[1].length <= item[1].length) break;
        if (next) items.push([next[3], next[1].length > item[1].length]);
        else if (/^\s+\S/.test(lines[i])) items.at(-1)[0] += ` ${lines[i].trim()}`;
        else break;
      }
      const start = ordered ? parseInt(item[2], 10) : undefined;
      out.push(html`<${ordered ? "ol" : "ul"} start=${start}>${items.map(([t, deep]) => html`<li style=${deep ? { marginLeft: "20px", listStyleType: "circle" } : undefined}>${words(t)}</li>`)}<//>`);
    } else if (/^\s*\|/.test(line) && /^\s*\|?[\s:|-]+$/.test(lines[i + 1] || "")) {
      const rows = [];
      for (i += 2; i < lines.length && /^\s*\|/.test(lines[i]); i += 1) rows.push(cells(lines[i]));
      out.push(html`<div class="table scroll" tabindex="0"><table><thead><tr>${cells(line).map((c) => html`<th scope="col">${c}</th>`)}</tr></thead>
        <tbody>${rows.map((r) => html`<tr>${r.map((c) => html`<td>${c}</td>`)}</tr>`)}</tbody></table></div>`);
    } else if (/^\s*>/.test(line)) {
      const quote = [];
      for (; i < lines.length && /^\s*>/.test(lines[i]); i += 1) quote.push(lines[i].replace(/^\s*>\s?/, ""));
      out.push(html`<blockquote>${words(quote.join(" "))}</blockquote>`);
    } else if (line.trim()) {
      const all = [];
      for (; i < lines.length && lines[i].trim() && !/^(#{1,6}\s|\s*(`{3}|~{3}|>|\|))/.test(lines[i]) && !ITEM.test(lines[i]); i += 1) all.push(lines[i].trim());
      if (!all.length) { all.push(line.trim()); i += 1; }   // a line that only looks like something else
      out.push(html`<p>${words(all.join(" "))}</p>`);
    } else i += 1;
  }
  return out;
}
