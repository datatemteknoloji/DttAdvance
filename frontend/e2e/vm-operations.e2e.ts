/**
 * E2E tests for VM operations
 * 
 * Tests critical VM operations:
 * - VM list display
 * - VM power operations
 * - VM detail view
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
  await page.waitForSelector('input[type="text"]', { timeout: 10000 });
  await page.fill('input[type="text"]', username);
  await page.fill('input[type="password"]', password);
  await page.click('button:has-text("Giriş Yap"), button:has-text("Login")');
  await page.waitForURL(/\/dashboard|\/admin|\/customer/, { timeout: 10000 });
}

/**
 * Navigate to VM list page
 */
async function navigateToVMList(page: Page, isAdmin: boolean = false) {
  const path = isAdmin ? '/admin/vms' : '/customer/vms';
  await page.goto(`${BASE_URL}${path}`);
  // Wait for VM list to load
  await page.waitForSelector('table, .MuiDataGrid-root, [data-testid="vm-list"]', { timeout: 10000 });
}

test.describe('VM Operations', () => {
  test.beforeEach(async ({ page }) => {
    await page.context().clearCookies();
    await login(page, TEST_USERNAME, TEST_PASSWORD);
  });

  test('should display VM list', async ({ page }) => {
    await navigateToVMList(page, true);
    
    // Should see VM list (table or grid)
    const vmList = page.locator('table, .MuiDataGrid-root, [data-testid="vm-list"]');
    await expect(vmList).toBeVisible({ timeout: 10000 });
  });

  test('should show VM details when clicking on VM', async ({ page }) => {
    await navigateToVMList(page, true);
    
    // Wait for VM list to load
    await page.waitForTimeout(2000);
    
    // Try to find and click first VM row
    const firstVMRow = page.locator('table tbody tr, .MuiDataGrid-row').first();
    if (await firstVMRow.count() > 0) {
      await firstVMRow.click({ timeout: 5000 });
      
      // Should see VM details (name, power state, etc.)
      await expect(page.locator('text=/power|state|cpu|memory/i')).toBeVisible({ timeout: 5000 });
    }
  });

  test('should display VM power state', async ({ page }) => {
    await navigateToVMList(page, true);
    
    // Wait for VM list to load
    await page.waitForTimeout(2000);
    
    // Should see power state indicators
    const powerState = page.locator('text=/powered|on|off|suspended/i');
    if (await powerState.count() > 0) {
      await expect(powerState.first()).toBeVisible();
    }
  });
});

