# The website

The pages are the Markdown files in [`../docs`](../docs). This folder turns them into the website with [Astro](https://astro.build) and [Starlight](https://starlight.astro.build).

```bash
cd web
npm ci
npm run dev      # http://localhost:4321, start it again after editing a page
npm run build    # the finished site, in web/dist
```

It needs Node 22.23.4 or newer. The build asks GitHub for the latest release, so version numbers and download links are never typed by hand. Without a connection, set `SITE_OFFLINE=1`.

| File | What it holds |
|---|---|
| `site.mjs` | name, links and page order of this site |
| `src/home/` | the top of this site's home page |
| everything else | shared by Titrate, AI Skills Library and Titrate Second Brain; edit it in Titrate, then run `node share.mjs <folder of the other site>` |
