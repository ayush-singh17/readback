import { defineConfig } from "vite"

export default defineConfig({
  build: { assetsInlineLimit: 0 },
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      "/documents": { target: "http://127.0.0.1:8765", changeOrigin: true }
    }
  }
})
