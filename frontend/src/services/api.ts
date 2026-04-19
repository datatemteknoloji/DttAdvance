import axios from 'axios';

// Determine API base URL dynamically
// If accessing from network (not localhost), use direct backend URL
// Otherwise use relative path to leverage webpack proxy
const getApiBaseUrl = (): string => {
  // Check if we're accessing from network (not localhost)
  const hostname = window.location.hostname;
  const isNetworkAccess = hostname !== 'localhost' && hostname !== '127.0.0.1' && hostname !== '';
  
  if (isNetworkAccess) {
    // Network access: use HTTPS through Nginx (port 443)
    const protocol = window.location.protocol === 'https:' ? 'https:' : 'http:';
    const port = window.location.port ? `:${window.location.port}` : '';
    const backendUrl = `${protocol}//${hostname}${port}/api/v1`;
    console.log(`[getApiBaseUrl] Network access detected (${hostname}), using backend URL: ${backendUrl}`);
    return backendUrl;
  }
  
  // Localhost: ALWAYS use relative path (webpack proxy)
  // REACT_APP_API_URL environment variable'ı ignore et, her zaman relative path kullan
  const apiUrl = '/api/v1';
  console.log(`[getApiBaseUrl] Localhost detected (${hostname}), using relative path: ${apiUrl}`);
  return apiUrl;
};

const API_BASE_URL = getApiBaseUrl();

export const api = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  // Ensure we use relative URLs, not absolute
  withCredentials: true, // Cookie'leri göndermek için (refresh token httpOnly cookie)
  timeout: 120000, // 120 saniye timeout (Grafana proxy için yeterli)
  // FormData için transformRequest kullanma (axios otomatik handle eder)
});

// Initialize CSRF token on app startup
// Phase 3.1: CSRF Protection - Get CSRF token cookie on first load
if (typeof window !== 'undefined') {
  // Make a GET request to get CSRF token cookie
  api.get('/health')
    .then(() => {
      console.log('CSRF token cookie initialized');
    })
    .catch((error) => {
      console.warn('Failed to initialize CSRF token cookie:', error);
    });
}

// Helper function to get CSRF token from cookie
const getCsrfTokenFromCookie = (): string | null => {
  if (typeof document === 'undefined') {
    return null;
  }
  
  const cookies = document.cookie.split(';');
  for (const cookie of cookies) {
    const [name, value] = cookie.trim().split('=');
    if (name === 'X-CSRF-Token') {
      return decodeURIComponent(value);
    }
  }
  return null;
};

// Request interceptor - token ekle, CSRF token ekle ve FormData için Content-Type'ı kaldır
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
    console.log(`[API Interceptor] Token added to request: ${config.method?.toUpperCase()} ${config.url}`, {
      hasToken: !!token,
      tokenLength: token.length,
      tokenPrefix: token.substring(0, 20) + '...'
    });
  } else {
    console.warn(`[API Interceptor] No token found in localStorage for request: ${config.method?.toUpperCase()} ${config.url}`);
  }
  
  // CSRF Protection: Add CSRF token to header for state-changing requests
  // Phase 3.1: CSRF Protection - Double Submit Cookie Pattern
  // Skip CSRF token for public endpoints (login, SSO login, MFA setup/verify)
  const publicEndpoints = [
    '/auth/login',
    '/auth/sso/login',
    '/auth/login/mfa',
    '/mfa/setup',
    '/mfa/setup/verify',
    '/mfa/verify',
    '/auth/sso/status',
  ];
  const isPublicEndpoint = publicEndpoints.some(endpoint => config.url?.includes(endpoint));
  
  const unsafeMethods = ['POST', 'PUT', 'DELETE', 'PATCH'];
  if (config.method && unsafeMethods.includes(config.method.toUpperCase()) && !isPublicEndpoint) {
    const csrfToken = getCsrfTokenFromCookie();
    if (csrfToken) {
      config.headers['X-CSRF-Token'] = csrfToken;
    } else {
      console.warn('CSRF token not found in cookie. Request may be rejected.');
    }
  }
  
  // FormData gönderirken Content-Type header'ını kaldır
  // Axios otomatik olarak multipart/form-data boundary ekler
  if (config.data instanceof FormData) {
    // Axios'un FormData'yı doğru serialize etmesi için
    // Content-Type'ı kaldır, axios otomatik ekleyecek (boundary ile birlikte)
    if (config.headers) {
      delete config.headers['Content-Type'];
    }
  }
  
  return config;
});

// Response interceptor - 401 durumunda refresh token ile yenileme dene
api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;
    const requestUrl = originalRequest.url || error.config?.url || '';

    // License: 503 + license_status — recovery sayfasına (login / lisans uçları hariç)
    if (error.response?.status === 503 && error.response?.data?.license_status) {
      const exempt =
        requestUrl.includes('/auth/me') ||
        requestUrl.includes('/auth/logout') ||
        requestUrl.includes('/auth/refresh') ||
        requestUrl.includes('/license/');
      if (typeof window !== 'undefined' && localStorage.getItem('token') && !exempt) {
        const p = window.location.pathname;
        if (p.startsWith('/admin') && !p.includes('/license-required')) {
          window.location.replace('/admin/license-required');
        }
      }
      return Promise.reject(error);
    }

    // 401 hatası ve daha önce retry edilmemişse
    if (error.response?.status === 401 && !originalRequest._retry) {
      console.warn('[API] 401 Unauthorized error:', {
        url: requestUrl,
        method: originalRequest.method,
        detail: error.response?.data?.detail,
        error_code: error.response?.data?.error_code
      });
      
      // SESSION_TIMEOUT hatası için refresh token deneme - direkt logout
      if (error.response?.data?.error_code === 'SESSION_TIMEOUT') {
        console.warn('[API] Session timeout detected, logging out...');
        // Set skipAutoSSO flag BEFORE removing token
        if (typeof window !== 'undefined') {
          sessionStorage.setItem('skipAutoSSO', 'true');
          localStorage.removeItem('token');
          if (window.location.pathname !== '/login') {
            window.location.href = '/login';
          }
        }
        return Promise.reject(error);
      }
      
      // Public authentication endpoints için refresh token deneme (login, SSO login, MFA)
      // Bu endpoint'ler için 401 hatası normal (yanlış şifre, vb.) ve refresh yapılmamalı
      const publicAuthEndpoints = [
        '/auth/login',
        '/auth/sso/login',
        '/auth/login/mfa',
        '/mfa/setup',
        '/mfa/setup/verify',
        '/mfa/verify',
      ];
      const isPublicAuthEndpoint = publicAuthEndpoints.some(endpoint => 
        requestUrl.includes(endpoint)
      );
      if (isPublicAuthEndpoint) {
        console.warn('[API] Public auth endpoint, skipping refresh token attempt:', requestUrl);
        return Promise.reject(error);
      }
      
      // SSO login endpoint'i için refresh yapma (SPNEGO handshake)
      const isSSOLogin = error.config?.url?.includes('/auth/sso/login');
      if (isSSOLogin) {
        return Promise.reject(error);
      }
      
      // Refresh endpoint'i için de refresh yapma (sonsuz döngüyü önle)
      const isRefreshEndpoint = error.config?.url?.includes('/auth/refresh');
      if (isRefreshEndpoint) {
        // Refresh token da başarısız, logout yap
        console.warn('[API] Refresh token failed, logging out...');
        // Set skipAutoSSO flag BEFORE removing token
        if (typeof window !== 'undefined') {
          sessionStorage.setItem('skipAutoSSO', 'true');
        }
        localStorage.removeItem('token');
        if (typeof window !== 'undefined') {
          window.location.href = '/login';
        }
        return Promise.reject(error);
      }
      
      originalRequest._retry = true;
      
      try {
        // Refresh token ile yeni access token al
        const refreshResponse = await axios.post(
          `${API_BASE_URL}/auth/refresh`,
          {},
          { withCredentials: true } // Cookie'yi gönder
        );
        
        const newAccessToken = refreshResponse.data.access_token;
        
        if (newAccessToken) {
          // Yeni token'ı localStorage'a kaydet
          localStorage.setItem('token', newAccessToken);
          
          // Authorization header'ını güncelle
          originalRequest.headers.Authorization = `Bearer ${newAccessToken}`;
          
          // Orijinal request'i tekrar dene
          return api(originalRequest);
        } else {
          throw new Error('No access token in refresh response');
        }
      } catch (refreshError: any) {
        // Refresh token da başarısız, logout yap
        console.error('[API] Token refresh failed:', refreshError);
        console.error('[API] Refresh error details:', {
          status: refreshError.response?.status,
          statusText: refreshError.response?.statusText,
          data: refreshError.response?.data,
          message: refreshError.message
        });
        
        // Session timeout kontrolü
        const errorDetail = refreshError.response?.data?.detail || '';
        const isSessionTimeout = 
          errorDetail.toLowerCase().includes('session expired') ||
          errorDetail.toLowerCase().includes('session timeout') ||
          errorDetail.toLowerCase().includes('session has expired');
        
        if (isSessionTimeout) {
          // Session timeout - kullanıcıyı bilgilendir
          console.warn('[API] Session expired. Redirecting to login...');
          // Snackbar veya toast mesajı gösterilebilir (component'lerden)
        }
        
        // Set skipAutoSSO flag BEFORE removing token
        if (typeof window !== 'undefined') {
          sessionStorage.setItem('skipAutoSSO', 'true');
        }
        localStorage.removeItem('token');
        if (typeof window !== 'undefined') {
          window.location.href = '/login';
        }
        return Promise.reject(refreshError);
      }
    }
    
    return Promise.reject(error);
  }
);

export default api;

