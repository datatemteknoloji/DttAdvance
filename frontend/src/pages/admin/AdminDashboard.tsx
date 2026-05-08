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
  LinearProgress,
} from '@mui/material';
import {
  Dashboard as DashboardIcon,
  Storage as VCenterIcon,
  Computer as VMIcon,
  Speed as PerformanceIcon,
  Description as LogsIcon,
  ExitToApp as LogoutIcon,
  Security as IAMIcon,
  VpnKey as SecuritySettingsIcon,
  ChevronLeft as ChevronLeftIcon,
  ChevronRight as ChevronRightIcon,
  Settings as SettingsIcon,
  Notifications as NotificationsIcon,
  Close as CloseIcon,
  DeleteOutline as DeleteIcon,
  CloudUpload as UploadIcon,
  Cancel as CancelIcon,
  Build as BuildIcon,
} from '@mui/icons-material';
import { useAuth } from '../../services/auth';
import { useLanguage } from '../../contexts/LanguageContext';
import { isDeveloper } from '../../utils/userUtils';
import { useConnectionStatus } from '../../hooks/useConnectionStatus';
import { connectionStatusService } from '../../services/connectionStatusService';
import { useUploadProgress } from '../../contexts/UploadProgressContext';
import { useBackupImport } from '../../contexts/BackupImportContext';
import { useSnapshotProgress } from '../../contexts/SnapshotProgressContext';
import { websocketService } from '../../services/websocket';
import api from '../../services/api';
import Dashboard from './Dashboard';
import VCenterManagement from './VCenterManagement';
import VMList from './VMList';
import VMPerformance from './VMPerformance';
import VMMonitoring from './VMMonitoring';
import AuditLogs from './AuditLogs';
import IAMModule from './IAMModule';
import Settings from './Settings';
import SecuritySettings from './SecuritySettings';
import DevTools from './DevTools';
import LicenseRequired from './LicenseRequired';
import ProfileDialog from '../../components/ProfileDialog';
import HelpMenu from '../../components/HelpMenu';
import { requiresLicenseRecovery } from '../../utils/licenseRecovery';
import { TOKEN_STALE_CHECK_MS, SNACKBAR_HISTORY_SYNC_MS } from '../../config/appTimers';

const ADMIN_PURGE_DIGEST_CHECK_KEY = 'adminPurgeDigestChecked';

// Logo dosyası public/assets klasöründe olmalı
const logoImage = '/assets/logo.png';

const drawerWidth = 184;
const collapsedDrawerWidth = 64;

const AdminLicenseGate: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user } = useAuth();
  const location = useLocation();
  if (!user) return <>{children}</>;
  const rec = requiresLicenseRecovery((user as { license_status?: string }).license_status);
  if (rec && !location.pathname.includes('/license-required')) {
    return <Navigate to="/admin/license-required" replace />;
  }
  if (!rec && location.pathname.includes('/license-required')) {
    return <Navigate to="/admin" replace />;
  }
  return <>{children}</>;
};

const AdminDashboard: React.FC = () => {
  const { logout, user, isAuthenticated, token } = useAuth();
  const { t, language } = useLanguage();
  const navigate = useNavigate();
  const location = useLocation();
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [profileDialogOpen, setProfileDialogOpen] = useState(false);
  const [appName, setAppName] = useState<string>(() => {
    // Get app_name from localStorage, fallback to default
    return localStorage.getItem('app_name') || 'dttAdvance platform';
  });
  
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

      // Role kontrolü - admin değilse login sayfasına yönlendir
      // Root user her zaman admin yetkisine sahiptir
      if (user && user.role?.toLowerCase() !== 'admin' && user.username?.toLowerCase() !== 'root') {
        navigate('/login', { replace: true });
        return;
      }
    };

    checkToken();

    const onFocus = () => checkToken();
    window.addEventListener('focus', onFocus);

    const interval = setInterval(checkToken, TOKEN_STALE_CHECK_MS);

    const handleStorageChange = (e: StorageEvent) => {
      if (e.key === 'token') {
        checkToken();
      }
    };
    window.addEventListener('storage', handleStorageChange);

    return () => {
      clearInterval(interval);
      window.removeEventListener('focus', onFocus);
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

  // Update document.title when appName or user changes
  useEffect(() => {
    if (appName && user) {
      const panelType = isDeveloper(user) ? 'Developer' : 'Admin Panel';
      document.title = `${appName} - ${panelType}`;
    } else if (appName) {
      document.title = appName;
    }
  }, [appName, user]);
  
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
  
  // Bildirim geçmişini dinle ve güncelle
  useEffect(() => {
    // localStorage'dan güncel history'yi oku
    const checkHistory = () => {
      const history = loadHistoryFromStorage();
      setSnackbarHistory(history);
    };
    
    // Sayfa yüklendiğinde kontrol et
    checkHistory();
    
    // localStorage değişikliklerini dinle (diğer sayfalardan güncellemeler için)
    const handleStorageChange = (e: StorageEvent) => {
      if (e.key === 'snackbarHistory') {
        checkHistory();
      }
    };
    
    window.addEventListener('storage', handleStorageChange);

    const interval = setInterval(checkHistory, SNACKBAR_HISTORY_SYNC_MS);

    return () => {
      window.removeEventListener('storage', handleStorageChange);
      clearInterval(interval);
    };
  }, []);

  useEffect(() => {
    if (!user || !token) return;
    const today = new Date().toISOString().slice(0, 10);
    try {
      if (localStorage.getItem(ADMIN_PURGE_DIGEST_CHECK_KEY) === today) return;
    } catch {
      return;
    }

    let cancelled = false;
    (async () => {
      try {
        const res = await api.get('/iam/local-users/pending-purge-soon', { params: { hours: 24 } });
        if (cancelled) return;
        try {
          localStorage.setItem(ADMIN_PURGE_DIGEST_CHECK_KEY, today);
        } catch {
          /* ignore */
        }
        const list = res.data?.users ?? [];
        if (list.length === 0) return;
        const names = list.map((u: { username: string }) => u.username).join(', ');
        const message = t('dashboard.pendingLocalUserPurge', { count: list.length, names });
        setSnackbarHistory((prev) => [
          { message, severity: 'warning' as const, timestamp: new Date() },
          ...prev,
        ]);
      } catch (e) {
        console.error('pending purge digest:', e);
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [user, token, t]);
  
  // Connection status hook - health check 1 dakikada bir
  const { disconnectedCount } = useConnectionStatus();
  
  // Upload progress context
  const { activeUploads, uploadProgresses, updateProgress, removeUpload } = useUploadProgress();
  
  // Backup import context
  const { activeImports, importProgresses } = useBackupImport();
  
  // Snapshot progress context
  const { activeSnapshots, snapshotProgresses, updateProgress: updateSnapshotProgress, removeSnapshot } = useSnapshotProgress();

  // Connection status değişikliklerini dinle ve snackbar göster
  useEffect(() => {
    let previousCount = disconnectedCount;
    
    const unsubscribe = connectionStatusService.addChangeListener((currentCount, prevCount) => {
      if (currentCount > prevCount) {
        // Bağlantı koptu
        const message = currentCount === 1 
          ? t('dashboard.vcenterDisconnected')
          : t('dashboard.vcentersDisconnected', { count: currentCount });
        // Snackbar history'ye ekle (localStorage'a kaydedilecek)
        const newHistory = [
          ...snackbarHistory,
          {
            message,
            severity: 'warning' as const,
            timestamp: new Date(),
          }
        ];
        setSnackbarHistory(newHistory);
      } else if (currentCount < prevCount && currentCount === 0) {
        // Tüm bağlantılar geri geldi
        const message = t('dashboard.connectionRestored');
        const newHistory = [
          ...snackbarHistory,
          {
            message,
            severity: 'success' as const,
            timestamp: new Date(),
          }
        ];
        setSnackbarHistory(newHistory);
      }
      previousCount = currentCount;
    });

    return unsubscribe;
  }, [disconnectedCount, snackbarHistory, t]);

  // Upload progress polling
  useEffect(() => {
    if (activeUploads.size === 0) return;

    // Upload durumlarını takip et (notification'ı sadece bir kez göstermek için)
    const uploadStatuses = new Map<string, string>();

    const interval = setInterval(async () => {
      for (const [uploadId] of activeUploads.entries()) {
        try {
          const response = await api.get(`/vms/upload-iso/${uploadId}/progress`);
          const progress = response.data;
          const previousStatus = uploadStatuses.get(uploadId);
          uploadStatuses.set(uploadId, progress.status);
          updateProgress(uploadId, progress);
          
          // Status değişikliğini kontrol et (sadece ilk kez tamamlandığında notification göster)
          if (previousStatus !== progress.status) {
            if (progress.status === 'completed') {
              // Upload tamamlandı - notification ekle
              const uploadInfo = uploadProgresses.get(uploadId);
              const vmName = uploadInfo?.vmName || 'VM';
              const message = t('vmList.isoUploadSuccess');
              setSnackbarHistory((prev) => [
                { message, severity: 'success' as const, timestamp: new Date() },
                ...prev
              ]);
            } else if (progress.status === 'error') {
              // Upload hatası - notification ekle
              const uploadInfo = uploadProgresses.get(uploadId);
              const vmName = uploadInfo?.vmName || 'VM';
              const errorMessage = progress.message || t('common.error');
              const message = `${t('vmList.isoUploadError')}: ${errorMessage}`;
              setSnackbarHistory((prev) => [
                { message, severity: 'error' as const, timestamp: new Date() },
                ...prev
              ]);
            } else if (progress.status === 'cancelled') {
              // Upload iptal edildi - notification ekle
              const message = t('vmList.isoUploadCancelled');
              setSnackbarHistory((prev) => [
                { message, severity: 'error' as const, timestamp: new Date() },
                ...prev
              ]);
            }
          }
          
          // Tamamlanan veya hata alan upload'ları 3 saniye sonra kaldır
          if (progress.status === 'completed' || progress.status === 'error' || progress.status === 'cancelled') {
            setTimeout(() => {
              removeUpload(uploadId);
              uploadStatuses.delete(uploadId);
            }, 3000);
          }
        } catch (error) {
          console.error(`Upload progress kontrolü hatası (${uploadId}):`, error);
        }
      }
    }, 1000); // Her saniye kontrol et

    return () => {
      clearInterval(interval);
      uploadStatuses.clear();
    };
  }, [activeUploads, updateProgress, removeUpload, uploadProgresses, t]);

  // Snapshot progress polling
  useEffect(() => {
    if (activeSnapshots.size === 0) return;

    // Snapshot durumlarını takip et (notification'ı sadece bir kez göstermek için)
    const snapshotStatuses = new Map<string, string>();

    const interval = setInterval(async () => {
      for (const [taskId] of activeSnapshots.entries()) {
        try {
          const response = await api.get(`/vms/snapshot/status/${taskId}`);
          const progress = response.data;
          const previousStatus = snapshotStatuses.get(taskId);
          snapshotStatuses.set(taskId, progress.status);
          updateSnapshotProgress(taskId, progress);
          
          // Status değişikliğini kontrol et (sadece ilk kez tamamlandığında notification göster)
          if (previousStatus !== progress.status) {
            if (progress.status === 'completed') {
              // Snapshot tamamlandı - notification ekle
              const snapshotInfo = activeSnapshots.get(taskId);
              const snapshotName = snapshotInfo?.snapshotName || 'Snapshot';
              const message = t('vmList.snapshotCreated', { name: snapshotName });
              setSnackbarHistory((prev) => [
                { message, severity: 'success' as const, timestamp: new Date() },
                ...prev
              ]);
            } else if (progress.status === 'error') {
              // Snapshot hatası - notification ekle
              const snapshotInfo = activeSnapshots.get(taskId);
              const snapshotName = snapshotInfo?.snapshotName || 'Snapshot';
              const errorMessage = progress.message || t('common.error');
              const message = `${t('vmList.snapshotCreateFailed')}: ${errorMessage}`;
              setSnackbarHistory((prev) => [
                { message, severity: 'error' as const, timestamp: new Date() },
                ...prev
              ]);
            } else if (progress.status === 'cancelled') {
              // Snapshot iptal edildi - notification ekle
              const message = t('vmList.snapshotCancelled');
              setSnackbarHistory((prev) => [
                { message, severity: 'error' as const, timestamp: new Date() },
                ...prev
              ]);
            }
          }
          
          // Tamamlanan veya hata alan snapshot'ları 3 saniye sonra kaldır
          if (progress.status === 'completed' || progress.status === 'error' || progress.status === 'cancelled') {
            setTimeout(() => {
              removeSnapshot(taskId);
              snapshotStatuses.delete(taskId);
            }, 3000);
          }
        } catch (error) {
          console.error(`Snapshot progress kontrolü hatası (${taskId}):`, error);
        }
      }
    }, 1000); // Her saniye kontrol et

    return () => {
      clearInterval(interval);
      snapshotStatuses.clear();
    };
  }, [activeSnapshots, updateSnapshotProgress, removeSnapshot, t]);

  // WebSocket bağlantısı ve session invalidate dinleme
  useEffect(() => {
    const token = localStorage.getItem('token');
    if (!token) {
      return;
    }

    // WebSocket bağlantısını aç
    websocketService
      .connect(token)
      .then(() => {
        console.log('[AdminDashboard] ✅ WebSocket connected');
      })
      .catch((error) => {
        console.error('[AdminDashboard] ❌ WebSocket connection failed:', error);
      });

    // Session invalidate mesajını dinle
    const handleWebSocketMessage = (message: { type: string; data: any }) => {
      if (message.type === 'session_invalidated') {
        // Check if this notification is for our current session
        const invalidatedSessionId = message.data?.session_id;
        const currentSessionId = user?.session_id;
        
        console.log('[AdminDashboard] Session invalidated notification received:', {
          invalidatedSessionId,
          currentSessionId,
          user: user ? { id: user.id, username: user.username, session_id: user.session_id } : null
        });
        
        // Only logout if the invalidated session matches our current session
        if (invalidatedSessionId && currentSessionId && invalidatedSessionId === currentSessionId) {
          console.log('[AdminDashboard] Our session was invalidated, logging out...');
          // Token'ı temizle
          localStorage.removeItem('token');
          // Logout yap ve login sayfasına yönlendir
          logout();
          navigate('/login', { replace: true });
        } else {
          console.log('[AdminDashboard] Session invalidated notification received, but not for our session. Ignoring.', {
            invalidatedSessionId,
            currentSessionId,
            matches: invalidatedSessionId === currentSessionId
          });
        }
      } else if (message.type === 'mfa_reset') {
        console.log('[AdminDashboard] MFA reset, logging out...');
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
    };
  }, [logout, navigate, language, setSnackbarHistory]);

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

  const menuItems = React.useMemo(() => {
    const base: { text: string; icon: React.ReactNode; path: string }[] = [
      { text: t('menu.dashboard'), icon: <DashboardIcon />, path: '/admin' },
      { text: t('menu.vcenterManagement'), icon: <VCenterIcon />, path: '/admin/vcenters' },
      { text: t('menu.vmList'), icon: <VMIcon />, path: '/admin/vms' },
      { text: t('menu.vmPerformance'), icon: <PerformanceIcon />, path: '/admin/vm-performance' },
      { text: t('menu.vmMonitoring'), icon: <PerformanceIcon />, path: '/admin/vm-monitoring' },
      { text: t('menu.iamModule'), icon: <IAMIcon />, path: '/admin/iam' },
      { text: t('menu.security'), icon: <SecuritySettingsIcon />, path: '/admin/security' },
      { text: t('menu.auditLogs'), icon: <LogsIcon />, path: '/admin/logs' },
    ];
    if (isDeveloper(user)) {
      base.push({ text: t('menu.devTools'), icon: <BuildIcon />, path: '/admin/dev-tools' });
    }
    return base;
  }, [t, user]);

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
            {appName} - {isDeveloper(user) ? 'Developer' : 'Admin Panel'}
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
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            {/* vCenter Connection Status Notification Badge */}
            {disconnectedCount > 0 && (
              <IconButton
                color="inherit"
                onClick={() => {
                  // Navigate to VCenter Management or show notification drawer
                  navigate('/admin/vcenters');
                }}
                sx={{ position: 'relative' }}
              >
                <Badge badgeContent={disconnectedCount} color="error">
                  <NotificationsIcon />
                </Badge>
              </IconButton>
            )}
            <HelpMenu collapsed={true} isCustomer={false} />
            <IconButton
              color="inherit"
              onClick={() => {
                // Mevcut path'i state olarak gönder
                navigate('/admin/settings', { state: { from: location.pathname } });
              }}
            >
              <SettingsIcon />
            </IconButton>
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
            display: 'flex',
            flexDirection: 'column',
          },
        }}
      >
        <Toolbar
          sx={(theme) => ({
            minHeight: 64,
            display: 'flex',
            alignItems: 'center',
            justifyContent: sidebarCollapsed ? 'center' : 'space-between',
            px: 1.5,
            gap: 1,
            borderBottom: `1px solid ${theme.palette.divider}`,
          })}
        >
          {!sidebarCollapsed && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, minWidth: 0 }}>
              <Box
                component="img"
                src={logoImage}
                alt="Logo"
                onError={(e) => {
                  (e.target as HTMLImageElement).style.display = 'none';
                }}
                sx={(theme) => ({
                  height: 26,
                  maxWidth: 110,
                  width: 'auto',
                  objectFit: 'contain',
                  display: 'block',
                  backgroundColor: 'transparent',
                  mixBlendMode: theme.palette.mode === 'dark' ? 'screen' : 'multiply',
                  filter: theme.palette.mode === 'dark'
                    ? 'brightness(1.1) drop-shadow(0 1px 2px rgba(0,0,0,0.4))'
                    : 'drop-shadow(0 1px 2px rgba(0,0,0,0.12))',
                  userSelect: 'none',
                  transition: 'opacity 0.2s',
                })}
              />
              <Typography
                variant="caption"
                noWrap
                sx={{ fontWeight: 600, letterSpacing: '0.02em', fontSize: '0.78rem' }}
              >
                dttAdvance
              </Typography>
            </Box>
          )}
          <Tooltip title={sidebarCollapsed ? 'Menüyü Genişlet' : 'Menüyü Daralt'}>
            <IconButton onClick={toggleSidebar} size="small">
              {sidebarCollapsed ? <ChevronRightIcon /> : <ChevronLeftIcon />}
            </IconButton>
          </Tooltip>
        </Toolbar>
        <List sx={{ flex: 1, overflow: 'auto' }}>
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
                    mr: sidebarCollapsed ? 0 : 2,
                    justifyContent: 'center',
                  }}
                >
                  {item.icon}
                </ListItemIcon>
                <ListItemText
                  primary={item.text}
                  primaryTypographyProps={{ fontSize: '0.8125rem' }}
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
                  mr: sidebarCollapsed ? 0 : 2,
                  justifyContent: 'center',
                }}
              >
                <Badge badgeContent={unreadCount > 0 ? unreadCount : undefined} color="primary">
                  <NotificationsIcon />
                </Badge>
              </ListItemIcon>
              <ListItemText
                primary={t('dashboard.notifications')}
                primaryTypographyProps={{ fontSize: '0.8125rem' }}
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
          {/* Aktif Import Progress'ler */}
          {activeImports.size > 0 && (
            <>
              <Box sx={{ mb: 2 }}>
                <Typography variant="subtitle2" sx={{ mb: 1, fontWeight: 'bold', px: 2 }}>
                  {t('dashboard.activeImports') || 'Active Imports'} ({activeImports.size})
                </Typography>
                {Array.from(activeImports.entries()).map(([importId, importInfo]) => {
                  const progress = importProgresses.get(importId) || {
                    status: 'importing' as const,
                    progress: 10,
                    message: 'Starting...',
                  };

                  return (
                    <Box
                      key={importId}
                      sx={{
                        mb: 1.5,
                        mx: 2,
                        p: 1.5,
                        border: '1px solid',
                        borderColor: 'divider',
                        borderRadius: 1,
                        backgroundColor: 'background.paper',
                      }}
                    >
                      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 1 }}>
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                          <VCenterIcon fontSize="small" color="primary" />
                          <Typography variant="body2" fontWeight="medium">
                            {importInfo.dbName}
                          </Typography>
                        </Box>
                      </Box>
                      {progress.status === 'importing' && (
                        <>
                          <LinearProgress
                            variant="determinate"
                            value={progress.progress}
                            sx={{ mb: 0.5, height: 6, borderRadius: 3 }}
                          />
                          <Typography variant="caption" color="text.secondary">
                            {progress.progress}% - {progress.message}
                          </Typography>
                        </>
                      )}
                      {progress.status === 'completed' && (
                        <Box>
                          <Chip label={t('dashboard.importCompleted') || 'Import Completed'} color="success" size="small" sx={{ mb: 0.5 }} />
                          <Typography variant="caption" color="text.secondary" display="block">
                            {progress.message}
                            {progress.errorCount && progress.errorCount > 0 && ` (${progress.errorCount} errors)`}
                          </Typography>
                        </Box>
                      )}
                      {progress.status === 'error' && (
                        <Chip label={progress.message || (t('dashboard.importError') || 'Import Error')} color="error" size="small" />
                      )}
                    </Box>
                  );
                })}
              </Box>
              {(activeUploads.size > 0 || activeSnapshots.size > 0 || snackbarHistory.length > 0) && <Divider sx={{ my: 2 }} />}
            </>
          )}
          
          {/* Aktif Snapshot Progress'ler */}
          {activeSnapshots.size > 0 && (
            <>
              <Box sx={{ mb: 2 }}>
                <Typography variant="subtitle2" sx={{ mb: 1, fontWeight: 'bold', px: 2 }}>
                  {t('dashboard.activeSnapshots') || 'Active Snapshots'} ({activeSnapshots.size})
                </Typography>
                {Array.from(activeSnapshots.entries()).map(([taskId, snapshotInfo]) => {
                  const progress = snapshotProgresses.get(taskId) || {
                    status: 'starting' as const,
                    progress: 0,
                    message: 'Starting...',
                  };

                  return (
                    <Box
                      key={taskId}
                      sx={{
                        mb: 1.5,
                        mx: 2,
                        p: 1.5,
                        border: '1px solid',
                        borderColor: 'divider',
                        borderRadius: 1,
                        backgroundColor: 'background.paper',
                      }}
                    >
                      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 1 }}>
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                          <VMIcon fontSize="small" color="primary" />
                          <Typography variant="body2" fontWeight="medium">
                            {snapshotInfo.vmName} - {snapshotInfo.snapshotName}
                          </Typography>
                        </Box>
                        {(progress.status === 'starting' || progress.status === 'connecting' || progress.status === 'creating' || progress.status === 'running') && (
                          <IconButton
                            size="small"
                            onClick={async () => {
                              try {
                                await api.post(`/vms/snapshot/${taskId}/cancel`);
                                // Snapshot iptal edildi, context'ten kaldır
                                removeSnapshot(taskId);
                                const message = t('vmList.snapshotCancelled');
                                setSnackbarHistory((prev) => [
                                  { message, severity: 'info' as const, timestamp: new Date() },
                                  ...prev
                                ]);
                              } catch (error: any) {
                                console.error('Snapshot iptal hatası:', error);
                                const errorMessage = error.response?.data?.detail || t('common.error');
                                setSnackbarHistory((prev) => [
                                  { message: `${t('vmList.snapshotCancelled')}: ${errorMessage}`, severity: 'error' as const, timestamp: new Date() },
                                  ...prev
                                ]);
                              }
                            }}
                          >
                            <CancelIcon fontSize="small" />
                          </IconButton>
                        )}
                      </Box>
                      {(progress.status === 'starting' || progress.status === 'connecting' || progress.status === 'creating' || progress.status === 'running') && (
                        <>
                          <LinearProgress
                            variant="determinate"
                            value={progress.progress}
                            sx={{ mb: 0.5, height: 6, borderRadius: 3 }}
                          />
                          <Typography variant="caption" color="text.secondary">
                            {progress.progress}% - {progress.message}
                          </Typography>
                        </>
                      )}
                      {progress.status === 'completed' && (
                        <Box>
                          <Chip label={t('dashboard.snapshotCompleted') || 'Snapshot Completed'} color="success" size="small" sx={{ mb: 0.5 }} />
                          <Typography variant="caption" color="text.secondary" display="block">
                            {progress.message}
                          </Typography>
                        </Box>
                      )}
                      {progress.status === 'error' && (
                        <Chip label={progress.message || (t('dashboard.snapshotError') || 'Snapshot Error')} color="error" size="small" />
                      )}
                      {progress.status === 'cancelled' && (
                        <Chip label={t('dashboard.snapshotCancelled') || 'Snapshot Cancelled'} color="error" size="small" />
                      )}
                    </Box>
                  );
                })}
              </Box>
              {(activeUploads.size > 0 || snackbarHistory.length > 0) && <Divider sx={{ my: 2 }} />}
            </>
          )}
          
          {/* Aktif Upload Progress'ler */}
          {activeUploads.size > 0 && (
            <>
              <Box sx={{ mb: 2 }}>
                <Typography variant="subtitle2" sx={{ mb: 1, fontWeight: 'bold', px: 2 }}>
                  {t('dashboard.activeUploads')} ({activeUploads.size})
                </Typography>
                {Array.from(activeUploads.entries()).map(([uploadId, uploadInfo]) => {
                  const progress = uploadProgresses.get(uploadId) || {
                    status: 'uploading' as const,
                    progress: 0,
                    message: 'Başlatılıyor...',
                  };

                  return (
                    <Box
                      key={uploadId}
                      sx={{
                        mb: 1.5,
                        mx: 2,
                        p: 1.5,
                        border: '1px solid',
                        borderColor: 'divider',
                        borderRadius: 1,
                        backgroundColor: 'background.paper',
                      }}
                    >
                      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 1 }}>
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                          <UploadIcon fontSize="small" color="primary" />
                          <Typography variant="body2" fontWeight="medium">
                            {uploadInfo.vmName}
                          </Typography>
                        </Box>
                        {progress.status === 'uploading' && (
                          <IconButton
                            size="small"
                            onClick={async () => {
                              try {
                                await api.post(`/vms/upload-iso/${uploadId}/cancel`);
                              } catch (error) {
                                console.error('Upload iptal hatası:', error);
                              }
                            }}
                          >
                            <CancelIcon fontSize="small" />
                          </IconButton>
                        )}
                      </Box>
                      {progress.status === 'uploading' && (
                        <>
                          <LinearProgress
                            variant="determinate"
                            value={progress.progress}
                            sx={{ mb: 0.5, height: 6, borderRadius: 3 }}
                          />
                          <Typography variant="caption" color="text.secondary">
                            {progress.progress}% - {progress.message}
                          </Typography>
                        </>
                      )}
                      {progress.status === 'completed' && (
                        <Chip label={t('dashboard.uploadCompleted')} color="success" size="small" />
                      )}
                      {progress.status === 'error' && (
                        <Chip label={progress.message || t('dashboard.uploadError')} color="error" size="small" />
                      )}
                      {progress.status === 'cancelled' && (
                        <Chip label={t('dashboard.uploadCancelled')} color="default" size="small" />
                      )}
                    </Box>
                  );
                })}
              </Box>
              {snackbarHistory.length > 0 && <Divider sx={{ my: 2 }} />}
            </>
          )}
          
          {/* Bildirim Geçmişi */}
          {snackbarHistory.length === 0 && activeUploads.size === 0 && activeImports.size === 0 && activeSnapshots.size === 0 ? (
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
          p: 2,
          width: `calc(100% - ${currentDrawerWidth}px)`,
          transition: (theme) => theme.transitions.create(['width', 'margin'], {
            easing: theme.transitions.easing.sharp,
            duration: theme.transitions.duration.enteringScreen,
          }),
        }}
      >
        <Toolbar />
        <AdminLicenseGate>
          <Routes>
            <Route path="/license-required" element={<LicenseRequired />} />
            <Route path="/" element={<Dashboard />} />
            <Route path="/vcenters" element={<VCenterManagement />} />
            <Route path="/vms" element={<VMList />} />
            <Route path="/vm-performance" element={<VMPerformance />} />
            <Route path="/vm-monitoring" element={<VMMonitoring />} />
            <Route path="/logs" element={<AuditLogs />} />
            <Route path="/iam" element={<IAMModule />} />
            <Route path="/security" element={<SecuritySettings />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/dev-tools" element={<DevTools />} />
            <Route path="*" element={<Navigate to="/admin" replace />} />
          </Routes>
        </AdminLicenseGate>
      </Box>
      
      <ProfileDialog 
        open={profileDialogOpen} 
        onClose={() => setProfileDialogOpen(false)} 
      />
    </Box>
  );
};

export default AdminDashboard;

