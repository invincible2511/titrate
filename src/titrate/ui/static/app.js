// The frame around every page: sidebar, live state, command search, messages and questions.
import { html, render, useCallback, useEffect, useMemo, useRef, useState } from "/preact-htm.js";
import { Action, Dialog, Failed, Icon, cx, enter, get, number, plural, post, useKept } from "/lib.js";
import { called, layers, learn, total, who } from "/parts.js";
import { Ask, Gone, THEMES, Theme, Toasts, keep, saved, useTheme, useToasts } from "/frame.js";
import { Notes, useNotes } from "/notes.js";
import { Bench } from "/bench.js";
import { Log } from "/log.js";
import { Skills } from "/skills.js";
import { Settings } from "/settings.js";

// The notes window of the second brain, inside the dashboard. While memory is off there is nothing to show.
function OpenNotes({ rest, say, ask, heading, settings }) {
  const [project, set] = useState(saved("notes-project", "")), notes = useNotes(project, say), { data, lost } = notes;
  const bad = ["", "stopped", "locked"].includes(lost) ? "" : lost;   // the frame says those two
  useEffect(() => { if (bad) settings.load(); }, [bad]);   // memory may have been turned off in a terminal
  const choose = (e) => { keep("notes-project", e.target.value); set(e.target.value); };
  if (bad && !data) return html`<header class="bar"><h1 ref=${heading} tabindex="-1">Notes</h1></header><${Failed} why=${bad} again=${notes.load} />`;
  return html`${bad && html`<p class="lost" role="alert"><${Icon} name="warn" />${bad}</p>`}<${Notes} base="notes" notes=${notes} rest=${rest} say=${say} ask=${ask} heading=${heading} projects=${data && html`<div class="places">
    <label class="choose"><span class="sr">Project</span><select value=${data.project} onChange=${choose}><option value="">All notes</option>${data.projects.map((p) => html`<option key=${p.id} value=${p.id}>${p.name} (${p.notes})</option>`)}</select></label>
    ${data.forgotten > 0 && html`<a href="#notes/forgotten">Forgotten notes (${data.forgotten})</a>`}</div>`} />`;
}

function NotesPage({ settings, attempt, ...shared }) {
  const memory = settings.data?.features.find((f) => f.id === "memory");
  if (memory?.on) return html`<${OpenNotes} settings=${settings} ...${shared} />`;
  const start = () => settings.during(() => attempt(() => post("/api/feature", { id: "memory", on: true })));
  return html`<header class="bar"><h1 ref=${shared.heading} tabindex="-1">Notes</h1></header><div class="scroll pane">${memory ? html`<section class="start"><h2>Memory is off</h2>
    <p>With memory on, your AI tools save decisions as notes on this computer and find them again later. Here you can read, change and add them.</p>
    <${Action} class="btn main" run=${start}>Turn on memory<//></section>` : html`<div class="wait" aria-busy="true"><i></i><i></i></div>`}</div>`;
}

const PAGES = [["bench", "Sessions", Bench], ["log", "Log", Log], ["skills", "Skills", Skills], ["notes", "Notes", NotesPage], ["settings", "Settings", Settings]];
const POLL = 2000, POLL_HIDDEN = 45000;
const page = () => { const [name, rest] = location.hash.slice(1).split("/"); return [PAGES.some(([id]) => id === name) ? name : "bench", decodeURIComponent(rest || "")]; };

// Asks for the state every two seconds, and seldom while the page is out of sight.
function useLive(project) {
  const [state, setState] = useState(null), [lost, setLost] = useState(""), last = useRef(""), memory = useRef([]), asked = useRef(0), shown = useRef(0);
  const ask = useCallback(async () => {
    const mine = ++asked.current;
    try {
      const now = await get("/api/state", { project });
      if (mine < shown.current) return;   // a newer answer is here already
      shown.current = mine;
      learn(now.labels);
      now.skew = now.now - Date.now() / 1000;
      if (now.machine.total) memory.current = [...memory.current, 1 - now.machine.free / now.machine.total].slice(-90);
      now.used = memory.current;
      const text = JSON.stringify({ ...now, now: 0, skew: 0 });
      if (text !== last.current) { last.current = text; setState(now); }
      setLost("");
    } catch (e) { setLost(e.status === 401 ? "locked" : e.status === 0 ? "stopped" : e.message); }
  }, [project]);
  useEffect(() => {
    let timer, on = true;
    const next = async () => { clearTimeout(timer); await ask(); if (on) timer = setTimeout(next, document.hidden ? POLL_HIDDEN : POLL); };
    const seen = () => { if (!document.hidden) next(); };
    next();
    document.addEventListener("visibilitychange", seen);
    return () => { on = false; clearTimeout(timer); document.removeEventListener("visibilitychange", seen); };
  }, [ask]);
  return [state, lost, ask];
}

function Command({ close, items }) {
  const [text, setText] = useState(""), [at, setAt] = useState(0), rows = useRef();
  const found = useMemo(() => {
    const parts = text.toLowerCase().split(/\s+/).filter(Boolean);
    return items.filter((i) => parts.every((p) => `${i.name} ${i.kind}`.toLowerCase().includes(p))).slice(0, 60);
  }, [text, items]);
  useEffect(() => { rows.current?.children[at]?.scrollIntoView({ block: "nearest" }); }, [at]);
  const pick = (item) => { close(); item?.run(); };
  const key = (e) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (step) { e.preventDefault(); setAt((n) => (n + step + found.length) % Math.max(found.length, 1)); }
    if (e.key === "Enter") { e.preventDefault(); pick(found[at]); }
  };
  return html`<${Dialog} label="Search" close=${close} wide>
    <div class="command"><div class="command-box"><${Icon} name="search" />
      <input autofocus placeholder="Search pages, projects, skills and actions" aria-label="Search" role="combobox" aria-expanded=${found.length > 0}
        aria-controls="found" aria-activedescendant=${found.length ? `found-${at}` : undefined} value=${text}
        onInput=${(e) => { setText(e.target.value); setAt(0); }} onKeyDown=${key} /><kbd>Esc</kbd></div>
      <ul id="found" role="listbox" aria-label="Results" class="scroll" ref=${rows}>${found.map((i, n) => html`
        <li key=${i.kind + i.name} id=${`found-${n}`} role="option" aria-selected=${n === at} onMouseMove=${() => n !== at && setAt(n)} onClick=${() => pick(i)}>
          <${Icon} name=${i.icon} /><span>${i.name}</span><small>${i.kind}</small></li>`)}</ul>
      <p class=${found.length ? "sr" : "none"} role="status">${found.length ? "" : `Nothing matches “${text}”.`}</p></div><//>`;
}

// The standing cost in small: one layer for each feature that adds tokens.
function Cost({ settings }) {
  if (!settings?.measured) return null;
  const sum = total(settings), over = sum > settings.budget;
  return html`<a class=${cx("cost", over && "over")} href="#settings"><span><b>${number(sum)}</b> tokens per session</span>
    <span class="cost-tube" aria-hidden="true">${layers(settings).map((f) => html`<i key=${f.id} class=${`liq-${f.id}`} style=${{ width: `${f.tokens / Math.max(sum, settings.budget) * 100}%` }}></i>`)}</span>
    <small>${over ? `${number(sum - settings.budget)} over your limit` : `Your limit is ${number(settings.budget)}`}</small></a>`;
}

// On a narrow screen the list of projects has no room, so this takes its place.
const Projects = ({ state, choose }) => state && state.projects.length > 1 && html`<label class="only-narrow choose"><span class="sr">Project</span>
  <select value=${state.project} onChange=${(e) => choose(e.target.value)}>${state.projects.map((p) => html`<option key=${p.key} value=${p.key}>${p.name}${p.wants ? " (needs you)" : ""}</option>`)}</select></label>`;

function App() {
  const [[name, rest], setPage] = useState(page()), [project, setProject] = useState(saved("titrate-project", ""));
  const [state, lost, refresh] = useLive(project);
  const [theme, setTheme] = useTheme(), [toasts, say, unsay] = useToasts(), [searching, setSearching] = useState(false), [question, ask] = useState(null);
  const heading = useRef(), first = useRef(true);

  const attempt = useCallback(async (work, done) => {
    try { const r = await work(); say(r?.warn ? r.note : done || r?.note, r?.warn ? "bad" : ""); return r || true; } catch (e) { say(e.message, "bad"); return null; }
  }, [say]);
  const settings = useKept("/api/settings", {}, say), skills = useKept("/api/skills", { project: state?.project || "" }, say);
  const back = lost === "" && state !== null;
  useEffect(() => { if (back) settings.load(); }, [back]);
  useEffect(() => { if (back) skills.load(); }, [back, state?.project]);

  useEffect(() => { const go = () => setPage(page()); addEventListener("hashchange", go); return () => removeEventListener("hashchange", go); }, []);
  useEffect(() => { if (first.current) first.current = false; else heading.current?.focus({ preventScroll: true }); }, [name]);
  useEffect(() => {
    const key = (e) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k" && !document.querySelector(".notes")) {   // there it searches the notes
      e.preventDefault(); setSearching((on) => !on); } };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, []);

  const needs = state ? state.wants.length + state.machine.held.length : 0;
  useEffect(() => { document.title = `${needs ? `(${needs}) ` : ""}${PAGES.find(([id]) => id === name)[1]} · Titrate`; }, [needs, name]);

  const choose = (key) => { keep("titrate-project", key); setProject(key); };
  // Skills and settings are the same for every project, so there a project opens its sessions.
  const visit = (key) => { choose(key); if (!["bench", "log"].includes(name)) location.hash = "bench"; };
  const change = async (path, body, done) => { const r = await attempt(() => post(path, body), done); await refresh(); return r; };
  const act = {
    pause: (on) => change("/api/pause", { project: state.project, on }, on ? "Sharing is paused" : "Sharing goes on"),
    stop: (name) => ask({ title: `Stop ${called(name)}?`, yes: "Stop it", text: "Its files are released, and the other sessions no longer see its messages. The AI tool itself keeps running.",
      run: () => change("/api/stop-session", { project: state.project, name }, `${called(name)} is stopped`) }),
    purge: (name) => ask({ title: `Erase ${called(name)}?`, yes: "Erase it", text: "Titrate forgets this session here: its messages, its lines in the log and which hints it was shown. Its files are released. The AI tool and its own history are not touched. This cannot be undone.",
      run: () => change("/api/purge", { project: state.project, name }, "The session is erased") }),
    free: (name, path) => change("/api/free", { project: state.project, name, path }, `${path} is free`),
    allow: (id) => change("/api/allow", { id }, "It may start the next time its session tries it"),
  };

  if (lost && !state && ["locked", "stopped"].includes(lost)) return html`<${Gone} why=${lost} command="titrate dashboard" />`;
  const commands = searching ? [
    ...PAGES.map(([id, title]) => ({ name: title, kind: "Page", icon: id, run: () => { location.hash = id; } })),
    ...(state ? [state.paused ? { name: "Resume sharing", kind: "Action", icon: "play", run: () => act.pause(false) }
      : { name: "Pause sharing", kind: "Action", icon: "pause", run: () => act.pause(true) }] : []),
    { name: "New skill", kind: "Action", icon: "plus", run: () => { location.hash = "skills/new-skill"; } },
    { name: "New note", kind: "Action", icon: "plus", run: () => { location.hash = "notes/new"; } },
    { name: "New agent", kind: "Action", icon: "plus", run: () => { location.hash = "skills/new-agent"; } },
    ...Object.keys(THEMES).map((t) => ({ name: THEMES[t][1], kind: "Action", icon: t, run: () => setTheme(t) })),
    ...(state?.sessions || []).map((s) => ({ name: `Stop ${who(s.name)}`, kind: "Action", icon: "stop", run: () => act.stop(s.name) })),
    ...(state?.projects || []).map((p) => ({ name: p.name, kind: "Project", icon: "folder", run: () => visit(p.key) })),
    ...(skills.data?.skills || []).map((s) => ({ name: s.name, kind: "Skill", icon: "skills", run: () => { location.hash = `skills/${s.name}`; } })),
  ] : [];

  const Page = PAGES.find(([id]) => id === name)[2];
  const shared = { state, settings, skills, rest, act, ask, say, attempt, heading, projects: html`<${Projects} state=${state} choose=${choose} />` };
  return html`<div class="app">
    <a class="skip" href="#main" onClick=${(e) => { e.preventDefault(); heading.current?.focus(); }}>Skip to the page</a>
    <aside class="side" aria-label="Titrate">
      <a class="brand" href="#bench"><img src="/logo.svg" width="30" height="30" alt="" />Titrate</a>
      <button class="find" aria-label="Search" onClick=${() => setSearching(true)}><${Icon} name="search" size="18" /><span>Search</span><kbd>Ctrl K</kbd></button>
      <nav aria-label="Main">${PAGES.map(([id, title]) => html`<a key=${id} href=${`#${id}`} aria-current=${id === name ? "page" : undefined}>
        <${Icon} name=${id} /><span>${title}</span>${id === "bench" && needs > 0 && html`<b class="count" ><span class="sr">${needs === 1 ? "thing needs" : "things need"} you: </span>${needs}</b>`}</a>`)}</nav>
      ${state && html`<div class="projects"><h2>Projects</h2><ul class="scroll">${state.projects.map((p) => html`<li key=${p.key}>
        <button aria-pressed=${p.key === state.project} title=${p.key} onClick=${() => visit(p.key)}><i class=${cx("live", p.sessions && "on", p.wants && "want")}></i>
          <span>${p.name}${p.wants > 0 && html`<span class="sr">, needs you</span>`}</span>${p.sessions > 0 && html`<small aria-label=${plural(p.sessions, "session")}>${p.sessions}</small>`}</button></li>`)}</ul></div>`}
      <div class="foot"><${Cost} settings=${settings.data} />
        <${Theme} theme=${theme} set=${setTheme} /></div>
    </aside>
    <main class="sheet" id="main">
      ${lost && html`<p class="lost" role="alert"><${Icon} name="warn" />${lost === "stopped" ? html`<span>The dashboard has stopped, so this page is no longer live. Start it again with <code>titrate dashboard</code>.</span>`
        : lost === "locked" ? "Titrate was started again, so this window can no longer save. Copy what you have not saved, then use the new window." : lost}</p>`}
      <p class="sr" role="status">${needs ? `${plural(needs, "thing")} ${needs === 1 ? "needs" : "need"} you` : ""}</p>
      ${state ? html`<${Page} key=${name} ...${shared} />` : html`<div class="wait" aria-busy="true"><span class="sr">Loading</span><i></i><i></i><i></i></div>`}
    </main>
    ${searching && html`<${Command} items=${commands} close=${() => setSearching(false)} />`}
    ${question && html`<${Ask} question=${question} close=${() => ask(null)} />`}
    <${Toasts} items=${toasts} drop=${unsay} />
  </div>`;
}

const root = document.getElementById("app");
if (saved("titrate-theme", "") && !saved("page-theme", "")) keep("page-theme", saved("titrate-theme", ""));   // its name before 0.12
enter("#bench").then((ok) => render(ok ? html`<${App} />` : html`<${Gone} why="locked" command="titrate dashboard" />`, root));
