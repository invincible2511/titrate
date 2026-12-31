// What only the dashboard has: how sessions and tools are called, and what the features cost. The rest is in lib.js of the second brain.
import { html } from "/preact-htm.js";
import { cx } from "/lib.js";

export const left = (seconds) => seconds >= 5400 ? `${Math.round(seconds / 3600)} h left` : `${Math.max(1, Math.round(seconds / 60))} min left`;
export const gb = (bytes) => `${(bytes / 1024 ** 3).toFixed(1)} GB`;

const TOOLS = { "claude-code": "Claude Code", claude: "Claude Code", opencode: "OpenCode", codex: "Codex", "codex-mcp-client": "Codex", cursor: "Cursor",
  "cursor-vscode": "Cursor", windsurf: "Windsurf", "gemini-cli": "Gemini CLI", cli: "The titrate command", mcp: "An AI tool" };
export const toolName = (id) => TOOLS[id] || (id || "").replace(/-/g, " ").replace(/^./, (c) => c.toUpperCase());

// What to call a session: its title, or its tool and start time. The short name stays in use between programs.
const labels = {};
export const learn = (more) => Object.assign(labels, more);
export const who = (name) => name === "you" ? "You" : (name || "").split(" and ").map((n) => labels[n] || n).join(" and ");
// The same inside a sentence, where a title needs its quotation marks.
export const called = (name) => name === "you" ? "you" : (name || "").split(" and ").map((n) => labels[n] ? `“${labels[n]}”` : n).join(" and ");

// One calm colour for each session, the same everywhere it is named.
const hues = new Map();
export const hue = (name) => { if (!hues.has(name)) hues.set(name, hues.size % 6); return `tint-${hues.get(name)}`; };
export const Mark = ({ name, small }) => html`<span class=${cx("mark", name === "you" ? "mark-you" : hue(name), small && "small")} aria-hidden="true">${
  name === "you" ? "You" : (who(name).match(/[\p{L}\p{N}]+/gu) || [name]).slice(0, 2).map((w) => [...w][0].toUpperCase()).join("")}</span>`;

export const Path = ({ path }) => {
  const at = path.lastIndexOf("/");
  return html`<span class="path" title=${path}><b>${path.slice(at + 1)}</b>${at > 0 && html`<span>${path.slice(0, at)}</span>`}</span>`;
};

// The features that add tokens to every session, and their sum.
export const layers = (settings) => settings ? settings.features.filter((f) => f.on && f.tokens) : [];
export const total = (settings) => layers(settings).reduce((n, f) => n + f.tokens, 0);
