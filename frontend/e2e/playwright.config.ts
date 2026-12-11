// End-to-end tests: the built website in Chromium, against a throwaway server with its own database.
//   cd frontend && npm run build            (the server serves frontend/dist)
//   cd e2e && npm install && npx playwright install chromium && npx playwright test
// E2E_PYTHON picks the Python to run the server with (on Windows: ..\..\backend\.venv\Scripts\python.exe);
// PW_CHROME uses an installed Chrome instead of Playwright's own Chromium.
import { defineConfig, devices } from '@playwright/test'

const PORT = 8765
const python = process.env.E2E_PYTHON ?? 'python'

export default defineConfig({
  testDir: './tests',
  timeout: 30_000,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? 'github' : 'list',
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    trace: 'retain-on-failure',
    ...(process.env.PW_CHROME ? { launchOptions: { executablePath: process.env.PW_CHROME, args: ['--no-sandbox'] } } : {}),
  },
  webServer: {
    command: `${python} ../../backend/e2e_server.py --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}/api/health`,
    reuseExistingServer: false,
    timeout: 90_000,
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
})
