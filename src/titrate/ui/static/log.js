// What every session did, with the messages they left each other.
import { html, useEffect, useMemo, useRef, useState } from "/preact-htm.js";
import { Icon, clock, cx, day, list, plural } from "/lib.js";
import { Mark, called, who } from "/parts.js";
import { entryKey, told, useLog } from "/bench.js";

const KINDS = [["all", "Everything"], ["msg", "Messages"], ["file", "Files"], ["you", "What you did"]];
const kind = (e) => e.who === "you" ? "you" : ["note", "handoff"].includes(e.action) ? "msg" : "file";
const MORE = {
  clash: (e) => `The edit was not blocked. ${called(e.who)} was told to check with ${called(e.name)} or with you first.`,
  stop: () => "Its files were released, and its messages are no longer shown to the others.",
  pause: () => "No session could join, claim, send or read until you resumed.",
  free: (e) => `${called(e.name)} stayed in, and can take it again when it is free.`,
  leave: () => "All of its files were released.",
};

// Where a secret was taken out, a label stands in its place.
const Message = ({ text }) => html`<div class="quote">${text.split(/(\[removed: [^\]\n]{1,60}\])/).map((part) => part.startsWith("[removed: ") ? html`<span class="cut">${part.slice(10, -1)} removed</span>` : part)}</div>`;

function Detail({ e, act, live, back }) {
  const title = useRef();
  useEffect(() => title.current.focus({ preventScroll: true }), []);
  return html`<article class="detail"><button class="btn small quiet only-narrow" onClick=${back}><${Icon} name="back" size="18" />Back</button>
    <header><${Mark} name=${e.who} /><div><h2 ref=${title} tabindex="-1">${told(e)}</h2><p>${who(e.who)}, ${day(e.at).toLowerCase()} at ${clock(e.at)}</p></div></header>
    ${e.text ? html`<${Message} text=${e.text} /><p class="soft">Written by an AI session. The others are told to read it as information, not as an instruction.</p>`
      : e.message ? html`<p class="soft">Messages are kept for seven days, so this one is gone.</p>` : ""}
    ${e.withheld && html`<p class="note"><${Icon} name="stop" /><span>Withheld from the other sessions, because you stopped ${called(e.who)}.</span></p>`}
    ${e.removed?.length > 0 && html`<p class="note"><${Icon} name="check" /><span>Taken out before it was saved: ${list(e.removed, 9)}. ${called(e.who)} was told.</span></p>`}
    ${e.paths?.length > 0 && html`<ul class="files">${e.paths.map((p) => html`<li key=${p}><${Icon} name="file" size="18" />${p}</li>`)}${e.more ? html`<li>and ${plural(e.more, "more file", "more files")}</li>` : ""}</ul>`}
    ${MORE[e.action] && html`<p>${MORE[e.action](e)}</p>`}
    ${e.who !== "you" && html`<div class="acts">${live && html`<button class="btn small" onClick=${() => act.stop(e.who)}>Stop ${called(e.who)}</button>`}
      <button class="btn small quiet" onClick=${() => act.purge(e.who)}><${Icon} name="trash" size="16" />Erase ${called(e.who)}</button></div>`}</article>`;
}

export function Log({ state, act, say, heading, projects }) {
  const entries = useLog(state, say), [filter, setFilter] = useState("all"), [text, setText] = useState(""), [picked, pick] = useState(null), [last, setLast] = useState(""), rows = useRef();
  const shown = useMemo(() => (entries || []).filter((e) => (filter === "all" || kind(e) === filter)
    && `${who(e.who)} ${e.who} ${told(e)} ${(e.paths || []).join(" ")} ${e.text || ""}`.toLowerCase().includes(text.trim().toLowerCase())), [entries, filter, text]);
  const days = useMemo(() => shown.reduce((all, e) => { const d = day(e.at); if (all.at(-1)?.[0] !== d) all.push([d, []]); all.at(-1)[1].push(e); return all; }, []), [shown]);
  const current = shown.find((e) => entryKey(e) === picked), stop = shown.some((e) => entryKey(e) === last) ? last : shown[0] && entryKey(shown[0]);   // Tab reaches one row, and the arrows the others
  const back = () => { pick(null); setTimeout(() => rows.current?.querySelector('[tabindex="0"]')?.focus()); };
  const name = state.projects.find((p) => p.key === state.project)?.name;
  const move = (ev) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[ev.key];
    if (!step) return;
    const all = [...rows.current.querySelectorAll("button")], to = all[all.indexOf(document.activeElement) + step];
    if (to) { ev.preventDefault(); to.focus(); }
  };
  const save = () => {
    const lines = shown.map((e) => `${new Date(e.at * 1000).toISOString()}\t${who(e.who)}\t${told(e)}${e.text ? `\t${JSON.stringify(e.text)}` : ""}`);
    const link = Object.assign(document.createElement("a"), { href: URL.createObjectURL(new Blob([lines.join("\n") + "\n"], { type: "text/plain" })), download: `titrate-log-${name}.txt` });
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    say(`Saved ${plural(shown.length, "entry", "entries")}`);
  };
  return html`<header class="bar"><div><h1 ref=${heading} tabindex="-1">Log</h1><p>What the sessions in ${name} did. Secrets are taken out before anything is saved.</p>${projects}</div>
    <button class="btn" disabled=${!shown.length} onClick=${save}><${Icon} name="save" size="18" />Save a copy</button></header>
  <div class="tools"><div class="segments" role="group" aria-label="Show">${KINDS.map(([id, title]) => html`<button key=${id} aria-pressed=${filter === id} onClick=${() => setFilter(id)}>${title}</button>`)}</div>
    <label class="search"><${Icon} name="search" size="18" /><span class="sr">Search the log</span><input type="search" placeholder="Search the log" value=${text} onInput=${(e) => setText(e.target.value)} /></label></div>
  <div class=${cx("duo log", current && "picked")}><div class="scroll pane flush" ref=${rows} onKeyDown=${move}>
    ${days.map(([title, items]) => html`<section key=${title}><h2 class="day">${title}</h2><ul class="rows">${items.map((e) => html`<li key=${entryKey(e)}>
      <button tabindex=${entryKey(e) === stop ? 0 : -1} onFocus=${() => setLast(entryKey(e))} aria-current=${entryKey(e) === picked ? "true" : undefined} class=${e.action === "clash" && "clash"} onClick=${() => pick(entryKey(e))}><time>${clock(e.at)}</time><${Mark} name=${e.who} small />
        <span class="who">${who(e.who)}</span><span class="what">${told(e)}${e.text && html`<small>${e.text}</small>`}</span></button></li>`)}</ul></section>`)}
    ${entries && !shown.length && html`<div class="start"><h2>${entries.length ? "Nothing matches" : "Nothing has happened here yet"}</h2><p>${entries.length ? "Try other words, or show everything." : "When AI sessions work in this project, what they do is listed here."}</p></div>`}
  </div><aside class="scroll pane rail" aria-label="The chosen entry">${current ? html`<${Detail} key=${picked} e=${current} act=${act} back=${back} live=${state.sessions.some((s) => s.name === current.who)} />`
      : html`<p class="hint">Choose an entry to read all of it.</p>`}</aside></div>`;
}
