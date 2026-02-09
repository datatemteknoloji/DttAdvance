import React, { useState, useEffect } from 'react';
import {
  Box,
  Typography,
  Paper,
  CircularProgress,
  Chip,
  useTheme,
  Alert,
  IconButton,
  Tooltip,
} from '@mui/material';
import {
  CheckCircle as CheckCircleIcon,
  Cancel as CancelIcon,
  Info as InfoIcon,
  ContentCopy as ContentCopyIcon,
} from '@mui/icons-material';
import api from '../../services/api';
import { useLanguage } from '../../contexts/LanguageContext';

interface AboutInfo {
  app_name: string;
  app_version: string;
  backend_version: string;
  frontend_version: string;
  build_date: string | null;
  license_status: string;
  license_type: string | null;
  license_expires_at: string | null;
  installation_date: string | null;
  environment: string;
  debug_mode: boolean;
}

const AboutTab: React.FC = () => {
  const { t } = useLanguage();
  const theme = useTheme();
  const [aboutInfo, setAboutInfo] = useState<AboutInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    loadAboutInfo();
  }, []);

  const loadAboutInfo = async () => {
    try {
      setError(null);
      const response = await api.get('/about');
      setAboutInfo(response.data);
    } catch (err: any) {
      console.error('Failed to load about info:', err);
      setError(err.response?.data?.detail || t('about.loadError'));
    } finally {
      setLoading(false);
    }
  };

  const copyToClipboard = (text: string) => {
    navigator.clipboard.writeText(text).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  };

  const formatDate = (dateString: string | null) => {
    if (!dateString) return '-';
    try {
      const date = new Date(dateString);
      return date.toLocaleString();
    } catch {
      return dateString;
    }
  };

  const getLicenseStatusColor = (status: string) => {
    switch (status) {
      case 'active':
        return 'success';
      case 'grace_period':
        return 'warning';
      case 'locked':
        return 'error';
      default:
        return 'default';
    }
  };

  const getLicenseStatusLabel = (status: string) => {
    switch (status) {
      case 'active':
        return t('about.licenseStatusActive');
      case 'grace_period':
        return t('about.licenseStatusGracePeriod');
      case 'locked':
        return t('about.licenseStatusLocked');
      default:
        return t('about.licenseStatusUnknown');
    }
  };

  if (loading) {
    return (
      <Box display="flex" justifyContent="center" alignItems="center" minHeight={200}>
        <CircularProgress />
      </Box>
    );
  }

  if (error) {
    return (
      <Alert severity="error">
        {error}
      </Alert>
    );
  }

  if (!aboutInfo) {
    return null;
  }

  return (
    <Box>
      {/* Application Information */}
      <Paper
        sx={{
          p: 3,
          mb: 3,
          bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
          border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}`,
        }}
      >
        <Typography variant="h6" gutterBottom>
          {t('about.application')}
        </Typography>
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 2 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <Typography variant="body2" color="text.secondary" sx={{ minWidth: 150 }}>
              {t('about.appName')}:
            </Typography>
            <Typography variant="body1">{aboutInfo.app_name}</Typography>
          </Box>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <Typography variant="body2" color="text.secondary" sx={{ minWidth: 150 }}>
              {t('about.version')}:
            </Typography>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
              <Typography variant="body1">{aboutInfo.app_version}</Typography>
              <Tooltip title={copied ? t('about.copied') : t('about.copyVersion')}>
                <IconButton
                  size="small"
                  onClick={() => copyToClipboard(aboutInfo.app_version)}
                >
                  <ContentCopyIcon fontSize="small" />
                </IconButton>
              </Tooltip>
            </Box>
          </Box>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <Typography variant="body2" color="text.secondary" sx={{ minWidth: 150 }}>
              {t('about.backendVersion')}:
            </Typography>
            <Typography variant="body1">{aboutInfo.backend_version}</Typography>
          </Box>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <Typography variant="body2" color="text.secondary" sx={{ minWidth: 150 }}>
              {t('about.frontendVersion')}:
            </Typography>
            <Typography variant="body1">{aboutInfo.frontend_version}</Typography>
          </Box>
          {aboutInfo.build_date && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
              <Typography variant="body2" color="text.secondary" sx={{ minWidth: 150 }}>
                {t('about.buildDate')}:
              </Typography>
              <Typography variant="body1">{formatDate(aboutInfo.build_date)}</Typography>
            </Box>
          )}
        </Box>
      </Paper>

      {/* License Information */}
      <Paper
        sx={{
          p: 3,
          mb: 3,
          bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
          border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}`,
        }}
      >
        <Typography variant="h6" gutterBottom>
          {t('about.license')}
        </Typography>
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 2 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <Typography variant="body2" color="text.secondary" sx={{ minWidth: 150 }}>
              {t('about.licenseStatus')}:
            </Typography>
            <Chip
              label={getLicenseStatusLabel(aboutInfo.license_status)}
              color={getLicenseStatusColor(aboutInfo.license_status) as any}
              variant="filled"
              size="small"
              icon={
                aboutInfo.license_status === 'active' ? (
                  <CheckCircleIcon />
                ) : aboutInfo.license_status === 'locked' ? (
                  <CancelIcon />
                ) : (
                  <InfoIcon />
                )
              }
              sx={{
                fontWeight: 600,
                ...(aboutInfo.license_status === 'active' && {
                  backgroundColor: theme.palette.success.main,
                  color: theme.palette.success.contrastText,
                }),
                ...(aboutInfo.license_status === 'grace_period' && {
                  backgroundColor: theme.palette.warning.main,
                  color: theme.palette.warning.contrastText,
                }),
                ...(aboutInfo.license_status === 'locked' && {
                  backgroundColor: theme.palette.error.main,
                  color: theme.palette.error.contrastText,
                }),
              }}
            />
          </Box>
          {aboutInfo.license_type && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
              <Typography variant="body2" color="text.secondary" sx={{ minWidth: 150 }}>
                {t('about.licenseType')}:
              </Typography>
              <Typography variant="body1">{aboutInfo.license_type}</Typography>
            </Box>
          )}
          {aboutInfo.license_expires_at && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
              <Typography variant="body2" color="text.secondary" sx={{ minWidth: 150 }}>
                {t('about.licenseExpiresAt')}:
              </Typography>
              <Typography variant="body1">{formatDate(aboutInfo.license_expires_at)}</Typography>
            </Box>
          )}
        </Box>
      </Paper>

      {/* System Information */}
      <Paper
        sx={{
          p: 3,
          mb: 3,
          bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
          border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}`,
        }}
      >
        <Typography variant="h6" gutterBottom>
          {t('about.system')}
        </Typography>
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 2 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <Typography variant="body2" color="text.secondary" sx={{ minWidth: 150 }}>
              {t('about.environment')}:
            </Typography>
            <Chip
              label={aboutInfo.environment}
              color={aboutInfo.environment === 'production' ? 'success' : 'warning'}
              variant="filled"
              size="small"
              sx={{
                fontWeight: 600,
                ...(aboutInfo.environment === 'production' && {
                  backgroundColor: theme.palette.success.main,
                  color: theme.palette.success.contrastText,
                }),
                ...(aboutInfo.environment === 'development' && {
                  backgroundColor: theme.palette.warning.main,
                  color: theme.palette.warning.contrastText,
                }),
              }}
            />
          </Box>
          {aboutInfo.installation_date && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
              <Typography variant="body2" color="text.secondary" sx={{ minWidth: 150 }}>
                {t('about.installationDate')}:
              </Typography>
              <Typography variant="body1">{formatDate(aboutInfo.installation_date)}</Typography>
            </Box>
          )}
          {aboutInfo.debug_mode && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
              <Typography variant="body2" color="text.secondary" sx={{ minWidth: 150 }}>
                {t('about.debugMode')}:
              </Typography>
              <Chip label={t('common.enabled')} color="warning" size="small" />
            </Box>
          )}
        </Box>
      </Paper>
    </Box>
  );
};

export default AboutTab;

