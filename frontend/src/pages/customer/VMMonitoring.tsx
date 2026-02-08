import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  Box,
  Typography,
  Paper,
  FormControl,
  InputLabel,
  Select,
  MenuItem,
  SelectChangeEvent,
  Grid,
  IconButton,
  Tooltip,
  CircularProgress,
  Alert,
  Button,
  ButtonGroup,
  Checkbox,
  ListItemText,
} from '@mui/material';
import {
  Fullscreen as FullscreenIcon,
  FullscreenExit as FullscreenExitIcon,
  Refresh as RefreshIcon,
} from '@mui/icons-material';
import api from '../../services/api';
import { useLanguage } from '../../contexts/LanguageContext';
import { useTheme } from '../../contexts/ThemeContext';

// Plotly grafikleri için require kullanıyoruz; default export'u almayı unutma
// eslint-disable-next-line @typescript-eslint/no-var-requires
const Plot = require('react-plotly.js').default || require('react-plotly.js');

interface VM {
  id: number;
  name: string;
  vcenter_id: number | null;
  vcenter_name: string | null;
  power_state: string | null;
}

interface VCenter {
  id: number;
  name: string;
  environment_name: string;
}

interface VMMetricData {
  vmName: string;
  timestamps: number[];
  values: number[];
}

interface MultiVMMetricData {
  vmData: VMMetricData[];
  unit: string;
}

interface Filters {
  datacenters: string[];
  hosts: string[];
  datastores: string[];
}

const VMMonitoring: React.FC = () => {
  const { t } = useLanguage();
  const { actualMode } = useTheme();
  const [vcenters, setVcenters] = useState<VCenter[]>([]);
  const [selectedVcenters, setSelectedVcenters] = useState<number[]>([]); // Boş array = tüm vcenters
  const [vms, setVms] = useState<VM[]>([]);
  const [selectedVms, setSelectedVms] = useState<string[]>([]); // Çoklu VM seçimi
  const [filters, setFilters] = useState<Filters>({
    datacenters: [],
    hosts: [],
    datastores: [],
  });
  const [selectedDatastores, setSelectedDatastores] = useState<string[]>([]); // Çoklu datastore seçimi
  const [timeRange, setTimeRange] = useState<string>('1h');
  const [refreshInterval, setRefreshInterval] = useState<string>('300000'); // 5 minutes default
  const [metrics, setMetrics] = useState<Record<string, MultiVMMetricData>>({});
  const [loading, setLoading] = useState(false);
  const [fullscreenChart, setFullscreenChart] = useState<string | null>(null);
  const refreshTimerRef = useRef<NodeJS.Timeout | null>(null);

  // Fullscreen change event listener
  useEffect(() => {
    const handleFullscreenChange = () => {
      const isFullscreen = !!(
        document.fullscreenElement ||
        (document as any).webkitFullscreenElement ||
        (document as any).mozFullScreenElement ||
        (document as any).msFullscreenElement
      );
      
      if (!isFullscreen && fullscreenChart) {
        // ESC tuşu ile veya başka bir şekilde fullscreen'den çıkıldıysa state'i temizle
        setFullscreenChart(null);
      }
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
  }, [fullscreenChart]);

  // VM'ler için renk paleti (her VM farklı renk)
  const vmColors = [
    '#1f77b4', '#ff7f0e', '#2ca02c', '#d62728', '#9467bd',
    '#8c564b', '#e377c2', '#7f7f7f', '#bcbd22', '#17becf',
    '#aec7e8', '#ffbb78', '#98df8a', '#ff9896', '#c5b0d5',
    '#c49c94', '#f7b6d3', '#c7c7c7', '#dbdb8d', '#9edae5'
  ];

  // Tüm metrik tipleri
  const metricTypes = [
    { key: 'cpu_usage', label: 'CPU Usage', color: '#1f77b4' },
    { key: 'cpu_usage_percent', label: 'CPU Usage %', color: '#ff7f0e' },
    { key: 'cpu_usage_mhz', label: 'CPU Usage MHz', color: '#2ca02c' },
    { key: 'cpu_ready', label: 'CPU Ready', color: '#d62728' },
    { key: 'cpu_scheduler_ready', label: 'CPU Scheduler (Ready)', color: '#9467bd' },
    { key: 'cpu_scheduler_costop', label: 'CPU Scheduler (Co-Stop)', color: '#8c564b' },
    { key: 'cpu_scheduler_limited', label: 'CPU Scheduler (Limited)', color: '#e377c2' },
    { key: 'memory_usage', label: 'Memory Usage', color: '#7f7f7f' },
    { key: 'memory_usage_percent', label: 'Memory Usage %', color: '#bcbd22' },
    { key: 'swap_usage', label: 'Swap Usage', color: '#17becf' },
    { key: 'disk_latency_max', label: 'Maximum VM Disk Latency', color: '#ff9896' },
    { key: 'disk_throughput_read', label: 'Disk Throughput (Read)', color: '#c5b0d5' },
    { key: 'disk_throughput_write', label: 'Disk Throughput (Write)', color: '#c49c94' },
    { key: 'disk_capacity', label: 'VM Guest Disk Capacity', color: '#f7b6d3' },
    { key: 'disk_free', label: 'VM Guest Disk Free', color: '#dbdb8d' },
    { key: 'network_broadcast', label: 'VM Network Broadcast', color: '#9edae5' },
    { key: 'network_multicast', label: 'VM Network Multicast', color: '#ffbb78' },
  ];

  const timeRanges = [
    { value: '5m' },
    { value: '15m' },
    { value: '30m' },
    { value: '1h' },
    { value: '3h' },
    { value: '6h' },
    { value: '12h' },
    { value: '24h' },
    { value: '2d' },
    { value: '7d' },
  ];

  const refreshIntervals = [
    { value: '60000' },
    { value: '300000' },
    { value: '900000' },
    { value: '1800000' },
    { value: '3600000' },
    { value: '7200000' },
  ];

  // İlk yükleme
  useEffect(() => {
    loadVCenters();
    loadFilters();
  }, []);

  // vCenter'lar yüklendiğinde, default olarak hepsini seç
  useEffect(() => {
    if (vcenters.length > 0 && selectedVcenters.length === 0) {
      setSelectedVcenters(vcenters.map(vc => vc.id));
    }
  }, [vcenters]);

  // vCenter seçildiğinde VM listesini yükle
  useEffect(() => {
    if (vcenters.length > 0) {
      loadAuthorizedVMs();
    }
  }, [selectedVcenters, vcenters.length]);

  // VM listesi değiştiğinde, seçili VM'lerin hala listede olup olmadığını kontrol et
  useEffect(() => {
    if (vms.length > 0) {
      // Seçili VM'lerin listede olup olmadığını kontrol et
      const validVms = selectedVms.filter(vmName => 
        vms.some(vm => vm.name === vmName)
      );
      if (validVms.length === 0 && selectedVms.length > 0) {
        // Hiçbiri geçerli değilse, ilk VM'i seç
        setSelectedVms([vms[0].name]);
      } else if (validVms.length !== selectedVms.length) {
        // Bazıları geçersizse, sadece geçerli olanları tut
        setSelectedVms(validVms);
      }
    } else if (selectedVms.length > 0) {
      // VM listesi boşsa, seçili VM'leri temizle
      setSelectedVms([]);
    }
  }, [vms]);

  // VM seçildiğinde metrikleri yükle
  useEffect(() => {
    if (selectedVms.length > 0) {
      loadAllMetrics();
    }
  }, [selectedVms, timeRange, selectedDatastores]);

  // Refresh timer
  useEffect(() => {
    const intervalMs = Number(refreshInterval);
    if (selectedVms.length > 0 && intervalMs > 0) {
      if (refreshTimerRef.current) {
        clearInterval(refreshTimerRef.current);
      }
      refreshTimerRef.current = setInterval(() => {
        loadAllMetrics();
      }, intervalMs);
      return () => {
        if (refreshTimerRef.current) {
          clearInterval(refreshTimerRef.current);
        }
      };
    }
  }, [selectedVms, refreshInterval]);

  const loadVCenters = async () => {
    try {
      const response = await api.get('/vms/monitoring/vcenters');
      setVcenters(response.data.vcenters);
    } catch (error: any) {
      console.error('vCenter listesi yüklenemedi:', error);
    }
  };

  const loadAuthorizedVMs = async () => {
    try {
      const params: any = {};
      // Eğer hiç vCenter seçili değilse veya tümü seçiliyse, filtreleme yapma
      if (selectedVcenters.length > 0 && selectedVcenters.length < vcenters.length) {
        params.vcenter_ids = selectedVcenters.join(',');
      }
      // VM Monitoring sayfasında sadece açık (poweredOn) VM'leri göster
      params.power_state = 'poweredOn';
      const response = await api.get('/vms/monitoring/authorized-vms', { params });
      const newVms = response.data.vms;
      setVms(newVms);
      
      // Seçili VM'lerin yeni listede olup olmadığını kontrol et
      if (newVms.length > 0) {
        const validVms = selectedVms.filter(vmName => 
          newVms.some((vm: VM) => vm.name === vmName)
        );
        if (validVms.length === 0) {
          // Hiçbiri geçerli değilse, ilk VM'i seç
          setSelectedVms([newVms[0].name]);
        } else {
          // Geçerli olanları koru
          setSelectedVms(validVms);
        }
      } else {
        setSelectedVms([]);
      }
    } catch (error: any) {
      console.error('VM listesi yüklenemedi:', error);
    }
  };

  const loadFilters = async () => {
    try {
      const response = await api.get('/vms/monitoring/filters');
      setFilters(response.data);
    } catch (error: any) {
      console.error('Filter listesi yüklenemedi:', error);
    }
  };

  // Batch processing utility - concurrent request sayısını sınırla
  const batchProcess = async <T, R>(
    items: T[],
    processor: (item: T) => Promise<R>,
    batchSize: number = 5
  ): Promise<R[]> => {
    const results: R[] = [];
    for (let i = 0; i < items.length; i += batchSize) {
      const batch = items.slice(i, i + batchSize);
      const batchResults = await Promise.all(batch.map(processor));
      results.push(...batchResults);
    }
    return results;
  };

  const loadAllMetrics = async () => {
    if (selectedVms.length === 0) return;
    
    setLoading(true);
    try {
      // Her metrik tipi için tüm seçili VM'lerden veri çek
      // Metrik tiplerini batch olarak işle (5'er 5'er)
      const results = await batchProcess(
        metricTypes,
        async (metric) => {
        try {
            // Her VM için metrikleri çek (VM'leri de batch olarak işle, 3'er 3'er)
            const vmResults = await batchProcess(
              selectedVms,
              async (vmName) => {
            try {
              // VM'nin vcenter_id'sini bul
              const vm = vms.find(v => v.name === vmName);
              const params: any = {
                metric_type: metric.key,
                time_range: timeRange,
              };
              if (selectedDatastores.length > 0) {
                params.datastores = selectedDatastores.join(',');
              }
              // vCenter ID parametresi ekle (eğer VM'nin vcenter_id'si varsa)
              if (vm && vm.vcenter_id) {
                params.vcenter_id = vm.vcenter_id;
              }

              const response = await api.get(`/vms/monitoring/metrics/${vmName}`, { params });
              return { vmName, data: response.data };
                } catch (error: any) {
                  // Timeout veya diğer hatalar için null döndür (hata mesajını logla)
                  const errorMsg = error?.response?.data?.detail || error?.message || 'Unknown error';
                  console.warn(`${vmName} - ${metric.key} yüklenemedi:`, errorMsg);
              return { vmName, data: null };
            }
              },
              3 // VM'leri 3'er 3'er işle (Prometheus'a fazla yük bindirmemek için)
            );
          
          // Tüm VM'lerin verilerini birleştir
          const allData: VMMetricData[] = [];
          let unit = '';
          vmResults.forEach((vmResult) => {
              // Error durumunda data null olabilir, kontrol et
              if (vmResult.data && !vmResult.data.error && vmResult.data.values && vmResult.data.values.length > 0) {
              allData.push({
                vmName: vmResult.vmName,
                timestamps: vmResult.data.timestamps,
                values: vmResult.data.values,
              });
              if (!unit && vmResult.data.unit) {
                unit = vmResult.data.unit;
              }
            }
          });

          return { key: metric.key, vmData: allData, unit };
        } catch (error) {
          console.error(`${metric.key} yüklenemedi:`, error);
          return { key: metric.key, vmData: [], unit: '' };
        }
        },
        5 // Metrik tiplerini 5'er 5'er işle
      );
      const metricsData: Record<string, MultiVMMetricData> = {};
      
      results.forEach((result) => {
        if (result.vmData && result.vmData.length > 0) {
          metricsData[result.key] = {
            vmData: result.vmData,
            unit: result.unit,
          };
        }
      });

      setMetrics(metricsData);
    } catch (error: any) {
      console.error('Metrikler yüklenemedi:', error);
    } finally {
      setLoading(false);
    }
  };

  const createPlotlyData = (metricKey: string): any[] => {
    const metric = metrics[metricKey];
    if (!metric || !metric.vmData || metric.vmData.length === 0) return [];

    // Her VM için ayrı bir trace oluştur
    return metric.vmData.map((vmData: VMMetricData, index: number) => {
      const vmColor = vmColors[index % vmColors.length];
      return {
        x: vmData.timestamps.map((ts: number) => new Date(ts)),
        y: vmData.values,
        type: 'scatter',
        mode: 'lines',
        name: vmData.vmName, // VM adı legend'da gösterilecek
        line: { 
          color: vmColor, 
          width: 1.5,
          shape: 'linear', // Grafana gibi düz çizgiler
        },
        fill: 'none', // Grafana'da genellikle dolu değil
        hovertemplate: '<b>' + vmData.vmName + '</b><br>' +
                       '<b>Time:</b> %{x|%Y-%m-%d %H:%M:%S}<br>' +
                       '<b>Value:</b> %{y:.2f} ' + metric.unit + '<br>' +
                       '<extra></extra>',
        showlegend: true,
      };
    });
  };

  const createPlotlyLayout = (title: string, yAxisTitle: string, metricKey: string): any => {
    // Theme'e göre renkler
    const isDark = actualMode === 'dark';
    const textColor = isDark ? '#d8d9da' : '#1f1f23';
    const gridColor = isDark ? 'rgba(255, 255, 255, 0.1)' : 'rgba(0, 0, 0, 0.1)';
    const bgColor = isDark ? '#1f1f23' : '#ffffff';
    const hoverBgColor = isDark ? 'rgba(0, 0, 0, 0.8)' : 'rgba(255, 255, 255, 0.95)';
    const hoverBorderColor = isDark ? 'rgba(255, 255, 255, 0.2)' : 'rgba(0, 0, 0, 0.2)';
    
    // Grafana benzeri görünüm - theme'e göre renkler
    return {
      // Title kaldırıldı - Paper component'inde Typography ile gösteriliyor
      xaxis: {
        title: {
          text: 'Time',
          font: { color: textColor, size: 12 },
        },
        type: 'date',
        showgrid: true,
        gridcolor: gridColor,
        zeroline: false,
        tickfont: { color: isDark ? '#8e8e93' : '#666666', size: 11 },
        linecolor: gridColor,
        showspikes: true,
        spikecolor: '#5794f2',
        spikethickness: 1,
        spikemode: 'across',
        spikedash: 'dot',
      },
      yaxis: {
        title: {
          text: yAxisTitle,
          font: { color: textColor, size: 12 },
        },
        showgrid: true,
        gridcolor: gridColor,
        zeroline: false,
        tickfont: { color: isDark ? '#8e8e93' : '#666666', size: 11 },
        linecolor: gridColor,
        showspikes: true,
        spikecolor: '#5794f2',
        spikethickness: 1,
        spikemode: 'across',
        spikedash: 'dot',
      },
      hovermode: 'x unified',
      hoverlabel: {
        bgcolor: hoverBgColor,
        bordercolor: hoverBorderColor,
        font: { color: textColor, size: 12 },
      },
      plot_bgcolor: 'rgba(0,0,0,0)',
      paper_bgcolor: bgColor,
      font: { color: textColor, family: 'Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif' },
      margin: { l: 60, r: 20, t: 10, b: 50 }, // Top margin azaltıldı (title kaldırıldı)
      showlegend: true,
      legend: {
        orientation: 'h',
        yanchor: 'bottom',
        y: -0.25,
        xanchor: 'right',
        x: 1,
        font: { color: textColor, size: 11 },
        bgcolor: 'rgba(0,0,0,0)',
        bordercolor: gridColor,
      },
      // Grafana benzeri tooltip ve hover
      dragmode: 'pan',
      selectdirection: 'h',
    };
  };

  const toggleFullscreen = (metricKey: string) => {
    const isCurrentlyFullscreen = !!(
      document.fullscreenElement ||
      (document as any).webkitFullscreenElement ||
      (document as any).mozFullScreenElement ||
      (document as any).msFullscreenElement
    );

    if (fullscreenChart === metricKey && isCurrentlyFullscreen) {
      // Fullscreen'den çık
      setFullscreenChart(null);
      try {
        if (document.exitFullscreen) {
          document.exitFullscreen();
        } else if ((document as any).webkitExitFullscreen) {
          (document as any).webkitExitFullscreen();
        } else if ((document as any).mozCancelFullScreen) {
          (document as any).mozCancelFullScreen();
        } else if ((document as any).msExitFullscreen) {
          (document as any).msExitFullscreen();
        }
      } catch (error) {
        console.warn('Fullscreen exit failed:', error);
        // State'i yine de temizle
        setFullscreenChart(null);
      }
    } else {
      // Fullscreen'e geç
      setFullscreenChart(metricKey);
      const element = document.documentElement;
      try {
        if (element.requestFullscreen) {
          element.requestFullscreen();
        } else if ((element as any).webkitRequestFullscreen) {
          (element as any).webkitRequestFullscreen();
        } else if ((element as any).mozRequestFullScreen) {
          (element as any).mozRequestFullScreen();
        } else if ((element as any).msRequestFullscreen) {
          (element as any).msRequestFullscreen();
        }
      } catch (error) {
        console.warn('Fullscreen request failed:', error);
        setFullscreenChart(null);
      }
    }
  };

  const handleManualRefresh = () => {
    loadAllMetrics();
  };

  return (
    <Box sx={{ p: 3 }}>
      <Paper sx={{ p: 3, mb: 3 }}>
        <Typography variant="h4" gutterBottom>
          {t('vmMonitoring.title')}
        </Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 3 }}>
          {t('vmMonitoring.description')}
        </Typography>

        <Grid container spacing={2} sx={{ mb: 2 }}>
          <Grid item xs={12} md={4}>
            <FormControl fullWidth>
              <InputLabel>{t('vmMonitoring.vcenter')}</InputLabel>
              <Select
                multiple
                value={selectedVcenters}
                onChange={(e: SelectChangeEvent<number[]>) => {
                  const value = e.target.value;
                  // value string[] veya number[] olabilir
                  const selected = typeof value === 'string' ? value : value;
                  setSelectedVcenters(typeof selected === 'string' ? [] : selected as number[]);
                }}
                label={t('vmMonitoring.vcenter')}
                renderValue={(selected) => {
                  if (selected.length === 0) {
                    return t('vmMonitoring.allVcenters');
                  }
                  if (selected.length === vcenters.length) {
                    return t('vmMonitoring.allVcenters');
                  }
                  if (selected.length === 1) {
                    const vc = vcenters.find(v => v.id === selected[0]);
                    return vc ? vc.name : '';
                  }
                  return `${selected.length} ${t('vmMonitoring.vcenter')}`;
                }}
              >
                {vcenters.map(vc => (
                  <MenuItem key={vc.id} value={vc.id}>
                    <Checkbox checked={selectedVcenters.includes(vc.id)} />
                    <ListItemText primary={vc.name} />
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
          </Grid>

          <Grid item xs={12} md={4}>
            <FormControl fullWidth>
              <InputLabel>{t('vmMonitoring.selectVm')}</InputLabel>
              <Select
                multiple
                value={selectedVms}
                onChange={(e: SelectChangeEvent<string[]>) => {
                  const value = e.target.value;
                  const selected = typeof value === 'string' ? value.split(',') : value;
                  setSelectedVms(selected);
                }}
                label={t('vmMonitoring.selectVm')}
                renderValue={(selected) => {
                  if (selected.length === 0) {
                    return <em>{t('vmMonitoring.selectVm')}</em>;
                  }
                  if (selected.length === 1) {
                    return selected[0];
                  }
                  return `${selected.length} ${t('vmMonitoring.vm')}`;
                }}
              >
                {vms.map(vm => (
                  <MenuItem key={vm.id} value={vm.name}>
                    <Checkbox checked={selectedVms.includes(vm.name)} />
                    <ListItemText primary={vm.name} />
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
          </Grid>

          <Grid item xs={12} md={4}>
            <FormControl fullWidth>
              <InputLabel>{t('vmMonitoring.datastore')}</InputLabel>
              <Select
                multiple
                value={selectedDatastores}
                onChange={(e: SelectChangeEvent<string[]>) => {
                  const value = e.target.value;
                  const selected = typeof value === 'string' ? value.split(',') : value;
                  setSelectedDatastores(selected);
                }}
                label={t('vmMonitoring.datastore')}
                renderValue={(selected) => {
                  if (selected.length === 0) {
                    return <em>{t('vmMonitoring.all')}</em>;
                  }
                  if (selected.length === filters.datastores.length) {
                    return t('vmMonitoring.all');
                  }
                  if (selected.length === 1) {
                    return selected[0];
                  }
                  return `${selected.length} ${t('vmMonitoring.datastore')}`;
                }}
              >
                {filters.datastores.map(ds => (
                  <MenuItem key={ds} value={ds}>
                    <Checkbox checked={selectedDatastores.includes(ds)} />
                    <ListItemText primary={ds} />
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
          </Grid>
        </Grid>

        <Grid container spacing={2} sx={{ mb: 2 }}>
          <Grid item xs={12} md={6}>
            <FormControl fullWidth>
              <InputLabel>{t('vmMonitoring.timeRange')}</InputLabel>
              <Select
                value={timeRange}
                onChange={(e: SelectChangeEvent) => setTimeRange(e.target.value)}
                label={t('vmMonitoring.timeRange')}
              >
                {timeRanges.map(tr => (
                  <MenuItem key={tr.value} value={tr.value}>{t(`vmMonitoring.timeRange.${tr.value}`)}</MenuItem>
                ))}
              </Select>
            </FormControl>
          </Grid>

          <Grid item xs={12} md={6}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 2 }}>
              <FormControl fullWidth>
                <InputLabel>{t('vmMonitoring.refreshInterval')}</InputLabel>
                <Select
                  value={refreshInterval}
                  onChange={(e: SelectChangeEvent) => setRefreshInterval(e.target.value)}
                  label={t('vmMonitoring.refreshInterval')}
                >
                  {refreshIntervals.map(ri => (
                    <MenuItem key={ri.value} value={String(ri.value)}>{t(`vmMonitoring.refreshInterval.${ri.value}`)}</MenuItem>
                  ))}
                </Select>
              </FormControl>
              <Tooltip title={t('vmMonitoring.manualRefresh')}>
                <IconButton onClick={handleManualRefresh} color="primary">
                  <RefreshIcon />
                </IconButton>
              </Tooltip>
            </Box>
          </Grid>
        </Grid>
      </Paper>

      {loading && !Object.keys(metrics).length && (
        <Box sx={{ display: 'flex', justifyContent: 'center', p: 4 }}>
          <CircularProgress />
        </Box>
      )}

      {selectedVms.length === 0 && (
        <Alert severity="info">Lütfen en az bir VM seçin</Alert>
      )}

      {selectedVms.length > 0 && Object.keys(metrics).length === 0 && !loading && (
        <Alert severity="warning">
          Seçilen VM'ler için metrik bulunamadı. VM'lerin çalışır durumda olduğundan ve Prometheus'ta metriklerin mevcut olduğundan emin olun.
        </Alert>
      )}

      <Grid container spacing={3}>
        {metricTypes.map((metric) => {
          const plotData = createPlotlyData(metric.key);
          if (!plotData || plotData.length === 0) return null;

          const isFullscreen = fullscreenChart === metric.key;
          const metricData = metrics[metric.key];

          return (
            <Grid item xs={12} md={6} key={metric.key}>
              <Paper
                sx={{
                  p: 2,
                  position: 'relative',
                  backgroundColor: actualMode === 'dark' ? '#1f1f23' : '#ffffff',
                  ...(isFullscreen && {
                    position: 'fixed',
                    top: 0,
                    left: 0,
                    right: 0,
                    bottom: 0,
                    zIndex: 9999,
                    width: '100vw',
                    height: '100vh',
                    m: 0,
                  }),
                }}
              >
                <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1 }}>
                  <Typography variant="h6">{metric.label}</Typography>
                  <Tooltip title={isFullscreen ? 'Tam Ekrandan Çık' : 'Tam Ekran'}>
                    <IconButton
                      size="small"
                      onClick={() => toggleFullscreen(metric.key)}
                    >
                      {isFullscreen ? <FullscreenExitIcon /> : <FullscreenIcon />}
                    </IconButton>
                  </Tooltip>
                </Box>
                {/* Seçili VM'leri göster */}
                {selectedVms.length > 0 && (
                  <Box sx={{ mb: 1, display: 'flex', flexWrap: 'wrap', gap: 0.5 }}>
                    <Typography variant="caption" color="text.secondary" sx={{ mr: 1 }}>
                      {t('vmMonitoring.selectedVms')}:
                    </Typography>
                    {selectedVms.map((vmName, idx) => (
                      <Box
                        key={vmName}
                        sx={{
                          display: 'inline-flex',
                          alignItems: 'center',
                          px: 1,
                          py: 0.25,
                          borderRadius: 1,
                          bgcolor: vmColors[idx % vmColors.length],
                          color: 'white',
                          fontSize: '0.75rem',
                        }}
                      >
                        {vmName}
                      </Box>
                    ))}
                  </Box>
                )}
                <Plot
                  data={plotData}
                  layout={createPlotlyLayout(
                    metric.label,
                    `${metric.label} (${metricData.unit})`,
                    metric.key
                  )}
                  config={{
                    displayModeBar: true,
                    displaylogo: false,
                    modeBarButtonsToRemove: ['lasso2d', 'select2d'],
                    toImageButtonOptions: {
                      format: 'png',
                      filename: `${metric.key}_${selectedVms.join('_')}`,
                      height: 600,
                      width: 1200,
                      scale: 1,
                    },
                    doubleClick: 'reset',
                    showTips: false,
                  }}
                  style={{
                    width: '100%',
                    height: isFullscreen ? 'calc(100vh - 100px)' : '400px',
                    backgroundColor: actualMode === 'dark' ? '#1f1f23' : '#ffffff',
                  }}
                  useResizeHandler={true}
                />
              </Paper>
            </Grid>
          );
        })}
      </Grid>
    </Box>
  );
};

export default VMMonitoring;

