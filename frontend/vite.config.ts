import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  server: {
    // Forward API calls to the FastAPI dev server so the browser sees one origin. 127.0.0.1 rather than
    // localhost: uvicorn listens on IPv4 and localhost can resolve to IPv6 (::1) first.
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
})
