// Which skill a request would load, the library, and the user's own skills and agents.
import { html, useEffect, useMemo, useRef, useState } from "/preact-htm.js";
import { Action, Failed, Icon, cx, get, number, plural, post, useLater } from "/lib.js";
import { Markdown } from "/markdown.js";

const TOOLS = [["read", "Read files"], ["search", "Search files"], ["edit", "Change files"], ["shell", "Run commands"], ["web", "Use the web"], ["mcp", "Use MCP tools"]];
const NAME = /^[a-z][a-z0-9]*(-[a-z0-9]+)*$/;
// What is typed and not saved yet, so that going to another page loses nothing.
const drafts = new Map();
addEventListener("beforeunload", (e) => { if (drafts.size) e.preventDefault(); });
const copy = (text, say, name = "") => navigator.clipboard.writeText(text).then(() => say("Copied"), () => say(name ? `Copying ${name} was blocked. Select it and press Ctrl+C.` : `Copying was blocked: ${text}`, "bad"));

function Try({ project, packs }) {
  const [text, setText] = useState(""), [found, setFound] = useState(null), later = useLater(text.trim(), 220);
  useEffect(() => {
    let on = true;
    if (!later) { setFound(null); return undefined; }
    post("/api/route", { project, request: later }).then((r) => on && setFound(r), (e) => on && setFound({ bad: e.message }));
    return () => { on = false; };
  }, [later, project, packs]);
  const names = (items) => items.map((s) => html`<a key=${s.name} class="chip" href=${`#skills/${s.name}`} title=${s.summary}>${s.name}</a>`);
  return html`<div class="try"><label for="request">Which skill would load?</label>
    <input id="request" type="text" autocomplete="off" placeholder="Type a request the way you would to your AI tool" value=${text} onInput=${(e) => setText(e.target.value)} />
    <div class="answer" aria-live="polite">${!found ? html`<p class="soft">Nothing is sent anywhere. Try “write a lesson plan about fractions for year 5”.</p>`
      : found.bad ? html`<p class="bad">${found.bad}</p>` : found.hits.length ? html`<p>${names(found.hits)}<span>${found.hits[0].summary}</span></p>`
      : found.possible.length ? html`<p><b>No skill stands out.</b> <span class="soft">Your AI tool sees these names and decides:</span> ${names(found.possible)}</p>`
      : html`<p><b>No skill would load,</b> so nothing is spent.${found.short && " The request is too short to be sure."}${found.near.length > 0 && html` <span class="soft">Nearest:</span> ${names(found.near)}`}</p>`}</div></div>`;
}

function Reader({ name, say, own }) {
  const [skill, set] = useState(null), [bad, setBad] = useState(""), title = useRef();
  useEffect(() => title.current?.focus({ preventScroll: true }), [skill]);
  useEffect(() => { let on = true; set(null); setBad(""); get("/api/skill", { name }).then((s) => on && set(s), (e) => on && setBad(e.message)); return () => { on = false; }; }, [name]);
  if (bad) return html`<p class="hint">${bad}</p>`;
  if (!skill) return html`<div class="wait" aria-busy="true"><i></i><i></i></div>`;
  return html`<article class="reader"><header><a class="btn small quiet only-narrow" href="#skills"><${Icon} name="back" size="18" />Back</a><h2 ref=${title} tabindex="-1">${skill.name}</h2><p>${skill.description}</p>
      <div class="acts">${own && html`<a class="btn small main" href=${`#skills/edit:skill:${name}`}>Edit</a>`}<button class="btn small" onClick=${() => copy(skill.file, say)}><${Icon} name="copy" size="16" />Copy the file’s path</button></div></header>
    <div class="prose"><${Markdown} text=${skill.body} /></div>${skill.files.length > 0 && html`<footer><h3>Comes with</h3><ul class="files">${skill.files.map((f) => html`<li key=${f}><${Icon} name="file" size="18" />${f}</li>`)}</ul></footer>`}</article>`;
}

// Going back from an entry on a narrow screen returns to its place in the list.
function useReturn(here, link) {
  const box = useRef(), was = useRef("");
  useEffect(() => { if (was.current && !here) box.current?.querySelector(`[href="${was.current}"]`)?.focus(); was.current = here && link; }, [here, link]);
  return box;
}

function Library({ skills, kept, rest, say, attempt }) {
  const [text, setText] = useState(""), [group, setGroup] = useState(""), box = useReturn(rest, `#skills/${rest}`);
  const shown = useMemo(() => skills.skills.filter((s) => (!group || s.group === group) && `${s.name} ${s.summary}`.toLowerCase().includes(text.trim().toLowerCase())), [skills, group, text]);
  const toggle = (pack, on) => { kept.set((s) => ({ ...s, packs: s.packs.map((p) => p.id === pack.id ? { ...p, on } : p) })); return kept.during(() => attempt(() => post("/api/packs", { id: pack.id, on }), `${pack.name} is ${on ? "on" : "off"}`)); };
  const packs = html`<button class="pack" aria-pressed=${!group} onClick=${() => setGroup("")}><span>All packs</span><small>${number(skills.skills.length)}</small></button>
      ${skills.packs.map((p) => html`<div key=${p.id} class="pack-row"><button class="pack" aria-pressed=${group === p.id} onClick=${() => setGroup(p.id)}><span>${p.name}</span><small>${p.skills}</small></button>
        <input type="checkbox" class="switch" checked=${p.on} aria-label=${`Suggest skills from ${p.name}`} onChange=${(e) => toggle(p, e.target.checked)} /></div>`)}
      <p class="soft tip">Turn off what you never do. It gives fewer wrong hints, and costs no tokens either way.${skills.project_packs && " This project chooses its own packs in titrate.toml, so your choice does not count here."}</p>`;
  return html`<div class=${cx("trio", rest && "picked")} ref=${box}><section class="scroll pane flush packs" aria-label="Skill packs">${packs}</section>
    <section class="pane column"><details class="packs-fold"><summary>${group ? skills.packs.find((p) => p.id === group)?.name : "Skill packs"}</summary><div class="packs scroll">${packs}</div></details><label class="search"><${Icon} name="search" size="18" /><span class="sr">Search skills</span><input type="search" placeholder=${`Search ${plural(shown.length, "skill")}`} value=${text} onInput=${(e) => setText(e.target.value)} /></label>
      <ul class="cards scroll">${shown.map((s) => html`<li key=${s.name}><a href=${`#skills/${s.name}`} aria-current=${rest === s.name ? "true" : undefined}><b>${s.name}</b><span>${s.summary}</span></a></li>`)}
        ${!shown.length && html`<li class="hint">No skill matches these words.</li>`}</ul></section>
    <aside class="scroll pane rail" aria-label="The chosen skill">${rest ? html`<${Reader} key=${rest} name=${rest} say=${say} own=${skills.own.some((o) => o.kind === "skill" && o.name === rest)} />` : html`<p class="hint">Choose a skill to read what your AI tool would read.</p>`}</aside></div>`;
}

const EMPTY = { name: "", description: "", examples: [], tools: ["read", "search"], seen: null,
  body: "## When to use\n\n\n## Steps\n\n1. \n\n## Output format\n" };

function Editor({ kind, name, say, attempt, kept, marked }) {
  const id = `${kind}:${name}`, [draft, show] = useState(drafts.get(id)?.draft || (name ? null : EMPTY)), [newer, setNewer] = useState(""), [bad, setBad] = useState(""), [request, setRequest] = useState(""), [verdict, setVerdict] = useState(null), clean = useRef(drafts.get(id)?.clean || EMPTY);
  const same = (d) => ["name", "description", "body", "examples", "tools"].every((k) => JSON.stringify(d[k]) === JSON.stringify(clean.current[k]));
  const set = (d) => { const had = drafts.has(id); if (same(d)) drafts.delete(id); else drafts.set(id, { draft: d, clean: clean.current }); show(d); if (had !== drafts.has(id)) marked(); };
  const load = (d) => { clean.current = d; setNewer(""); set(d); };
  const open = () => get("/api/own", { kind, name }).then(load);
  useEffect(() => { let on = true; if (name && !drafts.has(id)) get("/api/own", { kind, name }).then((d) => on && load(d), (e) => on && setBad(e.message)); return () => { on = false; }; }, [kind, name]);
  const dirty = draft && !same(draft);
  const asked = useLater(kind === "skill" && request.trim() && draft ? JSON.stringify([request, draft.description, draft.examples, draft.name]) : "", 300);
  useEffect(() => {
    let on = true;
    if (!asked) { setVerdict(null); return undefined; }
    post("/api/try", { kind, name: NAME.test(draft.name) ? draft.name : "", description: draft.description, examples: draft.examples, request }).then((r) => on && setVerdict(r), () => on && setVerdict(null));
    return () => { on = false; };
  }, [asked]);
  if (bad) return html`<p class="note bad"><${Icon} name="warn" /><span>${bad}</span></p>`;
  if (!draft) return html`<div class="wait" aria-busy="true"><i></i><i></i><i></i></div>`;
  const put = (key) => (e) => set({ ...draft, [key]: e.target.value });
  const wrong = draft.name && !NAME.test(draft.name);
  const save = async () => {
    const { name: called, description, body, examples, tools, seen } = draft;
    const work = () => post("/api/save", { kind, name: called, description, body, examples: examples.filter((x) => x.trim()), tools: kind === "agent" ? tools : [], seen });
    const done = await attempt(() => work().catch((e) => { if (e.status === 409 && name) setNewer(e.message); throw e; }), `${called} is saved`);
    if (done) { load(done); if (!name) { drafts.delete(id); location.hash = `skills/edit:${kind}:${called}`; } await kept.load(); }
  };
  return html`<form class="editor" onSubmit=${(e) => e.preventDefault()}>
    <div class="field"><label for="f-name">Name</label><input id="f-name" type="text" required readOnly=${!!name} value=${draft.name} onInput=${put("name")} placeholder=${kind === "skill" ? "writing-release-notes" : "release-helper"} aria-describedby="f-name-tip" aria-invalid=${wrong || undefined} />
      <small id="f-name-tip" class=${wrong && "bad"}>${name ? "The name is also its file name, so it stays." : "Lowercase words joined by hyphens."}</small></div>
    <div class="field"><label for="f-what">What it does and when to use it</label><textarea id="f-what" rows="3" maxlength="1024" value=${draft.description} onInput=${put("description")} aria-describedby="f-what-tip"></textarea>
      <small id="f-what-tip">${kind === "skill" ? "Titrate picks the skill by these words, so use the ones you would type." : "Your AI tool picks the agent by these words."}</small></div>
    ${kind === "skill" && html`<div class="field"><label for="f-examples">Requests that should pick it, one on each line</label><textarea id="f-examples" rows="3" value=${draft.examples.join("\n")} onInput=${(e) => set({ ...draft, examples: e.target.value.split("\n") })}></textarea></div>`}
    ${kind === "agent" && html`<fieldset class="field checks"><legend>What it may do</legend>${TOOLS.map(([id, title]) => html`<label key=${id}><input type="checkbox" checked=${draft.tools.includes(id)} onChange=${(e) => set({ ...draft, tools: TOOLS.map(([t]) => t).filter((t) => t === id ? e.target.checked : draft.tools.includes(t)) })} />${title}</label>`)}</fieldset>`}
    <div class="field"><label for="f-body">Instructions</label><textarea id="f-body" class="long" rows="14" value=${draft.body} onInput=${put("body")}></textarea></div>
    ${kind === "skill" && html`<div class="field"><label for="f-try">Try it with a request</label><input id="f-try" type="text" autocomplete="off" placeholder="draft the changelog for 2.4" value=${request} onInput=${(e) => setRequest(e.target.value)} />
      <small aria-live="polite">${!verdict ? "You can try it before you save." : verdict.loads ? html`<b class="good">Yes, this skill would load.</b>` : html`<b>No, it would not load.</b> ${verdict.instead.length ? `${verdict.instead[0]} would.` : verdict.short ? "The request is too short. Titrate looks for at least four telling words, to be sure." : "Add the words of this request to the description or the examples."}`}</small></div>`}
    ${newer && html`<div class="note bad" role="alert"><${Icon} name="warn" /><span>${newer}. Your text is still here.</span><button type="button" class="btn small" onClick=${() => copy(draft.body, say, "your text")}>Copy my text</button>
      <${Action} class="btn small" run=${() => attempt(open)}>Load the newer version<//></div>`}
    <div class="acts stick"><${Action} class="btn main" disabled=${!dirty || !draft.name || wrong || !draft.description.trim()} run=${save}>Save ${kind}<//>
      ${kind === "agent" && name && html`<${Action} class="btn" disabled=${dirty} run=${() => attempt(async () => { const r = await post("/api/share-agent", { name }); return { note: `Added to ${r.tools.join(" and ")}` }; })}>Add to my AI tools<//>`}
      ${name && html`<button type="button" class="btn quiet" onClick=${() => copy(draft.file, say)}><${Icon} name="copy" size="18" />Copy the file’s path</button>`}
      ${dirty && html`<button type="button" class="btn quiet" onClick=${() => { if (name) attempt(open); else load(EMPTY); }}>Discard changes</button>`}
      <span class="soft">${dirty ? "Not saved yet" : name ? "Saved" : ""}</span></div></form>`;
}

function Own({ skills, rest, ...more }) {
  const [, kind = "", name = ""] = rest.startsWith("edit:") ? rest.split(":") : rest.startsWith("new-") ? ["", rest.slice(4), ""] : [];
  const link = (k, n) => `#skills/edit:${k}:${n}`, box = useReturn(kind, name ? link(kind, name) : `#skills/new-${kind}`), lead = useRef(), [, mark] = useState(0);
  useEffect(() => lead.current?.focus({ preventScroll: true }), [kind, name]);
  const unsaved = (id) => drafts.has(id) && html` <small class="bad">Not saved yet</small>`;
  return html`<div class=${cx("duo own", kind && "picked")} ref=${box}><section class="scroll pane flush"><div class="acts tip"><a class="btn small" href="#skills/new-skill"><${Icon} name="plus" size="16" />New skill${unsaved("skill:")}</a><a class="btn small" href="#skills/new-agent"><${Icon} name="plus" size="16" />New agent${unsaved("agent:")}</a></div>
      <ul class="cards">${skills.own.map((o) => html`<li key=${o.kind + o.name}><a href=${link(o.kind, o.name)} aria-current=${o.kind === kind && o.name === name ? "true" : undefined}><b>${o.name}</b><small>${o.kind === "skill" ? "Skill" : "Agent"}</small>${unsaved(`${o.kind}:${o.name}`)}<span>${o.summary}</span></a></li>`)}</ul>
      ${skills.problems.map((p) => html`<p key=${p.file} class="note bad"><${Icon} name="warn" /><span><b>${p.file}</b> is not used: ${p.reason}.</span></p>`)}
      <p class="soft tip">Kept in your own folder. Updates never touch them, and uninstalling leaves them where they are.</p></section>
    <div class="scroll pane">${["skill", "agent"].includes(kind) ? html`<a class="btn small quiet only-narrow" href="#skills/own"><${Icon} name="back" size="18" />Back</a><h2 class="lead" ref=${lead} tabindex="-1">${name || (kind === "skill" ? "New skill" : "New agent")}</h2><${Editor} key=${kind + name} kind=${kind} name=${name} marked=${() => mark((n) => n + 1)} ...${more} />`
      : html`<div class="start"><h2>${skills.own.length ? "Choose one to edit" : "Teach your AI tools how you work"}</h2><p>A skill holds steps that load only when a request needs them. An agent works on a task in its own context.</p><a class="btn main" href="#skills/new-skill">Write your first skill</a></div>`}</div></div>`;
}

export function Skills({ state, skills: kept, rest, say, attempt, heading }) {
  const skills = kept.data;
  const own = rest === "own" || rest.startsWith("edit:") || rest.startsWith("new-");
  return html`<header class="bar"><div><h1 ref=${heading} tabindex="-1">Skills</h1><p>${skills ? `${plural(skills.skills.length, "skill")}, read only when a request needs one` : "Loading"}</p></div>
    <div class="segments" role="group" aria-label="Show"><button aria-pressed=${!own} onClick=${() => { location.hash = "skills"; }}>Library</button><button aria-pressed=${own} onClick=${() => { location.hash = "skills/own"; }}>Your own${skills?.own.length ? ` (${skills.own.length})` : ""}</button></div></header>
  ${!own && html`<${Try} project=${state.project} packs=${skills?.packs} />`}
  ${!skills && kept.bad ? html`<${Failed} why=${kept.bad} again=${kept.load} />` : !skills ? html`<div class="wait" aria-busy="true"><i></i><i></i><i></i></div>` : own ? html`<${Own} skills=${skills} kept=${kept} rest=${rest} say=${say} attempt=${attempt} />`
    : html`<${Library} skills=${skills} kept=${kept} rest=${rest} say=${say} attempt=${attempt} />`}`;
}
