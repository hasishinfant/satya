import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': 'http://localhost:8000' } },
  build: { outDir: '../backend/static', emptyOutDir: true },
  test: {
    include: ['src/**/*.test.{js,jsx}'],  // e2e/ is Playwright's
    coverage: {
      provider: 'v8',
      include: ['src/**/*.{js,jsx}'],
      exclude: ['src/**/*.test.{js,jsx}', 'src/test/**', 'src/main.jsx'],
      reporter: ['text-summary', 'text'],
      thresholds: { statements: 90, branches: 80, functions: 88, lines: 90 },  // CI fails below these
    },
  },
})
