import { fileURLToPath } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv, type ProxyOptions } from "vite";

import { lucideDirectImports } from "../../scripts/vite-lucide-direct";
import { iconSubset } from "./icons-plugin";

// The web app and the API share one origin, so the session cookies the API sets are first-party
// and the page never handles tokens. Locally Vite's server forwards the API's paths; in
// production a reverse proxy does the same (serve dist/, send /v1, /api, /health to the API).
export default defineConfig(({ mode }) => {
  const appRoot = fileURLToPath(new URL(".", import.meta.url));
  const env = { ...loadEnv(mode, appRoot, ""), ...process.env };
  const api = (env.DOTRIX_API_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
  // xfwd: the API sees the browser's address (it trusts X-Forwarded-For from 127.0.0.1).
  const forward: ProxyOptions = { target: api, xfwd: true };
  const proxy = { "/v1": forward, "/api": forward, "/health": forward };
  return {
    root: appRoot,
    envDir: appRoot,
    envPrefix: "VITE_",
    plugins: [lucideDirectImports(import.meta.url), react(), tailwindcss(), iconSubset(fileURLToPath(new URL("./src", import.meta.url)))],
    resolve: { alias: { "@": fileURLToPath(new URL(".", import.meta.url)) } },
    server: { port: 3000, strictPort: true, proxy },
    preview: { port: 3000, strictPort: true, proxy },
    build: {
      outDir: env.DOTRIX_WEB_OUT_DIR || "dist",
      rolldownOptions: {
        output: {
          codeSplitting: {
            groups: [
              { name: "vendor-react", test: /node_modules[\\/](react|react-dom|scheduler)[\\/]/, priority: 30 },
              { name: "vendor-tanstack", test: /node_modules[\\/]@tanstack[\\/]/, priority: 25 },
              { name: "vendor-ui", test: /node_modules[\\/](@ui-sdk|radix-ui|lucide-react|sonner)[\\/]/, priority: 20 },
              { name: "vendor-markdown", test: /node_modules[\\/](react-markdown|remark-|rehype-|unified|mdast-|micromark|hast-)/, priority: 15 },
            ],
          },
        },
      },
    },
  };
});
