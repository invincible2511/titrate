// What each feature costs before the first word, and the switches for it.
import { html, useEffect, useRef, useState } from "/preact-htm.js";
import { Action, Failed, Icon, cx, number, post } from "/lib.js";
import { total } from "/parts.js";

const ABOUT = {
  skills: ["Skills", "Finds the right skill when a request needs one, and stays quiet when none does."],
  hints: ["Hints", "Names the skill that fits when you send a message, so you need not know the skills by heart. Claude Code only."],
  agents: ["Specialist agents", "A code reviewer, a debugger and more, for jobs in a context of their own. For Claude Code and OpenCode."],
  memory: ["Memory", "Keeps notes on this computer that all your AI tools can search."],
  coord: ["Sharing between sessions", "Sessions in one project see each other, claim the files they edit and leave messages."],
  gate: ["Overload protection", "Holds builds and tests back while this computer is short of memory. Claude Code only."],
  compact: ["Keep decisions when a session is compacted", "Decisions, open questions and the next step survive when a long session is shortened. Claude Code only."],
  ladder: ["Cheaper model for simple chores", "Hands small jobs to a model you chose. Set up in your settings file."],
};

function Cylinder({ settings }) {
  const sum = total(settings), top = Math.max(1000, Math.ceil(Math.max(sum, settings.budget) * 1.15 / 500) * 500), before = useRef(sum), [drop, setDrop] = useState(0);
  useEffect(() => { if (sum > before.current) setDrop((n) => n + 1); before.current = sum; }, [sum]);
  const step = top > 4000 ? 1000 : 500, marks = [...Array(Math.floor(top / step) + 1).keys()].map((i) => i * step);
  return html`<figure class=${cx("cylinder", sum > settings.budget && "over")}><div class="tip-end" aria-hidden="true">${drop > 0 && html`<i key=${drop}></i>`}</div>
    <div class="glass" role="img" aria-label=${`${number(sum)} tokens in each session, against your limit of ${number(settings.budget)}`}>
      <div class="liquid">${settings.features.filter((f) => f.tokens).map((f) => html`<i key=${f.id} class=${`liq-${f.id}`} style=${{ height: `${f.on ? f.tokens / top * 100 : 0}%` }}></i>`)}</div>
      <span class="limit" style=${{ bottom: `${settings.budget / top * 100}%` }}></span>
      ${marks.map((m) => html`<span key=${m} class="mark-at" style=${{ bottom: `${m / top * 100}%` }}>${number(m)}</span>`)}</div></figure>`;
}

function Feature({ f, measured, turn }) {
  const [title, text] = ABOUT[f.id] || [f.id, ""], fixed = f.fixed || f.id === "skills" || f.id === "ladder";
  return html`<li class="feature"><i class=${cx("dot", f.tokens > 0 && `liq-${f.id}`)} aria-hidden="true"></i><div><label for=${`x-${f.id}`}>${title}</label><p>${text}</p>
      ${f.missing && html`<p class="fix"><${Icon} name="warn" size="16" />Claude Code is not connected to this yet. <${Action} class="link" run=${() => turn(f, true)}>Connect it<//></p>`}</div>
    <span class="price">${f.each ? html`<b>${number(f.each)}</b><small>${f.id === "hints" ? "for each hint" : "only when it happens"}</small>` : f.tokens || !measured ? html`<b>${measured ? number(f.tokens) : "?"}</b><small>tokens per session</small>` : html`<b>0</b><small>free</small>`}</span>
    ${fixed ? html`<span class="always">${f.fixed ? "By the plugin" : "Always on"}</span>` : html`<input id=${`x-${f.id}`} type="checkbox" class="switch" checked=${f.on} onChange=${(e) => turn(f, e.target.checked)} />`}</li>`;
}

function Limit({ id, title, text, value, save }) {
  const [now, set] = useState(String(value));
  useEffect(() => set(String(value)), [value]);
  const done = async () => { const n = Number(now); if (n !== value && !(Number.isInteger(n) && n > 0 && await save(id, n))) set(String(value)); };
  return html`<li><div><label for=${`l-${id}`}>${title}</label><p>${text}</p></div><input id=${`l-${id}`} class="num" type="number" min="1" inputmode="numeric" value=${now}
    onInput=${(e) => set(e.target.value)} onBlur=${done} onKeyDown=${(e) => { if (e.key === "Enter") done(); }} /></li>`;
}

export function Settings({ settings: kept, attempt, heading, ask, state }) {
  const settings = kept.data;
  const turn = (f, on) => {
    kept.set((s) => ({ ...s, features: s.features.map((x) => x.id === f.id ? { ...x, on } : x) }));
    return kept.during(() => attempt(() => post("/api/feature", { id: f.id, on })));
  };
  const limit = (id, value) => kept.during(() => attempt(() => post("/api/limit", { id, value }), "Saved"));
  const connect = (t) => kept.during(() => attempt(() => post("/api/connect", { tool: t.id }), `${t.name} is connected. Restart it to use Titrate.`));
  const disconnect = (t) => ask({ title: `Disconnect ${t.name}?`, yes: "Disconnect", text: `Titrate takes out only what it added to ${t.name}. Your notes and settings stay, and you can connect it again here.`,
    run: () => kept.during(() => attempt(() => post("/api/disconnect", { tool: t.id }), `${t.name} is disconnected. Restart it to finish.`)) });
  if (!settings) return html`<header class="bar"><h1 ref=${heading} tabindex="-1">Settings</h1></header>${kept.bad ? html`<${Failed} why=${kept.bad} again=${kept.load} />` : html`<div class="wait" aria-busy="true"><i></i><i></i><i></i></div>`}`;
  const sum = total(settings), over = sum - settings.budget;
  return html`<header class="bar"><div><h1 ref=${heading} tabindex="-1">Settings</h1><p>Saved in ${settings.file}</p></div></header>
  <div class="scroll pane"><div class="settings">
    <section class="meter"><${Cylinder} settings=${settings} /><div><h2 class="lead"><b>${number(sum)}</b> tokens before you type anything</h2>
      <p class=${cx("verdict", over > 0 && "bad")}>${!settings.measured ? "The cost cannot be measured, because the MCP server does not load. Run titrate mcp in a terminal to see why." : over > 0 ? `That is ${number(over)} more than your limit of ${number(settings.budget)}. Turn something off, or raise the limit.`
        : `Each session pays this once. Listing all ${number(settings.skills)} skills up front, as most collections do, would take about ${number(settings.all_skills)}.`}</p>
      <ul class="features">${settings.features.map((f) => html`<${Feature} key=${f.id} f=${f} measured=${settings.measured} turn=${turn} />`)}</ul></div></section>
    <div class="halves"><section class="tile"><h2>Your AI tools</h2><ul class="lines">${settings.tools.map((t) => html`<li key=${t.id}><b>${t.name}</b>${t.on ? html`<span class="good"><${Icon} name="check" size="18" />Connected</span>${t.ours && html`<button class="btn small quiet" onClick=${() => disconnect(t)}>Disconnect<span class="sr"> ${t.name}</span></button>`}`
        : t.can ? html`<${Action} class="btn small" run=${() => connect(t)}>Connect<span class="sr"> ${t.name}</span><//>` : html`<span class="soft">Connect it by hand</span>`}</li>`)}
        ${!settings.tools.length && html`<li class="soft">No AI tools were found on this computer.</li>`}</ul></section>
      <section class="tile"><h2>Limits</h2><ul class="lines"><${Limit} id="budget" title="Tokens per session" text="The dashboard warns you above this." value=${settings.budget} save=${limit} />
        <${Limit} id="heavy" title="Heavy commands at once" text=${settings.heavy_chosen ? "Chosen by you." : "Worked out from your memory and processors."} value=${settings.heavy} save=${limit} /></ul></section></div>
    <p class="soft">Titrate ${state?.version}. To update it, type <code>titrate update</code> in a terminal. To remove it, type <code>titrate uninstall</code>.</p>
  </div></div>`;
}
