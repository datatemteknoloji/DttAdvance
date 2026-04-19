import React, { useState, useEffect } from 'react';
import {
  Box,
  Typography,
  Alert,
  CircularProgress,
  IconButton,
  Tooltip,
  Paper,
} from '@mui/material';
import { Fullscreen as FullscreenIcon, FullscreenExit as FullscreenExitIcon } from '@mui/icons-material';
import api from '../../services/api';
import { useLanguage } from '../../contexts/LanguageContext';

const VMPerformance: React.FC = () => {
  const { t } = useLanguage();
  const [dashboardUrl, setDashboardUrl] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [isFullscreen, setIsFullscreen] = useState(false);

  useEffect(() => {
    loadDashboard();
  }, []);

  // Listen for fullscreen changes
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

  const loadDashboard = async () => {
    setLoading(true);
    setError(null);

    try {
      // Backend API'den VMware Grafana URL'ini al
      const response = await api.get('/vmperformance/dashboard');
      
      if (response.data.error_message) {
        setError(response.data.error_message);
        setDashboardUrl('');
      } else {
        // Force iframe reload by adding timestamp to URL
        let iframeUrl = response.data.iframe_url as string;
        // Eski backend / veya proxy: Host 'ip:3000' iken Grafana yanlışlıkla :3000'e yazılmış olabilir.
        // Grafana Nginx üzerinde 443'te; dev portunu URL'den at.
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
        
        setDashboardUrl(timestampedUrl);
      }
    } catch (err: any) {
      console.error('Dashboard yüklenirken hata:', err);
      setError(t('grafana.dashboardLoadFailed') + ': ' + (err.response?.data?.detail || err.message || 'Bilinmeyen hata'));
    } finally {
      setLoading(false);
    }
  };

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

  return (
    <Box>
      <Paper sx={{ p: 3, mb: 3 }}>
        <Typography variant="h4" gutterBottom>
          {t('vmPerformance.title')}
        </Typography>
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
        <Alert severity="info">
          {t('grafana.dashboardConfigPending')}
        </Alert>
      )}
    </Box>
  );
};

export default VMPerformance;

