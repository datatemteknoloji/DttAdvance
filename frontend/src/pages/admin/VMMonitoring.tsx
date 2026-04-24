import React, { useState, useEffect, useRef, useMemo, useCallback } from 'react';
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
  Checkbox,
  ListItemText,
  TextField,
  Autocomplete,
} from '@mui/material';
import {
  Fullscreen as FullscreenIcon,
  FullscreenExit as FullscreenExitIcon,
  Refresh as RefreshIcon,
} from '@mui/icons-material';
import api from '../../services/api';
import { useLanguage } from '../../contexts/LanguageContext';
import { useTheme } from '../../contexts/ThemeContext';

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

const SEARCH_DEBOUNCE_MS = 350;
const ALL_VCENTER_OPTION = '__all_vcenters__';
const ALL_HOST_OPTION = '__all_hosts__';

const VMMonitoring: React.FC = () => {
  const { t } = useLanguage();
  const { actualMode } = useTheme();
  const [vcenters, setVcenters] = useState<VCenter[]>([]);
  const [selectedVcenters, setSelectedVcenters] = useState<number[]>([]);
  const [vmOptions, setVmOptions] = useState<VM[]>([]);
  const [vmTotal, setVmTotal] = useState(0);
  const [selectedVms, setSelectedVms] = useState<VM[]>([]);
  const [vmSearchInput, setVmSearchInput] = useState('');
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [filters, setFilters] = useState<Filters>({
    datacenters: [],
    hosts: [],
    datastores: [],
  });
  const [selectedDatastores, setSelectedDatastores] = useState<string[]>([]);
  /** ESXi hosts (Prometheus host_name); empty = no host filter */
  const [selectedHosts, setSelectedHosts] = useState<string[]>([]);
  const [timeRange, setTimeRange] = useState<string>('1h');
  const [refreshInterval, setRefreshInterval] = useState<string>('300000');
  const [metrics, setMetrics] = useState<Record<string, MultiVMMetricData>>({});
  const [loading, setLoading] = useState(false);
  const [fullscreenChart, setFullscreenChart] = useState<string | null>(null);
  const refreshTimerRef = useRef<NodeJS.Timeout | null>(null);

  const metricTypes = useMemo(
    () => [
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
    ],
    []
  );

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

  const vmColors = [
    '#1f77b4', '#ff7f0e', '#2ca02c', '#d62728', '#9467bd',
    '#8c564b', '#e377c2', '#7f7f7f', '#bcbd22', '#17becf',
    '#aec7e8', '#ffbb78', '#98df8a', '#ff9896', '#c5b0d5',
    '#c49c94', '#f7b6d3', '#c7c7c7', '#dbdb8d', '#9edae5',
  ];

  useEffect(() => {
    const handleFullscreenChange = () => {
      const isFullscreen = !!(
        document.fullscreenElement ||
        (document as any).webkitFullscreenElement ||
        (document as any).mozFullScreenElement ||
        (document as any).msFullscreenElement
      );
      if (!isFullscreen && fullscreenChart) {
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

  useEffect(() => {
    loadVCenters();
  }, []);

  const loadFilters = useCallback(async () => {
    // vCenter listesi gecikse bile seçili ID'lerle /filters çağrılabilmeli; aksi halde host listesi boş kalır.
    if (selectedVcenters.length === 0) {
      setFilters((prev) => ({
        datacenters: prev.datacenters,
        hosts: [],
        datastores: [],
      }));
      return;
    }

    try {
      const params = {
        vcenter_ids: [...selectedVcenters].sort((a, b) => a - b).join(','),
      };
      const response = await api.get('/vms/monitoring/filters', { params });
      setFilters(response.data);
    } catch (error: any) {
      console.error('Filter listesi yüklenemedi:', error);
    }
  }, [selectedVcenters]);

  /** vCenter seçimi değişince host/VM seçimlerini sıfırla ve filtreleri yeniden yükle (sıra sabit). */
  useEffect(() => {
    setSelectedHosts([]);
    setSelectedVms([]);
    setVmOptions([]);
    setVmTotal(0);
    setVmSearchInput('');
    void loadFilters();
  }, [selectedVcenters, loadFilters]);

  const fetchVmPage = useCallback(
    async (search: string) => {
      if (selectedHosts.length === 0) {
        setVmOptions([]);
        setVmTotal(0);
        return;
      }
      try {
        const params: Record<string, string | number> = {
          page: 1,
          page_size: 50,
          power_state: 'poweredOn',
          hosts: selectedHosts.join(','),
        };
        if (selectedVcenters.length > 0 && selectedVcenters.length < vcenters.length) {
          params.vcenter_ids = selectedVcenters.join(',');
        }
        if (search.trim()) {
          params.q = search.trim();
        }
        const response = await api.get('/vms/monitoring/authorized-vms', { params });
        setVmOptions(response.data.vms || []);
        setVmTotal(response.data.total ?? 0);
      } catch (error) {
        console.error('VM arama yüklenemedi:', error);
      }
    },
    [selectedVcenters, vcenters.length, selectedHosts]
  );

  useEffect(() => {
    if (vcenters.length === 0) return;
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => {
      fetchVmPage(vmSearchInput);
    }, SEARCH_DEBOUNCE_MS);
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, [vmSearchInput, selectedVcenters, vcenters.length, selectedHosts, fetchVmPage]);

  useEffect(() => {
    setSelectedVms([]);
    setVmOptions([]);
    setVmTotal(0);
    setVmSearchInput('');
  }, [selectedHosts]);

  useEffect(() => {
    if (selectedVms.length === 0) {
      setMetrics({});
    }
  }, [selectedVms]);

  const loadVCenters = async () => {
    try {
      const response = await api.get('/vms/monitoring/vcenters');
      setVcenters(response.data.vcenters);
    } catch (error: any) {
      console.error('vCenter listesi yüklenemedi:', error);
    }
  };

  const loadAllMetrics = useCallback(async () => {
    if (selectedVms.length === 0) return;
    setLoading(true);
    try {
      const names = selectedVms.map((v) => v.name);
      const body: Record<string, unknown> = {
        vm_names: names,
        metric_types: metricTypes.map((m) => m.key),
        time_range: timeRange,
      };
      if (selectedDatastores.length > 0) {
        body.datastores = selectedDatastores.join(',');
      }
      const response = await api.post('/vms/monitoring/metrics/batch', body);
      const raw = response.data.metrics || {};
      const metricsData: Record<string, MultiVMMetricData> = {};
      metricTypes.forEach((mt) => {
        const block = raw[mt.key];
        if (!block || !block.series || !block.series.length) return;
        const vmData: VMMetricData[] = [];
        block.series.forEach((s: { vm_name: string; timestamps: number[]; values: number[] }) => {
          if (s.values && s.values.length > 0) {
            vmData.push({
              vmName: s.vm_name,
              timestamps: s.timestamps,
              values: s.values,
            });
          }
        });
        if (vmData.length > 0) {
          metricsData[mt.key] = {
            vmData,
            unit: block.unit || '',
          };
        }
      });
      setMetrics(metricsData);
    } catch (error: any) {
      console.error('Metrikler yüklenemedi:', error);
    } finally {
      setLoading(false);
    }
  }, [selectedVms, timeRange, selectedDatastores, metricTypes]);

  useEffect(() => {
    if (selectedVms.length > 0) {
      loadAllMetrics();
    }
  }, [selectedVms, timeRange, selectedDatastores, loadAllMetrics]);

  useEffect(() => {
    const intervalMs = Number(refreshInterval);
    if (selectedVms.length > 0 && intervalMs > 0) {
      if (refreshTimerRef.current) clearInterval(refreshTimerRef.current);
      refreshTimerRef.current = setInterval(() => {
        loadAllMetrics();
      }, intervalMs);
      return () => {
        if (refreshTimerRef.current) clearInterval(refreshTimerRef.current);
      };
    }
  }, [selectedVms, refreshInterval, loadAllMetrics]);

  const createPlotlyData = (metricKey: string): any[] => {
    const metric = metrics[metricKey];
    if (!metric || !metric.vmData || metric.vmData.length === 0) return [];
    return metric.vmData.map((vmData: VMMetricData, index: number) => {
      const vmColor = vmColors[index % vmColors.length];
      return {
        x: vmData.timestamps.map((ts: number) => new Date(ts)),
        y: vmData.values,
        type: 'scatter',
        mode: 'lines',
        name: vmData.vmName,
        line: { color: vmColor, width: 1.5, shape: 'linear' },
        fill: 'none',
        hovertemplate:
          '<b>' +
          vmData.vmName +
          '</b><br>' +
          '<b>Time:</b> %{x|%Y-%m-%d %H:%M:%S}<br>' +
          '<b>Value:</b> %{y:.2f} ' +
          metric.unit +
          '<br><extra></extra>',
        showlegend: true,
      };
    });
  };

  const createPlotlyLayout = (yAxisTitle: string, metricKey: string): any => {
    const isDark = actualMode === 'dark';
    const textColor = isDark ? '#d8d9da' : '#1f1f23';
    const gridColor = isDark ? 'rgba(255, 255, 255, 0.1)' : 'rgba(0, 0, 0, 0.1)';
    const bgColor = isDark ? '#1f1f23' : '#ffffff';
    const hoverBgColor = isDark ? 'rgba(0, 0, 0, 0.8)' : 'rgba(255, 255, 255, 0.95)';
    const hoverBorderColor = isDark ? 'rgba(255, 255, 255, 0.2)' : 'rgba(0, 0, 0, 0.2)';
    return {
      xaxis: {
        title: { text: 'Time', font: { color: textColor, size: 12 } },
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
        title: { text: yAxisTitle, font: { color: textColor, size: 12 } },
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
      font: {
        color: textColor,
        family: 'Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif',
      },
      margin: { l: 60, r: 20, t: 10, b: 50 },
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
      setFullscreenChart(null);
      try {
        if (document.exitFullscreen) document.exitFullscreen();
        else if ((document as any).webkitExitFullscreen) (document as any).webkitExitFullscreen();
        else if ((document as any).mozCancelFullScreen) (document as any).mozCancelFullScreen();
        else if ((document as any).msExitFullscreen) (document as any).msExitFullscreen();
      } catch {
        setFullscreenChart(null);
      }
    } else {
      setFullscreenChart(metricKey);
      const element = document.documentElement;
      try {
        if (element.requestFullscreen) element.requestFullscreen();
        else if ((element as any).webkitRequestFullscreen) (element as any).webkitRequestFullscreen();
        else if ((element as any).mozRequestFullScreen) (element as any).mozRequestFullScreen();
        else if ((element as any).msRequestFullscreen) (element as any).msRequestFullscreen();
      } catch {
        setFullscreenChart(null);
      }
    }
  };

  const selectedNames = selectedVms.map((v) => v.name);

  /** MUI multi-Select does not keep the "All" sentinel in `value`; second click often omits it in onChange — handle All explicitly. */
  const toggleAllVcentersSelection = useCallback(() => {
    const allIds = vcenters.map((vc) => vc.id);
    const alreadyAll =
      vcenters.length > 0 &&
      selectedVcenters.length === vcenters.length &&
      allIds.every((id) => selectedVcenters.includes(id));
    setSelectedVcenters(alreadyAll ? [] : allIds);
  }, [vcenters, selectedVcenters]);

  const toggleAllHostsSelection = useCallback(() => {
    const allH = filters.hosts;
    if (allH.length === 0) {
      setSelectedHosts([]);
      return;
    }
    const alreadyAll =
      selectedHosts.length === allH.length &&
      allH.every((h) => selectedHosts.includes(h)) &&
      selectedHosts.every((h) => allH.includes(h));
    setSelectedHosts(alreadyAll ? [] : [...allH]);
  }, [filters.hosts, selectedHosts]);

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
          <Grid item xs={12} md={3}>
            <FormControl fullWidth>
              <InputLabel>{t('vmMonitoring.vcenter')}</InputLabel>
              <Select
                multiple
                value={selectedVcenters}
                onChange={(e: SelectChangeEvent<number[]>) => {
                  const value = e.target.value;
                  const selected = typeof value === 'string' ? value.split(',') : value;
                  const selectedValues = selected as Array<number | string>;
                  setSelectedVcenters(
                    selectedValues
                      .filter((item) => item !== ALL_VCENTER_OPTION)
                      .map((item) => Number(item))
                      .filter((item) => Number.isFinite(item))
                  );
                }}
                label={t('vmMonitoring.vcenter')}
                renderValue={(selected) => {
                  if (selected.length === 0) {
                    return <em>{t('vmMonitoring.vcenterNone')}</em>;
                  }
                  if (selected.length === vcenters.length) {
                    return t('vmMonitoring.allVcenters');
                  }
                  if (selected.length === 1) {
                    const vc = vcenters.find((v) => v.id === selected[0]);
                    return vc ? vc.name : '';
                  }
                  return `${selected.length} ${t('vmMonitoring.vcenter')}`;
                }}
              >
                <MenuItem
                  value={ALL_VCENTER_OPTION}
                  onMouseDown={(e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    toggleAllVcentersSelection();
                  }}
                >
                  <Checkbox checked={selectedVcenters.length > 0 && selectedVcenters.length === vcenters.length} />
                  <ListItemText primary={t('vmMonitoring.all')} />
                </MenuItem>
                {vcenters.map((vc) => (
                  <MenuItem key={vc.id} value={vc.id}>
                    <Checkbox checked={selectedVcenters.includes(vc.id)} />
                    <ListItemText primary={vc.name} />
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
          </Grid>

          <Grid item xs={12} md={3}>
            <FormControl fullWidth>
              <InputLabel>{t('vmMonitoring.hosts')}</InputLabel>
              <Select
                multiple
                value={selectedHosts}
                onChange={(e: SelectChangeEvent<string[]>) => {
                  const v = e.target.value;
                  const selected = typeof v === 'string' ? v.split(',') : v;
                  setSelectedHosts((selected as string[]).filter((x) => x !== ALL_HOST_OPTION));
                }}
                label={t('vmMonitoring.hosts')}
                renderValue={(selected) => {
                  if (selected.length === 0) {
                    return <em>{t('vmMonitoring.hostNone')}</em>;
                  }
                  if (selected.length === filters.hosts.length) {
                    return t('vmMonitoring.all');
                  }
                  return (selected as string[]).join(', ');
                }}
              >
                <MenuItem
                  value={ALL_HOST_OPTION}
                  onMouseDown={(e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    toggleAllHostsSelection();
                  }}
                >
                  <Checkbox checked={selectedHosts.length > 0 && selectedHosts.length === filters.hosts.length} />
                  <ListItemText primary={t('vmMonitoring.all')} />
                </MenuItem>
                {filters.hosts.map((h) => (
                  <MenuItem key={h} value={h}>
                    <Checkbox checked={selectedHosts.indexOf(h) > -1} />
                    <ListItemText primary={h} />
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
          </Grid>

          <Grid item xs={12} md={3}>
            <Autocomplete
              multiple
              disabled={selectedHosts.length === 0}
              options={vmOptions}
              value={selectedVms}
              onChange={(_e, newValue) => setSelectedVms(newValue)}
              getOptionLabel={(option) => option.name}
              isOptionEqualToValue={(a, b) => a.name === b.name}
              inputValue={vmSearchInput}
              onInputChange={(_e, v, reason) => {
                if (reason === 'input') setVmSearchInput(v);
              }}
              onOpen={() => {
                if (selectedHosts.length > 0) fetchVmPage(vmSearchInput);
              }}
              filterOptions={(x) => x}
              renderInput={(params) => (
                <TextField
                  {...params}
                  label={t('vmMonitoring.selectVm')}
                  placeholder={
                    selectedHosts.length > 0 && vmTotal > 50 ? `${vmTotal} VM — arayın` : undefined
                  }
                  helperText={selectedHosts.length === 0 ? t('vmMonitoring.selectHostFirst') : undefined}
                />
              )}
              renderOption={(props, option) => (
                <li {...props} key={option.id}>
                  <Checkbox checked={selectedVms.some((s) => s.name === option.name)} style={{ marginRight: 8 }} />
                  {option.name}
                </li>
              )}
            />
          </Grid>

          <Grid item xs={12} md={3}>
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
                {filters.datastores.map((ds) => (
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
                {timeRanges.map((tr) => (
                  <MenuItem key={tr.value} value={tr.value}>
                    {t(`vmMonitoring.timeRange.${tr.value}`)}
                  </MenuItem>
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
                  {refreshIntervals.map((ri) => (
                    <MenuItem key={ri.value} value={String(ri.value)}>
                      {t(`vmMonitoring.refreshInterval.${ri.value}`)}
                    </MenuItem>
                  ))}
                </Select>
              </FormControl>
              <Tooltip title={t('vmMonitoring.manualRefresh')}>
                <IconButton onClick={() => loadAllMetrics()} color="primary">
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
        <Alert severity="info">
          {selectedHosts.length === 0
            ? t('vmMonitoring.selectHostFirst')
            : `${t('vmMonitoring.selectVm')}${
                vmTotal ? ` — (${vmTotal} ${t('vmMonitoring.poweredOnVmHint')})` : ''
              }`}
        </Alert>
      )}

      {selectedVms.length > 0 && Object.keys(metrics).length === 0 && !loading && (
        <Alert severity="warning">
          Seçilen VM'ler için metrik bulunamadı. VM'lerin çalışır durumda olduğundan ve Prometheus'ta
          metriklerin mevcut olduğundan emin olun.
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
                    <IconButton size="small" onClick={() => toggleFullscreen(metric.key)}>
                      {isFullscreen ? <FullscreenExitIcon /> : <FullscreenIcon />}
                    </IconButton>
                  </Tooltip>
                </Box>
                {selectedNames.length > 0 && (
                  <Box sx={{ mb: 1, display: 'flex', flexWrap: 'wrap', gap: 0.5 }}>
                    <Typography variant="caption" color="text.secondary" sx={{ mr: 1 }}>
                      {t('vmMonitoring.selectedVms')}:
                    </Typography>
                    {selectedNames.map((vmName, idx) => (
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
                  layout={createPlotlyLayout(`${metric.label} (${metricData.unit})`, metric.key)}
                  config={{
                    displayModeBar: true,
                    displaylogo: false,
                    modeBarButtonsToRemove: ['lasso2d', 'select2d'],
                    toImageButtonOptions: {
                      format: 'png',
                      filename: `${metric.key}_${selectedNames.join('_')}`,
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
