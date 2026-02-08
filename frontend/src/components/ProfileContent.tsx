import React, { useState, useEffect } from 'react';
import {
  Box,
  Typography,
  TextField,
  Button,
  Paper,
  Chip,
  FormControl,
  FormLabel,
  RadioGroup,
  FormControlLabel,
  Radio,
  Divider,
  CircularProgress,
  Alert,
  Grid,
} from '@mui/material';
import { useNavigate, useLocation } from 'react-router-dom';
import { useLanguage } from '../contexts/LanguageContext';
import { useTheme as useThemeContext } from '../contexts/ThemeContext';
import { useTheme } from '@mui/material/styles';
import api from '../services/api';

interface ProfileData {
  username: string;
  email?: string | null;
  display_name?: string | null;
  user_principal_name?: string | null;
  sam_account_name?: string | null;
  distinguished_name?: string | null;
  role: string;
  is_active: boolean;
  is_ad_user: boolean;
  ad_user_id?: number | null;
  host_targets: string[];
  host_permissions?: {
    can_console: boolean;
    can_power: boolean;
    can_iso: boolean;
  } | null;
  language?: string | null;
  theme_mode?: string | null;
  items_per_page?: number | null;
}

interface ProfileContentProps {
  isDialog?: boolean; // Dialog içinde mi yoksa tab içinde mi kullanılıyor
  onSaveSuccess?: () => void; // Dialog içindeyken save sonrası callback
}

const ProfileContent: React.FC<ProfileContentProps> = ({ isDialog = false, onSaveSuccess }) => {
  const { t, language, setLanguage } = useLanguage();
  const { mode, setMode } = useThemeContext();
  const theme = useTheme();
  const navigate = useNavigate();
  const location = useLocation();
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);
  const [profile, setProfile] = useState<ProfileData | null>(null);
  const [selectedLanguage, setSelectedLanguage] = useState<string>(language);
  const [selectedTheme, setSelectedTheme] = useState<string>(mode);
  const [itemsPerPage, setItemsPerPage] = useState<number>(20);
  const [previousPath, setPreviousPath] = useState<string | null>(null);

  useEffect(() => {
    // Settings sayfasına gelirken önceki path'i kaydet
    if (!isDialog && location.pathname === '/admin/settings') {
      // Önce location.state'den önceki path'i al
      const stateFrom = (location.state as any)?.from;
      // State'de from varsa, hem state'den hem sessionStorage'dan kontrol et
      const savedPath = stateFrom || sessionStorage.getItem('previousPath');
      
      if (savedPath) {
        setPreviousPath(savedPath);
        // State'de from varsa sessionStorage'a da kaydet (Settings sayfasındaki useEffect'ten önce çalışabilir)
        if (stateFrom) {
          sessionStorage.setItem('previousPath', stateFrom);
        }
      } else {
        // Eğer state yoksa, referrer'dan veya default path'ten al
        const referrer = document.referrer;
        if (referrer) {
          try {
            const referrerUrl = new URL(referrer);
            const referrerPath = referrerUrl.pathname;
            // Eğer referrer admin panel içindeyse kaydet
            if (referrerPath.startsWith('/admin/') && referrerPath !== '/admin/settings') {
              setPreviousPath(referrerPath);
              sessionStorage.setItem('previousPath', referrerPath);
            }
          } catch (e) {
            // URL parse hatası, ignore
          }
        }
      }
    }
    loadProfile();
  }, [location, isDialog]);

  const loadProfile = async () => {
    try {
      setLoading(true);
      setError(null);
      const response = await api.get('/profile/me');
      const data = response.data;
      setProfile(data);
      
      // Set preferences from profile or use current context values
      setSelectedLanguage(data.language || language);
      setSelectedTheme(data.theme_mode || mode);
      setItemsPerPage(data.items_per_page || 20);
    } catch (err: any) {
      console.error('Failed to load profile:', err);
      setError(err.response?.data?.detail || t('profile.loadError'));
    } finally {
      setLoading(false);
    }
  };

  const handleSave = async () => {
    try {
      setSaving(true);
      setError(null);
      setSuccess(false);
      
      await api.put('/profile/preferences', {
        language: selectedLanguage,
        theme_mode: selectedTheme,
        items_per_page: itemsPerPage,
      });
      
      // Update contexts
      if (selectedLanguage !== language) {
        setLanguage(selectedLanguage as 'tr' | 'en');
      }
      if (selectedTheme !== mode) {
        setMode(selectedTheme as 'light' | 'dark' | 'system');
      }
      
      setSuccess(true);
      
      // Reload profile to get updated data
      await loadProfile();
      
      // Settings sayfasındaysa ve dialog değilse, önceki sayfaya dön
      if (!isDialog && location.pathname === '/admin/settings') {
        // Başarı mesajını gösterdikten sonra kısa bir delay ile geri dön
        setTimeout(() => {
          // Önce state'den, sonra sessionStorage'dan previousPath'i al
          const savedPath = previousPath || sessionStorage.getItem('previousPath');
          if (savedPath && savedPath !== '/admin/settings') {
            navigate(savedPath);
          } else {
            // Önceki path yoksa, navigate(-1) ile geri dön
            navigate(-1);
          }
        }, 1500); // 1.5 saniye sonra geri dön (kullanıcı başarı mesajını görebilsin)
      } else if (isDialog) {
        // Dialog içindeyse, save sonrası callback'i çağır (dialog kapatma ve navigate ProfileDialog'da handle ediliyor)
        setTimeout(() => {
          if (onSaveSuccess) {
            onSaveSuccess();
          }
        }, 1500); // 1.5 saniye sonra geri dön (kullanıcı başarı mesajını görebilsin)
      } else {
        // Settings sayfasında değilse, sadece success mesajını göster
        setTimeout(() => setSuccess(false), 3000);
      }
    } catch (err: any) {
      console.error('Failed to save preferences:', err);
      setError(err.response?.data?.detail || t('profile.saveError'));
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: 200 }}>
        <CircularProgress />
        <Typography sx={{ ml: 2 }}>{t('profile.loading')}</Typography>
      </Box>
    );
  }

  if (error && !profile) {
    return (
      <Alert severity="error" sx={{ m: 2 }}>
        {error}
      </Alert>
    );
  }

  if (!profile) {
    return null;
  }

  const getRoleLabel = (role: string, username?: string) => {
    // Root user (developer) için özel kontrol
    if (username === 'root') return 'Developer';
    if (role === 'admin') return 'Admin';
    if (role === 'customer') return 'Customer';
    return role;
  };

  return (
    <Box sx={{ p: isDialog ? 0 : 3 }}>
      {error && (
        <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError(null)}>
          {error}
        </Alert>
      )}
      {success && (
        <Alert severity="success" sx={{ mb: 2 }} onClose={() => setSuccess(false)}>
          {t('profile.saveSuccess')}
        </Alert>
      )}

      {/* User Information Section */}
      <Paper
        sx={{
          p: 3,
          mb: 3,
          bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
          border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}`,
        }}
      >
        <Typography variant="h6" gutterBottom>
          {t('profile.userInfo')}
        </Typography>
        <Divider sx={{ mb: 2 }} />
        
        <Grid container spacing={2}>
          <Grid item xs={12} sm={6}>
            <TextField
              fullWidth
              label={t('profile.username')}
              value={profile.username}
              disabled
              variant="outlined"
            />
          </Grid>
          <Grid item xs={12} sm={6}>
            <TextField
              fullWidth
              label={t('profile.role')}
              value={getRoleLabel(profile.role, profile.username)}
              disabled
              variant="outlined"
            />
          </Grid>
          {profile.display_name && (
            <Grid item xs={12} sm={6}>
              <TextField
                fullWidth
                label={t('profile.displayName')}
                value={profile.display_name}
                disabled
                variant="outlined"
              />
            </Grid>
          )}
          {profile.email && (
            <Grid item xs={12} sm={6}>
              <TextField
                fullWidth
                label={t('profile.email')}
                value={profile.email}
                disabled
                variant="outlined"
              />
            </Grid>
          )}
          {profile.user_principal_name && (
            <Grid item xs={12} sm={6}>
              <TextField
                fullWidth
                label={t('profile.userPrincipalName')}
                value={profile.user_principal_name}
                disabled
                variant="outlined"
              />
            </Grid>
          )}
          {profile.sam_account_name && (
            <Grid item xs={12} sm={6}>
              <TextField
                fullWidth
                label={t('profile.samAccountName')}
                value={profile.sam_account_name}
                disabled
                variant="outlined"
              />
            </Grid>
          )}
          {profile.distinguished_name && (
            <Grid item xs={12}>
              <TextField
                fullWidth
                label={t('profile.distinguishedName')}
                value={profile.distinguished_name}
                disabled
                variant="outlined"
              />
            </Grid>
          )}
          <Grid item xs={12} sm={6}>
            <Box>
              <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
                {t('profile.accountStatus')}
              </Typography>
              <Chip
                label={profile.is_active ? t('profile.active') : t('profile.inactive')}
                color={profile.is_active ? 'success' : 'default'}
                sx={{
                  ...(profile.is_active ? {
                    backgroundColor: theme.palette.mode === 'dark' ? theme.palette.success.dark : theme.palette.success.main,
                    color: theme.palette.mode === 'dark' ? theme.palette.success.light : theme.palette.success.contrastText,
                    fontWeight: 600,
                  } : {
                    backgroundColor: theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300],
                    color: theme.palette.mode === 'dark' ? theme.palette.grey[200] : theme.palette.grey[800],
                    fontWeight: 600,
                  }),
                }}
              />
            </Box>
          </Grid>
        </Grid>
      </Paper>

      {/* Host Targets Section */}
      {profile.is_ad_user && (
        <Paper
          sx={{
            p: 3,
            mb: 3,
            bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
            border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}`,
          }}
        >
          <Typography variant="h6" gutterBottom>
            {t('profile.hostTargets')}
          </Typography>
          <Divider sx={{ mb: 2 }} />
          {profile.host_targets && profile.host_targets.length > 0 ? (
            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}>
              {profile.host_targets.map((target) => (
                <Chip key={target} label={target} color="primary" variant="outlined" />
              ))}
            </Box>
          ) : (
            <Typography color="text.secondary">{t('profile.noHostTargets')}</Typography>
          )}
        </Paper>
      )}

      {/* Host Permissions Section */}
      {profile.is_ad_user && profile.host_permissions && (
        <Paper
          sx={{
            p: 3,
            mb: 3,
            bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
            border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}`,
          }}
        >
          <Typography variant="h6" gutterBottom>
            {t('profile.hostPermissions')}
          </Typography>
          <Divider sx={{ mb: 2 }} />
          <Grid container spacing={2}>
            <Grid item xs={12} sm={4}>
              <Chip
                label={`${t('profile.consolePermission')}: ${profile.host_permissions.can_console ? '✓' : '✗'}`}
                color={profile.host_permissions.can_console ? 'success' : 'default'}
                variant="outlined"
              />
            </Grid>
            <Grid item xs={12} sm={4}>
              <Chip
                label={`${t('profile.powerPermission')}: ${profile.host_permissions.can_power ? '✓' : '✗'}`}
                color={profile.host_permissions.can_power ? 'success' : 'default'}
                variant="outlined"
              />
            </Grid>
            <Grid item xs={12} sm={4}>
              <Chip
                label={`${t('profile.isoPermission')}: ${profile.host_permissions.can_iso ? '✓' : '✗'}`}
                color={profile.host_permissions.can_iso ? 'success' : 'default'}
                variant="outlined"
              />
            </Grid>
          </Grid>
        </Paper>
      )}

      {/* Preferences Section */}
      <Paper
        sx={{
          p: 3,
          bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
          border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}`,
        }}
      >
        <Typography variant="h6" gutterBottom>
          {t('profile.preferences')}
        </Typography>
        <Divider sx={{ mb: 2 }} />
        
        <Grid container spacing={3}>
          <Grid item xs={12} md={6}>
            <FormControl component="fieldset">
              <FormLabel component="legend">{t('profile.language')}</FormLabel>
              <RadioGroup
                row
                value={selectedLanguage}
                onChange={(e) => setSelectedLanguage(e.target.value)}
              >
                <FormControlLabel value="tr" control={<Radio />} label={t('profile.languageTurkish')} />
                <FormControlLabel value="en" control={<Radio />} label={t('profile.languageEnglish')} />
              </RadioGroup>
            </FormControl>
          </Grid>
          
          <Grid item xs={12} md={6}>
            <FormControl component="fieldset">
              <FormLabel component="legend">{t('profile.theme')}</FormLabel>
              <RadioGroup
                row
                value={selectedTheme}
                onChange={(e) => setSelectedTheme(e.target.value)}
              >
                <FormControlLabel value="light" control={<Radio />} label={t('profile.themeLight')} />
                <FormControlLabel value="dark" control={<Radio />} label={t('profile.themeDark')} />
                <FormControlLabel value="system" control={<Radio />} label={t('profile.themeSystem')} />
              </RadioGroup>
            </FormControl>
          </Grid>
          
          <Grid item xs={12} md={6}>
            <TextField
              fullWidth
              type="number"
              label={t('profile.itemsPerPage')}
              value={itemsPerPage}
              onChange={(e) => {
                const value = parseInt(e.target.value);
                if (!isNaN(value) && value >= 1 && value <= 1000) {
                  setItemsPerPage(value);
                }
              }}
              inputProps={{ min: 1, max: 1000 }}
              helperText={t('profile.itemsPerPageHelper')}
              variant="outlined"
            />
          </Grid>
        </Grid>

        <Box sx={{ mt: 3, display: 'flex', justifyContent: 'flex-end' }}>
          <Button
            variant="contained"
            onClick={handleSave}
            disabled={saving}
            startIcon={saving ? <CircularProgress size={20} /> : null}
          >
            {saving ? t('common.loading') : t('profile.save')}
          </Button>
        </Box>
      </Paper>
    </Box>
  );
};

export default ProfileContent;

