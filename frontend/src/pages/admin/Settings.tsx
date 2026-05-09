import React, { useState, useEffect } from 'react';
import { useLocation } from 'react-router-dom';
import {
  Box,
  Typography,
  Paper,
  TextField,
  Button,
  Alert,
  CircularProgress,
  Tabs,
  Tab,
  useTheme,
} from '@mui/material';
import api from '../../services/api';
import { useLanguage } from '../../contexts/LanguageContext';
import { useAuth } from '../../services/auth';
import { isDeveloper, isAdmin } from '../../utils/userUtils';
import BackupSection from './BackupSection';
import ProfileTab from '../../components/ProfileTab';
import KeyManagement from './KeyManagement';
import LicenseTab from './LicenseTab';
import AboutTab from './AboutTab';

const Settings: React.FC = () => {
  const { t } = useLanguage();
  const { user } = useAuth();
  const theme = useTheme();
  const location = useLocation();
  const adminReadOnly = isAdmin(user);
  const [activeTab, setActiveTab] = useState(0);
  
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [passwordError, setPasswordError] = useState('');
  const [passwordSuccess, setPasswordSuccess] = useState('');
  const [passwordLoading, setPasswordLoading] = useState(false);
  
  const [dashboardRefreshMinutes, setDashboardRefreshMinutes] = useState(30);
  const [dashboardRefreshLoading, setDashboardRefreshLoading] = useState(false);
  const [dashboardRefreshSuccess, setDashboardRefreshSuccess] = useState('');
  const [dashboardRefreshError, setDashboardRefreshError] = useState('');
  
  const [vmListRefreshMinutes, setVmListRefreshMinutes] = useState(5);
  const [vmListRefreshLoading, setVmListRefreshLoading] = useState(false);
  const [vmListRefreshSuccess, setVmListRefreshSuccess] = useState('');
  const [vmListRefreshError, setVmListRefreshError] = useState('');
  
  const [isoUploadMaxSizeGB, setIsoUploadMaxSizeGB] = useState(5);
  const [isoUploadLoading, setIsoUploadLoading] = useState(false);
  const [isoUploadSuccess, setIsoUploadSuccess] = useState('');
  const [isoUploadError, setIsoUploadError] = useState('');

  const [purgeGraceDays, setPurgeGraceDays] = useState(7);
  const [purgeGraceLoading, setPurgeGraceLoading] = useState(false);
  const [purgeGraceSuccess, setPurgeGraceSuccess] = useState('');
  const [purgeGraceError, setPurgeGraceError] = useState('');


  useEffect(() => {
    // Settings sayfasına gelirken önceki path'i kaydet
    const stateFrom = (location.state as any)?.from;
    
    if (stateFrom) {
      // State'de from varsa, sessionStorage'a kaydet
      sessionStorage.setItem('previousPath', stateFrom);
    } else {
      // State'de from yoksa, sessionStorage'da zaten kayıtlı olabilir, kontrol et
      const savedPath = sessionStorage.getItem('previousPath');
      if (!savedPath) {
        // Eğer sessionStorage'da da yoksa, referrer'dan almayı dene
        const referrer = document.referrer;
        if (referrer) {
          try {
            const referrerUrl = new URL(referrer);
            const referrerPath = referrerUrl.pathname;
            // Eğer referrer admin panel içindeyse kaydet
            if (referrerPath.startsWith('/admin/') && referrerPath !== '/admin/settings') {
              sessionStorage.setItem('previousPath', referrerPath);
            }
          } catch (e) {
            // URL parse hatası, ignore
          }
        }
      }
    }
    // Load current settings
    loadSettings();
  }, [location]);

  const loadSettings = async () => {
    try {
      // Load dashboard refresh interval
      const dashboardRes = await api.get('/settings/dashboard-refresh-interval');
      if (dashboardRes.data?.interval_minutes) {
        setDashboardRefreshMinutes(dashboardRes.data.interval_minutes);
      }
      
      // Load VM list refresh interval
      const vmListRes = await api.get('/settings/vm-list-refresh-interval');
      if (vmListRes.data?.interval_minutes) {
        setVmListRefreshMinutes(vmListRes.data.interval_minutes);
      }
      
      // Load ISO upload max size
      const isoUploadRes = await api.get('/settings/iso-upload-max-size');
      if (isoUploadRes.data?.max_size_gb) {
        setIsoUploadMaxSizeGB(isoUploadRes.data.max_size_gb);
      }

      const graceRes = await api.get('/settings/local-user-expire-purge-grace-days');
      if (graceRes.data?.grace_days != null) {
        setPurgeGraceDays(graceRes.data.grace_days);
      }
    } catch (error) {
      console.error('Failed to load settings:', error);
      // Use defaults if API fails
    }
  };

  const handlePasswordChange = async () => {
    setPasswordError('');
    setPasswordSuccess('');
    
    if (!newPassword || !confirmPassword) {
      setPasswordError(t('settings.passwordRequired'));
      return;
    }
    
    if (newPassword !== confirmPassword) {
      setPasswordError(t('settings.passwordsDoNotMatch'));
      return;
    }
    
    setPasswordLoading(true);
    try {
      await api.post('/settings/change-root-password', {
        new_password: newPassword,
      });
      setPasswordSuccess(t('settings.passwordChanged'));
      setNewPassword('');
      setConfirmPassword('');
    } catch (error: any) {
      setPasswordError(error.response?.data?.detail || t('settings.passwordChangeFailed'));
    } finally {
      setPasswordLoading(false);
    }
  };

  const handleDashboardRefreshSave = async () => {
    setDashboardRefreshError('');
    setDashboardRefreshSuccess('');
    
    if (dashboardRefreshMinutes < 1) {
      setDashboardRefreshError(t('settings.intervalMinError'));
      return;
    }
    
    setDashboardRefreshLoading(true);
    try {
      const res = await api.post('/settings/dashboard-refresh-interval', {
        interval_minutes: dashboardRefreshMinutes,
      });
      const parts = [t('settings.dashboardRefreshSaved')];
      if (res.data?.beat_restart_recommended) {
        parts.push(t('settings.dashboardBeatRestartHint'));
      }
      setDashboardRefreshSuccess(parts.join(' '));
    } catch (error: any) {
      setDashboardRefreshError(error.response?.data?.detail || t('settings.dashboardRefreshSaveFailed'));
    } finally {
      setDashboardRefreshLoading(false);
    }
  };

  const handleVmListRefreshSave = async () => {
    setVmListRefreshError('');
    setVmListRefreshSuccess('');
    
    if (vmListRefreshMinutes < 1) {
      setVmListRefreshError(t('settings.intervalMinError'));
      return;
    }
    
    setVmListRefreshLoading(true);
    try {
      await api.post('/settings/vm-list-refresh-interval', {
        interval_minutes: vmListRefreshMinutes,
      });
      setVmListRefreshSuccess(t('settings.vmListRefreshSaved'));
    } catch (error: any) {
      setVmListRefreshError(error.response?.data?.detail || t('settings.vmListRefreshSaveFailed'));
    } finally {
      setVmListRefreshLoading(false);
    }
  };

  const handleISOUploadSave = async () => {
    setIsoUploadError('');
    setIsoUploadSuccess('');
    
    if (isoUploadMaxSizeGB < 0.1 || isoUploadMaxSizeGB > 20) {
      setIsoUploadError(t('settings.isoUploadSizeRangeError'));
      return;
    }
    
    setIsoUploadLoading(true);
    try {
      await api.post('/settings/iso-upload-max-size', {
        max_size_gb: isoUploadMaxSizeGB,
      });
      setIsoUploadSuccess(t('settings.isoUploadSizeSaved'));
    } catch (error: any) {
      setIsoUploadError(error.response?.data?.detail || t('settings.isoUploadSizeSaveFailed'));
    } finally {
      setIsoUploadLoading(false);
    }
  };

  const handlePurgeGraceSave = async () => {
    setPurgeGraceError('');
    setPurgeGraceSuccess('');

    if (purgeGraceDays < 1 || purgeGraceDays > 3650) {
      setPurgeGraceError(t('settings.localUserPurgeGraceRangeError'));
      return;
    }

    setPurgeGraceLoading(true);
    try {
      await api.post('/settings/local-user-expire-purge-grace-days', {
        grace_days: purgeGraceDays,
      });
      setPurgeGraceSuccess(t('settings.localUserPurgeGraceSaved'));
    } catch (error: any) {
      setPurgeGraceError(error.response?.data?.detail || t('settings.localUserPurgeGraceSaveFailed'));
    } finally {
      setPurgeGraceLoading(false);
    }
  };


  const handleTabChange = (event: React.SyntheticEvent, newValue: number) => {
    setActiveTab(newValue);
  };

  return (
    <Box>
      <Typography variant="h4" gutterBottom>
        {t('settings.title')}
      </Typography>

      <Box sx={{ borderBottom: 1, borderColor: 'divider', mb: 3 }}>
        <Tabs value={activeTab} onChange={handleTabChange}>
          <Tab label={t('profile.title')} />
          <Tab label={t('settings.generalTab')} />
          <Tab label={t('settings.encryptionKeysTab')} />
          <Tab label={t('settings.licenseTab')} />
          {isDeveloper(user) && (
            <Tab label={t('settings.backupTab')} />
          )}
          <Tab label={t('settings.aboutTab')} />
        </Tabs>
      </Box>

      {activeTab === 0 && (
        <ProfileTab />
      )}

      {activeTab === 1 && (
      <>
      {/* Password Section - Only visible to Developer */}
      {isDeveloper(user) && (
      <Paper
        sx={{
          p: 3,
          mb: 3,
          bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
          border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}`,
        }}
      >
        <Typography variant="h6" gutterBottom>
          {t('settings.changePassword')}
        </Typography>
        
        {passwordError && (
          <Alert severity="error" sx={{ mb: 2 }} onClose={() => setPasswordError('')}>
            {passwordError}
          </Alert>
        )}
        {passwordSuccess && (
          <Alert severity="success" sx={{ mb: 2 }} onClose={() => setPasswordSuccess('')}>
            {passwordSuccess}
          </Alert>
        )}
        
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, maxWidth: 400 }}>
          <TextField
            label={t('settings.newPassword')}
            type="password"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            fullWidth
          />
          <TextField
            label={t('settings.confirmPassword')}
            type="password"
            value={confirmPassword}
            onChange={(e) => setConfirmPassword(e.target.value)}
            fullWidth
          />
          <Button
            variant="contained"
            onClick={handlePasswordChange}
            disabled={passwordLoading}
            sx={{ alignSelf: 'flex-start' }}
          >
            {passwordLoading ? <CircularProgress size={24} /> : t('settings.save')}
          </Button>
        </Box>
      </Paper>
      )}

      {/* Dashboard Refresh Time Section */}
      <Paper
        sx={{
          p: 3,
          mb: 3,
          bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
          border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}`,
        }}
      >
        <Typography variant="h6" gutterBottom>
          {t('settings.dashboardRefresh')}
        </Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          {t('settings.dashboardRefreshDescription')}
        </Typography>
        
        {dashboardRefreshError && (
          <Alert severity="error" sx={{ mb: 2 }} onClose={() => setDashboardRefreshError('')}>
            {dashboardRefreshError}
          </Alert>
        )}
        {dashboardRefreshSuccess && (
          <Alert severity="success" sx={{ mb: 2 }} onClose={() => setDashboardRefreshSuccess('')}>
            {dashboardRefreshSuccess}
          </Alert>
        )}
        
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, maxWidth: 400 }}>
          <TextField
            label={t('settings.dashboardRefreshMinutes')}
            type="number"
            value={dashboardRefreshMinutes}
            onChange={(e) => setDashboardRefreshMinutes(parseInt(e.target.value) || 60)}
            inputProps={{ min: 1 }}
            sx={{ flex: 1 }}
          />
          <Button
            variant="contained"
            onClick={handleDashboardRefreshSave}
            disabled={dashboardRefreshLoading}
          >
            {dashboardRefreshLoading ? <CircularProgress size={24} /> : t('settings.save')}
          </Button>
        </Box>
      </Paper>

      {/* VM List Refresh Time Section */}
      <Paper
        sx={{
          p: 3,
          mb: 3,
          bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
          border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}`,
        }}
      >
        <Typography variant="h6" gutterBottom>
          {t('settings.vmListRefresh')}
        </Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          {t('settings.vmListRefreshDescription')}
        </Typography>
        
        {vmListRefreshError && (
          <Alert severity="error" sx={{ mb: 2 }} onClose={() => setVmListRefreshError('')}>
            {vmListRefreshError}
          </Alert>
        )}
        {vmListRefreshSuccess && (
          <Alert severity="success" sx={{ mb: 2 }} onClose={() => setVmListRefreshSuccess('')}>
            {vmListRefreshSuccess}
          </Alert>
        )}
        
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, maxWidth: 400 }}>
          <TextField
            label={t('settings.vmListRefreshMinutes')}
            type="number"
            value={vmListRefreshMinutes}
            onChange={(e) => setVmListRefreshMinutes(parseInt(e.target.value) || 5)}
            inputProps={{ min: 1 }}
            sx={{ flex: 1 }}
          />
          <Button
            variant="contained"
            onClick={handleVmListRefreshSave}
            disabled={vmListRefreshLoading}
          >
            {vmListRefreshLoading ? <CircularProgress size={24} /> : t('settings.save')}
          </Button>
        </Box>
      </Paper>

      {/* Local user purge grace (expire timer) */}
      <Paper
        sx={{
          p: 3,
          mb: 3,
          bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
          border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}`,
        }}
      >
        <Typography variant="h6" gutterBottom>
          {t('settings.localUserPurgeGrace')}
        </Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          {t('settings.localUserPurgeGraceDescription')}
        </Typography>

        {purgeGraceError && (
          <Alert severity="error" sx={{ mb: 2 }} onClose={() => setPurgeGraceError('')}>
            {purgeGraceError}
          </Alert>
        )}
        {purgeGraceSuccess && (
          <Alert severity="success" sx={{ mb: 2 }} onClose={() => setPurgeGraceSuccess('')}>
            {purgeGraceSuccess}
          </Alert>
        )}

        <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, maxWidth: 400 }}>
          <TextField
            label={t('settings.localUserPurgeGraceDays')}
            type="number"
            value={purgeGraceDays}
            onChange={(e) => setPurgeGraceDays(parseInt(e.target.value, 10) || 7)}
            inputProps={{ min: 1, max: 3650 }}
            sx={{ flex: 1 }}
          />
          <Button
            variant="contained"
            onClick={handlePurgeGraceSave}
            disabled={purgeGraceLoading || adminReadOnly}
          >
            {purgeGraceLoading ? <CircularProgress size={24} /> : t('settings.save')}
          </Button>
        </Box>
      </Paper>

      {/* ISO Upload Max Size Section */}
      <Paper
        sx={{
          p: 3,
          mb: 3,
          bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
          border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}`,
        }}
      >
        <Typography variant="h6" gutterBottom>
          {t('settings.isoUploadMaxSize')}
        </Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          {t('settings.isoUploadMaxSizeDescription')}
        </Typography>
        
        {isoUploadError && (
          <Alert severity="error" sx={{ mb: 2 }} onClose={() => setIsoUploadError('')}>
            {isoUploadError}
          </Alert>
        )}
        {isoUploadSuccess && (
          <Alert severity="success" sx={{ mb: 2 }} onClose={() => setIsoUploadSuccess('')}>
            {isoUploadSuccess}
          </Alert>
        )}
        
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, maxWidth: 400 }}>
          <TextField
            label={t('settings.isoUploadMaxSizeGB')}
            type="number"
            value={isoUploadMaxSizeGB}
            onChange={(e) => setIsoUploadMaxSizeGB(parseFloat(e.target.value) || 5)}
            inputProps={{ min: 0.1, max: 20, step: 0.1 }}
            sx={{ flex: 1 }}
          />
          <Button
            variant="contained"
            onClick={handleISOUploadSave}
            disabled={isoUploadLoading || adminReadOnly}
          >
            {isoUploadLoading ? <CircularProgress size={24} /> : t('settings.save')}
          </Button>
        </Box>
      </Paper>
      </>
      )}

      {activeTab === 2 && (
        <KeyManagement />
      )}

      {activeTab === 3 && (
        <LicenseTab />
      )}

      {activeTab === 4 && isDeveloper(user) && (
        <BackupSection />
      )}

      {((activeTab === 4 && !isDeveloper(user)) || (activeTab === 5 && isDeveloper(user))) && (
        <AboutTab />
      )}
    </Box>
  );
};

export default Settings;

