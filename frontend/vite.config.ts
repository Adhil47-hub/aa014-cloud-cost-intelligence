import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Vite runs in Node, so `process.env` is available at config time. Declared
// here so the config type-checks without @types/node.
declare const process: { env: Record<string, string | undefined> };

// Default target is the local backend on port 8000. Set AA014_API_TARGET when
// another service already uses that port.
const apiTarget = process.env.AA014_API_TARGET ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: {
      "/api": { target: apiTarget, changeOrigin: true },
      "/health": { target: apiTarget, changeOrigin: true },
    },
  },
});
