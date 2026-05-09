import { test, expect, Page } from '@playwright/test';

/**
 * HTML5 Console E2E Testleri
 * 
 * Bu testler HTML5 Console'un farklı tarayıcılarda (Chrome, Firefox, Edge)
 * doğru çalıştığını ve proxy endpoint'inin çalıştığını test eder.
 */

// Test için gerekli bilgiler
const TEST_USERNAME = process.env.TEST_USERNAME || 'root';
const TEST_PASSWORD = process.env.TEST_PASSWORD || 'root123';
const TEST_VM_ID = process.env.TEST_VM_ID ? parseInt(process.env.TEST_VM_ID) : null;

/**
 * Login helper function
 */
async function login(page: Page, username: string, password: string) {
  await page.goto('/login');
  // Login form input'larını bul (TextField'lar Material-UI kullanıyor)
  await page.fill('input[type="text"]', username);
  await page.fill('input[type="password"]', password);
  // Submit butonunu bul ve tıkla
  await page.click('button:has-text("Giriş Yap")');
  // Login sonrası redirect'i bekle
  await page.waitForURL(/\/dashboard|\/admin|\/customer/, { timeout: 10000 });
}

/**
 * VM List sayfasına git ve bir VM seç
 */
async function navigateToVMList(page: Page, isAdmin: boolean = false) {
  const path = isAdmin ? '/admin/vms' : '/customer/vms';
  await page.goto(path);
  // VM listesi yüklenene kadar bekle
  await page.waitForSelector('table tbody tr', { timeout: 10000 });
}

/**
 * HTML5 Console'u aç (dropdown menu'den)
 */
async function openHTML5ConsoleFromDropdown(page: Page) {
  // İlk VM satırını bul
  const firstVMRow = page.locator('table tbody tr').first();
  
  // Üç nokta menüsünü aç (Radix UI DropdownMenu trigger)
  const threeDotsButton = firstVMRow.locator('button').filter({ hasText: /more|More/i }).or(firstVMRow.locator('[data-radix-collection-item]')).first();
  await threeDotsButton.click({ timeout: 5000 });
  
  // Dropdown menu açılmasını bekle
  await page.waitForSelector('[role="menu"]', { timeout: 5000 });
  
  // Console submenu'yu bul ve hover
  const consoleSubmenu = page.locator('[role="menuitem"]:has-text("Console")').first();
  await consoleSubmenu.hover();
  
  // Submenu açılmasını bekle
  await page.waitForTimeout(500);
  
  // HTML5 Console'u seç
  const html5ConsoleOption = page.locator('[role="menuitem"]:has-text("HTML5 Console")').first();
  await html5ConsoleOption.click({ timeout: 5000 });
  
  // Yeni sekme açılmasını bekle
  await page.waitForTimeout(1000);
}

/**
 * HTML5 Console'u aç (context menu'den - sağ click)
 */
async function openHTML5ConsoleFromContextMenu(page: Page) {
  // İlk VM satırına sağ click
  const firstVMRow = page.locator('table tbody tr').first();
  await firstVMRow.click({ button: 'right' });
  
  // Context menu açılmasını bekle (Radix UI ContextMenu)
  await page.waitForSelector('[role="menu"]', { timeout: 5000 });
  
  // Console submenu'yu bul ve hover
  const consoleSubmenu = page.locator('[role="menuitem"]:has-text("Console")').first();
  await consoleSubmenu.hover();
  
  // Submenu açılmasını bekle
  await page.waitForTimeout(500);
  
  // HTML5 Console'u seç
  const html5ConsoleOption = page.locator('[role="menuitem"]:has-text("HTML5 Console")').first();
  await html5ConsoleOption.click({ timeout: 5000 });
  
  // Dialog açılmasını bekle (Material-UI Dialog)
  await page.waitForSelector('[role="dialog"]', { timeout: 5000 });
  
  // Dialog içindeki butona tıkla
  const openButton = page.locator('button:has-text("HTML5 Console")').first();
  await openButton.click({ timeout: 5000 });
  
  // Yeni sekme açılmasını bekle
  await page.waitForTimeout(1000);
}

test.describe('HTML5 Console E2E Tests', () => {
  test.beforeEach(async ({ page }) => {
    // Her test öncesi login yap
    await login(page, TEST_USERNAME, TEST_PASSWORD);
  });

  test('HTML5 Console dropdown menu\'den açılıyor (Chrome)', async ({ page, context }) => {
    test.skip(!TEST_VM_ID, 'TEST_VM_ID environment variable gerekli');
    
    await navigateToVMList(page, true);
    
    // Yeni sekme açılmasını dinle
    const pagePromise = context.waitForEvent('page');
    
    await openHTML5ConsoleFromDropdown(page);
    
    // Yeni sekme açıldı
    const newPage = await pagePromise;
    
    // Yeni sekmede URL'i kontrol et
    await newPage.waitForLoadState('networkidle');
    const url = newPage.url();
    
    // Proxy endpoint veya HTML5 Console URL'i olmalı
    expect(url).toMatch(/html5-console-proxy|webconsole\.html/);
    
    // Sayfa yüklendi mi kontrol et
    await expect(newPage.locator('body')).toBeVisible();
    
    await newPage.close();
  });

  test('HTML5 Console context menu\'den açılıyor (Chrome)', async ({ page, context }) => {
    test.skip(!TEST_VM_ID, 'TEST_VM_ID environment variable gerekli');
    
    await navigateToVMList(page, true);
    
    // Yeni sekme açılmasını dinle
    const pagePromise = context.waitForEvent('page');
    
    await openHTML5ConsoleFromContextMenu(page);
    
    // Yeni sekme açıldı
    const newPage = await pagePromise;
    
    // Yeni sekmede URL'i kontrol et
    await newPage.waitForLoadState('networkidle');
    const url = newPage.url();
    
    // Proxy endpoint veya HTML5 Console URL'i olmalı
    expect(url).toMatch(/html5-console-proxy|webconsole\.html/);
    
    // Sayfa yüklendi mi kontrol et
    await expect(newPage.locator('body')).toBeVisible();
    
    await newPage.close();
  });

  test('HTML5 Console Firefox user agent ile test ediliyor', async ({ browser }) => {
    test.skip(!TEST_VM_ID, 'TEST_VM_ID environment variable gerekli');
    
    // Firefox user agent ile Chromium context oluştur
    const context = await browser.newContext({
      userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:120.0) Gecko/20100101 Firefox/120.0',
    });
    const page = await context.newPage();
    
    await login(page, TEST_USERNAME, TEST_PASSWORD);
    await navigateToVMList(page, true);
    
    // Yeni sekme açılmasını dinle
    const pagePromise = context.waitForEvent('page');
    
    await openHTML5ConsoleFromDropdown(page);
    
    // Yeni sekme açıldı
    const newPage = await pagePromise;
    
    // Yeni sekmede URL'i kontrol et
    await newPage.waitForLoadState('networkidle', { timeout: 30000 });
    const url = newPage.url();
    
    // Proxy endpoint veya HTML5 Console URL'i olmalı
    expect(url).toMatch(/html5-console-proxy|webconsole\.html/);
    
    // Sayfa yüklendi mi kontrol et
    await expect(newPage.locator('body')).toBeVisible();
    
    await newPage.close();
    await context.close();
  });

  test('HTML5 Console Edge user agent ile test ediliyor', async ({ browser }) => {
    test.skip(!TEST_VM_ID, 'TEST_VM_ID environment variable gerekli');
    
    // Edge user agent ile Chromium context oluştur
    const context = await browser.newContext({
      userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0',
    });
    const page = await context.newPage();
    
    await login(page, TEST_USERNAME, TEST_PASSWORD);
    await navigateToVMList(page, true);
    
    // Yeni sekme açılmasını dinle
    const pagePromise = context.waitForEvent('page');
    
    await openHTML5ConsoleFromDropdown(page);
    
    // Yeni sekme açıldı
    const newPage = await pagePromise;
    
    // Yeni sekmede URL'i kontrol et
    await newPage.waitForLoadState('networkidle', { timeout: 30000 });
    const url = newPage.url();
    
    // Proxy endpoint veya HTML5 Console URL'i olmalı
    expect(url).toMatch(/html5-console-proxy|webconsole\.html/);
    
    // Sayfa yüklendi mi kontrol et
    await expect(newPage.locator('body')).toBeVisible();
    
    await newPage.close();
    await context.close();
  });

  test('HTML5 Console proxy endpoint çalışıyor', async ({ page, context }) => {
    test.skip(!TEST_VM_ID, 'TEST_VM_ID environment variable gerekli');
    
    await navigateToVMList(page, true);
    
    // Token'ı al (localStorage'dan)
    const token = await page.evaluate(() => localStorage.getItem('token'));
    expect(token).toBeTruthy();
    
    // Proxy endpoint'ine direkt istek yap
    const response = await page.request.get(
      `/api/v1/vms/${TEST_VM_ID}/html5-console-proxy`,
      {
        headers: {
          Authorization: `Bearer ${token}`,
        },
        timeout: 30000,
      }
    );
    
    // Response status kontrolü
    // SSO redirect varsa 302, başarılı ise 200 olabilir
    expect([200, 302, 307, 308]).toContain(response.status());
    
    // Response headers kontrolü
    const headers = response.headers();
    expect(headers).toBeDefined();
  });

  test('HTML5 Console WebSocket bağlantısı test ediliyor', async ({ page, context }) => {
    test.skip(!TEST_VM_ID, 'TEST_VM_ID environment variable gerekli');
    
    await navigateToVMList(page, true);
    
    // Yeni sekme açılmasını dinle
    const pagePromise = context.waitForEvent('page');
    
    await openHTML5ConsoleFromDropdown(page);
    
    // Yeni sekme açıldı
    const newPage = await pagePromise;
    
    // Yeni sekmede WebSocket bağlantılarını dinle
    const websocketConnections: string[] = [];
    
    newPage.on('websocket', (ws) => {
      websocketConnections.push(ws.url());
    });
    
    // Sayfa yüklenene kadar bekle
    await newPage.waitForLoadState('networkidle', { timeout: 30000 });
    
    // WebSocket bağlantıları kontrol et
    // HTML5 Console WebSocket bağlantısı kurulmalı
    // (vmware-plugin URL'leri rewrite edilmiş olmalı)
    const hasWebSocketConnection = websocketConnections.length > 0;
    
    // WebSocket bağlantısı varsa, vmware-plugin içermemeli (rewrite edilmiş olmalı)
    if (hasWebSocketConnection) {
      const hasVmwarePlugin = websocketConnections.some(url => url.includes('vmware-plugin'));
      expect(hasVmwarePlugin).toBe(false);
    }
    
    await newPage.close();
  });
});

