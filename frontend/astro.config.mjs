import { defineConfig } from "astro/config";
import node from "@astrojs/node";
const backend = process.env.DJANGO_INTERNAL_ORIGIN || "http://127.0.0.1:8000";
export default defineConfig({
  site: "https://basoa.eu",
  output: "server",
  adapter: node({ mode: "standalone" }),
  security: {
    allowedDomains: [
      { hostname: "basoa.eu" },
      { hostname: "basoa-web.onrender.com" },
    ],
  },
  vite: {
    server: {
      proxy: {
        "/api": backend,
        "/admin": backend,
        "/static": backend,
        "/health/": backend,
        "^/version(?:\\?|$)": backend,
        "^/outings/[0-9]+/track.gpx": backend,
      },
    },
  },
});
