import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
// Production: `npm run build` → FastAPI serves dist/ on :8700 (one port, one URL).
// Dev only: `npm run dev` on :5175 proxies /api to the running backend.
export default defineConfig({
  plugins: [react()],
  server: { host: '0.0.0.0', port: 5175, allowedHosts: ['mpfi-linux1', '.ts.net'], proxy: { '/api': 'http://127.0.0.1:8700' } },
})
