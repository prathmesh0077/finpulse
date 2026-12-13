import {defineConfig} from '@playwright/test';
export default defineConfig({
  testDir: 'e2e',
  workers: 1,
  use: {
    baseURL: process.env.FINPULSE_TEST_URL ?? 'http://127.0.0.1:8080',
    launchOptions: process.env.FINPULSE_CHROMIUM_PATH
      ? {executablePath: process.env.FINPULSE_CHROMIUM_PATH}
      : undefined,
  },
});
