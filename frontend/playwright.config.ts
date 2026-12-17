import { defineConfig } from '@playwright/test'

// Start the demo server with python scripts/dev.py --mode demo before testing.
export default defineConfig({
  testDir: './e2e',
  use: { baseURL: 'http://127.0.0.1:5173', browserName: 'chromium' },
  workers: 1,
  forbidOnly: !!process.env.CI,
})
