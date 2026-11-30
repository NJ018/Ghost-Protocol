import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// In development, Vite forwards API, admin and admin static requests to Django,
// so the browser only ever talks to localhost:5173. One origin means session and
// CSRF cookies work without any CORS setup (docs/auth.md).
//
// API_PROXY_TARGET lets Docker Compose point the proxy at the backend container.
// changeOrigin is off (Vite's string shorthand turns it on), so Django sees the
// browser's Host, "localhost:5173", which ALLOWED_HOSTS accepts. With it on,
// Django would see "backend:8000" in Docker and answer 400.
const apiTarget = process.env.API_PROXY_TARGET || 'http://127.0.0.1:8000'
const toDjango = { target: apiTarget, changeOrigin: false }

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      '/api': toDjango,
      '/admin': toDjango,
      '/static': toDjango,
    },
  },
})
