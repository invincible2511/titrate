// Who is at work, what they hold, and what needs the user.
import { html, useEffect, useMemo, useState } from "/preact-htm.js";
import { Action, Icon, ago, clock, cx, get, list, number, plural, post, words } from "/lib.js";
import { Mark, Path, called, gb, learn, left, toolName, who } from "/parts.js";

const LINE = "Other AI sessions may be at work in this project. Before you edit files, call coord_join with this folder, then coord_claim the files you change.";

// Everything the log knows, said in a few words. Used here and on the log page.
export function told(e) {
  const files = list([...(e.paths || []), ...Array(e.more || 0).fill("")].map(String), 2);
  switch (e.action) {
    case "join": return `Joined from ${toolName(e.tool)}`;
    case "leave": return "Left";
    case "claim": return `Took ${files}`;
    case "release": return `Let go of ${files}`;
    case "note": return `Wrote to ${e.to === "all" ? "everyone" : called(e.to)}`;
    case "handoff": return "Handed over to everyone";
    case "clash": return `Wanted ${files}, which ${called(e.name)} holds`;
    case "free": return `Released ${files} from ${called(e.name)}`;
    case "pause": return "Paused sharing";
    case "resume": return "Resumed sharing";
    case "stop": return `Stopped ${called(e.name)}`;
    case "purge": return "Erased a session";
    default: return e.action;
  }
}

export const entryKey = (e) => `${e.at} ${e.who} ${e.action}`;

export function useLog(state, say) {
  const [entries, set] = useState(null);
  useEffect(() => {
    let on = true;
    get("/api/log", { project: state.project }).then((r) => { if (on) { learn({ ...r.labels, ...state.labels }); set(r.entries.reverse()); } }).catch((e) => e.status && say(e.message, "bad"));
    return () => { on = false; };
  }, [state.project, state.log]);
  return entries;
}

function Ring({ share }) {
  const round = 2 * Math.PI * 7;
  return html`<svg class="ring" viewBox="0 0 18 18" width="18" height="18" aria-hidden="true"><circle cx="9" cy="9" r="7" />
    <circle cx="9" cy="9" r="7" class="on" stroke-dasharray=${`${round * Math.min(1, Math.max(0.04, share))} ${round}`} transform="rotate(-90 9 9)" /></svg>`;
}

function Session({ s, now, wants, act }) {
  const mine = wants.filter((w) => w.name === s.name), taken = (path) => wants.some((w) => w.held.some((h) => h.name === s.name && h.path === path));
  const quiet = now - s.seen;
  return html`<article class="session" aria-label=${who(s.name)}>
    <header><${Mark} name=${s.name} /><div><h2>${who(s.name)}</h2><p title=${`Its short name in commands and messages: ${s.name}`}>${toolName(s.tool)}</p></div>
      <span class=${cx("pulse", quiet < 120 && "on")}>${quiet < 120 ? "Active now" : `Seen ${ago(quiet)}`}</span></header>
    ${s.claims.length || mine.length ? html`<ul class="held scroll" tabindex=${s.claims.length > 5 ? 0 : undefined} aria-label="Files it holds">
      ${mine.map((w) => html`<li key=${"want" + w.path} class="clash"><${Icon} name="warn" size="18" /><${Path} path=${w.path} /><span class="when">held by ${called(w.held[0]?.name)}</span></li>`)}
      ${s.claims.map((c) => html`<li key=${c.path} class=${taken(c.path) && "clash"} title=${c.reason || undefined}><${Ring} share=${(c.until - now) / 1800} /><${Path} path=${c.path} /><span class="when">${left(c.until - now)}</span></li>`)}
    </ul>` : html`<p class="nothing">Holds no files right now.</p>`}
    <footer><span>Joined at ${clock(s.started)}</span><span><button class="btn small quiet" onClick=${() => act.stop(s.name)}>Stop<span class="sr"> ${who(s.name)}</span></button><button class="btn small quiet" onClick=${() => act.purge(s.name)}>Erase<span class="sr"> ${who(s.name)}</span></button></span></footer>
  </article>`;
}

function Memory({ machine, used }) {
  if (!machine.total) return html`<p class="soft">This system does not say how much memory is free.</p>`;
  const share = 1 - machine.free / machine.total, points = used.length > 1 ? used : [share, share];
  const line = points.map((v, i) => `${(i / (points.length - 1) * 100).toFixed(2)},${(40 - v * 38).toFixed(2)}`).join(" ");
  const verdict = { ok: "Plenty of room", tight: "Getting short", critical: "Nearly gone" }[machine.level];
  return html`<div class=${cx("memory", machine.level)}>
    <p class="big">${gb(machine.free)}<small> free of ${gb(machine.total)}</small></p>
    <svg viewBox="0 0 100 40" preserveAspectRatio="none" role="img" aria-label=${`Memory in use over the last three minutes, now ${Math.round(share * 100)} percent`}>
      <polygon points=${`0,40 ${line} 100,40`} /><polyline points=${line} vector-effect="non-scaling-stroke" /></svg>
    <p><b>${verdict}</b><span class="soft">${Math.round(share * 100)}% in use</span></p></div>`;
}

export function Bench({ state, act, say, attempt, settings, heading, projects }) {
  const [, tick] = useState(0), entries = useLog(state, say), now = Date.now() / 1000 + state.skew;
  useEffect(() => { const t = setInterval(() => tick((n) => n + 1), 10000); return () => clearInterval(t); }, []);
  const { sessions, wants, machine } = state, name = state.projects.find((p) => p.key === state.project)?.name;
  const recent = useMemo(() => (entries || []).slice(0, 40), [entries]);
  const needs = wants.length + machine.held.length;
  const share = () => settings.during(() => attempt(() => post("/api/feature", { id: "coord", on: true })));
  const copy = async () => { await navigator.clipboard.writeText(LINE).then(() => say("Copied"), () => say("Copying was blocked. The line is: " + LINE, "bad")); };
  return html`<header class="bar"><div><h1 ref=${heading} tabindex="-1">${name}</h1>
      <p>${sessions.length ? `${words(sessions.length)} AI ${sessions.length === 1 ? "session is" : "sessions are"} at work` : "No AI sessions are at work here"}${state.unread ? `, ${plural(state.unread, "message")} unread` : ""}</p>${projects}</div>
    ${state.paused ? html`<${Action} class="btn main" run=${() => act.pause(false)}><${Icon} name="play" size="18" />Resume sharing<//>`
      : html`<${Action} class="btn" run=${() => act.pause(true)}><${Icon} name="pause" size="18" />Pause sharing<//>`}</header>
  <div class="duo"><div class="scroll pane">
    ${state.problem && html`<p class="note bad"><${Icon} name="warn" /><span>${state.problem}</span></p>`}
    ${state.paused && html`<p class="note"><${Icon} name="pause" /><span><b>Sharing is paused in ${name}.</b> Sessions keep working, but cannot see each other, claim files or send messages.</span></p>`}
    ${state.stopped.length > 0 && !state.paused && html`<p class="note"><${Icon} name="stop" /><span><b>You stopped ${list(state.stopped.map(called))}.</b> Stopped sessions stay out until you let them back in.</span><${Action} class="btn small" run=${() => act.pause(false)}>Let back in<//></p>`}
    ${needs > 0 && html`<section class="needs" aria-label="Needs you"><h2>${words(needs)} ${needs === 1 ? "thing needs" : "things need"} you</h2>
      ${wants.map((w) => html`<div key=${w.name + w.path} class="need"><${Icon} name="file" /><div><b>${called(w.name)} and ${list(w.held.map((h) => called(h.name)))} both want ${w.path}</b>
        <p>${called(w.held[0]?.name)} had it first and holds ${w.held[0]?.path === w.path ? "it" : w.held[0]?.path} until ${clock(w.held[0]?.until || now)}. ${called(w.name)} was told to check with you.</p></div>
        <${Action} class="btn need" run=${async () => { for (const h of w.held) await act.free(h.name, h.path); }}>Release it from ${list(w.held.map((h) => called(h.name)))}<//></div>`)}
      ${machine.held.map((h) => html`<div key=${h.id} class="need"><${Icon} name="pause" /><div><b>A heavy command was held back ${number(h.count)} times</b>
        <p>${{ critical: "This machine is nearly out of memory.", tight: "Memory is short.", ok: "Other heavy commands are running." }[machine.level] || "This machine was busy."} Your AI session can tell you which command it is. Letting it run once may slow everything down.</p></div>
        <${Action} class="btn need" run=${() => act.allow(h.id)}>Let it run once<//></div>`)}</section>`}
    ${sessions.length ? html`<div class="sessions">${sessions.map((s) => html`<${Session} key=${s.id} s=${s} now=${now} wants=${wants} act=${act} />`)}</div>` : ""}
    ${sessions.length < 2 && html`<section class="start"><div class="benches" aria-hidden="true"><i></i><i></i><i></i></div>
      <h2>${sessions.length ? "Start a second session to see them side by side" : "Sessions appear here when they start"}</h2>
      ${state.coord ? html`<p>Claude Code joins by itself. Other AI tools join when you ask for it once, in your project’s instructions file.</p>
        <button class="btn" onClick=${copy}><${Icon} name="copy" size="18" />Copy the line to add</button>`
      : html`<p>Sharing lets sessions in one project see each other, so that they do not overwrite each other’s files. It is off now.</p>
        <${Action} class="btn main" run=${share}>Turn on sharing<//>`}</section>`}
  </div>
  <aside class="scroll pane rail" aria-label="This computer and recent activity">
    <section class="tile"><h2>Memory</h2><${Memory} machine=${machine} used=${state.used} /></section>
    <section class="tile"><h2>Heavy commands</h2>${machine.heavy_limit ? html`<div class="slots" aria-hidden="true">${[...Array(Math.min(12, machine.heavy_limit)).keys()].map((i) => html`<i key=${i} class=${i < machine.heavy_running && "on"}></i>`)}</div>
      <p><b>${number(machine.heavy_running)} running</b><span class="soft">${machine.gate ? `at most ${number(machine.heavy_limit)} at once` : "overload protection is off"}</span></p>` : html`<p class="soft">Not known on this system.</p>`}</section>
    <section class="tile grow"><h2>Activity</h2>${recent.length ? html`<ol class="feed">${recent.map((e) => html`<li key=${entryKey(e)} class=${e.action === "clash" && "clash"}><${Mark} name=${e.who} small />
      <div><b>${who(e.who)}</b> <time>${clock(e.at)}</time><p>${told(e)}</p></div></li>`)}</ol><a class="more" href="#log">Open the log</a>`
      : html`<p class="soft">${entries ? "Nothing has happened here yet." : "Loading"}</p>`}</section>
  </aside></div>`;
}
