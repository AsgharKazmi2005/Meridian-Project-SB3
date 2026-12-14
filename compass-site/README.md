# Compass Assurance

React presentation for Meridian Compass SP-3. The presentation and its interactive charts run in the browser without a backend or API keys.

## Local development

From the repository root, using Node.js 22.12 or newer within the 22.x release line:

```sh
npm ci --prefix compass-site
npm run dev --prefix compass-site
```

## Vercel

In Vercel, set **Settings → Build and Deployment → Root Directory** to `compass-site`. The `vercel.json` in this directory installs from the app's lockfile and serves the Vite build from `dist`. Clear any dashboard Install Command, Build Command, or Output Directory overrides left from an earlier deployment. If Root Directory is blank, the repository-level `vercel.json` supports that layout.

The site has no runtime data files. Its presentation data is in `src.jsx`. Stage this app and the root `vercel.json` to publish the presentation source without including the assignment evidence files.
