// After `vite build` (the page) and `vite build --ssr` (its server render): each route's HTML,
// sitemap.xml, and robots.txt are written into dist/, so dotrix.cc loads as crawlable static HTML, then hydrates.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const root = path.dirname(fileURLToPath(import.meta.url));
const SITE_URL = (process.env.VITE_SITE_URL || "https://dotrix.cc").replace(/\/$/, "");
const template = fs.readFileSync(path.join(root, "dist/index.html"), "utf8");
const { render } = await import(pathToFileURL(path.join(root, "dist-ssr/entry-server.js")).href);
if (!template.includes("<!--app-->")) throw new Error("dist/index.html has no <!--app--> placeholder");

const ROUTES = [
  {
    route: "/",
    out: "dist/index.html",
    title: null,
    description: null,
    priority: "1.0",
  },
  {
    route: "/terms",
    out: "dist/terms/index.html",
    title: "Terms of Service · dotrix",
    description: "Terms of Service governing use of the dotrix software development workspace.",
    priority: "0.3",
  },
  {
    route: "/privacy",
    out: "dist/privacy/index.html",
    title: "Privacy Policy · dotrix",
    description: "Privacy Policy explaining how dotrix handles account data, projects, and encrypted personal API keys.",
    priority: "0.3",
  },
];

for (const { route, out, title, description } of ROUTES) {
  const url = `${SITE_URL}${route === "/" ? "/" : route}`;
  let html = template
    .replace("<!--app-->", render(route))
    .replace('<link rel="canonical" href="https://dotrix.cc/" />', `<link rel="canonical" href="${url}" />`)
    .replace('<meta property="og:url" content="https://dotrix.cc/" />', `<meta property="og:url" content="${url}" />`)
    .replaceAll("https://dotrix.cc/og.png", `${SITE_URL}/og.png`)
    .replaceAll("https://dotrix.cc/favicon.svg", `${SITE_URL}/favicon.svg`);
  if (title) {
    html = html
      .replace(/<title>[^<]*<\/title>/, `<title>${title}</title>`)
      .replace(/<meta property="og:title" content="[^"]*" \/>/, `<meta property="og:title" content="${title}" />`)
      .replace(/<meta name="twitter:title" content="[^"]*" \/>/, `<meta name="twitter:title" content="${title}" />`);
  }
  if (description) {
    html = html
      .replace(/<meta\s+name="description"\s+content="[^"]*"\s*\/>/, `<meta name="description" content="${description}" />`)
      .replace(/<meta\s+property="og:description"\s+content="[^"]*"\s*\/>/, `<meta property="og:description" content="${description}" />`)
      .replace(/<meta\s+name="twitter:description"\s+content="[^"]*"\s*\/>/, `<meta name="twitter:description" content="${description}" />`);
  }
  const dest = path.join(root, out);
  fs.mkdirSync(path.dirname(dest), { recursive: true });
  fs.writeFileSync(dest, html);
  console.log(`prerendered ${out}`);
}

const sitemapEntries = ROUTES.map(
  ({ route, priority }) => `  <url>\n    <loc>${SITE_URL}${route === "/" ? "/" : route}</loc>\n    <priority>${priority}</priority>\n  </url>`,
).join("\n");
const sitemap = `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${sitemapEntries}\n</urlset>\n`;
fs.writeFileSync(path.join(root, "dist/sitemap.xml"), sitemap);

const robots = `User-agent: *\nAllow: /\n\nSitemap: ${SITE_URL}/sitemap.xml\n`;
fs.writeFileSync(path.join(root, "dist/robots.txt"), robots);
console.log("generated dist/sitemap.xml and dist/robots.txt");

fs.rmSync(path.join(root, "dist-ssr"), { recursive: true, force: true });
