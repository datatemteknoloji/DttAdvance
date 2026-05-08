import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  Box,
  Typography,
  Alert,
  CircularProgress,
  IconButton,
  Tooltip,
  Paper,
} from '@mui/material';
import {
  Fullscreen as FullscreenIcon,
  FullscreenExit as FullscreenExitIcon,
  Refresh as RefreshIcon,
} from '@mui/icons-material';
import api from '../../services/api';
import { useLanguage } from '../../contexts/LanguageContext';

async function fetchVmwareDashboardIframeUrl(): Promise<{ ok: true; url: string } | { ok: false; errorMessage: string }> {
  const response = await api.get('/vmperformance/dashboard');

  if (response.data.error_message) {
    return { ok: false, errorMessage: response.data.error_message };
  }

  let iframeUrl = response.data.iframe_url as string;
  try {
    const parsed = new URL(iframeUrl);
    const badPorts = ['3000', '8080', '5173', '4200'];
    if (badPorts.includes(parsed.port)) {
      parsed.port = '';
      iframeUrl = parsed.toString();
    }
  } catch {
    /* ignore */
  }
  const separator = iframeUrl.includes('?') ? '&' : '?';
  const timestampedUrl = `${iframeUrl}${separator}_t=${Date.now()}`;
  return { ok: true, url: timestampedUrl };
}

const VMPerformance: React.FC = () => {
  const { t } = useLanguage();
  const tRef = useRef(t);
  tRef.current = t;

  const [dashboardUrl, setDashboardUrl] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isFullscreen, setIsFullscreen] = useState(false);

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setError(null);

    try {
      const result = await fetchVmwareDashboardIframeUrl();
      if (!result.ok) {
        setError(result.errorMessage);
        setDashboardUrl('');
      } else {
        setDashboardUrl(result.url);
      }
    } catch (err: any) {
      console.error('Dashboard yüklenirken hata:', err);
      setError(
        tRef.current('grafana.dashboardLoadFailed') +
          ': ' +
          (err.response?.data?.detail || err.message || 'Bilinmeyen hata')
      );
    } finally {
      setLoading(false);
    }
  }, []);

  const handleRefreshDashboard = useCallback(async () => {
    setRefreshing(true);
    setError(null);
    try {
      try {
        await api.post('/vmperformance/sync-grafana-dashboard');
      } catch (syncErr: any) {
        if (syncErr.response?.status !== 403) {
          setError(
            tRef.current('vmPerformance.syncGrafanaFailed') +
              ': ' +
              (syncErr.response?.data?.detail || syncErr.message || 'Bilinmeyen hata')
          );
          return;
        }
      }

      const result = await fetchVmwareDashboardIframeUrl();
      if (!result.ok) {
        setError(result.errorMessage);
        setDashboardUrl('');
      } else {
        setDashboardUrl(result.url);
      }
    } catch (err: any) {
      console.error('Dashboard yenilenirken hata:', err);
      setError(
        tRef.current('grafana.dashboardLoadFailed') +
          ': ' +
          (err.response?.data?.detail || err.message || 'Bilinmeyen hata')
      );
    } finally {
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  useEffect(() => {
    const handleFullscreenChange = () => {
      setIsFullscreen(
        !!document.fullscreenElement ||
          !!(document as any).webkitFullscreenElement ||
          !!(document as any).mozFullScreenElement ||
          !!(document as any).msFullscreenElement
      );
    };

    document.addEventListener('fullscreenchange', handleFullscreenChange);
    document.addEventListener('webkitfullscreenchange', handleFullscreenChange);
    document.addEventListener('mozfullscreenchange', handleFullscreenChange);
    document.addEventListener('MSFullscreenChange', handleFullscreenChange);

    return () => {
      document.removeEventListener('fullscreenchange', handleFullscreenChange);
      document.removeEventListener('webkitfullscreenchange', handleFullscreenChange);
      document.removeEventListener('mozfullscreenchange', handleFullscreenChange);
      document.removeEventListener('MSFullscreenChange', handleFullscreenChange);
    };
  }, []);

  const toggleFullscreen = () => {
    const element = document.documentElement;
    if (!isFullscreen) {
      if (element.requestFullscreen) {
        element.requestFullscreen();
      } else if ((element as any).webkitRequestFullscreen) {
        (element as any).webkitRequestFullscreen();
      } else if ((element as any).mozRequestFullScreen) {
        (element as any).mozRequestFullScreen();
      } else if ((element as any).msRequestFullscreen) {
        (element as any).msRequestFullscreen();
      }
    } else {
      if (document.exitFullscreen) {
        document.exitFullscreen();
      } else if ((document as any).webkitExitFullscreen) {
        (document as any).webkitExitFullscreen();
      } else if ((document as any).mozCancelFullScreen) {
        (document as any).mozCancelFullScreen();
      } else if ((document as any).msExitFullscreen) {
        (document as any).msExitFullscreen();
      }
    }
  };

  const refreshDisabled = loading || refreshing;

  return (
    <Box>
      <Paper sx={{ p: 3, mb: 3, overflow: 'hidden' }}>
        <Box
          sx={{
            display: 'flex',
            alignItems: 'flex-start',
            justifyContent: 'space-between',
            gap: 1,
            mb: 1,
            minWidth: 0,
          }}
        >
          <Typography
            variant="h4"
            component="h1"
            sx={{
              flex: 1,
              minWidth: 0,
              pr: 1,
              wordBreak: 'break-word',
            }}
          >
            {t('vmPerformance.title')}
          </Typography>
          <Box
            sx={{
              flexShrink: 0,
              display: 'inline-flex',
              alignItems: 'center',
              alignSelf: 'flex-start',
            }}
          >
            <Tooltip title={t('vmPerformance.refreshDashboard')}>
              <span>
                <IconButton
                  size="small"
                  color="primary"
                  onClick={handleRefreshDashboard}
                  disabled={refreshDisabled}
                  aria-label={t('vmPerformance.refreshDashboard')}
                  sx={{
                    border: 1,
                    borderColor: 'divider',
                    bgcolor: 'background.paper',
                    '&:hover': { bgcolor: 'action.hover' },
                    '&.Mui-disabled': { opacity: 0.6 },
                  }}
                >
                  {refreshing ? (
                    <CircularProgress color="inherit" size={20} />
                  ) : (
                    <RefreshIcon fontSize="small" />
                  )}
                </IconButton>
              </span>
            </Tooltip>
          </Box>
        </Box>
        <Typography variant="body2" color="text.secondary">
          {t('vmPerformance.description')}
        </Typography>
      </Paper>

      {error && (
        <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError(null)}>
          {error}
        </Alert>
      )}

      {loading ? (
        <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '400px' }}>
          <CircularProgress />
        </Box>
      ) : dashboardUrl ? (
        <Box sx={{ position: 'relative' }}>
          <Box sx={{ position: 'absolute', top: 8, right: 8, zIndex: 1000 }}>
            <Tooltip title={isFullscreen ? t('grafana.exitFullscreen') : t('grafana.fullscreen')}>
              <IconButton
                onClick={toggleFullscreen}
                sx={{
                  bgcolor: 'rgba(255, 255, 255, 0.9)',
                  '&:hover': { bgcolor: 'rgba(255, 255, 255, 1)' },
                }}
              >
                {isFullscreen ? <FullscreenExitIcon /> : <FullscreenIcon />}
              </IconButton>
            </Tooltip>
          </Box>
          <iframe
            key={dashboardUrl}
            src={dashboardUrl}
            width="100%"
            height={isFullscreen ? '100vh' : '900px'}
            frameBorder="0"
            title="VMware Performance Dashboard"
            allow="fullscreen"
            style={{
              border: '1px solid #ddd',
              borderRadius: '4px',
              position: isFullscreen ? 'fixed' : 'relative',
              top: isFullscreen ? 0 : 'auto',
              left: isFullscreen ? 0 : 'auto',
              width: isFullscreen ? '100vw' : '100%',
              height: isFullscreen ? '100vh' : '900px',
              zIndex: isFullscreen ? 9999 : 'auto',
            }}
          />
        </Box>
      ) : (
        <Alert severity="info">{t('grafana.dashboardConfigPending')}</Alert>
      )}
    </Box>
  );
};

export default VMPerformance;
