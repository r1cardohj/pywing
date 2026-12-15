import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

export default defineConfig({
  // Relative base so packaged file-based loading works.
  base: "./",
  clearScreen: false,
  plugins: [vue()],
  server: {
    port: 5173,
    strictPort: true,
  },
  build: {
    outDir: "dist-frontend",
    emptyOutDir: true,
  },
});
