import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  testMatch: '**/*.e2e.ts',
  use: {
    baseURL: 'http://127.0.0.1:5189',
    channel: 'chrome',
    screenshot: 'only-on-failure',
    viewport: { width: 1845, height: 1280 },
  },
  webServer: {
    command: 'npm run dev -- --host 127.0.0.1 --port 5189 --strictPort',
    url: 'http://127.0.0.1:5189',
    env: { VITE_API_BASE_URL: '/api' },
  },
});
