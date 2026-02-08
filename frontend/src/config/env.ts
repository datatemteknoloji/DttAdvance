/**
 * Environment Configuration
 * Frontend environment variables with defaults for backward compatibility
 * 
 * Note: Webpack DefinePlugin replaces process.env.REACT_APP_* with string literals at build-time
 * At runtime, process.env.REACT_APP_BACKEND_PORT becomes "8000" (string literal), not undefined
 * But process object itself may not exist, so we use try-catch and fallback to defaults
 */

// Backend port (default: 8000)
// Webpack DefinePlugin replaces process.env.REACT_APP_BACKEND_PORT with actual value at build-time
export const BACKEND_PORT: number = (() => {
  try {
    // @ts-ignore - process.env is injected by webpack DefinePlugin as string literals
    const portStr = (typeof process !== 'undefined' && process.env && process.env.REACT_APP_BACKEND_PORT) || '8000';
    const port = parseInt(portStr, 10);
    return isNaN(port) ? 8000 : port;
  } catch (e) {
    return 8000;
  }
})();

// Frontend port (default: 3000)
export const FRONTEND_PORT: number = (() => {
  try {
    // @ts-ignore
    const portStr = (typeof process !== 'undefined' && process.env && process.env.REACT_APP_FRONTEND_PORT) || '3000';
    const port = parseInt(portStr, 10);
    return isNaN(port) ? 3000 : port;
  } catch (e) {
    return 3000;
  }
})();

// Grafana port (default: 3001)
export const GRAFANA_PORT: number = (() => {
  try {
    // @ts-ignore
    const portStr = (typeof process !== 'undefined' && process.env && process.env.REACT_APP_GRAFANA_PORT) || '3001';
    const port = parseInt(portStr, 10);
    return isNaN(port) ? 3001 : port;
  } catch (e) {
    return 3001;
  }
})();

// Application hostname (auto-detect from window.location, or from env var)
export const getAppHostname = (): string => {
  if (typeof window !== 'undefined') {
    return window.location.hostname;
  }
  try {
    // @ts-ignore
    return (typeof process !== 'undefined' && process.env && process.env.REACT_APP_HOSTNAME) || 'localhost';
  } catch (e) {
    return 'localhost';
  }
};

// Application IP (from env var, or auto-detect)
export const getAppIP = (): string => {
  try {
    // @ts-ignore
    return (typeof process !== 'undefined' && process.env && process.env.REACT_APP_IP) || '';
  } catch (e) {
    return '';
  }
};

// Application domain (from env var)
export const getAppDomain = (): string => {
  try {
    // @ts-ignore
    return (typeof process !== 'undefined' && process.env && process.env.REACT_APP_DOMAIN) || '';
  } catch (e) {
    return '';
  }
};

// Check if current access is network access (not localhost)
export const isNetworkAccess = (): boolean => {
  if (typeof window === 'undefined') {
    return false;
  }
  const hostname = window.location.hostname;
  return hostname !== 'localhost' && hostname !== '127.0.0.1' && hostname !== '';
};

// Get backend URL for localhost access
export const getBackendUrl = (): string => {
  if (typeof window === 'undefined') {
    return `http://localhost:${BACKEND_PORT}`;
  }
  const protocol = window.location.protocol === 'https:' ? 'https:' : 'http:';
  const hostname = window.location.hostname;
  return `${protocol}//${hostname}:${BACKEND_PORT}`;
};

// Get WebSocket URL for localhost access
export const getWebSocketUrl = (path: string, token?: string): string => {
  if (typeof window === 'undefined') {
    return `ws://localhost:${BACKEND_PORT}${path}`;
  }
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  const hostname = window.location.hostname;
  const tokenParam = token ? `?token=${encodeURIComponent(token)}` : '';
  return `${protocol}//${hostname}:${BACKEND_PORT}${path}${tokenParam}`;
};
