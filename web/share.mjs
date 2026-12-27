/** Copies the shared parts of web/ to another site: node share.mjs ../../titrate-second-brain */
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const web = path.dirname(fileURLToPath(import.meta.url));
const to = process.argv[2] && path.resolve(process.argv[2]);
if (!to || !fs.existsSync(path.join(to, '.git'))) throw new Error('Give the folder of the other repository');
const listed = execFileSync('git', ['ls-files', '--cached', '--others', '--exclude-standard'], { cwd: web, encoding: 'utf8' });
const shared = listed.split('\n').filter((f) => f && f !== 'site.mjs' && !f.startsWith('src/home/'));
for (const file of shared) {
	fs.mkdirSync(path.dirname(path.join(to, 'web', file)), { recursive: true });
	fs.copyFileSync(path.join(web, file), path.join(to, 'web', file));
}
console.log(`${shared.length} files copied to ${path.join(to, 'web')}`);
