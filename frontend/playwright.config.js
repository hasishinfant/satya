import { defineConfig } from '@playwright/test'

// Drives the built app (backend/static) served by the real API with fake market data and no LLM.
const PY = process.env.E2E_PYTHON || 'python'
export default defineConfig({
  testDir: 'e2e',
  timeout: 30_000,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['list'], ['html', { outputFolder: 'e2e-report', open: 'never' }]] : 'list',
  use: { baseURL: 'http://127.0.0.1:8020', trace: 'retain-on-failure' },
  webServer: {
    command: `${PY} ../backend/tests/e2e_server.py 8020`,
    url: 'http://127.0.0.1:8020/api/health',
    reuseExistingServer: !process.env.CI,
    timeout: 60_000,
  },
})
