import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The React app is served at the site root by FastAPI (backend/spa.py).
// In development, /api and /media go to FastAPI; everything else is the React app.
const backend = process.env.BACKEND_URL ?? 'http://localhost:8000'
const toBackend = { target: backend, changeOrigin: false, xfwd: true }

export default defineConfig({
  base: '/',
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    // File events don't cross a Windows bind mount into Docker: poll instead
    watch: process.env.VITE_POLL ? { usePolling: true, interval: 300 } : undefined,
    proxy: {
      '/api': toBackend,
      '/media': toBackend,
    },
  },
})
