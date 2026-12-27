/**
 * Turns the Markdown in ../docs into pages for Starlight, so the originals stay readable on GitHub.
 * It handles links between .md files, tabs (=== "Name"), notes (!!! tip), included files (--8<-- "FILE")
 * and the {{ ... }} marks for the latest release.
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import site from './site.mjs';

const web = path.dirname(fileURLToPath(import.meta.url));
const root = path.dirname(web);
const docs = path.join(root, 'docs');
const pages = path.join(web, 'src/content/docs');
const files = path.join(web, 'public');

const FENCE = /^( *)(`{3,}|~{3,})[^\n]*\n[\s\S]*?^\1\2[`~]* *$/gm;
const problems = [];

/** Applies change to the text outside code blocks; with inline set, outside `code` too. */
function outsideCode(text, change, inline = false) {
	const kept = [];
	const keep = (code) => `\u0000${kept.push(code) - 1}\u0000`;
	let out = text.replace(FENCE, keep);
	if (inline) out = out.replace(/(`+)(?!`)[^\n]*?[^`]\1(?!`)/g, keep);
	out = change(out);
	while (/\u0000\d+\u0000/.test(out)) out = out.replace(/\u0000(\d+)\u0000/g, (_, n) => kept[n]);
	return out;
}

const address = (file) => {
	const rel = path.relative(docs, file).split(path.sep).join('/');
	return `${site.base}/${rel.replace(/(^|\/)index\.md$/, '$1').replace(/\.md$/, '/')}`;
};

function fixLinks(text, from) {
	return outsideCode(text, (part) =>
		part.replace(/(\]\()([^)\s]+)(?=[)\s])/g, (all, open, target) => {
			if (/^([a-z][a-z0-9+.-]*:|#|\/)/i.test(target)) return all;
			const [file, hash] = target.split('#');
			const full = path.resolve(path.dirname(from), file);
			if (!fs.existsSync(full)) problems.push(`${path.relative(root, from)}: no file for the link ${target}`);
			return open + address(full) + (hash ? `#${hash}` : '');
		}), true);
}

/** A block that starts with a marker line and goes on for as long as lines are indented by four spaces. */
const indented = (first) => new RegExp(`^${first}\\n((?: {4}[^\\n]*\\n|[ \\t]*\\n)+)`, 'gm');
const dedent = (text) => text.replace(/^ {4}/gm, '').trim();

const asides = (text) =>
	text.replace(indented('!!! (\\w+)(?: "([^"\\n]*)")?'), (_, kind, title, body) => {
		const type = { info: 'note', warning: 'caution' }[kind] ?? kind;
		return `:::${type}${title ? `[${title}]` : ''}\n${dedent(body)}\n:::\n\n`;
	});

const TAB = '=== "([^"\\n]+)"';
function tabs(text) {
	const safe = (t) => outsideCode(t, (s) => s.replace(/[{}<]/g, (c) => `\\${c}`), true);
	const group = new RegExp(`(?:^${TAB}\\n(?: {4}[^\\n]*\\n|[ \\t]*\\n)+)+`, 'gm');
	let out = '';
	let last = 0;
	for (const m of text.matchAll(group)) {
		out += safe(text.slice(last, m.index));
		const items = [...m[0].matchAll(indented(TAB))];
		out += `<Tabs syncKey="${items.map((i) => i[1]).join('|').toLowerCase()}">\n`;
		for (const [, label, body] of items) out += `<TabItem label="${label}">\n\n${safe(dedent(body))}\n\n</TabItem>\n`;
		out += '</Tabs>\n\n';
		last = m.index + m[0].length;
	}
	return `import { Tabs, TabItem } from '@astrojs/starlight/components';\n\n${out}${safe(text.slice(last))}`;
}

async function github(address) {
	const headers = { accept: 'application/vnd.github+json', 'user-agent': 'docs-website' };
	if (process.env.GITHUB_TOKEN) headers.authorization = `Bearer ${process.env.GITHUB_TOKEN}`;
	const answer = await fetch(`https://api.github.com/repos/${site.repo}/${address}`, { headers });
	if (!answer.ok) throw new Error(`GitHub answered ${answer.status} for ${address}`);
	return answer.json();
}

async function release() {
	const changes = `${site.base}/project/changelog/`;
	if (site.version === 'changelog') {
		const text = fs.readFileSync(path.join(root, 'CHANGELOG.md'), 'utf8');
		const [, version, date] = text.match(/^## \[?v?(\d+\.\d+\.\d+)\]?[^\n\d]*(\d{4}-\d\d-\d\d)?/m) ?? [];
		if (!version) throw new Error('CHANGELOG.md has no released version');
		return { version, date, notes: `https://github.com/${site.repo}/blob/main/CHANGELOG.md`, files: [] };
	}
	if (site.version !== 'release') return null;
	if (process.env.SITE_OFFLINE) return { version: '0.0.0', date: '2000-01-01', notes: changes, files: [] };
	const found = await github('releases/latest');
	return {
		version: found.tag_name.replace(/^v/, ''),
		date: found.published_at.slice(0, 10),
		notes: changes,
		files: found.assets.map((a) => ({ name: a.name, bytes: a.size, url: a.browser_download_url })),
	};
}

const KINDS = [
	[/\.whl$/, 'Python package, ready to install'],
	[/\.tar\.gz$/, 'Source code of the package'],
];
function marks(text, latest) {
	if (!text.includes('{{')) return text;
	const day = new Date(`${latest?.date}T00:00:00Z`).toLocaleDateString('en-GB', { dateStyle: 'long', timeZone: 'UTC' });
	const size = (bytes) => (bytes < 1e6 ? `${Math.round(bytes / 1e3)} KB` : `${(bytes / 1e6).toFixed(1)} MB`);
	const rows = (latest?.files ?? []).map((f) => {
		const kind = KINDS.find(([name]) => name.test(f.name))?.[1] ?? 'File of this release';
		return `| [${f.name}](${f.url}) | ${kind} | ${size(f.bytes)} |`;
	});
	const values = { version: latest?.version, date: day, files: ['| File | What it is | Size |', '|---|---|---|', ...rows].join('\n') };
	return text.replace(/\{\{ (version|date|files) \}\}/g, (_, name) => values[name]);
}

function page(file, latest) {
	const rel = path.relative(docs, file).split(path.sep).join('/');
	const [, front, rest] = fs.readFileSync(file, 'utf8').replace(/\r\n/g, '\n').match(/^---\n([\s\S]*?)\n---\n([\s\S]*)$/) ?? [];
	if (!front) return problems.push(`docs/${rel}: needs a title and a description at the top`);
	let source = `docs/${rel}`;
	let body = rest.replace(/^--8<-- "([^"]+)"$/gm, (_, name) => {
		source = name;
		return fs.readFileSync(path.join(root, name), 'utf8').replace(/\r\n/g, '\n');
	});
	body = marks(`${body.trim()}\n`, latest);
	let heading = '';
	body = outsideCode(body, (t) => t.replace(/^# (.+)\n/m, (_, h) => ((heading = h.trim()), '')));
	if (!heading) problems.push(`docs/${rel}: needs a heading that starts with one #`);
	heading = heading.replace(/`/g, '').replace(/\u0000/g, '');
	body = outsideCode(body, (t) => t.replace(/^(#{2,6} .+?) \{#([\w-]+)\}$/gm, '<a id="$2"></a>\n\n$1'));
	body = asides(fixLinks(body, file));

	const line = (name) => front.match(new RegExp(`^${name}: *(.+)$`, 'm'))?.[1] ?? '';
	const plain = (v) => (/^".*"$/.test(v) ? JSON.parse(v) : v.replace(/^'(.*)'$/, '$1').replace(/''/g, "'"));
	const title = plain(line('title')) || heading;
	const home = rel === 'index.md';
	const head = [
		{ tag: 'title', content: title.includes(site.name) ? title : `${title} | ${site.name}` },
		{ tag: 'meta', attrs: { property: 'og:title', content: title } },
	];
	const lines = [
		`title: ${JSON.stringify(heading)}`,
		`description: ${JSON.stringify(plain(line('description')))}`,
		`head: ${JSON.stringify(head)}`,
		`editUrl: ${site.edit && !home ? JSON.stringify(`https://github.com/${site.repo}/edit/main/${source}`) : false}`,
	];
	if (home) lines.push('template: splash', 'hero: { title: home }', 'prev: false', 'next: false');
	const tabbed = new RegExp(`^${TAB}$`, 'm').test(body);
	const target = path.join(pages, tabbed ? rel.replace(/\.md$/, '.mdx') : rel);
	fs.mkdirSync(path.dirname(target), { recursive: true });
	fs.writeFileSync(target, `---\n${lines.join('\n')}\n---\n\n${tabbed ? tabs(body) : body}`);
}

fs.rmSync(path.join(web, 'src/content'), { recursive: true, force: true });
fs.rmSync(files, { recursive: true, force: true });
const latest = await release();
fs.writeFileSync(path.join(web, 'src/release.json'), JSON.stringify(latest));
let count = 0;
for (const entry of fs.readdirSync(docs, { recursive: true, withFileTypes: true })) {
	if (!entry.isFile()) continue;
	const file = path.join(entry.parentPath, entry.name);
	if (entry.name.endsWith('.md')) {
		page(file, latest);
		count++;
	} else {
		const target = path.join(files, path.relative(docs, file));
		fs.mkdirSync(path.dirname(target), { recursive: true });
		fs.copyFileSync(file, target);
	}
}
if (problems.length) {
	console.error(problems.join('\n'));
	process.exit(1);
}
console.log(`${count} pages ready${latest ? `, version ${latest.version}` : ''}`);
