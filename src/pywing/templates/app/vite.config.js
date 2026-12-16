import { defineConfig } from "vite";

// Port must match pywing.toml [build] dev_url. strictPort: fail if busy
// instead of hopping to another port (same idea as Tauri).
export default defineConfig({
  base: "./",
  clearScreen: false,
  server: {
    port: 5173,
    strictPort: true,
  },
  build: {
    outDir: "dist-frontend",
    emptyOutDir: true,
  },
});
