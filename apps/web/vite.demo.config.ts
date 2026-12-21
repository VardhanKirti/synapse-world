import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
// Dev harness only: `vite build -c vite.demo.config.ts` then `vite preview -c vite.demo.config.ts`
export default defineConfig({ plugins: [react()], build: { outDir: 'dist-demo', rollupOptions: { input: 'demo.html' } }, preview: { port: 5199, strictPort: true } })
