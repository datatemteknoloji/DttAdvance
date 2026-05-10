import React, { useEffect, useState, useCallback, useRef, useMemo } from 'react';
import { 
  Grid, 
  Paper, 
  Typography, 
  Box, 
  Alert, 
  Button, 
  CircularProgress,
  List, 
  ListItem, 
  ListItemText, 
  Chip,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  TextField,
  Checkbox,
  FormControlLabel,
  IconButton,
  Divider,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TableSortLabel,
  LinearProgress,
  Accordion,
  AccordionSummary,
  AccordionDetails,
} from '@mui/material';
import { useTheme } from '@mui/material/styles';
import { 
  Warning as WarningIcon,
  CheckCircle as CheckCircleIcon,
  Error as ErrorIcon,
  Refresh as RefreshIcon,
  Add as AddIcon,
  Edit as EditIcon,
  Delete as DeleteIcon,
  ExpandMore as ExpandMoreIcon,
} from '@mui/icons-material';
import { ResponsiveContainer, Legend, Tooltip, BarChart, Bar, XAxis, YAxis, CartesianGrid } from 'recharts';
import api from '../../services/api';
import { useLanguage } from '../../contexts/LanguageContext';
import { websocketService } from '../../services/websocket';
import AnnouncementDialogContent from '../../components/AnnouncementDialogContent';
import StatCard from '../../components/StatCard';
import { useConnectionStatus } from '../../hooks/useConnectionStatus';

interface Problem {
  id: number;
  problem_type: string;
  vm_id: number | null;
  severity: string;
  status: string;
  description: string | null;
  metadata: any;
  created_at: string;
}

interface VCenterSummary {
  id: number;
  environment_name: string;
  hostname: string;
  summary: {
    cpu?: { total_ghz: number; used_ghz: number; free_ghz: number };
    memory?: { total_gb: number; used_gb: number; free_gb: number };
    storage?: { total_tb: number; used_tb: number; free_tb: number };
    vms?: { total: number; powered_on: number; powered_off: number; suspended: number };
    hosts?: {
      total: number;
      connected: number;
      disconnected: number;
      maintenance: number;
      powered_on?: number;
      powered_off?: number;
      standby?: number;
      items?: Array<{ name: string; power_state?: string }>;
    };
  };
}

type VCenterVmSummary = NonNullable<VCenterSummary['summary']['vms']>;

const EMPTY_VM_SUMMARY: VCenterVmSummary = {
  total: 0,
  powered_on: 0,
  powered_off: 0,
  suspended: 0,
};

interface TopTalker {
  vm_id: string;
  vm_name: string;
  vcenter_id: number;
  vcenter_name: string;
  cpu_usage_mhz: number;
  cpu_allocated_mhz: number;
  cpu_percent: number;
  memory_usage_mb: number;
  memory_allocated_mb: number;
  memory_percent: number;
  disk_usage_gb: number;
  disk_allocated_gb: number;
  disk_percent: number;
  network_received_mbps: number;
  network_transmitted_mbps: number;
  total_score: number;
}

interface ConnectionStatus {
  vcenter_id: number;
  vcenter_name: string;
  hostname: string;
  connected: boolean;
  status: string;
  version?: string;
}

interface CriticalAlarm {
  alarm_name: string;
  description: string;
  severity: string;
  entity_name: string;
  entity_type: string;
  entity_id?: string;
  time?: string;
  acknowledged: boolean;
  vcenter_id: number;
  vcenter_name: string;
}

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
  const theme = useTheme();
  const isDarkMode = theme.palette.mode === 'dark';
  const [stats, setStats] = useState({
    vms: 0,
    vcenters: 0,
    poweredOnVMs: 0,
    poweredOffVMs: 0,
  });
  const [vmPowerStateByVcenter, setVmPowerStateByVcenter] = useState<{
    poweredOn: { [vcenterName: string]: number };
    poweredOff: { [vcenterName: string]: number };
  }>({
    poweredOn: {},
    poweredOff: {},
  });
  const [vmCountByVcenter, setVmCountByVcenter] = useState<{ [vcenterName: string]: number }>({});
  const [problems, setProblems] = useState<Problem[]>([]);
  const [loadingProblems, setLoadingProblems] = useState(false);
  const [vcSummaries, setVcSummaries] = useState<VCenterSummary[]>([]);
  const [loadingVcs, setLoadingVcs] = useState(false);
  const [topTalkers, setTopTalkers] = useState<TopTalker[]>([]);
  const [loadingTalkers, setLoadingTalkers] = useState(false);
  const [topTalkersOrderBy, setTopTalkersOrderBy] = useState<keyof TopTalker>('total_score');
  const [topTalkersOrder, setTopTalkersOrder] = useState<'asc' | 'desc'>('desc');
  const [connectionStatuses, setConnectionStatuses] = useState<ConnectionStatus[]>([]);
  const [loadingStatuses, setLoadingStatuses] = useState(false);
  const [criticalAlarms, setCriticalAlarms] = useState<CriticalAlarm[]>([]);
  const [loadingCriticalAlarms, setLoadingCriticalAlarms] = useState(false);
  const [performanceMetrics, setPerformanceMetrics] = useState<any[]>([]);
  const [loadingPerformanceMetrics, setLoadingPerformanceMetrics] = useState(false);
  const [performanceHours, setPerformanceHours] = useState<number>(1); // 1, 24, or 168 (1 hour, 1 day, 1 week)
  const [refreshing, setRefreshing] = useState(false);
  const [announcements, setAnnouncements] = useState<Announcement[]>([]);
  const [loadingAnnouncements, setLoadingAnnouncements] = useState(false);
  const [announcementDialogOpen, setAnnouncementDialogOpen] = useState(false);
  const [editingAnnouncement, setEditingAnnouncement] = useState<Announcement | null>(null);
  const [announcementsAccordionExpanded, setAnnouncementsAccordionExpanded] = useState(false);
  const [alarmDetailsOpen, setAlarmDetailsOpen] = useState(false);
  
  // Dialog açıkken WebSocket mesajlarını ignore etmek için ref
  const announcementDialogOpenRef = useRef(false);
  const [alarmDetailsVcenter, setAlarmDetailsVcenter] = useState<{ id: number; name: string } | null>(null);
  const [alarmDetailsSeverity, setAlarmDetailsSeverity] = useState<'all' | 'critical' | 'warning'>('all');
  const [alarmDetailsLoading, setAlarmDetailsLoading] = useState(false);
  const [alarmDetails, setAlarmDetails] = useState<CriticalAlarm[]>([]);
  const [bannerDismissed, setBannerDismissed] = useState(false);

  const fetchAnnouncements = useCallback(async () => {
    setLoadingAnnouncements(true);
    try {
      const res = await api.get('/announcements/all');
      setAnnouncements(res.data || []);
    } catch (error) {
      console.error('Announcements fetch failed:', error);
      setAnnouncements([]);
    } finally {
      setLoadingAnnouncements(false);
    }
  }, []);

  useEffect(() => {
    // Tüm fetch'leri paralel yap (daha hızlı yükleme)
    Promise.all([
      fetchStats(),
      fetchProblems(),
      fetchVcenterSummaries(),
      fetchTopTalkers(),
      fetchCriticalAlarms(),
      fetchPerformanceMetrics(),
      fetchAnnouncements(),
    ]).catch(error => {
      console.error('[Dashboard] Initial fetch error:', error);
    });
  }, []);

  useEffect(() => {
    fetchPerformanceMetrics();
  }, [performanceHours]);

  // Panel bazlı ve staggered refresh ownership (dashboard seviyesinde tek owner)
  useEffect(() => {
    const timers: number[] = [];
    const intervals: number[] = [];
    const schedule = (fn: () => void, delayMs: number, everyMs: number) => {
      const t = window.setTimeout(() => {
        fn();
        const i = window.setInterval(fn, everyMs);
        intervals.push(i);
      }, delayMs);
      timers.push(t);
    };

    schedule(fetchStats, 8000, 60000);               // 1 dk
    schedule(fetchProblems, 12000, 120000);          // 2 dk
    schedule(fetchAnnouncements, 16000, 120000);     // 2 dk
    schedule(() => fetchVcenterSummaries(false), 20000, 300000); // 5 dk
    schedule(() => fetchTopTalkers(false), 28000, 300000);       // 5 dk
    schedule(fetchCriticalAlarms, 36000, 180000);    // 3 dk

    return () => {
      timers.forEach((t) => window.clearTimeout(t));
      intervals.forEach((i) => window.clearInterval(i));
    };
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      fetchPerformanceMetrics(false);
    }, 44000);
    const interval = window.setInterval(() => {
      fetchPerformanceMetrics(false);
    }, 180000);
    return () => {
      window.clearTimeout(timer);
      window.clearInterval(interval);
    };
  }, [performanceHours]);

  // Dialog açık durumunu ref'te tut
  useEffect(() => {
    announcementDialogOpenRef.current = announcementDialogOpen;
  }, [announcementDialogOpen]);

  // WebSocket ile duyuru değişikliklerini dinle
  // GEÇİCİ OLARAK DEVRE DIŞI: TextField sorunu çözülene kadar
  // useEffect(() => {
  //   console.log('[Admin Dashboard] 🔌 Setting up WebSocket message listener for announcements...');

  //   const handleWebSocketMessage = (message: { type: string; data: any }) => {
  //     console.log('[Admin Dashboard] 📨 WebSocket message received:', message);
      
  //     // Dialog açıkken WebSocket mesajlarını TAMAMEN ignore et
  //     if (announcementDialogOpenRef.current) {
  //       console.log('[Admin Dashboard] ⏸️ Dialog açık, websocket mesajı ignore edildi');
  //       return;
  //     }
      
  //     // Dialog kapalıysa anında güncelle
  //     if (message.type === 'announcement_created' || message.type === 'announcement_updated' || message.type === 'announcement_deleted') {
  //       console.log('[Admin Dashboard] 🔄 Announcement changed, refreshing announcements...', message.data);
  //       fetchAnnouncements();
  //     }
  //   };

  //   websocketService.addListener(handleWebSocketMessage);

  //   return () => {
  //     console.log('[Admin Dashboard] 🧹 Cleaning up WebSocket listener');
  //     websocketService.removeListener(handleWebSocketMessage);
  //   };
  // }, []);

  const fetchStats = async () => {
    try {
      const res = await api.get('/vcenters/dashboard-stats');
      const data = res.data || {};
      setStats({
        vms: data.total_vms || 0,
        vcenters: data.vcenters_count || 0,
        poweredOnVMs: data.powered_on_vms || 0,
        poweredOffVMs: data.powered_off_vms || 0,
      });
    } catch (error) {
      console.error('Stats fetch failed:', error);
    }
  };

  const fetchProblems = async () => {
    setLoadingProblems(true);
    try {
      const response = await api.get('/problems/problems?limit=10');
      setProblems(response.data);
    } catch (error) {
      console.error('Problems fetch failed:', error);
      // Silently fail - problems are optional
      setProblems([]);
    } finally {
      setLoadingProblems(false);
    }
  };

  const fetchVcenterSummaries = async (forceRefresh: boolean = false) => {
    setLoadingVcs(true);
    try {
      const res = await api.get(`/vcenters/summaries${forceRefresh ? '?force_refresh=true' : ''}`);
      const summaries = res.data || [];
      setVcSummaries(summaries);
      const poweredOnByVcenter: { [vcenterName: string]: number } = {};
      const poweredOffByVcenter: { [vcenterName: string]: number } = {};
      const vmCounts: { [vcenterName: string]: number } = {};
      summaries.forEach((s: VCenterSummary) => {
        const key = s.environment_name || s.hostname || 'Unknown';
        const vms: VCenterVmSummary = { ...EMPTY_VM_SUMMARY, ...s.summary?.vms };
        vmCounts[key] = vms.total || 0;
        poweredOnByVcenter[key] = vms.powered_on || 0;
        poweredOffByVcenter[key] = vms.powered_off || 0;
      });
      setVmCountByVcenter(vmCounts);
      setVmPowerStateByVcenter({ poweredOn: poweredOnByVcenter, poweredOff: poweredOffByVcenter });
      
      // İlk yüklemede veri yoksa ve force refresh yapılmadıysa, force refresh yap
      if (!forceRefresh && (res.data || []).length === 0) {
        console.log('[Dashboard] vCenter summaries boş, force refresh yapılıyor...');
        const refreshRes = await api.get('/vcenters/summaries?force_refresh=true');
        const refreshed = refreshRes.data || [];
        setVcSummaries(refreshed);
      }
    } catch (error) {
      console.error('vCenter summaries fetch failed:', error);
      setVcSummaries([]);
    } finally {
      setLoadingVcs(false);
    }
  };

  const fetchTopTalkers = async (forceRefresh: boolean = false) => {
    setLoadingTalkers(true);
    try {
      const res = await api.get(`/vcenters/top-talkers?limit=10${forceRefresh ? '&force_refresh=true' : ''}`);
      const data = res.data || [];
      setTopTalkers(data);
      
      // İlk yüklemede veri yoksa ve force refresh yapılmadıysa, force refresh yap
      if (!forceRefresh && data.length === 0) {
        console.log('[Dashboard] Top talkers boş, force refresh yapılıyor...');
        const refreshRes = await api.get(`/vcenters/top-talkers?limit=10&force_refresh=true`);
        setTopTalkers(refreshRes.data || []);
      }
    } catch (error) {
      console.error('Top talkers fetch failed:', error);
      setTopTalkers([]);
    } finally {
      setLoadingTalkers(false);
    }
  };

  const fetchConnectionStatuses = async () => {
    setLoadingStatuses(true);
    try {
      const res = await api.get('/vcenters/connection-statuses');
      setConnectionStatuses(res.data || []);
    } catch (error) {
      console.error('Connection statuses fetch failed:', error);
      setConnectionStatuses([]);
    } finally {
      setLoadingStatuses(false);
    }
  };

  const fetchCriticalAlarms = async () => {
    setLoadingCriticalAlarms(true);
    try {
      const res = await api.get('/vcenters/critical-alarms?limit=50');
      setCriticalAlarms(res.data || []);
    } catch (error) {
      console.error('Critical alarms fetch failed:', error);
      setCriticalAlarms([]);
    } finally {
      setLoadingCriticalAlarms(false);
    }
  };

  const fetchPerformanceMetrics = async (forceRefresh: boolean = false) => {
    setLoadingPerformanceMetrics(true);
    try {
      // İlk yüklemede veri yoksa force refresh yap (tüm hours değerleri için)
      const res = await api.get(`/vcenters/vm-performance-metrics?hours=${performanceHours}&limit=10${forceRefresh ? '&force_refresh=true' : ''}`);
      let data = res.data || [];
      
      // Eğer veri yoksa ve force refresh yapılmadıysa, force refresh yap
      if (!forceRefresh && data.length === 0) {
        console.log(`[Dashboard] Performance metrics boş (${performanceHours}h), force refresh yapılıyor...`);
        const refreshRes = await api.get(`/vcenters/vm-performance-metrics?hours=${performanceHours}&limit=10&force_refresh=true`);
        data = refreshRes.data || [];
      }
      
      setPerformanceMetrics(data);
    } catch (error) {
      console.error('Performance metrics fetch failed:', error);
      setPerformanceMetrics([]);
    } finally {
      setLoadingPerformanceMetrics(false);
    }
  };

  const handleDashboardRefresh = async () => {
    setRefreshing(true);
    try {
      // Tüm fetch'leri paralel yap (force refresh ile)
      await Promise.all([
        fetchStats(),
        fetchProblems(),
        fetchVcenterSummaries(true), // Force refresh
        fetchTopTalkers(true), // Force refresh
        fetchCriticalAlarms(),
        fetchPerformanceMetrics(true), // Force refresh
        fetchAnnouncements(),
      ]);
    } catch (error) {
      console.error('[Dashboard] Refresh error:', error);
    } finally {
      setRefreshing(false);
    }
  };

  // Connection status hook - health check tek owner service tarafından yönetilir
  const { statuses: healthStatuses, disconnectedVcenters, disconnectedCount, refresh: refreshConnectionStatus } = useConnectionStatus();

  useEffect(() => {
    setConnectionStatuses(healthStatuses || []);
  }, [healthStatuses]);


  const getSeverityColor = (severity: string) => {
    switch (severity) {
      case 'critical':
        return 'error';
      case 'high':
        return 'warning';
      case 'medium':
        return 'info';
      default:
        return 'default';
    }
  };


  // Dialog açıkken announcement prop'unun değişmemesi için ref artık gerekli değil
  // Component conditional rendering ile sadece dialog açık olduğunda render ediliyor

  // Callback'leri stabilize et
  const handleAnnouncementSave = useCallback(async () => {
    await fetchAnnouncements();
    setAnnouncementDialogOpen(false);
    setEditingAnnouncement(null);
  }, [fetchAnnouncements]);

  const handleAnnouncementCancel = useCallback(() => {
    setAnnouncementDialogOpen(false);
    setEditingAnnouncement(null);
  }, []);

  const totalEsxiHostsCount = useMemo(
    () =>
      vcSummaries.reduce((acc, vc) => acc + (vc.summary.hosts?.total ?? 0), 0),
    [vcSummaries]
  );

  const totalVMTooltip = useMemo(() => {
    const keys = Object.keys(vmCountByVcenter);
    if (keys.length === 0) return undefined;
    const header = `${t('dashboard.tooltipVmByVcenter')}:\n`;
    const body = keys
      .sort()
      .map((vc) => {
        const total = vmCountByVcenter[vc];
        const on = vmPowerStateByVcenter.poweredOn[vc] ?? 0;
        const off = vmPowerStateByVcenter.poweredOff[vc] ?? 0;
        return `${vc}: ${total} VM — ${on} ${t('dashboard.powerOnCount')}, ${off} ${t('dashboard.powerOffCount')}`;
      })
      .join('\n');
    return header + body;
  }, [vmCountByVcenter, vmPowerStateByVcenter, t]);

  const vcenterConnectionTooltip = useMemo(() => {
    if (connectionStatuses.length === 0) return undefined;
    return connectionStatuses
      .map((status) => {
        const statusText = status.connected
          ? status.status === 'Connected'
            ? t('dashboard.connected') === 'Connected'
              ? '✓ Connected'
              : '✓ Bağlı'
            : `✓ ${status.status}`
          : t('dashboard.disconnected') === 'Disconnected'
            ? '✗ Disconnected'
            : '✗ Bağlantı Kesik';
        return `${status.vcenter_name || status.hostname}: ${statusText}`;
      })
      .join('\n');
  }, [connectionStatuses, t]);

  const vmPowerStateByVcenterTooltip = useMemo(() => {
    const names = new Set([
      ...Object.keys(vmPowerStateByVcenter.poweredOn),
      ...Object.keys(vmPowerStateByVcenter.poweredOff),
    ]);
    if (names.size === 0) return undefined;
    const header = `${t('dashboard.tooltipVmByVcenter')}:\n`;
    const body = [...names]
      .sort()
      .map((vc) => {
        const on = vmPowerStateByVcenter.poweredOn[vc] ?? 0;
        const off = vmPowerStateByVcenter.poweredOff[vc] ?? 0;
        return `${vc}: ${on} ${t('dashboard.poweredOn')} — ${off} ${t('dashboard.poweredOff')}`;
      })
      .join('\n');
    return header + body;
  }, [vmPowerStateByVcenter, t]);

  const totalEsxiHostsTooltip = useMemo(() => {
    if (!vcSummaries.length) return undefined;
    let sumOn = 0;
    let sumOff = 0;
    vcSummaries.forEach((vc) => {
      const h = vc.summary.hosts;
      if (!h) return;
      sumOn += h.powered_on ?? 0;
      sumOff += h.powered_off ?? 0;
    });
    const lines: string[] = [
      `${t('dashboard.hostsPoweredOn')}: ${sumOn} — ${t('dashboard.hostsPoweredOff')}: ${sumOff}`,
      '',
      t('dashboard.tooltipHostsByVcenter') + ':',
      '',
    ];
    vcSummaries.forEach((vc) => {
      const h = vc.summary.hosts;
      if (!h) return;
      const label = vc.environment_name || vc.hostname;
      lines.push(
        `${label} (${vc.hostname})`,
        `  ${t('dashboard.totalLabel')}: ${h.total ?? 0} — ${t('dashboard.hostsPoweredOn')}: ${h.powered_on ?? '-'}, ${t('dashboard.hostsPoweredOff')}: ${h.powered_off ?? '-'}`,
        `  ${t('dashboard.connected')}: ${h.connected ?? 0}, ${t('dashboard.disconnected')}: ${h.disconnected ?? 0}, ${t('dashboard.maintenance')}: ${h.maintenance ?? 0}`,
      );
      const items = h.items;
      if (items && items.length) {
        items.slice(0, 28).forEach((it) => {
          lines.push(`    • ${it.name} (${it.power_state || '?'})`);
        });
        if (items.length > 28) {
          lines.push(`    … +${items.length - 28}`);
        }
      }
      lines.push('');
    });
    return lines.join('\n').trimEnd();
  }, [vcSummaries, t]);

  const TopTalkersTable: React.FC<{ 
    talkers: TopTalker[];
    orderBy: keyof TopTalker;
    order: 'asc' | 'desc';
    onSort: (property: keyof TopTalker) => void;
  }> = ({ talkers, orderBy, order, onSort }) => {
    const handleSort = (property: keyof TopTalker) => {
      onSort(property);
    };

    const sortedTalkers = [...talkers].sort((a, b) => {
      let aValue: number = a[orderBy] as number;
      let bValue: number = b[orderBy] as number;
      
      if (order === 'asc') {
        return aValue - bValue;
      } else {
        return bValue - aValue;
      }
    });

    return (
      <TableContainer component={Paper}>
        <Table>
          <TableHead>
            <TableRow sx={{ backgroundColor: 'primary.main' }}>
              <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}><strong>{t('dashboard.vmName')}</strong></TableCell>
              <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}><strong>{t('dashboard.vCenter')}</strong></TableCell>
              <TableCell align="right" sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>
                <TableSortLabel
                  active={orderBy === 'cpu_percent'}
                  direction={orderBy === 'cpu_percent' ? order : 'asc'}
                  onClick={() => handleSort('cpu_percent')}
                  sx={{ color: 'primary.contrastText', '&:hover': { color: 'primary.contrastText', opacity: 0.8 }, '& .MuiTableSortLabel-icon': { color: 'primary.contrastText !important' } }}
                >
                  <strong>{t('dashboard.cpuPercent')}</strong>
                </TableSortLabel>
              </TableCell>
              <TableCell align="right" sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>
                <TableSortLabel
                  active={orderBy === 'memory_percent'}
                  direction={orderBy === 'memory_percent' ? order : 'asc'}
                  onClick={() => handleSort('memory_percent')}
                  sx={{ color: 'primary.contrastText', '&:hover': { color: 'primary.contrastText', opacity: 0.8 }, '& .MuiTableSortLabel-icon': { color: 'primary.contrastText !important' } }}
                >
                  <strong>{t('dashboard.ramPercent')}</strong>
                </TableSortLabel>
              </TableCell>
              <TableCell align="right" sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>
                <TableSortLabel
                  active={orderBy === 'disk_percent'}
                  direction={orderBy === 'disk_percent' ? order : 'asc'}
                  onClick={() => handleSort('disk_percent')}
                  sx={{ color: 'primary.contrastText', '&:hover': { color: 'primary.contrastText', opacity: 0.8 }, '& .MuiTableSortLabel-icon': { color: 'primary.contrastText !important' } }}
                >
                  <strong>{t('dashboard.diskPercent')}</strong>
                </TableSortLabel>
              </TableCell>
              <TableCell align="right" sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}><strong>{t('dashboard.cpuMhz')}</strong></TableCell>
              <TableCell align="right" sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}><strong>{t('dashboard.ramMb')}</strong></TableCell>
              <TableCell align="right" sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}><strong>{t('dashboard.diskGb')}</strong></TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {sortedTalkers.map((talker) => (
              <TableRow key={talker.vm_id}>
                <TableCell>{talker.vm_name}</TableCell>
                <TableCell>{talker.vcenter_name}</TableCell>
                <TableCell align="right">{talker.cpu_percent.toFixed(1)}%</TableCell>
                <TableCell align="right">{talker.memory_percent.toFixed(1)}%</TableCell>
                <TableCell align="right">{talker.disk_percent.toFixed(1)}%</TableCell>
                <TableCell align="right">{talker.cpu_usage_mhz.toFixed(0)} / {talker.cpu_allocated_mhz.toFixed(0)}</TableCell>
                <TableCell align="right">{talker.memory_usage_mb.toFixed(0)} / {talker.memory_allocated_mb.toFixed(0)}</TableCell>
                <TableCell align="right">{talker.disk_allocated_gb.toFixed(1)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>
    );
  };

  const VCenterCard: React.FC<{ data: VCenterSummary; isDarkMode: boolean }> = ({ data, isDarkMode }) => {
    const cpu = data.summary?.cpu ?? { total_ghz: 0, used_ghz: 0, free_ghz: 0 };
    const mem = data.summary?.memory ?? { total_gb: 0, used_gb: 0, free_gb: 0 };
    const sto = data.summary?.storage ?? { total_tb: 0, used_tb: 0, free_tb: 0 };
    const vms = data.summary?.vms ?? { total: 0, powered_on: 0, powered_off: 0, suspended: 0 };
    const hosts = data.summary?.hosts ?? { total: 0, connected: 0, disconnected: 0, maintenance: 0 };

    const percent = (used: number | undefined, total: number | undefined) => {
      if (!used || !total || total === 0) return 0;
      return Math.min(100, Math.max(0, (used / total) * 100));
    };

    // Dark mode uyumlu progress bar background
    const progressBarBg = isDarkMode ? 'grey.700' : 'grey.300';

    return (
      <Paper sx={{ p: 2, mb: 2 }}>
        <Typography variant="h6" sx={{ mb: 1 }}>
          {data.environment_name || data.hostname}
        </Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          {data.hostname}
        </Typography>
        <Grid container spacing={2}>
          <Grid item xs={12} md={4}>
            <Typography variant="subtitle2">CPU</Typography>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
              <Box sx={{ flexGrow: 1, height: 10, bgcolor: progressBarBg, borderRadius: 1, overflow: 'hidden' }}>
                <Box
                  sx={{
                    width: `${percent(cpu.used_ghz, cpu.total_ghz)}%`,
                    height: '100%',
                    bgcolor: 'success.main',
                  }}
                />
              </Box>
              <Typography variant="caption">
                {cpu.free_ghz ?? '-'} GHz free
              </Typography>
            </Box>
            <Typography variant="caption">
              {cpu.used_ghz ?? '-'} GHz used | {cpu.total_ghz ?? '-'} GHz total
            </Typography>
          </Grid>
          <Grid item xs={12} md={4}>
            <Typography variant="subtitle2">Memory</Typography>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
              <Box sx={{ flexGrow: 1, height: 10, bgcolor: progressBarBg, borderRadius: 1, overflow: 'hidden' }}>
                <Box
                  sx={{
                    width: `${percent(mem.used_gb, mem.total_gb)}%`,
                    height: '100%',
                    bgcolor: 'success.main',
                  }}
                />
              </Box>
              <Typography variant="caption">
                {mem.free_gb ?? '-'} GB free
              </Typography>
            </Box>
            <Typography variant="caption">
              {mem.used_gb ?? '-'} GB used | {mem.total_gb ?? '-'} GB total
            </Typography>
          </Grid>
          <Grid item xs={12} md={4}>
            <Typography variant="subtitle2">Storage</Typography>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
              <Box sx={{ flexGrow: 1, height: 10, bgcolor: progressBarBg, borderRadius: 1, overflow: 'hidden' }}>
                <Box
                  sx={{
                    width: `${percent(sto.used_tb, sto.total_tb)}%`,
                    height: '100%',
                    bgcolor: 'success.main',
                  }}
                />
              </Box>
              <Typography variant="caption">
                {sto.free_tb ?? '-'} TB free
              </Typography>
            </Box>
            <Typography variant="caption">
              {sto.used_tb ?? '-'} TB used | {sto.total_tb ?? '-'} TB total
            </Typography>
          </Grid>
          <Grid item xs={12} md={6}>
            <Typography variant="subtitle2" sx={{ mb: 0.5 }}>VMs</Typography>
            <Typography variant="body2">
              Powered On: {vms.powered_on ?? '-'} | Powered Off: {vms.powered_off ?? '-'} | Suspended: {vms.suspended ?? '-'} | Total: {vms.total ?? '-'}
            </Typography>
          </Grid>
          <Grid item xs={12} md={6}>
            <Typography variant="subtitle2" sx={{ mb: 0.5 }}>Hosts</Typography>
            <Typography variant="body2">
              Connected: {hosts.connected ?? '-'} | Disconnected: {hosts.disconnected ?? '-'} | Maintenance: {hosts.maintenance ?? '-'} | Total: {hosts.total ?? '-'}
            </Typography>
          </Grid>
        </Grid>
      </Paper>
    );
  };

  return (
    <Box>
      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
        <Typography variant="h4">Dashboard</Typography>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 2 }}>
          <Button
            variant="contained"
            startIcon={refreshing ? <CircularProgress size={16} /> : <RefreshIcon />}
            onClick={handleDashboardRefresh}
            disabled={refreshing}
          >
            {refreshing ? t('common.refreshing') : t('common.refresh')}
          </Button>
        </Box>
      </Box>

      {/* Alarm Detayları Dialogu (vCenter bazlı) */}
      <Dialog
        open={alarmDetailsOpen}
        onClose={() => setAlarmDetailsOpen(false)}
        maxWidth="lg"
        fullWidth
      >
        <DialogTitle>
          {t('dashboard.alarmDetailsTitle')} {alarmDetailsVcenter ? `- ${alarmDetailsVcenter.name}` : ''}
        </DialogTitle>
        <DialogContent>
          <Box sx={{ mb: 2, display: 'flex', gap: 1, alignItems: 'center' }}>
            <Typography variant="body2">{t('dashboard.alarmSeverityFilter')}:</Typography>
            <Button
              size="small"
              variant={alarmDetailsSeverity === 'all' ? 'contained' : 'outlined'}
              onClick={() => setAlarmDetailsSeverity('all')}
            >
              {t('dashboard.all')}
            </Button>
            <Button
              size="small"
              variant={alarmDetailsSeverity === 'critical' ? 'contained' : 'outlined'}
              color="error"
              sx={{
                ...(alarmDetailsSeverity === 'critical' && isDarkMode && {
                  backgroundColor: theme.palette.error.main,
                  color: theme.palette.error.contrastText,
                  '&:hover': {
                    backgroundColor: theme.palette.error.dark,
                  },
                }),
              }}
              onClick={() => setAlarmDetailsSeverity('critical')}
            >
              {t('dashboard.critical')}
            </Button>
            <Button
              size="small"
              variant={alarmDetailsSeverity === 'warning' ? 'contained' : 'outlined'}
              color="warning"
              sx={{
                ...(alarmDetailsSeverity === 'warning' && isDarkMode && {
                  backgroundColor: theme.palette.warning.main,
                  color: theme.palette.warning.contrastText,
                  '&:hover': {
                    backgroundColor: theme.palette.warning.dark,
                  },
                }),
              }}
              onClick={() => setAlarmDetailsSeverity('warning')}
            >
              {t('dashboard.medium')}
            </Button>
          </Box>

          {alarmDetailsVcenter && (
            alarmDetailsLoading ? (
              <Box sx={{ p: 2 }}>
                <LinearProgress />
              </Box>
            ) : alarmDetails.length === 0 ? (
              <Typography variant="body2" color="text.secondary">
                {t('dashboard.noAlarms')}
              </Typography>
            ) : (
              <TableContainer component={Paper}>
                <Table size="small">
                  <TableHead>
                    <TableRow sx={{ backgroundColor: 'primary.main' }}>
                      <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}><strong>{t('dashboard.alarmName')}</strong></TableCell>
                      <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}><strong>{t('dashboard.severity')}</strong></TableCell>
                      <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}><strong>{t('dashboard.entity')}</strong></TableCell>
                      <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}><strong>{t('dashboard.entityType')}</strong></TableCell>
                      <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}><strong>{t('dashboard.description')}</strong></TableCell>
                      <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}><strong>{t('dashboard.time')}</strong></TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {alarmDetails
                      .filter((a) =>
                        alarmDetailsSeverity === 'all' ? true : a.severity === alarmDetailsSeverity
                      )
                      .map((alarm, index) => (
                        <TableRow key={index}>
                          <TableCell>{alarm.alarm_name}</TableCell>
                          <TableCell>
                            <Chip
                              label={alarm.severity === 'critical' ? t('dashboard.critical') : t('dashboard.medium')}
                              color={alarm.severity === 'critical' ? 'error' : 'warning'}
                              size="small"
                              sx={{
                                ...(isDarkMode && {
                                  backgroundColor: alarm.severity === 'critical' 
                                    ? theme.palette.error.main 
                                    : theme.palette.warning.main,
                                  color: alarm.severity === 'critical' 
                                    ? theme.palette.error.contrastText 
                                    : theme.palette.warning.contrastText,
                                  fontWeight: 600,
                                }),
                              }}
                            />
                          </TableCell>
                          <TableCell>{alarm.entity_name}</TableCell>
                          <TableCell>{alarm.entity_type}</TableCell>
                          <TableCell>{alarm.description || '-'}</TableCell>
                          <TableCell>
                            {alarm.time ? new Date(alarm.time).toLocaleString('tr-TR') : '-'}
                          </TableCell>
                        </TableRow>
                      ))}
                  </TableBody>
                </Table>
              </TableContainer>
            )
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setAlarmDetailsOpen(false)}>
            {t('dashboard.cancel')}
          </Button>
        </DialogActions>
      </Dialog>

      {/* vCenter Connection Status Banner */}
      {disconnectedCount > 0 && !bannerDismissed && (
        <Alert 
          severity="warning" 
          icon={<WarningIcon />}
          sx={{ mb: 2 }}
          onClose={() => setBannerDismissed(true)}
          action={
            <Button 
              color="inherit" 
              size="small"
              onClick={async () => {
                await refreshConnectionStatus();
                await handleDashboardRefresh();
              }}
            >
              {t('dashboard.retryConnection')}
            </Button>
          }
        >
          {disconnectedCount === 1 
            ? t('dashboard.vcenterDisconnected')
            : t('dashboard.vcentersDisconnected', { count: disconnectedCount })
          }: {disconnectedVcenters.map(v => v.vcenter_name).join(', ')}
        </Alert>
      )}

      {problems.length > 0 && (
        <Paper sx={{ p: 2, mb: 3 }}>
          <Typography variant="h6" gutterBottom>
            Aktif Problemler ({problems.length})
          </Typography>
          <List>
            {problems.slice(0, 5).map((problem) => (
              <ListItem key={problem.id}>
                <ListItemText
                  primary={
                    <Box component="span" sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                      {problem.problem_type === 'high_cpu_usage' && <ErrorIcon color="error" />}
                      {problem.problem_type === 'high_memory_usage' && <ErrorIcon color="error" />}
                      <Typography variant="body1" component="span">{problem.description}</Typography>
                      <Chip 
                        label={problem.severity} 
                        color={getSeverityColor(problem.severity) as any}
                        size="small"
                      />
                    </Box>
                  }
                  secondary={new Date(problem.created_at).toLocaleString('tr-TR')}
                />
              </ListItem>
            ))}
          </List>
          {problems.length > 5 && (
            <Typography variant="body2" color="text.secondary" sx={{ mt: 1, textAlign: 'center' }}>
              ... ve {problems.length - 5} problem daha
            </Typography>
          )}
        </Paper>
      )}


      <Box
        sx={{
          display: 'grid',
          gap: 3,
          mt: 1,
          gridTemplateColumns: {
            xs: '1fr',
            sm: 'repeat(2, minmax(0, 1fr))',
            md: 'repeat(3, minmax(0, 1fr))',
            lg: 'repeat(5, minmax(0, 1fr))',
          },
        }}
      >
        <StatCard
          title={t('dashboard.vCentersCount')}
          value={stats.vcenters}
          tooltip={vcenterConnectionTooltip}
        />
        <StatCard
          title={t('dashboard.totalEsxiHosts')}
          value={totalEsxiHostsCount}
          tooltip={totalEsxiHostsTooltip}
        />
        <StatCard title={t('dashboard.totalVM')} value={stats.vms} tooltip={totalVMTooltip} />
        <StatCard
          title={t('dashboard.poweredOnVMs')}
          value={stats.poweredOnVMs}
          tooltip={vmPowerStateByVcenterTooltip}
        />
        <StatCard
          title={t('dashboard.poweredOffVMs')}
          value={stats.poweredOffVMs}
          tooltip={vmPowerStateByVcenterTooltip}
        />
      </Box>

      {/* Aktif Duyurular - Accordion */}
      <Box sx={{ mt: 3 }}>
        <Accordion 
          expanded={announcementsAccordionExpanded} 
          onChange={(e, expanded) => setAnnouncementsAccordionExpanded(expanded)}
          sx={{ mb: 2 }}
        >
          <AccordionSummary expandIcon={<ExpandMoreIcon />}>
            <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', width: '100%', mr: 2 }}>
              <Typography variant="h6" sx={{ fontWeight: 'bold' }}>
                {t('dashboard.activeAnnouncements')}
              </Typography>
              <Button
                variant="contained"
                size="small"
                startIcon={<AddIcon />}
                onClick={(e) => {
                  e.stopPropagation();
                  e.preventDefault();
                  setEditingAnnouncement(null);
                  setTimeout(() => {
                    setAnnouncementDialogOpen(true);
                  }, 0);
                }}
              >
                {t('dashboard.newAnnouncement')}
              </Button>
            </Box>
          </AccordionSummary>
          <AccordionDetails>
            {loadingAnnouncements ? (
              <Box sx={{ display: 'flex', justifyContent: 'center', p: 2 }}>
                <LinearProgress sx={{ width: '100%' }} />
              </Box>
            ) : announcements.filter(a => a.is_active).length === 0 ? (
              <Paper sx={{ p: 2 }}>{t('dashboard.noAnnouncements')}</Paper>
            ) : (
              <Paper sx={{ p: 2 }}>
                <List>
                  {announcements.filter(a => a.is_active).map((announcement) => (
                    <React.Fragment key={announcement.id}>
                      <ListItem
                        secondaryAction={
                          <Box sx={{ display: 'flex', gap: 1 }}>
                            <IconButton
                              edge="end"
                              size="small"
                              onClick={(e) => {
                                e.stopPropagation();
                                // State'leri sırayla güncelle
                                setEditingAnnouncement(announcement);
                                setTimeout(() => {
                                  setAnnouncementDialogOpen(true);
                                }, 0);
                              }}
                            >
                              <EditIcon />
                            </IconButton>
                            <IconButton
                              edge="end"
                              size="small"
                              onClick={async () => {
                                if (window.confirm(t('dashboard.announcementDeleteConfirm'))) {
                                  try {
                                    await api.delete(`/announcements/${announcement.id}`);
                                    alert(t('dashboard.announcementDeleted'));
                                    fetchAnnouncements();
                                  } catch (error: any) {
                                    alert(t('dashboard.announcementDeleteFailed') + ': ' + (error.response?.data?.detail || 'Bilinmeyen hata'));
                                  }
                                }
                              }}
                            >
                              <DeleteIcon />
                            </IconButton>
                          </Box>
                        }
                      >
                        <ListItemText
                          primary={
                            <Typography variant="subtitle1" component="span" sx={{ fontWeight: 'bold' }}>
                              {announcement.title}
                            </Typography>
                          }
                          secondary={
                            <Box component="span">
                              <Typography variant="body2" component="span" sx={{ mt: 1, whiteSpace: 'pre-wrap', display: 'block' }}>
                                {announcement.content}
                              </Typography>
                              <Typography variant="caption" component="span" color="text.secondary" sx={{ mt: 1, display: 'block' }}>
                                {t('dashboard.announcementCreatedAt')}: {new Date(announcement.created_at).toLocaleString('tr-TR')}
                                {announcement.created_by && ` | ${t('dashboard.announcementCreatedBy')}: ${announcement.created_by}`}
                              </Typography>
                            </Box>
                          }
                        />
                      </ListItem>
                      {announcement.id !== announcements.filter(a => a.is_active)[announcements.filter(a => a.is_active).length - 1].id && <Divider />}
                    </React.Fragment>
                  ))}
                </List>
              </Paper>
            )}
          </AccordionDetails>
        </Accordion>
      </Box>

      {/* 1. vCenter Özetleri */}
      <Box sx={{ mt: 3 }}>
        <Typography variant="h6" sx={{ mb: 1 }}>
          {t('dashboard.vCenterSummaries')}
        </Typography>
        {loadingVcs ? (
          <Paper sx={{ p: 2 }}>{t('dashboard.loading')}</Paper>
        ) : vcSummaries.length === 0 ? (
          <Paper sx={{ p: 2 }}>{t('dashboard.noVCenters')}</Paper>
        ) : (
          vcSummaries.map((vc) => <VCenterCard key={vc.id} data={vc} isDarkMode={isDarkMode} />)
        )}
      </Box>

      {/* En Kritik 5 Alarm Listesi */}
      {criticalAlarms.length > 0 && (
        <Box sx={{ mt: 3, mb: 3 }}>
          <Typography variant="h6" sx={{ mb: 2 }}>
            {t('dashboard.top5CriticalAlarms')}
          </Typography>
          {loadingCriticalAlarms ? (
            <Paper sx={{ p: 2 }}><LinearProgress /></Paper>
          ) : (
            <TableContainer component={Paper}>
              <Table>
                <TableHead>
                  <TableRow sx={{ backgroundColor: 'primary.main' }}>
                    <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}><strong>{t('dashboard.alarmName')}</strong></TableCell>
                    <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}><strong>{t('dashboard.severity')}</strong></TableCell>
                    <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}><strong>{t('dashboard.entity')}</strong></TableCell>
                    <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}><strong>{t('dashboard.entityType')}</strong></TableCell>
                    <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}><strong>{t('dashboard.vCenter')}</strong></TableCell>
                    <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}><strong>{t('dashboard.description')}</strong></TableCell>
                    <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}><strong>{t('dashboard.time')}</strong></TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {criticalAlarms.map((alarm, index) => (
                    <TableRow key={index}>
                      <TableCell>{alarm.alarm_name}</TableCell>
                      <TableCell>
                        <Chip 
                          label={alarm.severity === 'critical' ? t('dashboard.critical') : t('dashboard.medium')} 
                          color={alarm.severity === 'critical' ? 'error' : 'warning'}
                          size="small"
                          sx={{
                            ...(isDarkMode && {
                              backgroundColor: alarm.severity === 'critical' 
                                ? theme.palette.error.main 
                                : theme.palette.warning.main,
                              color: alarm.severity === 'critical' 
                                ? theme.palette.error.contrastText 
                                : theme.palette.warning.contrastText,
                              fontWeight: 600,
                            }),
                          }}
                        />
                      </TableCell>
                      <TableCell>{alarm.entity_name}</TableCell>
                      <TableCell>{alarm.entity_type}</TableCell>
                      <TableCell>{alarm.vcenter_name}</TableCell>
                      <TableCell>{alarm.description || '-'}</TableCell>
                      <TableCell>
                        {alarm.time ? new Date(alarm.time).toLocaleString('tr-TR') : '-'}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          )}
        </Box>
      )}

      {/* Son 1 saat/gün içinde en çok CPU, RAM veya Ağ Kullanımı yapan VM'ler */}
      <Box sx={{ mt: 3 }}>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
          <Typography variant="h6">
            {performanceHours === 1 
              ? t('dashboard.topResourceConsumingVMs', { hours: '1' })
              : performanceHours === 24
              ? t('dashboard.topResourceConsumingVMs', { hours: '24' })
              : t('dashboard.topResourceConsumingVMsWeek')
            }
          </Typography>
          <Box sx={{ display: 'flex', gap: 1 }}>
            <Button
              variant={performanceHours === 1 ? 'contained' : 'outlined'}
              size="small"
              onClick={() => setPerformanceHours(1)}
            >
              {t('dashboard.oneHour')}
            </Button>
            <Button
              variant={performanceHours === 24 ? 'contained' : 'outlined'}
              size="small"
              onClick={() => setPerformanceHours(24)}
            >
              {t('dashboard.oneDay')}
            </Button>
            <Button
              variant={performanceHours === 168 ? 'contained' : 'outlined'}
              size="small"
              onClick={() => setPerformanceHours(168)}
            >
              {t('dashboard.oneWeek')}
            </Button>
          </Box>
        </Box>
        {loadingPerformanceMetrics ? (
          <Paper sx={{ p: 2 }}><LinearProgress /></Paper>
        ) : performanceMetrics.length === 0 ? (
          <Paper sx={{ p: 2, textAlign: 'center' }}>
            <Typography variant="body1" color="text.secondary">
              {t('dashboard.noData')}
            </Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
              {t('dashboard.dataLoadingMessage')}
            </Typography>
          </Paper>
        ) : (
          <Grid container spacing={2}>
            <Grid item xs={12} md={8}>
              <Paper sx={{ p: 2 }}>
                <ResponsiveContainer width="100%" height={400}>
                  <BarChart data={performanceMetrics}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis 
                      dataKey="vm_name" 
                      angle={-45}
                      textAnchor="end"
                      height={100}
                      interval={0}
                    />
                    <YAxis />
                    <Tooltip />
                    <Legend />
                    <Bar 
                      dataKey="cpu_percent" 
                      fill={isDarkMode ? '#9c88ff' : '#8884d8'} 
                      name="CPU %" 
                    />
                    <Bar 
                      dataKey="memory_percent" 
                      fill={isDarkMode ? '#6dd4a3' : '#82ca9d'} 
                      name="RAM %" 
                    />
                    <Bar 
                      dataKey="network_mbps" 
                      fill={isDarkMode ? '#ffd966' : '#ffc658'} 
                      name="Network (Mbps)" 
                    />
                  </BarChart>
                </ResponsiveContainer>
              </Paper>
            </Grid>
            <Grid item xs={12} md={4}>
              <TableContainer component={Paper}>
                <Table size="small">
                  <TableHead>
                    <TableRow sx={{ backgroundColor: 'primary.main' }}>
                      <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}><strong>{t('dashboard.vmName')}</strong></TableCell>
                      <TableCell align="right" sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}><strong>{t('dashboard.cpuPercent')}</strong></TableCell>
                      <TableCell align="right" sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}><strong>{t('dashboard.ramPercent')}</strong></TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {performanceMetrics.map((metric) => (
                      <TableRow key={metric.vm_id}>
                        <TableCell>{metric.vm_name}</TableCell>
                        <TableCell align="right">{metric.cpu_percent.toFixed(1)}%</TableCell>
                        <TableCell align="right">{metric.memory_percent.toFixed(1)}%</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </TableContainer>
            </Grid>
          </Grid>
        )}
      </Box>

      {/* 2. En Çok Kaynak Kullanan VM'ler (Top 10) */}
      <Box sx={{ mt: 3 }}>
        <Typography variant="h6" sx={{ mb: 2 }}>
          {t('dashboard.top10ResourceConsumingVMs')}
        </Typography>
        {loadingTalkers ? (
          <Paper sx={{ p: 2 }}><LinearProgress /></Paper>
        ) : topTalkers.length === 0 ? (
          <Paper sx={{ p: 2, textAlign: 'center' }}>
            <Typography variant="body1" color="text.secondary">
              {t('dashboard.noData')}
            </Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
              {t('dashboard.dataLoadingMessage')}
            </Typography>
          </Paper>
        ) : (
          <TopTalkersTable 
            talkers={topTalkers} 
            orderBy={topTalkersOrderBy}
            order={topTalkersOrder}
            onSort={(property) => {
              const isAsc = topTalkersOrderBy === property && topTalkersOrder === 'asc';
              setTopTalkersOrder(isAsc ? 'desc' : 'asc');
              setTopTalkersOrderBy(property);
            }}
          />
        )}
      </Box>

      {/* Announcement Dialog */}
      {announcementDialogOpen && (
        <Dialog 
          open={announcementDialogOpen}
          onClose={() => {
            setAnnouncementDialogOpen(false);
            setEditingAnnouncement(null);
          }}
          maxWidth="md"
          fullWidth
        >
          <DialogTitle>
            {editingAnnouncement ? t('dashboard.editAnnouncement') : t('dashboard.newAnnouncement')}
          </DialogTitle>
          <AnnouncementDialogContent
            initialAnnouncement={editingAnnouncement}
            onSave={handleAnnouncementSave}
            onCancel={handleAnnouncementCancel}
          />
        </Dialog>
      )}

    </Box>
  );
};

export default Dashboard;


