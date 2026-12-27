import starlight from '@astrojs/starlight';
import { defineConfig } from 'astro/config';
import links from 'starlight-links-validator';
import site from './site.mjs';

const origin = 'https://invincible2511.github.io';

export default defineConfig({
	site: origin,
	base: site.base,
	trailingSlash: 'always',
	redirects: Object.fromEntries(Object.entries(site.redirects ?? {}).map(([from, to]) => [from, `${site.base}/${to}`])),
	prefetch: { prefetchAll: true, defaultStrategy: 'hover' },
	integrations: [
		starlight({
			title: site.name,
			description: site.description,
			logo: { src: './public/assets/logo.svg', alt: '' },
			favicon: '/assets/logo.svg',
			customCss: ['./src/kit/brand.css'],
			sidebar: site.sidebar,
			lastUpdated: false,
			components: {
				Header: './src/kit/Header.astro',
				Hero: './src/kit/Home.astro',
				Footer: './src/kit/Footer.astro',
			},
			expressiveCode: {
				themes: ['github-dark-default', 'github-light-default'],
				defaultProps: { wrap: true, overridesByLang: { 'bash,sh,powershell,text': { frame: 'none' } } },
				styleOverrides: { borderRadius: '0.5rem', borderColor: 'var(--sl-color-hairline-light)', frames: { shadowColor: 'transparent', editorActiveTabIndicatorTopColor: 'transparent' } },
			},
			head: [
				{ tag: 'script', content: "try { if (localStorage.getItem('page-list') === 'hidden') document.documentElement.setAttribute('data-list-hidden', ''); } catch {}" },
				{ tag: 'meta', attrs: { property: 'og:image', content: `${origin}${site.base}/assets/social.png` } },
				{ tag: 'meta', attrs: { name: 'theme-color', content: '#f8f9fb', media: '(prefers-color-scheme: light)' } },
				{ tag: 'meta', attrs: { name: 'theme-color', content: '#191c23', media: '(prefers-color-scheme: dark)' } },
			],
			plugins: [links({ errorOnRelativeLinks: true, errorOnLocalLinks: false })],
		}),
	],
});
