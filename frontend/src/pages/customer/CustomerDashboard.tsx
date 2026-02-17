import React, { useState, useEffect } from 'react';
import { Routes, Route, Navigate, Link, useNavigate, useLocation } from 'react-router-dom';
import {
  Box,
  Drawer,
  List,
  ListItem,
  ListItemIcon,
  ListItemText,
  Toolbar,
  Typography,
  AppBar,
  Button,
  IconButton,
  Tooltip,
  Menu,
  MenuItem,
  Chip,
  Badge,
  Divider,
  Alert,
} from '@mui/material';
import {
  Dashboard as DashboardIcon,
  Computer as VMIcon,
  Speed as PerformanceIcon,
  ExitToApp as LogoutIcon,
  ChevronLeft as ChevronLeftIcon,
  ChevronRight as ChevronRightIcon,
  Notifications as NotificationsIcon,
  Close as CloseIcon,
  DeleteOutline as DeleteIcon,
} from '@mui/icons-material';
import { useAuth } from '../../services/auth';
import { useLanguage } from '../../contexts/LanguageContext';
import { websocketService } from '../../services/websocket';
import api from '../../services/api';
import Dashboard from './Dashboard';
import VMList from './VMList';
import VMMonitoring from './VMMonitoring';
import ProfileDialog from '../../components/ProfileDialog';

// Logo dosyası public/assets klasöründe olmalı
const logoImage = '/assets/datatem-logo.png';

const drawerWidth = 240;
const collapsedDrawerWidth = 64;

const CustomerDashboard: React.FC = () => {
  const { logout, user, isAuthenticated, token } = useAuth();
  const { t, language } = useLanguage();
  const navigate = useNavigate();
  const location = useLocation();
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [profileDialogOpen, setProfileDialogOpen] = useState(false);
  const [appName, setAppName] = useState<string>(() => {
    // Get app_name from localStorage, fallback to default
    return localStorage.getItem('app_name') || 'DttAdvance Enterprise Platform';
  });
  
  // Bildirim geçmişi (localStorage tabanlı)
  const loadHistoryFromStorage = (): Array<{ message: string; severity: 'success' | 'error' | 'info' | 'warning'; timestamp: Date }> => {
    try {
      const stored = localStorage.getItem('snackbarHistory');
      if (stored) {
        const parsed = JSON.parse(stored);
        return parsed.map((item: any) => ({
          ...item,
          timestamp: new Date(item.timestamp)
        }));
      }
    } catch (e) {
      console.error('Failed to load snackbar history from storage:', e);
    }
    return [];
  };

  const [snackbarHistory, setSnackbarHistory] = useState<Array<{ message: string; severity: 'success' | 'error' | 'info' | 'warning'; timestamp: Date }>>(loadHistoryFromStorage());
  const [historyDrawerOpen, setHistoryDrawerOpen] = useState(false);
  const [lastViewedCount, setLastViewedCount] = useState(0);
  
  // History değiştiğinde localStorage'a kaydet
  useEffect(() => {
    try {
      localStorage.setItem('snackbarHistory', JSON.stringify(snackbarHistory));
    } catch (e) {
      console.error('Failed to save snackbar history to storage:', e);
    }
  }, [snackbarHistory]);

  // Authentication kontrolü - defense in depth (ProtectedRoute ile birlikte)
  useEffect(() => {
    // Check both state and localStorage for token with periodic check
    const checkToken = () => {
      const storedToken = localStorage.getItem('token');
      const hasToken = token || storedToken;

      if (!hasToken) {
        navigate('/login', { replace: true });
        return;
      }

      // User yoksa bekle (fetch ediliyor olabilir)
      if (hasToken && !user) {
        // User fetch ediliyor, bekle
        return;
      }

      // Role kontrolü - customer veya admin olmalı
      if (user && user.role?.toLowerCase() !== 'customer' && user.role?.toLowerCase() !== 'admin') {
        navigate('/login', { replace: true });
        return;
      }
    };

    // Check immediately
    checkToken();

    // Check periodically (every 500ms) for same-tab changes
    const interval = setInterval(checkToken, 500);

    // Listen for storage events (cross-tab synchronization)
    const handleStorageChange = (e: StorageEvent) => {
      if (e.key === 'token') {
        checkToken();
      }
    };
    window.addEventListener('storage', handleStorageChange);

    return () => {
      clearInterval(interval);
      window.removeEventListener('storage', handleStorageChange);
    };
  }, [token, user, navigate]);

  // Fetch app_name from backend on mount
  useEffect(() => {
    const fetchAppName = async () => {
      try {
        const response = await api.get('/auth/sso/status');
        if (response.data?.app_name) {
          setAppName(response.data.app_name);
          localStorage.setItem('app_name', response.data.app_name);
        }
      } catch (error) {
        console.error('Failed to fetch app_name:', error);
        // Keep existing app_name from localStorage or default
      }
    };
    fetchAppName();
  }, []); // Run once on mount

  // Update document.title when appName changes
  useEffect(() => {
    if (appName) {
      document.title = `${appName} - Customer Panel`;
    }
  }, [appName]);

  // Customer panel açık olduğu sürece WebSocket bağlantısını canlı tut
  useEffect(() => {
    const token = localStorage.getItem('token');
    if (!token) {
      console.warn('No token found, WebSocket connection skipped (CustomerDashboard)');
      return;
    }

    console.log('[CustomerDashboard] 🔌 Setting up WebSocket connection...');

    websocketService
      .connect(token)
      .then(() => {
        console.log('[CustomerDashboard] ✅ WebSocket connected successfully!');
      })
      .catch((error) => {
        console.error('[CustomerDashboard] ❌ WebSocket connection failed:', error);
      });

    // Session invalidate mesajını dinle
    const handleWebSocketMessage = (message: { type: string; data: any }) => {
      if (message.type === 'session_invalidated') {
        // Check if this notification is for our current session
        const invalidatedSessionId = message.data?.session_id;
        const currentSessionId = user?.session_id;
        
        console.log('[CustomerDashboard] Session invalidated notification received:', {
          invalidatedSessionId,
          currentSessionId,
          user: user ? { id: user.id, username: user.username, session_id: user.session_id } : null
        });
        
        // Only logout if the invalidated session matches our current session
        if (invalidatedSessionId && currentSessionId && invalidatedSessionId === currentSessionId) {
          console.log('[CustomerDashboard] Our session was invalidated, logging out...');
          // Token'ı temizle
          localStorage.removeItem('token');
          // Logout yap ve login sayfasına yönlendir
          logout();
          navigate('/login', { replace: true });
        } else {
          console.log('[CustomerDashboard] Session invalidated notification received, but not for our session. Ignoring.', {
            invalidatedSessionId,
            currentSessionId,
            matches: invalidatedSessionId === currentSessionId
          });
        }
      } else if (message.type === 'mfa_reset') {
        console.log('[CustomerDashboard] MFA reset, logging out...');
        // Token'ı temizle
        localStorage.removeItem('token');
        // Logout yap ve login sayfasına yönlendir
        logout();
        navigate('/login', { replace: true });
      }
    };

    websocketService.addListener(handleWebSocketMessage);

    return () => {
      websocketService.removeListener(handleWebSocketMessage);
      // Customer panel kapandığında tamamen bağlantıyı kesmek isterseniz uncomment edilebilir:
      // console.log('CustomerDashboard: disconnecting WebSocket');
      // websocketService.disconnect();
    };
  }, [logout, navigate]);

  const menuItems = [
    { text: t('menu.dashboard'), icon: <DashboardIcon />, path: '/customer' },
    { text: t('menu.vmList'), icon: <VMIcon />, path: '/customer/vms' },
    { text: t('menu.vmMonitoring'), icon: <PerformanceIcon />, path: '/customer/vm-monitoring' },
  ];

  // Unread count hesapla (toplam bildirim sayısı - son görüntülenen sayı)
  const unreadCount = Math.max(0, snackbarHistory.length - lastViewedCount);
  
  const handleHistoryDrawerOpen = () => {
    setHistoryDrawerOpen(true);
    // Drawer açıldığında son görüntülenen sayıyı güncelle
    setLastViewedCount(snackbarHistory.length);
  };
  
  const handleClearHistory = () => {
    setSnackbarHistory([]);
    setLastViewedCount(0);
  };

  const toggleSidebar = () => {
    setSidebarCollapsed(!sidebarCollapsed);
  };

  const currentDrawerWidth = sidebarCollapsed ? collapsedDrawerWidth : drawerWidth;

  return (
    <Box sx={{ display: 'flex' }}>
      <AppBar 
        position="fixed" 
        sx={{ 
          zIndex: (theme) => theme.zIndex.drawer + 1,
          marginLeft: `${currentDrawerWidth}px`,
          width: `calc(100% - ${currentDrawerWidth}px)`,
          transition: (theme) => theme.transitions.create(['width', 'margin'], {
            easing: theme.transitions.easing.sharp,
            duration: theme.transitions.duration.enteringScreen,
          }),
        }}
      >
        <Toolbar>
          <Typography variant="h6" noWrap component="div" sx={{ flexGrow: 1, display: 'flex', alignItems: 'center', gap: 1 }}>
            {appName} - Customer Panel
            {user && (
              <Chip
                label={user.username}
                onClick={() => setProfileDialogOpen(true)}
                sx={{
                  ml: 1,
                  fontWeight: 700,
                  fontSize: '0.95rem',
                  height: 32,
                  backgroundColor: 'primary.main',
                  color: 'primary.contrastText',
                  cursor: 'pointer',
                  boxShadow: '0 2px 8px rgba(25, 118, 210, 0.4)',
                  border: '2px solid',
                  borderColor: 'primary.dark',
                  '&:hover': {
                    backgroundColor: 'primary.dark',
                    boxShadow: '0 4px 12px rgba(25, 118, 210, 0.6)',
                    transform: 'translateY(-1px)',
                  },
                  transition: 'all 0.2s ease-in-out',
                }}
              />
            )}
          </Typography>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
            <Button color="inherit" onClick={logout} startIcon={<LogoutIcon />}>
              {t('common.logout')}
            </Button>
          </Box>
        </Toolbar>
      </AppBar>
      <Drawer
        variant="permanent"
        sx={{
          width: currentDrawerWidth,
          flexShrink: 0,
          whiteSpace: 'nowrap',
          transition: (theme) => theme.transitions.create('width', {
            easing: theme.transitions.easing.sharp,
            duration: theme.transitions.duration.enteringScreen,
          }),
          '& .MuiDrawer-paper': {
            width: currentDrawerWidth,
            transition: (theme) => theme.transitions.create('width', {
              easing: theme.transitions.easing.sharp,
              duration: theme.transitions.duration.enteringScreen,
            }),
            overflowX: 'hidden',
            boxSizing: 'border-box',
          },
        }}
      >
        <Toolbar
          sx={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: sidebarCollapsed ? 'flex-end' : 'space-between',
            px: [1],
          }}
        >
          {!sidebarCollapsed && (
            <Box
              component="img"
              src={logoImage}
              alt="datatem Logo"
              onError={(e) => {
                // Logo dosyası yoksa görünmez yap
                (e.target as HTMLImageElement).style.display = 'none';
              }}
              sx={{
                height: 40,
                width: 'auto',
                objectFit: 'contain',
                transition: 'opacity 0.2s',
              }}
            />
          )}
          <Tooltip title={sidebarCollapsed ? 'Menüyü Genişlet' : 'Menüyü Daralt'}>
            <IconButton onClick={toggleSidebar}>
              {sidebarCollapsed ? <ChevronRightIcon /> : <ChevronLeftIcon />}
            </IconButton>
          </Tooltip>
        </Toolbar>
        <List>
          {menuItems.map((item) => (
            <Tooltip 
              key={item.text} 
              title={sidebarCollapsed ? item.text : ''} 
              placement="right"
              arrow
            >
              <ListItem
                button
                component={Link}
                to={item.path}
                selected={location.pathname === item.path}
                sx={{
                  minHeight: 48,
                  justifyContent: sidebarCollapsed ? 'center' : 'flex-start',
                  px: 2.5,
                }}
              >
                <ListItemIcon
                  sx={{
                    minWidth: 0,
                    mr: sidebarCollapsed ? 0 : 3,
                    justifyContent: 'center',
                  }}
                >
                  {item.icon}
                </ListItemIcon>
                <ListItemText 
                  primary={item.text} 
                  sx={{ 
                    opacity: sidebarCollapsed ? 0 : 1,
                    transition: 'opacity 0.2s',
                  }} 
                />
              </ListItem>
            </Tooltip>
          ))}
        </List>
        
        {/* Bildirim Butonu */}
        <Box sx={{ mt: 'auto', mb: 1 }}>
          <Tooltip 
            title={sidebarCollapsed ? t('dashboard.notifications') : ''} 
            placement="right"
            arrow
          >
            <ListItem
              button
              onClick={handleHistoryDrawerOpen}
              sx={{
                minHeight: 48,
                justifyContent: sidebarCollapsed ? 'center' : 'flex-start',
                px: 2.5,
              }}
            >
              <ListItemIcon
                sx={{
                  minWidth: 0,
                  mr: sidebarCollapsed ? 0 : 3,
                  justifyContent: 'center',
                }}
              >
                <Badge badgeContent={unreadCount > 0 ? unreadCount : undefined} color="primary">
                  <NotificationsIcon />
                </Badge>
              </ListItemIcon>
              <ListItemText 
                primary={t('dashboard.notifications')} 
                sx={{ 
                  opacity: sidebarCollapsed ? 0 : 1,
                  transition: 'opacity 0.2s',
                }} 
              />
            </ListItem>
          </Tooltip>
        </Box>
      </Drawer>
      
      {/* Bildirim Geçmişi Drawer */}
      <Drawer
        anchor="right"
        open={historyDrawerOpen}
        onClose={() => setHistoryDrawerOpen(false)}
        PaperProps={{
          sx: { 
            width: 400, 
            p: 2,
            display: 'flex',
            flexDirection: 'column'
          }
        }}
      >
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
          <Typography variant="h6">{t('dashboard.notificationHistory')} ({snackbarHistory.length})</Typography>
          <IconButton onClick={() => setHistoryDrawerOpen(false)} size="small">
            <CloseIcon />
          </IconButton>
        </Box>
        <Divider />
        <List sx={{ mt: 1, flex: 1, overflow: 'auto' }}>
          {/* Bildirim Geçmişi */}
          {snackbarHistory.length === 0 ? (
            <ListItem>
              <ListItemText primary={t('dashboard.noNotificationsYet')} secondary={t('dashboard.notificationsWillAppearHere')} />
            </ListItem>
          ) : (
            snackbarHistory.map((item, index) => (
              <React.Fragment key={index}>
                <ListItem>
                  <ListItemText
                    primary={
                      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                        <Alert severity={item.severity} sx={{ width: '100%', py: 0 }}>
                          {item.message}
                        </Alert>
                      </Box>
                    }
                    secondary={new Date(item.timestamp).toLocaleString(language === 'tr' ? 'tr-TR' : 'en-US', {
                      day: '2-digit',
                      month: '2-digit',
                      year: 'numeric',
                      hour: '2-digit',
                      minute: '2-digit',
                      second: '2-digit',
                    })}
                  />
                </ListItem>
                {index < snackbarHistory.length - 1 && <Divider />}
              </React.Fragment>
            ))
          )}
        </List>
        <Divider sx={{ mt: 'auto' }} />
        <Box sx={{ p: 2, display: 'flex', justifyContent: 'center' }}>
          <Tooltip title={snackbarHistory.length > 0 ? t('dashboard.clearAll') : t('dashboard.historyEmpty')}>
            <span>
              <Button
                onClick={handleClearHistory}
                variant="outlined"
                color="error"
                disabled={snackbarHistory.length === 0}
                startIcon={<DeleteIcon />}
                fullWidth
              >
                {t('dashboard.clearAll')}
              </Button>
            </span>
          </Tooltip>
        </Box>
      </Drawer>
      
      <Box 
        component="main" 
        sx={{ 
          flexGrow: 1, 
          p: 3,
          width: `calc(100% - ${currentDrawerWidth}px)`,
          transition: (theme) => theme.transitions.create(['width', 'margin'], {
            easing: theme.transitions.easing.sharp,
            duration: theme.transitions.duration.enteringScreen,
          }),
        }}
      >
        <Toolbar />
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/vms" element={<VMList />} />
          <Route path="/vm-monitoring" element={<VMMonitoring />} />
          <Route path="*" element={<Navigate to="/customer" replace />} />
        </Routes>
      </Box>
      
      <ProfileDialog 
        open={profileDialogOpen} 
        onClose={() => setProfileDialogOpen(false)} 
      />
    </Box>
  );
};

export default CustomerDashboard;

