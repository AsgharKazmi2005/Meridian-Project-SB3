# Compass Assurance

React presentation for Meridian Compass SP-3. The presentation and its interactive charts run in the browser without a backend or API keys.

## Local development

From the repository root, using Node.js 22.12 or newer within the 22.x release line:

```sh
npm ci --prefix compass-site
npm run dev --prefix compass-site
```

## Vercel

Import the GitHub repository into Vercel and keep the project's Root Directory at the repository root. The root `vercel.json` configures dependency installation, the Vite build, and the static output directory.

The site has no runtime data files. Its presentation data is in `src.jsx`. Stage this app and the root `vercel.json` to publish the presentation source without including the assignment evidence files.
