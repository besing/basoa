import { defineConfig } from "astro/config";
import node from "@astrojs/node";
export default defineConfig({
  output: "server",
  adapter: node({ mode: "standalone" }),
  vite: {
    server: {
      proxy: {
        "/api": "http://127.0.0.1:8000",
        "/admin": "http://127.0.0.1:8000",
        "/static": "http://127.0.0.1:8000",
        "/health/": "http://127.0.0.1:8000",
        "^/outings/[0-9]+/track.gpx": "http://127.0.0.1:8000",
      },
    },
  },
});
