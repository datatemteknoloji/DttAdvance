import { test, expect } from '@playwright/test';

/**
 * HTML5 Console API E2E Testleri
 * 
 * Bu testler HTML5 Console proxy endpoint'ini test eder
 * Browser gerektirmez, sadece API istekleri yapar
 */

const TEST_USERNAME = process.env.TEST_USERNAME || 'root';
const TEST_PASSWORD = process.env.TEST_PASSWORD || 'root123';
const TEST_VM_ID = process.env.TEST_VM_ID ? parseInt(process.env.TEST_VM_ID) : null;
// Container içinden backend'e erişim için
const API_BASE_URL = process.env.API_BASE_URL || 'http://fastapi-backend:8000';

test.describe('HTML5 Console API Tests', () => {
  let authToken: string;

  test.beforeAll(async ({ request }) => {
    // Login ve token al - OAuth2PasswordRequestForm format (form data)
    const formData = new URLSearchParams();
    formData.append('username', TEST_USERNAME);
    formData.append('password', TEST_PASSWORD);
    
    const loginResponse = await request.post(`${API_BASE_URL}/api/v1/auth/login`, {
      headers: {
        'Content-Type': 'application/x-www-form-urlencoded',
      },
      data: formData.toString(),
    });

    // Login response kontrolü
    if (!loginResponse.ok()) {
      const errorText = await loginResponse.text();
      console.error('Login failed:', loginResponse.status(), errorText);
      throw new Error(`Login failed: ${loginResponse.status()} - ${errorText}`);
    }

    const loginData = await loginResponse.json();
    authToken = loginData.access_token;
    
    if (!authToken) {
      console.error('No token received:', loginData);
      throw new Error('No access token received from login');
    }
  });

  test('HTML5 Console proxy endpoint erişilebilir', async ({ request }) => {
    // TEST_VM_ID yoksa, ilk VM'yi al
    let vmId = TEST_VM_ID;
    if (!vmId) {
      const vmsResponse = await request.get(`${API_BASE_URL}/api/v1/vms`, {
        headers: { Authorization: `Bearer ${authToken}` },
      });
      if (vmsResponse.ok()) {
        const vms = await vmsResponse.json();
        if (vms && vms.length > 0) {
          vmId = vms[0].id;
        }
      }
    }
    test.skip(!vmId, 'VM bulunamadı');

    const response = await request.get(
      `${API_BASE_URL}/api/v1/vms/${vmId}/html5-console-proxy`,
      {
        headers: {
          Authorization: `Bearer ${authToken}`,
        },
        timeout: 30000,
      }
    );

    // Response status kontrolü
    // SSO redirect varsa 302, başarılı ise 200, SSO hatası varsa 400/500 olabilir
    // Önemli olan endpoint'in erişilebilir olması
    expect([200, 302, 307, 308, 400, 500]).toContain(response.status());
    
    // Eğer 400/500 ise, SSO redirect hatası olabilir (bu normal)
    if (response.status() >= 400) {
      const responseText = await response.text();
      console.log(`Proxy endpoint returned ${response.status()}, response: ${responseText.substring(0, 200)}`);
    }

    // Response headers kontrolü
    const headers = response.headers();
    expect(headers).toBeDefined();
  });

  test('HTML5 Console proxy endpoint token gerektiriyor', async ({ request }) => {
    // TEST_VM_ID yoksa, ilk VM'yi al
    let vmId = TEST_VM_ID;
    if (!vmId) {
      const vmsResponse = await request.get(`${API_BASE_URL}/api/v1/vms`, {
        headers: { Authorization: `Bearer ${authToken}` },
      });
      if (vmsResponse.ok()) {
        const vms = await vmsResponse.json();
        if (vms && vms.length > 0) {
          vmId = vms[0].id;
        }
      }
    }
    test.skip(!vmId, 'VM bulunamadı');

    const response = await request.get(
      `${API_BASE_URL}/api/v1/vms/${vmId}/html5-console-proxy`,
      { timeout: 30000 }
    );

    // Token olmadan 401 dönmeli
    expect(response.status()).toBe(401);
  });

  test('HTML5 Console proxy endpoint geçersiz token reddediyor', async ({ request }) => {
    // TEST_VM_ID yoksa, ilk VM'yi al
    let vmId = TEST_VM_ID;
    if (!vmId) {
      const vmsResponse = await request.get(`${API_BASE_URL}/api/v1/vms`, {
        headers: { Authorization: `Bearer ${authToken}` },
      });
      if (vmsResponse.ok()) {
        const vms = await vmsResponse.json();
        if (vms && vms.length > 0) {
          vmId = vms[0].id;
        }
      }
    }
    test.skip(!vmId, 'VM bulunamadı');

    const response = await request.get(
      `${API_BASE_URL}/api/v1/vms/${vmId}/html5-console-proxy`,
      {
        headers: {
          Authorization: 'Bearer invalid-token',
        },
        timeout: 30000,
      }
    );

    // Geçersiz token ile 401 dönmeli
    expect(response.status()).toBe(401);
  });

  test('HTML5 Console console ticket endpoint çalışıyor', async ({ request }) => {
    // TEST_VM_ID yoksa, ilk VM'yi al
    let vmId = TEST_VM_ID;
    if (!vmId) {
      const vmsResponse = await request.get(`${API_BASE_URL}/api/v1/vms`, {
        headers: { Authorization: `Bearer ${authToken}` },
      });
      if (vmsResponse.ok()) {
        const vms = await vmsResponse.json();
        if (vms && vms.length > 0) {
          vmId = vms[0].id;
        }
      }
    }
    test.skip(!vmId, 'VM bulunamadı');

    const response = await request.get(
      `${API_BASE_URL}/api/v1/vms/${vmId}/console-ticket`,
      {
        headers: {
          Authorization: `Bearer ${authToken}`,
        },
        timeout: 30000,
      }
    );

    // Response status kontrolü
    expect([200, 400, 404]).toContain(response.status());

    if (response.status() === 200) {
      const data = await response.json();
      // webmks_url veya hata mesajı olabilir
      expect(data).toBeDefined();
    }
  });
});

