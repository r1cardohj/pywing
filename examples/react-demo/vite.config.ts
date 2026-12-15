import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  // Relative base so packaged file-based loading works.
  base: "./",
  clearScreen: false,
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
  },
  build: {
    outDir: "dist-frontend",
    emptyOutDir: true,
  },
});
