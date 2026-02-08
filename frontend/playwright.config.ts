import { defineConfig, devices } from '@playwright/test';

/**
 * Playwright E2E Test Configuration
 * @see https://playwright.dev/docs/test-configuration
 */
export default defineConfig({
  testDir: './e2e',
  /* Test dosyalarının pattern'i */
  testMatch: /.*\.(e2e|api)\.(ts|tsx|js|jsx)/,
  /* Test timeout (30 saniye) */
  timeout: 30000,
  /* Test başına timeout */
  expect: {
    timeout: 5000,
  },
  /* Paralel test çalıştırma */
  fullyParallel: true,
  /* CI'da fail fast */
  forbidOnly: !!process.env.CI,
  /* Retry sayısı */
  retries: process.env.CI ? 2 : 0,
  /* Worker sayısı */
  workers: process.env.CI ? 1 : undefined,
  /* Reporter */
  reporter: [
    ['html'],
    ['list'],
    ['json', { outputFile: 'test-results/results.json' }],
  ],
  /* Shared settings */
  use: {
    /* Base URL */
    baseURL: process.env.PLAYWRIGHT_BASE_URL || 'http://localhost:3000',
    /* Trace on failure */
    trace: 'on-first-retry',
    /* Screenshot on failure */
    screenshot: 'only-on-failure',
    /* Video on failure */
    video: 'retain-on-failure',
    /* Action timeout */
    actionTimeout: 10000,
    /* Navigation timeout */
    navigationTimeout: 30000,
    /* Chromium için ek ayarlar (Alpine Linux için) */
    launchOptions: {
      args: ['--no-sandbox', '--disable-setuid-sandbox'],
    },
  },

  /* Tarayıcılar - Sadece Chromium (container'da diğerleri yüklenemeyebilir) */
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
    // Firefox ve WebKit container'da yüklenemeyebilir, opsiyonel
    // {
    //   name: 'firefox',
    //   use: { ...devices['Desktop Firefox'] },
    // },
    // {
    //   name: 'webkit',
    //   use: { ...devices['Desktop Safari'] },
    // },
  ],

  /* Web server - test sırasında frontend'i başlat */
  webServer: {
    command: 'npm run start',
    url: 'http://localhost:3000',
    reuseExistingServer: !process.env.CI,
    timeout: 120000,
  },
});

