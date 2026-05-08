import React, { useState, useEffect, useRef, useCallback } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import { useAuth } from '../services/auth';
import {
  Paper,
  TextField,
  Button,
  Typography,
  Box,
  Alert,
  IconButton,
  Menu,
  MenuItem,
  ListItemIcon,
  ListItemText,
  Chip,
  CircularProgress,
  InputAdornment,
  useMediaQuery,
} from '@mui/material';
import { useTheme as useMuiTheme } from '@mui/material/styles';
import {
  Brightness4 as DarkModeIcon,
  Brightness7 as LightModeIcon,
  SettingsBrightness as SystemModeIcon,
  PersonOutline as PersonIcon,
  LockOutlined as LockIcon,
  ShieldOutlined as ShieldIcon,
} from '@mui/icons-material';
import { useTheme } from '../contexts/ThemeContext';
import { useLanguage } from '../contexts/LanguageContext';
import LanguageToggleButton from '../components/LanguageToggleButton';
import api from '../services/api';

interface LoginResponse {
  access_token?: string;
  role?: string;
  requires_mfa?: boolean;
  requires_mfa_setup?: boolean;
  mfa_token?: string;
  success?: boolean; // For SSO response
  username?: string; // For SSO response
}

interface SSOStatusResponse {
  sso_enabled: boolean;
  mfa_enabled: boolean;
  gssapi_available: boolean;
  app_name: string;
}

const LoginPage: React.FC = () => {
  const navigate = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [ssoEnabled, setSsoEnabled] = useState(false);
  const [pageLoading, setPageLoading] = useState(true);
  const [appName, setAppName] = useState<string>('dttAdvance platform'); // Default value, will be updated from backend
  const [ssoAttempted, setSsoAttempted] = useState(false); // Track if SSO was already attempted
  const [remainingSeconds, setRemainingSeconds] = useState<number | null>(null); // For countdown timer (in seconds)
  // Check skip flag immediately on component mount (before any SSO attempt)
  // Use only sessionStorage for skip flag - it clears when tab closes (new browser = new session)
  // localStorage persists across tabs, so we don't use it for skip flag
  const [skipAutoSSO, setSkipAutoSSO] = useState(() => {
    return sessionStorage.getItem('skipAutoSSO') === 'true';
  });
  const { setToken, token } = useAuth();
  const { mode, setMode, actualMode } = useTheme();
  const { t, language } = useLanguage();
  const muiTheme = useMuiTheme();
  const isDesktop = useMediaQuery(muiTheme.breakpoints.up('md'));
  const [themeMenuAnchor, setThemeMenuAnchor] = useState<null | HTMLElement>(null);
  
  // Track if we've already attempted SSO in this session
  const ssoAttemptedRef = useRef(false);

  // Handle login response (must be defined before checkSsoStatusAndAttemptLogin)
  const handleLoginResponse = useCallback((data: LoginResponse) => {
    console.log('Handling login response:', data);
    
    // REMOVED: skipAutoSSO flag check here
    // Reason: 
    // 1. SSO auto-attempt is already blocked in checkSsoStatusAndAttemptLogin
    // 2. Manual login clears the flag in handleSubmit before calling this function
    // 3. This check was blocking manual username/password login unnecessarily
    
    // CRITICAL: Always set loading to false when handling login response
    setLoading(false);
    
    if (data.requires_mfa_setup) {
      // Redirect to MFA setup
      navigate(`/auth/mfa-setup?token=${data.mfa_token}`);
    } else if (data.requires_mfa) {
      // Redirect to MFA verification
      navigate(`/auth/mfa-verify?token=${data.mfa_token}&role=${data.role}`);
    } else if (data.access_token) {
      // Normal login success (both SSO and username/password)
      // Only set token if we're on login page (to prevent re-writing after manual deletion)
      if (window.location.pathname === '/login') {
        // CRITICAL: Set a flag to prevent checkToken from deleting the token during navigation
        // This flag will be cleared after navigation completes
        sessionStorage.setItem('loginInProgress', 'true');
        
        localStorage.setItem('token', data.access_token);
        setToken(data.access_token);
        
        // Clear the flag after a delay to allow navigation and initial API calls to complete
        // Increased timeout to 5 seconds to ensure dashboard loads and initial API calls complete
        setTimeout(() => {
          sessionStorage.removeItem('loginInProgress');
          console.log('[LoginPage] loginInProgress flag cleared after navigation');
        }, 5000); // 5 seconds should be enough for navigation and initial API calls
        
        // Root user always goes to admin panel, regardless of role
        // Role check is case-insensitive (ADMIN vs admin)
        if (data.role?.toLowerCase() === 'admin' || data.username?.toLowerCase() === 'root') {
          navigate('/admin');
        } else {
          navigate('/customer');
        }
      } else {
        console.log('Login response received but not on login page, ignoring');
      }
    } else {
      console.error('Login response missing access_token:', data);
      setError(language === 'tr' 
        ? 'Giriş başarısız oldu. Lütfen tekrar deneyin.'
        : 'Login failed. Please try again.');
    }
  }, [navigate, setToken, language, setLoading]);

  // Check SSO status and attempt auto-login if enabled
  const checkSsoStatusAndAttemptLogin = useCallback(async () => {
    // Don't run if we're not on login page
    if (window.location.pathname !== '/login') {
      console.log('Not on login page, skipping SSO check');
      return;
    }

    // CRITICAL: Check skipAutoSSO flag FIRST, before any async operations
    // Check immediately to catch flag set before component mount
    const skipAutoSSO = sessionStorage.getItem('skipAutoSSO') === 'true';
    if (skipAutoSSO) {
      console.log('skipAutoSSO flag is set, skipping SSO attempt (user may have manually deleted token)');
      setPageLoading(false);
      return;
    }

    // Double-check flag after a small delay (race condition prevention)
    // This catches cases where flag is set between component mount and SSO check
    await new Promise(resolve => setTimeout(resolve, 50)); // 50ms delay
    const skipAutoSSOAfterDelay = sessionStorage.getItem('skipAutoSSO') === 'true';
    if (skipAutoSSOAfterDelay) {
      console.log('skipAutoSSO flag is set (after delay check), skipping SSO attempt');
      setPageLoading(false);
      return;
    }

    try {
      // Check if token exists - if token exists, validate it first
      const storedToken = localStorage.getItem('token');
      const currentToken = storedToken; // Always read from localStorage, not from state
      
      // CRITICAL: Check skipAutoSSO flag BEFORE token validation
      // If flag is set, user manually deleted token, don't validate or use it
      const skipAutoSSOBeforeValidation = sessionStorage.getItem('skipAutoSSO') === 'true';
      if (skipAutoSSOBeforeValidation && currentToken) {
        console.log('skipAutoSSO flag is set and token exists, clearing token and skipping validation');
        localStorage.removeItem('token');
        setToken(null);
        setPageLoading(false);
        return;
      }
      
      if (currentToken) {
        console.log('Token exists, validating token...');
        // Try to validate token by fetching user info
        try {
          const userResponse = await api.get('/auth/me');
          if (userResponse.data) {
            // Token is valid, user is already logged in, redirect to dashboard
            console.log('Token is valid, user already logged in:', userResponse.data.username, 'role:', userResponse.data.role);
            setPageLoading(false);
            // Redirect to appropriate dashboard based on role
            // Root user always goes to admin panel, regardless of role
            // Role check is case-insensitive (ADMIN vs admin)
            if (userResponse.data.role?.toLowerCase() === 'admin' || userResponse.data.username?.toLowerCase() === 'root') {
              navigate('/admin', { replace: true });
            } else {
              navigate('/customer', { replace: true });
            }
            return;
          }
        } catch (err: any) {
          // /auth/me başarısızsa profile endpoint ile ikinci doğrulama dene
          try {
            const profileResponse = await api.get('/profile/me');
            if (profileResponse.data) {
              console.log('Token validated via /profile/me fallback');
              setPageLoading(false);
              const role = String(profileResponse.data.role || profileResponse.data.user_role || '').toLowerCase();
              const username = String(profileResponse.data.username || '').toLowerCase();
              if (role === 'admin' || username === 'root') {
                navigate('/admin', { replace: true });
              } else {
                navigate('/customer', { replace: true });
              }
              return;
            }
          } catch (fallbackErr: any) {
            // Token gerçekten geçersiz olabilir
            const status = fallbackErr.response?.status || fallbackErr.status || err.response?.status || err.status;
            console.log('Token is invalid, clearing and attempting SSO:', status || fallbackErr.message || err.message);
            localStorage.removeItem('token');
            setToken(null);
          }
        }
      }
      
      // Double-check: if token was removed while we were validating, don't proceed
      const finalStoredToken = localStorage.getItem('token');
      if (!finalStoredToken && currentToken) {
        console.log('Token was removed during validation, stopping SSO check');
        setPageLoading(false);
        return;
      }

      // After token validation, check again if token still exists
      // BUT: Only skip SSO if token is VALID (user is actually logged in)
      // If token was cleared during validation (invalid token), proceed with SSO
      const finalToken = localStorage.getItem('token');
      if (finalToken) {
        // Token still exists - check if it's valid by trying to fetch user
        // If this fails, token is invalid and we should proceed with SSO
        try {
          const finalUserResponse = await api.get('/auth/me');
          if (finalUserResponse.data) {
            console.log('Token still exists and is valid, user is logged in');
            setPageLoading(false);
            return;
          }
        } catch (finalErr: any) {
          try {
            const profileResponse = await api.get('/profile/me');
            if (profileResponse.data) {
              console.log('Final token validation via /profile/me fallback succeeded');
              setPageLoading(false);
              return;
            }
          } catch {
            // Token exists but is invalid - clear it and proceed with SSO
            console.log('Token exists but is invalid, clearing and proceeding with SSO');
            localStorage.removeItem('token');
            setToken(null);
          }
        }
      }

      // Final check: if we're not on login page, don't proceed with SSO
      if (window.location.pathname !== '/login') {
        console.log('Not on login page, skipping SSO check');
        setPageLoading(false);
        return;
      }

      console.log('No valid token, fetching SSO status from API...');
      // Use direct timeout parameter - increased timeout for network issues
      // If timeout occurs, we'll continue without SSO (normal for non-authenticated machines)
      let response;
      try {
        response = await api.get<SSOStatusResponse>('/auth/sso/status', {
          timeout: 10000, // 10 second timeout (increased from 5s for network issues)
        });
      } catch (timeoutError: any) {
        // If timeout, assume SSO is not available and continue without it
        console.warn('SSO status check timeout, assuming SSO not available');
        setSsoEnabled(false);
        setPageLoading(false);
        // Don't return here - continue to show login form
        // The outer catch block will handle this
        throw timeoutError; // Re-throw to be caught by outer catch
      }
      
      const isEnabled = response.data.sso_enabled && response.data.gssapi_available;
      setSsoEnabled(isEnabled);
      if (response.data.app_name) {
        setAppName(response.data.app_name);
        // Store app_name in localStorage for use in Dashboard pages
        localStorage.setItem('app_name', response.data.app_name);
      }
      console.log('SSO status response:', response.data);

      const skipAutoSSOFlag = sessionStorage.getItem('skipAutoSSO');
      console.log('SSO Status Check:', {
        sso_enabled: response.data.sso_enabled,
        gssapi_available: response.data.gssapi_available,
        isEnabled,
        sessionStorageFlag: skipAutoSSOFlag,
        skipAutoSSOFlagValue: skipAutoSSOFlag === 'true',
        token: storedToken,
        ssoAttemptedRef: ssoAttemptedRef.current
      });

      // If SSO is enabled and we're not skipping auto SSO, attempt automatic login
      // Also check if we've already attempted SSO in this session
      const currentSkipFlag = sessionStorage.getItem('skipAutoSSO') === 'true';
      const shouldAttemptSSO = isEnabled && !currentSkipFlag && !ssoAttemptedRef.current;
      
      console.log('SSO Attempt Decision:', {
        isEnabled,
        currentSkipFlag,
        ssoAttemptedRef: ssoAttemptedRef.current,
        shouldAttemptSSO
      });
      
      if (shouldAttemptSSO) {
        // CRITICAL: Double-check flag right before SSO attempt (race condition prevention)
        const skipAutoSSOBeforeAttempt = sessionStorage.getItem('skipAutoSSO') === 'true';
        if (skipAutoSSOBeforeAttempt) {
          console.log('skipAutoSSO flag is set right before SSO attempt, aborting');
          setPageLoading(false);
          return;
        }
        
        console.log('Attempting auto SSO login...');
        ssoAttemptedRef.current = true;
        setSsoAttempted(true);
        setLoading(true);
        
        try {
          // Use fetch API for SSO login - it better supports browser's native SPNEGO handshake
          // Browser will automatically handle 401 + WWW-Authenticate: Negotiate and retry with token
          const apiBaseUrl = api.defaults.baseURL || '/api/v1';
          const ssoUrl = `${apiBaseUrl}/auth/sso/login`;
          
          const fetchResponse = await fetch(ssoUrl, {
            method: 'POST',
            credentials: 'include', // Important for SPNEGO
            headers: {
              'Accept': 'application/json',
              'Content-Type': 'application/json',
            },
          });

          // Check if response is successful
          if (fetchResponse.ok) {
            // CRITICAL: Check flag again after SSO response (in case flag was set during request)
            const skipAutoSSOAfterResponse = sessionStorage.getItem('skipAutoSSO') === 'true';
            if (skipAutoSSOAfterResponse) {
              console.log('skipAutoSSO flag is set after SSO response, ignoring successful SSO (user manually deleted token)');
              ssoAttemptedRef.current = false;
              setPageLoading(false);
              return;
            }
            
            const data = await fetchResponse.json();
            
            if (data.success && (data.access_token || data.requires_mfa || data.requires_mfa_setup)) {
              console.log('SSO login successful:', data);
              // DON'T clear skipAutoSSO flag here - user manually deleted token, respect that
              // Only clear if user explicitly clicks login button (in handleSubmit)
              // sessionStorage.removeItem('skipAutoSSO'); // REMOVED - respect user's manual token deletion
              ssoAttemptedRef.current = false; // Reset for next attempt
              setPageLoading(false);
              handleLoginResponse(data);
              return; // SSO successful, no need to show form
            } else {
              console.log('SSO login failed:', data.message || 'No valid response data');
              // SSO failed - show login form, but don't set skip flag yet
              // Allow user to manually try username/password login
              // Reset attempted flag so SSO can be retried if user navigates away and back
              ssoAttemptedRef.current = false;
              setPageLoading(false);
            }
          } else {
            // HTTP error (401, 403, etc.)
            const errorData = await fetchResponse.json().catch(() => ({}));
            console.log('SSO login failed with status:', fetchResponse.status, errorData);
            
            // If 401 or 403, user probably cancelled popup or no valid ticket
            // But don't set skip flag immediately - let user try username/password
            if (fetchResponse.status === 401 || fetchResponse.status === 403) {
              console.log('SSO authentication failed (401/403) - user can try username/password');
              // Don't set skip flag - allow user to manually login with username/password
              // Only set skip flag if user explicitly clicks login button after SSO failed
            }
            // Reset attempted flag so SSO can be retried if user navigates away and back
            ssoAttemptedRef.current = false;
            setPageLoading(false);
          }
        } catch (err: any) {
          // Network error or other exception
          console.error('Auto SSO login failed:', err.message, err);
          // Don't set skip flag on network errors - might be temporary
          // Reset attempted flag so SSO can be retried
          ssoAttemptedRef.current = false;
          setPageLoading(false);
        } finally {
          setLoading(false);
        }
      } else {
        // SSO not enabled, skip flag set, or already attempted
        const currentSkipFlag = sessionStorage.getItem('skipAutoSSO') === 'true';
        console.log('SSO not attempted:', {
          isEnabled,
          currentSkipFlag,
          ssoAttemptedRef: ssoAttemptedRef.current,
          reason: !isEnabled ? 'SSO not enabled' : currentSkipFlag ? 'Skip flag set' : 'Already attempted'
        });
        setPageLoading(false);
      }
    } catch (err: any) {
      console.error('SSO status check failed:', err);
      // Always set pageLoading to false, even on error
      setSsoEnabled(false);
      setPageLoading(false);
      // Log error details for debugging
      if (err.code === 'ECONNABORTED' || err.message?.includes('timeout')) {
        console.warn('SSO status check timed out, continuing without SSO');
      } else if (err.response?.status === 500 || err.response?.status === 503) {
        console.warn('Backend server error, continuing without SSO');
      } else {
        console.warn('SSO status check failed, continuing without SSO:', err.message || err);
      }
    }
  }, [handleLoginResponse, navigate]); // Removed 'token' dependency - token is read from localStorage inside function

  // Check SSO status on mount and attempt auto-login if enabled
  useEffect(() => {
    // Don't run if we're not on login page (e.g., redirected to dashboard)
    if (location.pathname !== '/login') {
      console.log('Not on login page, skipping SSO check');
      return;
    }

    // sessionStorage automatically clears when tab closes, so new browser = no session
    // Only check sessionStorage for skip flag (not localStorage)
    // Reset SSO attempted flag when component mounts or location changes
    ssoAttemptedRef.current = false;
    setSsoAttempted(false);
    // Update skipAutoSSO from sessionStorage (in case it changed)
    setSkipAutoSSO(sessionStorage.getItem('skipAutoSSO') === 'true');
    checkSsoStatusAndAttemptLogin();
  }, [location.pathname, checkSsoStatusAndAttemptLogin]); // Re-run when location changes (e.g., navigate to /login)

  // Countdown timer for rate limiting (updates every second)
  useEffect(() => {
    if (remainingSeconds !== null && remainingSeconds > 0) {
      const timer = setInterval(() => {
        setRemainingSeconds((prev) => {
          if (prev === null || prev <= 1) {
            clearInterval(timer);
            return null;
          }
          return prev - 1;
        });
      }, 1000); // Update every second

      return () => clearInterval(timer);
    }
  }, [remainingSeconds]);

  // Update document.title when appName changes
  useEffect(() => {
    if (appName) {
      document.title = appName;
    }
  }, [appName]);

  // Update error message when remainingSeconds changes
  useEffect(() => {
    if (remainingSeconds !== null && remainingSeconds > 0) {
      const minutes = Math.floor(remainingSeconds / 60);
      const seconds = remainingSeconds % 60;
      
      let timeMessage = '';
      if (language === 'tr') {
        if (minutes > 0 && seconds > 0) {
          timeMessage = `${minutes} dakika ${seconds} saniye`;
        } else if (minutes > 0) {
          timeMessage = `${minutes} dakika`;
        } else {
          timeMessage = `${seconds} saniye`;
        }
      } else {
        if (minutes > 0 && seconds > 0) {
          timeMessage = `${minutes} minute${minutes > 1 ? 's' : ''} ${seconds} second${seconds > 1 ? 's' : ''}`;
        } else if (minutes > 0) {
          timeMessage = `${minutes} minute${minutes > 1 ? 's' : ''}`;
        } else {
          timeMessage = `${seconds} second${seconds > 1 ? 's' : ''}`;
        }
      }
      
      const baseMessage = language === 'tr' 
        ? 'Çok fazla başarısız deneme. Lütfen'
        : 'Too many failed attempts. Please try again in';
      const suffix = language === 'tr' ? 'sonra tekrar deneyin.' : '.';
      setError(`${baseMessage} ${timeMessage} ${suffix}`);
    } else if (remainingSeconds === 0) {
      setError('');
      setRemainingSeconds(null);
    }
  }, [remainingSeconds, language]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setLoading(true);

    // Check if we should skip SSO (e.g., after logout)
    // Only check sessionStorage (localStorage persists across tabs, we don't want that)
    const skipAutoSSOButton = sessionStorage.getItem('skipAutoSSO') === 'true';
    
    // If SSO was already attempted on page load OR skip flag is set, skip SSO and go directly to username/password
    // This prevents double popup (one on page load, one on button click) and respects logout flag
    if (ssoEnabled && !ssoAttempted && !skipAutoSSOButton) {
      // SSO enabled but not attempted yet and not skipping (shouldn't happen, but just in case)
      setSsoAttempted(true);
      try {
        const ssoResponse = await api.post('/auth/sso/login', {}, {
          withCredentials: true,
          headers: {
            'Accept': 'application/json',
          },
        });

        if (ssoResponse.data.success) {
          // Clear skip flag on successful SSO login
          sessionStorage.removeItem('skipAutoSSO');
          handleLoginResponse(ssoResponse.data);
          setLoading(false);
          return; // SSO successful, no need for username/password login
        }
      } catch (err: any) {
        // SSO failed, fall back to username/password login
        console.log('SSO failed, falling back to username/password login');
      }
    }

    // SSO not enabled, already attempted, or SSO failed - proceed with username/password login
    if (!username || !password) {
      if (ssoEnabled && ssoAttempted) {
        setError(language === 'tr' 
          ? 'SSO ile giriş başarısız oldu. Lütfen kullanıcı adı ve şifre ile deneyin.'
          : 'SSO login failed. Please try with username and password.');
      } else {
        setError(t('login.error'));
      }
      setLoading(false);
      return;
    }

    try {
      const formData = new URLSearchParams();
      formData.append('username', username);
      formData.append('password', password);

      const response = await api.post<LoginResponse>('/auth/login', formData, {
        headers: {
          'Content-Type': 'application/x-www-form-urlencoded',
        },
        timeout: 30000, // 30 second timeout for login
      });

      // CRITICAL: Clear skipAutoSSO flag BEFORE calling handleLoginResponse
      // User manually logged in with username/password, so flag should be cleared
      sessionStorage.removeItem('skipAutoSSO');
      console.log('skipAutoSSO flag cleared after manual username/password login');
      
      handleLoginResponse(response.data);
    } catch (err: any) {
      // Handle rate limiting (429 Too Many Requests)
      const status = err.response?.status || err.status;
      const errorDetail = err.response?.data?.detail || err.response?.data?.message || err.message;
      
      if (status === 429) {
        // Extract minutes from error message (e.g., "Lütfen 15 dakika sonra tekrar deneyin." or "try again in 15 minutes")
        const minutesMatch = errorDetail?.match(/(\d+)\s*(?:dakika|minute)/i);
        const extractedMinutes = minutesMatch ? parseInt(minutesMatch[1], 10) : null;
        
        if (extractedMinutes !== null && extractedMinutes > 0) {
          // Convert minutes to seconds for countdown
          setRemainingSeconds(extractedMinutes * 60);
          // Error message will be updated by useEffect based on remainingSeconds
        } else {
          setRemainingSeconds(null);
          setError(errorDetail || (language === 'tr' 
            ? 'Çok fazla başarısız deneme. Lütfen daha sonra tekrar deneyin.'
            : 'Too many failed attempts. Please try again later.'));
        }
      } else {
        setRemainingSeconds(null); // Clear countdown on other errors
        setError(errorDetail || t('login.error'));
      }
    } finally {
      setLoading(false);
    }
  };

  const handleThemeMenuOpen = (event: React.MouseEvent<HTMLElement>) => {
    setThemeMenuAnchor(event.currentTarget);
  };

  const handleThemeMenuClose = () => {
    setThemeMenuAnchor(null);
  };

  const handleThemeChange = (newMode: 'light' | 'dark' | 'system') => {
    setMode(newMode);
    handleThemeMenuClose();
  };

  const getThemeModeLabel = () => {
    switch (mode) {
      case 'light':
        return 'LIGHT';
      case 'dark':
        return 'DARK';
      case 'system':
        return 'SYSTEM';
      default:
        return 'LIGHT';
    }
  };

  const getThemeModeIcon = () => {
    switch (mode) {
      case 'light':
        return <LightModeIcon fontSize="small" />;
      case 'dark':
        return <DarkModeIcon fontSize="small" />;
      case 'system':
        return <SystemModeIcon fontSize="small" />;
      default:
        return <LightModeIcon fontSize="small" />;
    }
  };

  // Show loading while checking SSO status
  if (pageLoading) {
    return (
      <Box sx={{ 
        display: 'flex', 
        flexDirection: 'column',
        alignItems: 'center', 
        justifyContent: 'center', 
        minHeight: '100vh' 
      }}>
        <CircularProgress size={48} />
        <Typography sx={{ mt: 2 }} color="text.secondary">
          {language === 'tr' ? 'Yükleniyor...' : 'Loading...'}
        </Typography>
      </Box>
    );
  }

  const isDark = actualMode === 'dark';
  const bgImage = isDark ? '/assets/kocsistem-dark.png' : '/assets/kocsistem-light.png';
  const fallbackBg = '/assets/background.png';

  return (
    <Box
      sx={{
        position: 'relative',
        minHeight: '100vh',
        overflow: 'hidden',
        backgroundColor: isDark ? '#0a0e1a' : '#e8eef5',
        '&::before': {
          content: '""',
          position: 'fixed',
          top: '-5%',
          left: '-5%',
          width: '110%',
          height: '110%',
          backgroundImage: `url(${bgImage}), url(${fallbackBg})`,
          backgroundSize: 'cover',
          backgroundPosition: 'center',
          backgroundRepeat: 'no-repeat',
          zIndex: 0,
          opacity: isDark ? 0.55 : 0.7,
          filter: 'blur(8px) saturate(1.05)',
          animation: 'backgroundMove 18s ease-out forwards',
          '@keyframes backgroundMove': {
            '0%':   { transform: 'scale(1.04) translate(0, 0)' },
            '100%': { transform: 'scale(1.10) translate(-2%, -1.5%)' },
          },
        },
        '&::after': {
          content: '""',
          position: 'fixed',
          top: 0,
          left: 0,
          width: '100%',
          height: '100%',
          background: isDark
            ? 'linear-gradient(135deg, rgba(8, 14, 28, 0.62) 0%, rgba(8, 14, 28, 0.88) 100%)'
            : 'linear-gradient(135deg, rgba(15, 30, 60, 0.35) 0%, rgba(15, 30, 60, 0.55) 100%)',
          zIndex: 1,
          pointerEvents: 'none',
        },
      }}
    >
      {/* Top left brand logo */}
      <Box
        sx={{
          position: 'absolute',
          top: { xs: 12, md: 16 },
          left: { xs: 12, md: 16 },
          zIndex: 1000,
          display: 'flex',
          alignItems: 'center',
        }}
      >
        <Box
          component="img"
          src="/assets/logo.png"
          alt="Brand"
          onError={(e: any) => { e.currentTarget.style.display = 'none'; }}
          sx={{
            height: { xs: 32, md: 40 },
            width: 'auto',
            objectFit: 'contain',
            display: 'block',
            backgroundColor: 'transparent',
            mixBlendMode: isDark ? 'screen' : 'multiply',
            filter: isDark
              ? 'brightness(1.15) drop-shadow(0 2px 6px rgba(0,0,0,0.5))'
              : 'drop-shadow(0 1px 3px rgba(0,0,0,0.18))',
            userSelect: 'none',
            pointerEvents: 'none',
          }}
        />
      </Box>

      {/* Top right buttons */}
      <Box
        sx={{
          position: 'absolute',
          top: 16,
          right: 16,
          display: 'flex',
          alignItems: 'center',
          gap: 1,
          zIndex: 1000,
          backgroundColor: isDark ? 'rgba(255, 255, 255, 0.1)' : 'rgba(255, 255, 255, 0.08)',
          backdropFilter: 'blur(10px)',
          borderRadius: 2,
          padding: 0.5,
          opacity: isDark ? 1 : 0.75,
        }}
      >
        <LanguageToggleButton />
        <IconButton
          onClick={handleThemeMenuOpen}
          color="inherit"
          size="small"
          sx={{
            display: 'flex',
            alignItems: 'center',
            gap: 0.5,
            px: 1,
            py: 0.5,
            borderRadius: 1,
            '&:hover': {
              backgroundColor: 'rgba(0, 0, 0, 0.04)',
            },
          }}
        >
          <Chip
            label={getThemeModeLabel()}
            size="small"
            icon={getThemeModeIcon()}
            sx={{
              height: 24,
              fontSize: '0.75rem',
              backgroundColor: 'rgba(0, 0, 0, 0.04)',
              '& .MuiChip-icon': {
                color: 'inherit',
              },
            }}
          />
        </IconButton>
        <Menu
          anchorEl={themeMenuAnchor}
          open={Boolean(themeMenuAnchor)}
          onClose={handleThemeMenuClose}
          anchorOrigin={{
            vertical: 'bottom',
            horizontal: 'right',
          }}
          transformOrigin={{
            vertical: 'top',
            horizontal: 'right',
          }}
        >
          <MenuItem
            onClick={() => handleThemeChange('light')}
            selected={mode === 'light'}
          >
            <ListItemIcon>
              <LightModeIcon fontSize="small" />
            </ListItemIcon>
            <ListItemText>Light Mode</ListItemText>
          </MenuItem>
          <MenuItem
            onClick={() => handleThemeChange('dark')}
            selected={mode === 'dark'}
          >
            <ListItemIcon>
              <DarkModeIcon fontSize="small" />
            </ListItemIcon>
            <ListItemText>Dark Mode</ListItemText>
          </MenuItem>
          <MenuItem
            onClick={() => handleThemeChange('system')}
            selected={mode === 'system'}
          >
            <ListItemIcon>
              <SystemModeIcon fontSize="small" />
            </ListItemIcon>
            <ListItemText>System Mode</ListItemText>
          </MenuItem>
        </Menu>
      </Box>

      <Box
        sx={{
          position: 'relative',
          zIndex: 2,
          minHeight: '100vh',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          px: { xs: 2, sm: 4, md: 6 },
          py: { xs: 4, md: 0 },
        }}
      >
        <Box
          sx={{
            display: 'flex',
            flexDirection: { xs: 'column', md: 'row' },
            alignItems: 'center',
            justifyContent: 'center',
            gap: { xs: 4, md: 8 },
            width: '100%',
            maxWidth: 1100,
          }}
        >
          {/* Left brand panel */}
          <Box
            sx={{
              flex: { xs: '0 0 auto', md: '1 1 0' },
              maxWidth: { xs: '100%', md: 480 },
              textAlign: { xs: 'center', md: 'left' },
              color: isDark ? 'rgba(255,255,255,0.95)' : 'rgba(255,255,255,0.95)',
              textShadow: '0 2px 12px rgba(0,0,0,0.45)',
              display: 'flex',
              flexDirection: 'column',
              alignItems: { xs: 'center', md: 'flex-start' },
              gap: 1.5,
            }}
          >
            <Typography
              variant="h3"
              component="h1"
              sx={{
                fontWeight: 700,
                fontSize: { xs: '1.75rem', sm: '2.25rem', md: '2.5rem' },
                lineHeight: 1.1,
                letterSpacing: '-0.02em',
              }}
            >
              {appName.split(' ')[0]}
              <Box component="span" sx={{ fontWeight: 300, opacity: 0.85 }}>
                {appName.includes(' ') ? ` ${appName.split(' ').slice(1).join(' ')}` : ''}
              </Box>
            </Typography>
            {isDesktop && (
              <Typography
                variant="body1"
                sx={{
                  maxWidth: 420,
                  opacity: 0.85,
                  fontSize: '1rem',
                  lineHeight: 1.6,
                  mt: 0.5,
                }}
              >
                {t('login.tagline')}
              </Typography>
            )}
            {isDesktop && (
              <Box
                sx={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 1,
                  mt: 2,
                  opacity: 0.85,
                }}
              >
                <ShieldIcon fontSize="small" />
                <Typography variant="body2" sx={{ fontWeight: 500 }}>
                  {t('login.values')}
                </Typography>
              </Box>
            )}
          </Box>

          {/* Right form panel */}
          <Box
            sx={{
              flex: { xs: '0 0 auto', md: '0 0 420px' },
              width: '100%',
              maxWidth: 420,
            }}
          >
            <Paper
              elevation={0}
              sx={{
                p: { xs: 3, sm: 4 },
                borderRadius: 3,
                backgroundColor: isDark
                  ? 'rgba(20, 26, 42, 0.72)'
                  : 'rgba(255, 255, 255, 0.88)',
                backdropFilter: 'blur(22px)',
                WebkitBackdropFilter: 'blur(22px)',
                border: isDark
                  ? '1px solid rgba(255, 255, 255, 0.08)'
                  : '1px solid rgba(255, 255, 255, 0.6)',
                boxShadow: isDark
                  ? '0 24px 64px rgba(0, 0, 0, 0.55), 0 0 0 1px rgba(255,255,255,0.04) inset'
                  : '0 24px 64px rgba(15, 30, 60, 0.18), 0 0 0 1px rgba(255,255,255,0.4) inset',
              }}
            >
              <Typography
                variant="h5"
                component="h2"
                align="center"
                sx={{
                  fontWeight: 600,
                  letterSpacing: '-0.01em',
                  mb: 0.5,
                  color: isDark ? 'rgba(255,255,255,0.95)' : 'inherit',
                }}
              >
                {appName}
              </Typography>
              <Typography
                variant="body2"
                align="center"
                sx={{
                  mb: 3,
                  fontSize: '0.85rem',
                  color: isDark ? 'rgba(255,255,255,0.65)' : 'text.secondary',
                }}
              >
                {t('login.subtitle')}
              </Typography>

              {error && (
                <Alert severity="error" sx={{ mb: 2 }}>
                  {error}
                </Alert>
              )}

              <form onSubmit={handleSubmit}>
                <TextField
                  fullWidth
                  label={t('login.username')}
                  variant="outlined"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  required
                  autoFocus
                  InputProps={{
                    startAdornment: (
                      <InputAdornment position="start">
                        <PersonIcon fontSize="small" sx={{ opacity: 0.7 }} />
                      </InputAdornment>
                    ),
                  }}
                  sx={{
                    mb: 2,
                    '& .MuiOutlinedInput-root': {
                      height: 48,
                      borderRadius: 2,
                      backgroundColor: isDark
                        ? 'rgba(255,255,255,0.04)'
                        : 'rgba(255,255,255,0.6)',
                      '& fieldset': {
                        borderColor: isDark ? 'rgba(255,255,255,0.12)' : 'rgba(15,30,60,0.12)',
                      },
                      '&:hover fieldset': {
                        borderColor: isDark ? 'rgba(255,255,255,0.25)' : 'rgba(15,30,60,0.25)',
                      },
                      '&.Mui-focused fieldset': {
                        borderWidth: 1.5,
                      },
                    },
                  }}
                />
                <TextField
                  fullWidth
                  label={t('login.password')}
                  type="password"
                  variant="outlined"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  InputProps={{
                    startAdornment: (
                      <InputAdornment position="start">
                        <LockIcon fontSize="small" sx={{ opacity: 0.7 }} />
                      </InputAdornment>
                    ),
                  }}
                  sx={{
                    mb: 3,
                    '& .MuiOutlinedInput-root': {
                      height: 48,
                      borderRadius: 2,
                      backgroundColor: isDark
                        ? 'rgba(255,255,255,0.04)'
                        : 'rgba(255,255,255,0.6)',
                      '& fieldset': {
                        borderColor: isDark ? 'rgba(255,255,255,0.12)' : 'rgba(15,30,60,0.12)',
                      },
                      '&:hover fieldset': {
                        borderColor: isDark ? 'rgba(255,255,255,0.25)' : 'rgba(15,30,60,0.25)',
                      },
                      '&.Mui-focused fieldset': {
                        borderWidth: 1.5,
                      },
                    },
                  }}
                />
                <Button
                  type="submit"
                  fullWidth
                  variant="contained"
                  color="primary"
                  disabled={loading}
                  sx={{
                    height: 48,
                    borderRadius: 2,
                    fontWeight: 600,
                    fontSize: '0.95rem',
                    textTransform: 'none',
                    boxShadow: isDark
                      ? '0 8px 24px rgba(25, 118, 210, 0.45)'
                      : '0 8px 24px rgba(25, 118, 210, 0.30)',
                    '&:hover': {
                      boxShadow: isDark
                        ? '0 10px 28px rgba(25, 118, 210, 0.55)'
                        : '0 10px 28px rgba(25, 118, 210, 0.4)',
                    },
                  }}
                >
                  {loading ? <CircularProgress size={22} sx={{ color: 'inherit' }} /> : t('login.submit')}
                </Button>
              </form>
            </Paper>
          </Box>
        </Box>
      </Box>
    </Box>
  );
};

export default LoginPage;
