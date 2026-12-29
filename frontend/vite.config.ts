import { defineConfig } from "vite";
import { fileURLToPath } from "node:url";

const api = "http://127.0.0.1:8000";
const proxy = {
  "/api": { target: api, changeOrigin: false },
  "/health": { target: api, changeOrigin: false },
};
export default defineConfig({
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy,
    fs: { allow: [fileURLToPath(new URL("..", import.meta.url))] },
  },
  preview: { host: "127.0.0.1", port: 4173, strictPort: true, proxy },
  build: { assetsInlineLimit: 0 },
});
