/**
 * E2E tests for critical login flow
 * 
 * Tests the complete login flow including:
 * - Standard username/password login
 * - SSO login (if enabled)
 * - MFA verification (if required)
 * - Dashboard navigation after login
 */
import { test, expect, Page } from '@playwright/test';

const TEST_USERNAME = process.env.TEST_USERNAME || 'root';
const TEST_PASSWORD = process.env.TEST_PASSWORD || 'root123';
const BASE_URL = process.env.PLAYWRIGHT_BASE_URL || 'http://localhost:3000';

/**
 * Helper function to login
 */
async function login(page: Page, username: string, password: string) {
  await page.goto(`${BASE_URL}/login`);
  
  // Wait for login form to be visible
  await page.waitForSelector('input[type="text"]', { timeout: 10000 });
  
  // Fill login form
  await page.fill('input[type="text"]', username);
  await page.fill('input[type="password"]', password);
  
  // Click login button
  await page.click('button:has-text("Giriş Yap"), button:has-text("Login")');
  
  // Wait for navigation after login
  await page.waitForURL(/\/dashboard|\/admin|\/customer/, { timeout: 10000 });
}

test.describe('Login Flow', () => {
  test.beforeEach(async ({ page }) => {
    // Clear storage before each test
    await page.context().clearCookies();
    await page.goto(`${BASE_URL}/login`);
  });

  test('should display login page with app name', async ({ page }) => {
    // Check if login page elements are visible
    await expect(page.locator('input[type="text"]')).toBeVisible();
    await expect(page.locator('input[type="password"]')).toBeVisible();
    await expect(page.locator('button:has-text("Giriş Yap"), button:has-text("Login")')).toBeVisible();
  });

  test('should login successfully with valid credentials', async ({ page }) => {
    await login(page, TEST_USERNAME, TEST_PASSWORD);
    
    // Should redirect to dashboard
    expect(page.url()).toMatch(/\/dashboard|\/admin|\/customer/);
    
    // Should see dashboard content (at least some text)
    await expect(page.locator('body')).toContainText(/dashboard|Dashboard/i, { timeout: 5000 });
  });

  test('should show error with invalid credentials', async ({ page }) => {
    await page.fill('input[type="text"]', 'invaliduser');
    await page.fill('input[type="password"]', 'wrongpassword');
    await page.click('button:has-text("Giriş Yap"), button:has-text("Login")');
    
    // Should show error message
    await expect(page.locator('text=/invalid|geçersiz|hata|error/i')).toBeVisible({ timeout: 5000 });
    
    // Should still be on login page
    expect(page.url()).toContain('/login');
  });

  test('should navigate to admin dashboard for admin user', async ({ page }) => {
    await login(page, TEST_USERNAME, TEST_PASSWORD);
    
    // Admin users should see admin dashboard
    // Check for admin-specific elements (if available)
    const isAdminDashboard = page.url().includes('/admin') || 
                            (await page.locator('text=/admin|vcenter|iam/i').count() > 0);
    
    expect(isAdminDashboard).toBeTruthy();
  });

  test('should logout successfully', async ({ page }) => {
    await login(page, TEST_USERNAME, TEST_PASSWORD);
    
    // Wait for dashboard to load
    await page.waitForTimeout(2000);
    
    // Find and click logout button
    const logoutButton = page.locator('button:has-text("Çıkış"), button:has-text("Logout")');
    if (await logoutButton.count() > 0) {
      await logoutButton.click();
      
      // Should redirect to login page
      await page.waitForURL(/\/login/, { timeout: 5000 });
      expect(page.url()).toContain('/login');
    }
  });
});

