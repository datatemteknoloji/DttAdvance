import React, { createContext, useContext, useState, useEffect } from 'react';
import axios from 'axios';
import { useNavigate } from 'react-router-dom';
import api from './api';
import { requiresLicenseRecovery } from '../utils/licenseRecovery';
import { TOKEN_STALE_CHECK_MS } from '../config/appTimers';
import { devLog } from '../utils/devLog';
import { getEnv } from '../config/runtimeConfig';
// Determine API base URL dynamically (same logic as api.ts)
const getApiBaseUrl = (): string => {
  const hostname = window.location.hostname;
  const isNetworkAccess = hostname !== 'localhost' && hostname !== '127.0.0.1';
  
  if (isNetworkAccess) {
    // Network access: use HTTPS through Nginx (port 443)
    const protocol = window.location.protocol === 'https:' ? 'https:' : 'http:';
    const port = window.location.port ? `:${window.location.port}` : '';
    return `${protocol}//${hostname}${port}/api/v1`;
  }
  
  return getEnv('REACT_APP_API_URL') || '/api/v1';
};

const API_BASE_URL = getApiBaseUrl();

interface User {
  id: number;
  username: string;
  email: string;
  role: string;
  session_id?: string;
  license_status?: string;
}

interface AuthContextType {
  user: User | null;
  token: string | null;
  login: (username: string, password: string) => Promise<void>;
  logout: () => void;
  isAuthenticated: boolean;
  setToken: (token: string | null) => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

// Navigate hook wrapper component
const AuthProviderInner: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const navigate = useNavigate();
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(
    localStorage.getItem('token')
  );

  // Listen for localStorage changes (token removed/updated in other tabs or manually)
  useEffect(() => {
    const handleStorageChange = (e: StorageEvent) => {
      if (e.key === 'token') {
        // CRITICAL: Don't handle storage events if login is in progress (prevents race condition)
        const loginInProgress = sessionStorage.getItem('loginInProgress') === 'true';
        if (loginInProgress) {
          // Login is in progress, don't interfere with token management
          return;
        }
        
        const newToken = e.newValue;
        if (newToken !== token) {
          // Token changed in localStorage
          if (newToken) {
            setToken(newToken);
            axios.defaults.headers.common['Authorization'] = `Bearer ${newToken}`;
          } else {
            // Token removed from localStorage
            devLog('Token removed from localStorage (storage event), clearing state and redirecting to login');
            // CRITICAL: Set skipAutoSSO flag FIRST
            sessionStorage.setItem('skipAutoSSO', 'true');
            devLog('skipAutoSSO flag set to prevent SSO auto-login (storage event)');
            setToken(null);
            setUser(null);
            delete axios.defaults.headers.common['Authorization'];
            navigate('/login');
          }
        }
      }
    };

    // Listen for storage events (cross-tab synchronization)
    window.addEventListener('storage', handleStorageChange);

    // Also check localStorage on mount and periodically (for same-tab changes)
    const checkToken = () => {
      // CRITICAL: Don't check token if login is in progress (prevents race condition)
      const loginInProgress = sessionStorage.getItem('loginInProgress') === 'true';
      if (loginInProgress) {
        // Login is in progress, don't interfere with token management
        return;
      }
      
      // CRITICAL: Don't check token if we're on login page (prevents race condition during login)
      if (window.location.pathname === '/login') {
        return;
      }
      
      const storedToken = localStorage.getItem('token');
      
      // CRITICAL: If token exists in localStorage but not in state, update state (don't delete)
      // This handles the case where token was just added but state hasn't updated yet
      // Also handles the case where login just completed and we navigated to dashboard
      if (storedToken && !token) {
        // Token exists in localStorage but not in state - update state
        devLog('[Auth] Token exists in localStorage but not in state, updating state');
        setToken(storedToken);
        axios.defaults.headers.common['Authorization'] = `Bearer ${storedToken}`;
        return;
      }
      
      // CRITICAL: If login is in progress, don't delete token even if state is null
      // This prevents race condition where checkToken runs before state is updated after login
      if (loginInProgress && storedToken) {
        devLog('[Auth] Login in progress, token exists in localStorage, keeping token');
        // Update state if needed
        if (!token) {
          setToken(storedToken);
          axios.defaults.headers.common['Authorization'] = `Bearer ${storedToken}`;
        }
            return;
          }
          
      // CRITICAL: If both token and storedToken exist but are different, update state (don't delete)
      // This handles the case where token was updated (e.g., refresh token)
      if (storedToken && token && storedToken !== token) {
        devLog('Token in localStorage differs from state, updating state');
            setToken(storedToken);
            axios.defaults.headers.common['Authorization'] = `Bearer ${storedToken}`;
        return;
          }
      
      // CRITICAL: Only remove token if it's actually missing from localStorage
      // Don't remove token if it exists in localStorage but state is null (state will be updated above)
      if (!storedToken && token) {
          // Token removed from localStorage
          devLog('Token removed from localStorage, clearing state and redirecting to login');
          
          // CRITICAL: Set skipAutoSSO flag FIRST, synchronously, before any async operations
          // This prevents race condition where LoginPage mounts and SSO check runs before flag is set
          sessionStorage.setItem('skipAutoSSO', 'true');
          devLog('skipAutoSSO flag set to prevent SSO auto-login');
          
          setToken(null);
          setUser(null);
          delete axios.defaults.headers.common['Authorization'];
          
          // Always navigate to login when token is removed
          if (window.location.pathname !== '/login') {
            navigate('/login', { replace: true });
        }
      }
    };

    // Check immediately
    checkToken();

    const onFocus = () => checkToken();
    window.addEventListener('focus', onFocus);

    const interval = setInterval(checkToken, TOKEN_STALE_CHECK_MS);

    return () => {
      window.removeEventListener('storage', handleStorageChange);
      window.removeEventListener('focus', onFocus);
      clearInterval(interval);
    };
  }, [token, navigate]);

  useEffect(() => {
    if (token) {
      // Verify token still exists in localStorage before using it
      const storedToken = localStorage.getItem('token');
      if (storedToken === token) {
        // Double-check we're not on login page or MFA setup page
        // MFA setup page uses temporary token that doesn't work with /auth/me
        const currentPath = window.location.pathname;
        const loginInProgress = sessionStorage.getItem('loginInProgress') === 'true';
        
        if (currentPath !== '/login' && !currentPath.startsWith('/auth/mfa-setup')) {
          // Not on login or MFA setup page - fetch user normally
          axios.defaults.headers.common['Authorization'] = `Bearer ${token}`;
          fetchUser();
        } else if (currentPath === '/login' && !loginInProgress) {
          // On login page but login is not in progress - clear token (user may have deleted it)
          devLog('Token exists in state but on login page and login not in progress, clearing state');
          setToken(null);
          setUser(null);
          delete axios.defaults.headers.common['Authorization'];
        } else if (currentPath === '/login' && loginInProgress) {
          // On login page and login is in progress - keep token and wait for navigation
          devLog('Token exists in state and login in progress, keeping token for navigation');
          axios.defaults.headers.common['Authorization'] = `Bearer ${token}`;
        } else {
          // On MFA setup page - keep token for API calls but don't fetch user
          axios.defaults.headers.common['Authorization'] = `Bearer ${token}`;
        }
      } else {
        // Token in state doesn't match localStorage, clear state
        devLog('Token mismatch: state token exists but localStorage token is different or missing');
        setToken(null);
        setUser(null);
        delete axios.defaults.headers.common['Authorization'];
      }
    } else {
      // Token is null, clear user and auth header
      setUser(null);
      delete axios.defaults.headers.common['Authorization'];
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  const handleLogout = async () => {
    try {
      // Call backend logout endpoint to invalidate session and refresh token
      // Use 'api' instead of 'axios' to include CSRF token header automatically via interceptor
      await api.post('/auth/logout', {});
    } catch (error) {
      // Continue with logout even if backend call fails (network error, etc.)
      console.warn('Backend logout request failed, continuing with local logout:', error);
    } finally {
      // Always clear local state and redirect
      setToken(null);
      setUser(null);
      localStorage.removeItem('token');
      // Set flag to skip auto SSO after logout (only use sessionStorage)
      // sessionStorage clears when tab closes, so new browser = new session = auto SSO works
      // localStorage persists across tabs, so we don't use it (would block new browser tabs)
      sessionStorage.setItem('skipAutoSSO', 'true');
      delete axios.defaults.headers.common['Authorization'];
      navigate('/login');
    }
  };

  const fetchUserFromProfile = async () => {
    const response = await api.get('/profile/me');
    const profile = response.data || {};
    const mappedUser: User = {
      id: profile.user_id ?? profile.id ?? 0,
      username: profile.username ?? '',
      email: profile.email ?? '',
      role: profile.role ?? profile.user_role ?? 'customer',
      session_id: profile.session_id,
      license_status: profile.license_status,
    };
    setUser(mappedUser);
    return mappedUser;
  };

  const fetchUser = async () => {
    try {
      // Skip /auth/me call on MFA setup page (uses temporary token)
      const currentPath = window.location.pathname;
      if (currentPath.startsWith('/auth/mfa-setup')) {
        devLog('[Auth] Skipping /auth/me call on MFA setup page');
        return;
      }

      // Double-check token still exists in localStorage before fetching user
      const storedToken = localStorage.getItem('token');
      if (!storedToken || storedToken !== token) {
        devLog('Token removed from localStorage during fetchUser, aborting');
        setToken(null);
        setUser(null);
        delete axios.defaults.headers.common['Authorization'];
        return;
      }

      const response = await axios.get(`${API_BASE_URL}/auth/me`, {
        withCredentials: true // Ensure cookies are sent (refresh_token cookie)
      });
      devLog('[Auth] /auth/me response:', response.data);
      setUser(response.data);
    } catch (error: any) {
      console.warn('User fetch from /auth/me failed, trying /profile/me fallback');
      try {
        await fetchUserFromProfile();
        return;
      } catch (fallbackError) {
        console.error('User fetch fallback (/profile/me) failed:', fallbackError);
      }
      // Don't logout on initial fetch failure, just clear invalid token
      // But skip clearing on MFA setup page (uses temporary token)
      const currentPath = window.location.pathname;
      if (currentPath.startsWith('/auth/mfa-setup')) {
        devLog('[Auth] Skipping token clear on MFA setup page');
        return;
      }

      if (token) {
        // Only clear if token is actually invalid (401/403), not network errors
        const status = error.response?.status || error.status;
        if (status === 401 || status === 403) {
          devLog('Token is invalid (401/403), clearing token');
          setToken(null);
          setUser(null);
          localStorage.removeItem('token');
          delete axios.defaults.headers.common['Authorization'];
        }
      }
    }
  };


  const login = async (username: string, password: string) => {
    // OAuth2PasswordRequestForm expects application/x-www-form-urlencoded
    const params = new URLSearchParams();
    params.append('username', username);
    params.append('password', password);

    const response = await axios.post(`${API_BASE_URL}/auth/login`, params, {
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      timeout: 30000, // 30 saniye timeout
    });

    const { access_token, role, license_status } = response.data;
    
    // CRITICAL: Set loginInProgress flag BEFORE setting token to prevent checkToken from deleting it
    sessionStorage.setItem('loginInProgress', 'true');
    
    setToken(access_token);
    localStorage.setItem('token', access_token);
    axios.defaults.headers.common['Authorization'] = `Bearer ${access_token}`;

    // Redirect based on role - user fetch'i async yap, login'i bloklamasın
    axios.get(`${API_BASE_URL}/auth/me`)
      .then((userResponse) => {
        setUser(userResponse.data);
      })
      .catch(async (error) => {
        console.warn('Post-login /auth/me failed, trying /profile/me fallback');
        try {
          await fetchUserFromProfile();
        } catch (fallbackError) {
          console.error('Post-login fallback user fetch failed:', fallbackError);
        }
        // Fallback de başarısız olsa bile login akışı devam etsin
      });

    // Root user always goes to admin panel, regardless of role
    // Role check is case-insensitive (ADMIN vs admin)
    if (role?.toLowerCase() === 'admin' || username.toLowerCase() === 'root') {
      if (requiresLicenseRecovery(license_status)) {
        navigate('/admin/license-required', { replace: true });
      } else {
        navigate('/admin');
      }
    } else {
      navigate('/customer');
    }
    
    // Clear loginInProgress flag after navigation (allow time for navigation and initial API calls to complete)
    // Increased timeout to 5 seconds to ensure dashboard loads and initial API calls complete
    setTimeout(() => {
      sessionStorage.removeItem('loginInProgress');
      devLog('[Auth] loginInProgress flag cleared after navigation');
    }, 5000); // 5 seconds should be enough for navigation and initial API calls
  };

  const logout = handleLogout;

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        login,
        logout,
        isAuthenticated: !!token,
        setToken,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  return <AuthProviderInner>{children}</AuthProviderInner>;
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};

