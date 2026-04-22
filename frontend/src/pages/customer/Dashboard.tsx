import React, { useEffect, useState, useCallback } from 'react';
import { 
  Grid, 
  Paper, 
  Typography, 
  Box,
  LinearProgress,
  Button,
  CircularProgress,
  List,
  ListItem,
  ListItemText,
  Divider,
} from '@mui/material';
import { Refresh as RefreshIcon } from '@mui/icons-material';
import api from '../../services/api';
import { websocketService } from '../../services/websocket';
import { useLanguage } from '../../contexts/LanguageContext';
import { devLog } from '../../utils/devLog';


interface Announcement {
  id: number;
  title: string;
  content: string;
  is_active: boolean;
  created_at: string;
  updated_at?: string;
  created_by?: string;
}

const Dashboard: React.FC = () => {
  const { t } = useLanguage();
  const [stats, setStats] = useState({
    vms: 0,
    poweredOn: 0,
    poweredOff: 0,
    suspended: 0,
  });
  const [announcements, setAnnouncements] = useState<Announcement[]>([]);
  const [loadingAnnouncements, setLoadingAnnouncements] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  const fetchStats = useCallback(async () => {
      try {
        const res = await api.get('/vcenters/dashboard-stats');
        const data = res.data || {};
        setStats({
          vms: data.total_vms || 0,
          poweredOn: data.powered_on_vms || 0,
          poweredOff: data.powered_off_vms || 0,
          suspended: data.suspended_vms || 0,
        });
      devLog('[Customer Dashboard] stats refreshed');
      } catch (error) {
      console.error('[Customer Dashboard] stats fetch failed:', error);
      }
  }, []);

  const fetchAnnouncements = useCallback(async () => {
    setLoadingAnnouncements(true);
    try {
      const res = await api.get('/announcements?active_only=true');
      setAnnouncements(res.data || []);
    } catch (error) {
      console.error('[Customer Dashboard] announcements fetch failed:', error);
      setAnnouncements([]);
    } finally {
      setLoadingAnnouncements(false);
    }
  }, []);


  const handleDashboardRefresh = useCallback(async () => {
    setRefreshing(true);
    try {
      await Promise.all([
        fetchStats(),
        fetchAnnouncements(),
      ]);
    } finally {
      setRefreshing(false);
    }
  }, [
    fetchStats,
    fetchAnnouncements,
  ]);

  useEffect(() => {
    fetchStats();
    fetchAnnouncements();
  }, [fetchStats, fetchAnnouncements]);

  useEffect(() => {
    const statsInterval = window.setInterval(() => {
      fetchStats();
    }, 60000);
    const annInterval = window.setInterval(() => {
      fetchAnnouncements();
    }, 120000);
    return () => {
      window.clearInterval(statsInterval);
      window.clearInterval(annInterval);
    };
  }, [fetchStats, fetchAnnouncements]);

  // WebSocket ile host target değişikliklerini ve duyuruları dinle
  useEffect(() => {
    devLog('[Customer Dashboard] setting up websocket listener');

    const handleWebSocketMessage = (message: { type: string; data: any }) => {
      devLog('[Customer Dashboard] websocket message', message.type);
      if (message.type === 'host_targets_updated' || message.type === 'role_updated') {
        // Host target veya rol değişikliği oldu, istatistikleri yenile
        devLog('[Customer Dashboard] host targets/role updated, refreshing stats');
        fetchStats();
        fetchAnnouncements();
      } else if (message.type === 'announcement_created' || message.type === 'announcement_updated' || message.type === 'announcement_deleted') {
        // Duyuru değişikliği oldu, anında güncelle
        devLog('[Customer Dashboard] announcement changed, refreshing');
        fetchAnnouncements();
      }
    };

    websocketService.addListener(handleWebSocketMessage);

    return () => {
      devLog('[Customer Dashboard] cleaning websocket listener');
      websocketService.removeListener(handleWebSocketMessage);
    };
  }, [fetchStats, fetchAnnouncements]);

  const StatCard: React.FC<{ title: string; value: number }> = ({ title, value }) => (
    <Paper sx={{ p: 3, textAlign: 'center' }}>
      <Typography variant="h4" component="div">
        {value}
      </Typography>
      <Typography variant="body2" color="text.secondary">
        {title}
      </Typography>
    </Paper>
  );


  return (
    <Box>
      <Typography variant="h4" gutterBottom>
        Dashboard
      </Typography>
      <Box sx={{ display: 'flex', justifyContent: 'flex-end', mt: 1, mb: 1 }}>
        <Button
          variant="contained"
          startIcon={refreshing ? <CircularProgress size={16} /> : <RefreshIcon />}
          onClick={handleDashboardRefresh}
          disabled={refreshing}
        >
          {refreshing ? t('common.refreshing') : t('common.refresh')}
        </Button>
      </Box>
      <Grid container spacing={3} sx={{ mt: 2 }}>
        <Grid item xs={12} sm={6} md={3}>
          <StatCard title={t('dashboard.authorizedVMs')} value={stats.vms} />
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <StatCard title={t('dashboard.powerOnCount')} value={stats.poweredOn} />
      </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <StatCard title={t('dashboard.powerOffCount')} value={stats.poweredOff} />
            </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <StatCard title={t('dashboard.suspendCount')} value={stats.suspended} />
            </Grid>
          </Grid>

      {/* Duyurular Paneli */}
      <Box sx={{ mt: 3 }}>
        <Typography variant="h6" sx={{ mb: 2 }}>
          {t('dashboard.announcements')}
        </Typography>
        {loadingAnnouncements ? (
          <Paper sx={{ p: 2 }}><LinearProgress /></Paper>
        ) : announcements.length === 0 ? (
          <Paper sx={{ p: 2 }}>{t('dashboard.noAnnouncements')}</Paper>
        ) : (
          <Paper sx={{ p: 2 }}>
            <List>
              {announcements.map((announcement) => (
                <React.Fragment key={announcement.id}>
                  <ListItem>
                    <ListItemText
                      primary={announcement.title}
                      primaryTypographyProps={{ variant: 'subtitle1', sx: { fontWeight: 'bold' } }}
                      secondary={
                        <>
                          <Box component="span" sx={{ display: 'block', mt: 1, whiteSpace: 'pre-wrap' }}>
                            {announcement.content}
                          </Box>
                          <Box component="span" sx={{ display: 'block', mt: 1, fontSize: '0.75rem', color: 'text.secondary' }}>
                            {new Date(announcement.created_at).toLocaleString('tr-TR')}
                        </Box>
                        </>
                      }
                      secondaryTypographyProps={{ component: 'div' }}
                    />
                  </ListItem>
                  {announcement.id !== announcements[announcements.length - 1].id && <Divider />}
                </React.Fragment>
              ))}
            </List>
                  </Paper>
        )}
      </Box>

    </Box>
  );
};

export default Dashboard;










