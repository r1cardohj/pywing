import { defineConfig } from "vite";

export default defineConfig({
  // Relative base so packaged file:// loads work (not absolute /assets/...).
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
