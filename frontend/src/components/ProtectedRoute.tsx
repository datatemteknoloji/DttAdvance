import React, { useEffect, useState } from 'react';
import { Navigate } from 'react-router-dom';
import { useAuth } from '../services/auth';
import { CircularProgress, Box } from '@mui/material';

interface ProtectedRouteProps {
  children: React.ReactNode;
  requiredRole?: 'admin' | 'customer';
}

const ProtectedRoute: React.FC<ProtectedRouteProps> = ({ children, requiredRole }) => {
  const { isAuthenticated, user, token } = useAuth();

  // Check both state and localStorage for token (defense in depth)
  // Use state for reactivity, but also check localStorage directly
  const [storedToken, setStoredToken] = React.useState<string | null>(
    localStorage.getItem('token')
  );

  // Check if login is in progress (prevents redirect during login)
  const [loginInProgress, setLoginInProgress] = React.useState<boolean>(
    sessionStorage.getItem('loginInProgress') === 'true'
  );

  // Listen for localStorage changes (token removed/updated)
  useEffect(() => {
    const checkToken = () => {
      const currentToken = localStorage.getItem('token');
      if (currentToken !== storedToken) {
        setStoredToken(currentToken);
      }
      
      // Check loginInProgress flag (sessionStorage doesn't trigger storage events, so check directly)
      const loginInProgressFlag = sessionStorage.getItem('loginInProgress') === 'true';
      if (loginInProgressFlag !== loginInProgress) {
        setLoginInProgress(loginInProgressFlag);
      }
    };

    // Check immediately
    checkToken();

    // Check periodically (every 500ms) for same-tab changes
    const interval = setInterval(checkToken, 500);

    // Listen for storage events (cross-tab synchronization) - only for localStorage (token)
    // Note: sessionStorage doesn't trigger storage events, so we check it directly in checkToken
    const handleStorageChange = (e: StorageEvent) => {
      if (e.key === 'token') {
        setStoredToken(e.newValue);
      }
    };
    window.addEventListener('storage', handleStorageChange);

    return () => {
      clearInterval(interval);
      window.removeEventListener('storage', handleStorageChange);
    };
  }, [storedToken, loginInProgress]);

  const hasToken = token || storedToken;
  // If login is in progress, consider user authenticated (token is being set)
  const actuallyAuthenticated = loginInProgress || (hasToken && (isAuthenticated || storedToken !== null));

  // Token varsa ama user yoksa, user bilgisini fetch et (loading state)
  useEffect(() => {
    // Auth context zaten fetch ediyor, burada sadece kontrol ediyoruz
  }, [token, user]);

  // Token yoksa (neither in state nor localStorage) veya isAuthenticated false ise login sayfasına yönlendir
  if (!hasToken || !actuallyAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  // Role kontrolü gerekliyse
  if (requiredRole) {
    if (!user) {
      // User henüz yüklenmedi, loading göster
      return (
        <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '100vh' }}>
          <CircularProgress />
        </Box>
      );
    }

    const userRole = user.role?.toLowerCase();
    const isRootUser = user.username?.toLowerCase() === 'root';
    // Admin her zaman erişebilir, root user da admin yetkisine sahiptir
    // Customer sadece customer route'larına erişebilir
    if (requiredRole === 'admin' && userRole !== 'admin' && !isRootUser) {
      // Admin route'una customer erişmeye çalışıyor
      return <Navigate to="/login" replace />;
    }
    if (requiredRole === 'customer' && userRole !== 'customer' && userRole !== 'admin') {
      // Customer route'una yetkisiz kullanıcı erişmeye çalışıyor
      return <Navigate to="/login" replace />;
    }
  }

  return <>{children}</>;
};

export default ProtectedRoute;

