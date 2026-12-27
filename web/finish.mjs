/** Search engines were given sitemap.xml, so the site keeps that address next to Astro's own files. */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const dist = path.join(path.dirname(fileURLToPath(import.meta.url)), 'dist');
if (fs.existsSync(path.join(dist, 'sitemap-1.xml'))) throw new Error('The sitemap has more than one part; sitemap.xml would miss pages');
fs.copyFileSync(path.join(dist, 'sitemap-0.xml'), path.join(dist, 'sitemap.xml'));
