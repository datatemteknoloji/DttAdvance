import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  Box,
  Typography,
  Paper,
  Tabs,
  Tab,
  useTheme,
  Button,
  CircularProgress,
  Alert,
  TextField,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Chip,
  Card,
  CardContent,
  Grid,
  Tooltip,
  IconButton,
  Badge,
  Menu,
  MenuItem,
  TablePagination,
  LinearProgress,
  TableSortLabel,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Accordion,
  AccordionSummary,
  AccordionDetails,
  List,
  ListItem,
  ListItemText,
  Divider,
  Checkbox,
  FormControlLabel,
  Select,
} from '@mui/material';
import {
  Refresh as RefreshIcon,
  Security as SecurityIcon,
  Code as CodeIcon,
  Storage as StorageIcon,
  Lock as LockIcon,
  Computer as ComputerIcon,
  Info as InfoIcon,
  FileDownload as FileDownloadIcon,
  Search as SearchIcon,
  Delete as DeleteIcon,
  Visibility as VisibilityIcon,
} from '@mui/icons-material';
import api from '../../services/api';
import { useLanguage } from '../../contexts/LanguageContext';
import { useAuth } from '../../services/auth';
import { isDeveloper } from '../../utils/userUtils';

interface LogEntry {
  timestamp?: string;
  level?: string;
  message: string;
}

interface LogResponse {
  logs: LogEntry[];
  total_lines: number;
  service: string;
  log_type: string;
  page?: number;
  page_size?: number;
  total_pages?: number;
}

interface LogCountResponse {
  service: string;
  counts: {
    all: number;
    error: number;
    warning: number;
    info: number;
    debug: number;
  };
}

interface VulnerabilityScanResult {
  tool: string;
  status: string;
  vulnerabilities: any[];
  scan_date?: string;
  summary: any;
}

interface VulnerabilityScanResponse {
  frontend?: VulnerabilityScanResult;
  backend?: VulnerabilityScanResult;
  owasp_zap?: VulnerabilityScanResult;
  nuclei?: VulnerabilityScanResult;
  trivy?: VulnerabilityScanResult;
}

const DevTools: React.FC = () => {
  const { t, language } = useLanguage();
  const { user } = useAuth();
  const theme = useTheme();
  const [activeMainTab, setActiveMainTab] = useState(0);
  const [activeSubTab, setActiveSubTab] = useState(0);
  
  // Vulnerability Scanning
  // localStorage'dan cached data'yı yükle (sayfa değişikliklerinde korunması için)
  const getCachedVulnerabilityData = (): { data: VulnerabilityScanResponse | null, timestamp: number | null } => {
    try {
      const cached = localStorage.getItem('devTools_vulnerability_data');
      const cachedTimestamp = localStorage.getItem('devTools_vulnerability_timestamp');
      if (cached && cachedTimestamp) {
        const timestamp = parseInt(cachedTimestamp, 10);
        const CACHE_DURATION_MS = 4 * 60 * 1000; // 4 dakika
        if (Date.now() - timestamp < CACHE_DURATION_MS) {
          return { data: JSON.parse(cached), timestamp };
        }
      }
    } catch (error) {
      console.warn('Failed to load cached vulnerability data:', error);
    }
    return { data: null, timestamp: null };
  };
  
  const cachedData = getCachedVulnerabilityData();
  const [vulnerabilityData, setVulnerabilityData] = useState<VulnerabilityScanResponse | null>(cachedData.data);
  const [vulnerabilityLoading, setVulnerabilityLoading] = useState(false);
  const [vulnerabilityError, setVulnerabilityError] = useState('');
  const [vulnerabilityLastLoadedAt, setVulnerabilityLastLoadedAt] = useState<number | null>(cachedData.timestamp);
  const [exportMenuAnchor, setExportMenuAnchor] = useState<null | HTMLElement>(null);
  const [exporting, setExporting] = useState(false);
  const [scanHistory, setScanHistory] = useState<any[]>([]);
  const [scanHistoryLoading, setScanHistoryLoading] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [scanDetailsDialogOpen, setScanDetailsDialogOpen] = useState(false);
  const [selectedScanDetails, setSelectedScanDetails] = useState<VulnerabilityScanResponse | null>(null);
  const [scanDetailsLoading, setScanDetailsLoading] = useState(false);
  const [selectedScans, setSelectedScans] = useState<Set<number>>(new Set());
  const [scanMode, setScanMode] = useState<'passive' | 'active'>('passive');
  const [selectedTools, setSelectedTools] = useState<Set<string>>(new Set(['owasp_zap', 'nuclei', 'trivy']));
  
  // Confirmation Dialog
  const [confirmDialogOpen, setConfirmDialogOpen] = useState(false);
  const [confirmDialogConfig, setConfirmDialogConfig] = useState<{
    title: string;
    message: string;
    onConfirm: () => void;
  } | null>(null);
  
  // Logs
  const [selectedService, setSelectedService] = useState('backend');
  const [logLines, setLogLines] = useState(1000);
  const [logData, setLogData] = useState<LogResponse | null>(null);
  const [logLoading, setLogLoading] = useState(false);
  const [logError, setLogError] = useState('');
  const [logCounts, setLogCounts] = useState<Record<string, LogCountResponse['counts']>>({});
  const [logCountsLoading, setLogCountsLoading] = useState(false);
  const [searchTerm, setSearchTerm] = useState('');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(100);
  const [secondsBack, setSecondsBack] = useState<number | null>(null);
  const [orderBy, setOrderBy] = useState<'timestamp' | 'message'>('timestamp');
  const [order, setOrder] = useState<'asc' | 'desc'>('desc'); // desc = yeniden eskiye

  // Root/Developer kontrolü
  useEffect(() => {
    if (!isDeveloper(user)) {
      window.location.href = '/admin/dashboard';
    }
  }, [user]);

  // Timestamp formatını okunabilir hale getir
  // Örnek: "2026-01-12T15:03:48.315745440Z" -> "2026-01-12 15:03:48.315"
  // Açıklama: 
  // - T: Tarih ve saat arasındaki ayırıcı
  // - .315745440: Mikrosaniye (nanosaniye değil, sadece ilk 3 hanesi gösterilir)
  // - Z: UTC timezone (Zulu time)
  const formatTimestamp = (timestamp: string): string => {
    try {
      // ISO 8601 formatını parse et (örn: "2026-01-12T15:03:48.315745440Z")
      const date = new Date(timestamp);
      
      // Geçerli tarih kontrolü
      if (isNaN(date.getTime())) {
        return timestamp; // Parse edilemezse orijinali döndür
      }
      
      // Kullanıcı dostu format: "2026-01-12 15:03:48.315"
      const year = date.getFullYear();
      const month = String(date.getMonth() + 1).padStart(2, '0');
      const day = String(date.getDate()).padStart(2, '0');
      const hours = String(date.getHours()).padStart(2, '0');
      const minutes = String(date.getMinutes()).padStart(2, '0');
      const seconds = String(date.getSeconds()).padStart(2, '0');
      
      // Milliseconds (ilk 3 hane)
      const milliseconds = String(date.getMilliseconds()).padStart(3, '0');
      
      return `${year}-${month}-${day} ${hours}:${minutes}:${seconds}.${milliseconds}`;
    } catch (error) {
      return timestamp; // Hata durumunda orijinali döndür
    }
  };

  // Service mapping
  const serviceMap: Record<number, { services: string[], label: string }> = {
    1: { services: ['backend', 'frontend'], label: t('devTools.tab.applicationLogs') },
    2: { services: ['nginx', 'celery', 'postgresql', 'redis'], label: t('devTools.tab.infrastructureLogs') },
    3: { services: ['audit', 'security'], label: t('devTools.tab.securityLogs') },
    4: { services: ['docker', 'monitoring'], label: t('devTools.tab.systemLogs') },
  };

  // Log type tab'ları
  const logTypeTabs = ['all', 'error', 'warning', 'info', 'debug'];

  // Ana tab değiştiğinde service'i güncelle
  useEffect(() => {
    if (activeMainTab > 0 && activeMainTab <= 4) {
      const config = serviceMap[activeMainTab];
      if (config && !config.services.includes(selectedService)) {
        setSelectedService(config.services[0]);
      }
    }
  }, [activeMainTab]);

  // Log count'ları yükle
  const loadLogCounts = useCallback(async (service: string) => {
    if (!service) return;
    
    setLogCountsLoading(true);
    try {
      const response = await api.get('/dev-tools/logs/counts', {
        params: { service, lines: logLines },
      });
      setLogCounts((prev) => ({
        ...prev,
        [service]: response.data.counts,
      }));
    } catch (error) {
      console.error('Failed to load log counts:', error);
    } finally {
      setLogCountsLoading(false);
    }
  }, [logLines]);

  // Service değiştiğinde count'ları yükle
  useEffect(() => {
    if (activeMainTab > 0 && selectedService) {
      loadLogCounts(selectedService);
    }
  }, [selectedService, activeMainTab, loadLogCounts]);

  // Vulnerability scanning sonuçlarını yükle (DB'den) - conditional loading ile
  // Ref kullanarak conditional loading için state'leri takip ediyoruz (infinite loop önlemek için)
  // Ref'leri localStorage'dan yüklenen cached data ile initialize et
  const cachedDataForRef = getCachedVulnerabilityData();
  const vulnerabilityDataRef = useRef<VulnerabilityScanResponse | null>(cachedDataForRef.data);
  const vulnerabilityLastLoadedAtRef = useRef<number | null>(cachedDataForRef.timestamp);
  
  // Ref'leri state ile senkronize et
  useEffect(() => {
    vulnerabilityDataRef.current = vulnerabilityData;
  }, [vulnerabilityData]);
  
  useEffect(() => {
    vulnerabilityLastLoadedAtRef.current = vulnerabilityLastLoadedAt;
  }, [vulnerabilityLastLoadedAt]);
  
  const loadVulnerabilityData = useCallback(async (force: boolean = false) => {
    // Conditional loading: Eğer veri zaten varsa ve force=false ise yeniden yükleme
    // (Cache 5 dakika backend'de, burada da 4 dakika kontrol ediyoruz - kullanıcı deneyimi için)
    const CACHE_DURATION_MS = 4 * 60 * 1000; // 4 dakika
    const now = Date.now();
    
    // Ref'lerden oku (state'leri dependency array'e eklememek için)
    const cachedData = vulnerabilityDataRef.current;
    const cachedLastLoadedAt = vulnerabilityLastLoadedAtRef.current;
    
    if (!force && cachedData && cachedLastLoadedAt && (now - cachedLastLoadedAt < CACHE_DURATION_MS)) {
      // Veri zaten var ve cache süresi dolmamış, yeniden yükleme
      return;
    }
    
    setVulnerabilityLoading(true);
    setVulnerabilityError('');
    try {
      const response = await api.get('/dev-tools/vulnerability-scan');
      setVulnerabilityData(response.data);
      setVulnerabilityLastLoadedAt(now);
      // localStorage'a kaydet (sayfa değişikliklerinde korunması için)
      try {
        localStorage.setItem('devTools_vulnerability_data', JSON.stringify(response.data));
        localStorage.setItem('devTools_vulnerability_timestamp', now.toString());
      } catch (storageError) {
        console.warn('Failed to cache vulnerability data:', storageError);
      }
    } catch (error: any) {
      setVulnerabilityError(error.response?.data?.detail || 'Failed to load vulnerability data');
    } finally {
      setVulnerabilityLoading(false);
    }
  }, []); // Empty dependency array - ref'ler kullanıldığı için güvenli

  // Polling için ref ve state
  const pollingIntervalRef = useRef<NodeJS.Timeout | null>(null);
  const [isPolling, setIsPolling] = useState(false);

  // Polling'i durdur
  const stopPolling = useCallback(() => {
    if (pollingIntervalRef.current) {
      clearInterval(pollingIntervalRef.current);
      pollingIntervalRef.current = null;
    }
    setIsPolling(false);
  }, []);

  // Polling mekanizması - scan running durumunda periyodik kontrol
  const startPolling = useCallback(() => {
    // Eğer zaten polling yapılıyorsa, yeni başlatma
    if (pollingIntervalRef.current) {
      return;
    }

    setIsPolling(true);
    const POLLING_INTERVAL_MS = 5000; // 5 saniyede bir kontrol et
    const MAX_POLLING_DURATION_MS = 30 * 60 * 1000; // 30 dakika timeout
    const startTime = Date.now();

    pollingIntervalRef.current = setInterval(async () => {
      // Timeout kontrolü
      if (Date.now() - startTime > MAX_POLLING_DURATION_MS) {
        console.warn('Vulnerability scan polling timeout (30 minutes)');
        if (pollingIntervalRef.current) {
          clearInterval(pollingIntervalRef.current);
          pollingIntervalRef.current = null;
        }
        setIsPolling(false);
        setVulnerabilityError(t('devTools.vulnerabilityScanning.pollingTimeout'));
        return;
      }

      try {
        // Scan history'yi yükle (en son scan'in status'ünü kontrol etmek için)
        const historyResponse = await api.get('/dev-tools/vulnerability-scan/history', {
          params: { skip: 0, limit: 1 }
        });
        
        const latestScan = historyResponse.data.scans?.[0];
        if (latestScan) {
          // En son scan'in status'ü completed veya failed ise polling'i durdur
          if (latestScan.status === 'completed' || latestScan.status === 'failed') {
            console.log('Vulnerability scan completed, stopping polling');
            if (pollingIntervalRef.current) {
              clearInterval(pollingIntervalRef.current);
              pollingIntervalRef.current = null;
            }
            setIsPolling(false);
            // Sonuçları yükle
            await loadVulnerabilityData(true);
            // Scan history'yi güncelle (doğrudan API çağrısı yapıyoruz, loadScanHistory dependency'si yok)
            try {
              const fullHistoryResponse = await api.get('/dev-tools/vulnerability-scan/history', {
                params: { skip: 0, limit: 20 }
              });
              setScanHistory(fullHistoryResponse.data.scans || []);
            } catch (historyError) {
              console.error('Failed to load scan history:', historyError);
            }
            return;
          }
        }

        // Scan hala running ise, vulnerability data'yı da güncelle (progress için)
        await loadVulnerabilityData(true);
      } catch (error) {
        console.error('Polling error:', error);
        // Polling hatası olsa bile devam et (network geçici sorunları olabilir)
      }
    }, POLLING_INTERVAL_MS);
  }, [loadVulnerabilityData, t]);

  // Component unmount'ta polling'i temizle
  useEffect(() => {
    return () => {
      stopPolling();
    };
  }, [stopPolling]);

  // Manual scan başlat
  const runVulnerabilityScan = async () => {
    setScanning(true);
    setVulnerabilityError('');
    try {
      // Tool seçimi parametresi oluştur
      const toolsParam = Array.from(selectedTools).join(',');
      const url = `/dev-tools/vulnerability-scan/run?scan_mode=${scanMode}${toolsParam ? `&tools=${toolsParam}` : ''}`;
      
      const response = await api.post(url);
      // Scan başlatıldı, localStorage cache'ini temizle (yeni scan başladı)
      try {
        localStorage.removeItem('devTools_vulnerability_data');
        localStorage.removeItem('devTools_vulnerability_timestamp');
      } catch (storageError) {
        console.warn('Failed to clear vulnerability cache:', storageError);
      }
      
      // İlk yükleme - 3 saniye sonra (scan başlamış olur)
      setTimeout(async () => {
        await loadVulnerabilityData(true); // Force reload
        loadScanHistory();
        setScanning(false);
        
        // Polling başlat - scan running durumunda periyodik kontrol
        startPolling();
      }, 3000);
    } catch (error: any) {
      setVulnerabilityError(error.response?.data?.detail || 'Failed to start scan');
      setScanning(false);
      stopPolling();
    }
  };
  
  // Tool seçimi toggle
  const toggleTool = (tool: string) => {
    setSelectedTools(prev => {
      const newSet = new Set(prev);
      if (newSet.has(tool)) {
        newSet.delete(tool);
      } else {
        newSet.add(tool);
      }
      return newSet;
    });
  };
  
  // Confirmation dialog helper
  const showConfirmDialog = (title: string, message: string, onConfirm: () => void) => {
    setConfirmDialogConfig({ title, message, onConfirm });
    setConfirmDialogOpen(true);
  };
  
  // Confirmation dialog handler
  const handleConfirm = () => {
    if (confirmDialogConfig) {
      confirmDialogConfig.onConfirm();
      setConfirmDialogOpen(false);
      setConfirmDialogConfig(null);
    }
  };
  
  // Seçili tarama kayıtlarını sil
  const deleteAllScans = async () => {
    if (selectedScans.size === 0) {
      return;
    }
    
    const scanIds = Array.from(selectedScans);
    const count = scanIds.length;
    
    showConfirmDialog(
      t('devTools.vulnerabilityScanning.confirmDeleteSelected', { count }),
      language === 'tr' 
        ? `${count} adet tarama kaydını silmek istediğinize emin misiniz?`
        : `Are you sure you want to delete ${count} scan record(s)?`,
      async () => {
        try {
          // POST body olarak scan_ids gönder
          const response = await api.post('/dev-tools/vulnerability-scan/delete-selected', scanIds);
          // localStorage cache'ini temizle (scan'ler silindi)
          try {
            localStorage.removeItem('devTools_vulnerability_data');
            localStorage.removeItem('devTools_vulnerability_timestamp');
          } catch (storageError) {
            console.warn('Failed to clear vulnerability cache:', storageError);
          }
          // Scan geçmişini yeniden yükle
          loadScanHistory();
          loadVulnerabilityData(true); // Force reload
          setSelectedScans(new Set());
        } catch (error: any) {
          setVulnerabilityError(error.response?.data?.detail || 'Failed to delete selected scans');
        }
      }
    );
  };

  // Scan geçmişini yükle
  const loadScanHistory = useCallback(async () => {
    setScanHistoryLoading(true);
    try {
      const response = await api.get('/dev-tools/vulnerability-scan/history', {
        params: { skip: 0, limit: 20 }
      });
      setScanHistory(response.data.scans || []);
    } catch (error: any) {
      console.error('Failed to load scan history:', error);
    } finally {
      setScanHistoryLoading(false);
    }
  }, []);

  // Scan detaylarını yükle
  const loadScanDetails = async (scanId: number) => {
    setScanDetailsLoading(true);
    try {
      const response = await api.get(`/dev-tools/vulnerability-scan/${scanId}/details`);
      setSelectedScanDetails(response.data.results);
      setScanDetailsDialogOpen(true);
    } catch (error: any) {
      setVulnerabilityError(error.response?.data?.detail || 'Failed to load scan details');
    } finally {
      setScanDetailsLoading(false);
    }
  };

  // Takılı scan'leri temizle
  const cleanupStuckScans = async () => {
    showConfirmDialog(
      t('devTools.vulnerabilityScanning.confirmCleanup'),
      language === 'tr'
        ? 'Takılı tarama kayıtlarını temizlemek istediğinize emin misiniz?'
        : 'Are you sure you want to cleanup stuck scan records?',
      async () => {
        try {
          const response = await api.post('/dev-tools/vulnerability-scan/cleanup-stuck');
          // localStorage cache'ini temizle (scan'ler temizlendi)
          try {
            localStorage.removeItem('devTools_vulnerability_data');
            localStorage.removeItem('devTools_vulnerability_timestamp');
          } catch (storageError) {
            console.warn('Failed to clear vulnerability cache:', storageError);
          }
          // Scan geçmişini ve vulnerability data'yı yenile
          loadScanHistory();
          loadVulnerabilityData(true);
          // Başarı mesajı göster
          setVulnerabilityError(''); // Error state'i temizle
          alert(t('devTools.vulnerabilityScanning.cleanupSuccess', { count: response.data.cleaned_count || 0 }));
        } catch (error: any) {
          setVulnerabilityError(error.response?.data?.detail || 'Failed to cleanup stuck scans');
        }
      }
    );
  };

  // Scan sil - takılı scan'leri otomatik temizle
  const deleteScan = async (scanId: number) => {
    showConfirmDialog(
      t('devTools.vulnerabilityScanning.confirmDelete'),
      language === 'tr'
        ? 'Bu tarama kaydını silmek istediğinize emin misiniz?'
        : 'Are you sure you want to delete this scan record?',
      async () => {
        try {
          // Önce takılı scan'leri temizle (10 dakikadan eski running/pending scan'ler)
          try {
            await api.post('/dev-tools/vulnerability-scan/cleanup-stuck');
          } catch (cleanupError) {
            // Cleanup hatası kritik değil, devam et
            console.warn('Cleanup stuck scans failed:', cleanupError);
          }
          
          // Sonra seçilen scan'i sil
          await api.delete(`/dev-tools/vulnerability-scan/${scanId}`);
          
          // localStorage cache'ini temizle (scan silindi)
          try {
            localStorage.removeItem('devTools_vulnerability_data');
            localStorage.removeItem('devTools_vulnerability_timestamp');
          } catch (storageError) {
            console.warn('Failed to clear vulnerability cache:', storageError);
          }
          
          // Scan geçmişini yeniden yükle
          loadScanHistory();
          // Eğer silinen scan en son scan ise, vulnerability data'yı da yenile
          loadVulnerabilityData(true); // Force reload
        } catch (error: any) {
          setVulnerabilityError(error.response?.data?.detail || 'Failed to delete scan');
        }
      }
    );
  };

  // Logları yükle
  const loadLogs = useCallback(async () => {
    if (!selectedService) return;
    
    setLogLoading(true);
    setLogError('');
    try {
      const logType = logTypeTabs[activeSubTab];
      const params: any = {
        service: selectedService,
        log_type: logType,
        lines: logLines,
        page: page,
        page_size: pageSize,
        order_by: orderBy,
        order: order,
      };
      
      if (searchTerm) {
        params.search = searchTerm;
      }
      
      if (secondsBack) {
        params.seconds_back = secondsBack;
      }
      
      const response = await api.get('/dev-tools/logs', { params });
      setLogData(response.data);
      
      // Count'ları güncelle (sadece search ve seconds_back yoksa)
      if (!searchTerm && !secondsBack) {
        setLogCounts((prev) => {
          const counts = prev[selectedService] || { all: 0, error: 0, warning: 0, info: 0, debug: 0 };
          return {
            ...prev,
            [selectedService]: {
              ...counts,
              [logType]: response.data.total_lines,
            },
          };
        });
      }
    } catch (error: any) {
      setLogError(error.response?.data?.detail || 'Failed to load logs');
    } finally {
      setLogLoading(false);
    }
  }, [selectedService, activeSubTab, logLines, page, pageSize, searchTerm, secondsBack, orderBy, order]);

  // Vulnerability export
  const handleExport = async (format: string) => {
    setExportMenuAnchor(null);
    setExporting(true);
    try {
      // Seçili scan'ler varsa onları export et, yoksa latest scan'i export et
      const scanIds = selectedScans.size > 0 ? Array.from(selectedScans) : null;
      
      if (scanIds && scanIds.length > 0) {
        // Multiple scan export - her biri için ayrı dosya indir
        for (const scanId of scanIds) {
          try {
            const response = await api.post(
              `/dev-tools/vulnerability-scan/export?format=${format}&scan_id=${scanId}`,
              {},
              { responseType: 'blob' }
            );
            
            // Blob'u indir
            const url = window.URL.createObjectURL(new Blob([response.data]));
            const link = document.createElement('a');
            link.href = url;
            link.setAttribute('download', `vulnerability-scan-${scanId}-${new Date().toISOString().split('T')[0]}.${format}`);
            document.body.appendChild(link);
            link.click();
            link.remove();
            window.URL.revokeObjectURL(url);
          } catch (error: any) {
            console.error(`Failed to export scan ${scanId}:`, error);
          }
        }
      } else {
        // Latest scan export
        const response = await api.post(
          `/dev-tools/vulnerability-scan/export?format=${format}`,
          {},
          { responseType: 'blob' }
        );
        
        // Blob'u indir
        const url = window.URL.createObjectURL(new Blob([response.data]));
        const link = document.createElement('a');
        link.href = url;
        link.setAttribute('download', `vulnerability-scan-${new Date().toISOString().split('T')[0]}.${format}`);
        document.body.appendChild(link);
        link.click();
        link.remove();
        window.URL.revokeObjectURL(url);
      }
    } catch (error: any) {
      setVulnerabilityError(error.response?.data?.detail || 'Failed to export report');
    } finally {
      setExporting(false);
    }
  };

  // Search debounce (500ms) - sadece search değiştiğinde
  useEffect(() => {
    if (activeMainTab > 0 && selectedService) {
      const timer = setTimeout(() => {
        setPage(1); // Search yapıldığında sayfayı sıfırla
        loadLogs();
      }, 500);
      
      return () => clearTimeout(timer);
    }
  }, [searchTerm]);

      // Tab, service, log type, page, pageSize, secondsBack, logLines, orderBy, order değiştiğinde yükle
      useEffect(() => {
        if (activeMainTab === 0) {
          loadVulnerabilityData();
          loadScanHistory();
        } else if (activeMainTab > 0 && selectedService) {
      // Search debounce'u beklemek için searchTerm değişikliklerini buraya dahil etme
      loadLogs();
    }
  }, [activeMainTab, activeSubTab, selectedService, page, pageSize, secondsBack, logLines, orderBy, order]);

  // Sıralama değiştiğinde sayfayı sıfırla
  const handleSort = (property: 'timestamp' | 'message') => {
    const isAsc = orderBy === property && order === 'asc';
    setOrder(isAsc ? 'desc' : 'asc');
    setOrderBy(property);
    setPage(1);
  };

  // Service değiştiğinde sayfayı sıfırla
  useEffect(() => {
    if (activeMainTab > 0) {
      setPage(1);
    }
  }, [selectedService, activeMainTab]);

  const renderVulnerabilityScanning = () => {
    return (
      <Box>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 3 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <Typography variant="h6">{t('devTools.vulnerabilityScanning.title')}</Typography>
            <Tooltip title={t('devTools.vulnerabilityScanning.refresh')} arrow>
              <IconButton
                size="small"
                onClick={() => loadVulnerabilityData(true)}
                disabled={vulnerabilityLoading}
                color="primary"
              >
                {vulnerabilityLoading ? <CircularProgress size={20} /> : <RefreshIcon />}
              </IconButton>
            </Tooltip>
          </Box>
          <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
            <Box sx={{ display: 'flex', gap: 2 }}>
                <Tooltip title={t('devTools.vulnerabilityScanning.owaspZap.description')} arrow enterDelay={300}>
                  <FormControlLabel
                    control={
                      <Checkbox
                        checked={selectedTools.has('owasp_zap')}
                        onChange={() => toggleTool('owasp_zap')}
                        size="small"
                      />
                    }
                    label={t('devTools.vulnerabilityScanning.owaspZap')}
                  />
                </Tooltip>
                <Tooltip title={t('devTools.vulnerabilityScanning.nuclei.description')} arrow enterDelay={300}>
                  <FormControlLabel
                    control={
                      <Checkbox
                        checked={selectedTools.has('nuclei')}
                        onChange={() => toggleTool('nuclei')}
                        size="small"
                      />
                    }
                    label={t('devTools.vulnerabilityScanning.nuclei')}
                  />
                </Tooltip>
                <Tooltip title={t('devTools.vulnerabilityScanning.trivy.description')} arrow enterDelay={300}>
                  <FormControlLabel
                    control={
                      <Checkbox
                        checked={selectedTools.has('trivy')}
                        onChange={() => toggleTool('trivy')}
                        size="small"
                      />
                    }
                    label={t('devTools.vulnerabilityScanning.trivy')}
                  />
                </Tooltip>
            </Box>
            <Select
              value={scanMode}
              onChange={(e) => setScanMode(e.target.value as 'passive' | 'active')}
              size="small"
              sx={{ minWidth: 120 }}
            >
              <MenuItem value="passive">{t('devTools.vulnerabilityScanning.passive')}</MenuItem>
              <MenuItem value="active">{t('devTools.vulnerabilityScanning.active')}</MenuItem>
            </Select>
            {scanMode === 'active' && (
              <Tooltip title={t('devTools.vulnerabilityScanning.activeWarning')}>
                <InfoIcon color="warning" fontSize="small" />
              </Tooltip>
            )}
            <Button
              variant="contained"
              startIcon={scanning ? <CircularProgress size={20} /> : <RefreshIcon />}
              onClick={runVulnerabilityScan}
              disabled={scanning || vulnerabilityLoading || selectedTools.size === 0}
            >
              {scanning ? t('devTools.vulnerabilityScanning.scanning') : t('devTools.vulnerabilityScanning.scanNow')}
            </Button>
          </Box>
        </Box>

        {vulnerabilityError && (
          <Alert severity="error" sx={{ mb: 2 }}>{vulnerabilityError}</Alert>
        )}

        {vulnerabilityLoading && !vulnerabilityData && (
          <Box sx={{ display: 'flex', justifyContent: 'center', p: 4 }}>
            <CircularProgress />
          </Box>
        )}

        {!vulnerabilityLoading && vulnerabilityData && (
          <Grid container spacing={2}>
            {/* Frontend */}
            {vulnerabilityData.frontend && (
              <Grid item xs={12} md={6}>
                <Card>
                  <CardContent>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
                      <Typography variant="h6">
                        {t('devTools.vulnerabilityScanning.frontend')}
                      </Typography>
                      <Tooltip title={t('devTools.vulnerabilityScanning.npmAudit.description')} arrow>
                        <IconButton size="small" sx={{ p: 0.5 }}>
                          <InfoIcon fontSize="small" />
                        </IconButton>
                      </Tooltip>
                    </Box>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
                      <Typography variant="body2" sx={{ fontWeight: 500 }}>
                        {t('devTools.vulnerabilityScanning.status')}:
                      </Typography>
                      <Chip
                        label={vulnerabilityData.frontend.status}
                        size="small"
                        color={
                          vulnerabilityData.frontend.status === 'completed' ? 'success' :
                          vulnerabilityData.frontend.status === 'running' ? 'info' :
                          vulnerabilityData.frontend.status === 'failed' ? 'error' : 'default'
                        }
                        sx={{
                          fontWeight: 600,
                          ...(theme.palette.mode === 'dark' && {
                            '&.MuiChip-colorSuccess': {
                              backgroundColor: '#2e7d32',
                              color: '#ffffff',
                              border: '1px solid #4caf50',
                            },
                            '&.MuiChip-colorInfo': {
                              backgroundColor: '#0288d1',
                              color: '#ffffff',
                              border: '1px solid #03a9f4',
                            },
                            '&.MuiChip-colorError': {
                              backgroundColor: '#d32f2f',
                              color: '#ffffff',
                              border: '1px solid #f44336',
                            },
                            '&.MuiChip-colorDefault': {
                              backgroundColor: theme.palette.grey[500],
                              color: theme.palette.common.white,
                              border: `1px solid ${theme.palette.grey[400]}`,
                            },
                          }),
                        }}
                      />
                    </Box>
                    {vulnerabilityData.frontend.summary && (
                      <Box sx={{ mt: 2 }}>
                        <Typography variant="body2">
                          {t('devTools.vulnerabilityScanning.total')}: {vulnerabilityData.frontend.summary.total || 0}
                        </Typography>
                        <Typography variant="body2">
                          {t('devTools.vulnerabilityScanning.critical')}: {vulnerabilityData.frontend.summary.critical || 0}
                        </Typography>
                        <Typography variant="body2">
                          {t('devTools.vulnerabilityScanning.high')}: {vulnerabilityData.frontend.summary.high || 0}
                        </Typography>
                      </Box>
                    )}
                  </CardContent>
                </Card>
              </Grid>
            )}

            {/* Backend */}
            {vulnerabilityData.backend && (
              <Grid item xs={12} md={6}>
                <Card>
                  <CardContent>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
                      <Typography variant="h6">
                        {t('devTools.vulnerabilityScanning.backend')}
                      </Typography>
                      <Tooltip title={t('devTools.vulnerabilityScanning.pipAudit.description')} arrow>
                        <IconButton size="small" sx={{ p: 0.5 }}>
                          <InfoIcon fontSize="small" />
                        </IconButton>
                      </Tooltip>
                    </Box>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
                      <Typography variant="body2" sx={{ fontWeight: 500 }}>
                        {t('devTools.vulnerabilityScanning.status')}:
                      </Typography>
                      <Chip
                        label={vulnerabilityData.backend.status}
                        size="small"
                        color={
                          vulnerabilityData.backend.status === 'completed' ? 'success' :
                          vulnerabilityData.backend.status === 'running' ? 'info' :
                          vulnerabilityData.backend.status === 'failed' ? 'error' : 'default'
                        }
                        sx={{
                          fontWeight: 600,
                          ...(theme.palette.mode === 'dark' && {
                            '&.MuiChip-colorSuccess': {
                              backgroundColor: '#2e7d32',
                              color: '#ffffff',
                              border: '1px solid #4caf50',
                            },
                            '&.MuiChip-colorInfo': {
                              backgroundColor: '#0288d1',
                              color: '#ffffff',
                              border: '1px solid #03a9f4',
                            },
                            '&.MuiChip-colorError': {
                              backgroundColor: '#d32f2f',
                              color: '#ffffff',
                              border: '1px solid #f44336',
                            },
                            '&.MuiChip-colorDefault': {
                              backgroundColor: theme.palette.grey[500],
                              color: theme.palette.common.white,
                              border: `1px solid ${theme.palette.grey[400]}`,
                            },
                          }),
                        }}
                      />
                    </Box>
                    {vulnerabilityData.backend.summary && (
                      <Box sx={{ mt: 2 }}>
                        <Typography variant="body2">
                          {t('devTools.vulnerabilityScanning.total')}: {vulnerabilityData.backend.summary.total || 0}
                        </Typography>
                      </Box>
                    )}
                  </CardContent>
                </Card>
              </Grid>
            )}

            {/* OWASP ZAP */}
            <Grid item xs={12} md={4}>
              <Card sx={{ height: '100%' }}>
                <CardContent>
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
                    <Typography variant="h6">
                      {t('devTools.vulnerabilityScanning.owaspZap')}
                    </Typography>
                    <Tooltip title={t('devTools.vulnerabilityScanning.owaspZap.description')} arrow>
                      <IconButton size="small" sx={{ p: 0.5 }}>
                        <InfoIcon fontSize="small" />
                      </IconButton>
                    </Tooltip>
                  </Box>
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2 }}>
                    {vulnerabilityData.owasp_zap ? (
                      <>
                        <Typography variant="body2" sx={{ fontWeight: 500 }}>
                          {t('devTools.vulnerabilityScanning.status')}:
                        </Typography>
                        <Chip
                          label={vulnerabilityData.owasp_zap.status}
                          size="small"
                          color={
                            vulnerabilityData.owasp_zap.status === 'completed' ? 'success' :
                            vulnerabilityData.owasp_zap.status === 'running' ? 'info' :
                            vulnerabilityData.owasp_zap.status === 'failed' ? 'error' : 'default'
                          }
                          sx={{
                            fontWeight: 600,
                            ...(theme.palette.mode === 'dark' && {
                              '&.MuiChip-colorSuccess': {
                                backgroundColor: '#2e7d32',
                                color: '#ffffff',
                                border: '1px solid #4caf50',
                              },
                              '&.MuiChip-colorInfo': {
                                backgroundColor: '#0288d1',
                                color: '#ffffff',
                                border: '1px solid #03a9f4',
                              },
                              '&.MuiChip-colorError': {
                                backgroundColor: '#d32f2f',
                                color: '#ffffff',
                                border: '1px solid #f44336',
                              },
                              '&.MuiChip-colorDefault': {
                                backgroundColor: theme.palette.grey[500],
                                color: theme.palette.common.white,
                                border: `1px solid ${theme.palette.grey[400]}`,
                              },
                            }),
                          }}
                        />
                      </>
                    ) : (
                      <Typography variant="body2" color="text.secondary">
                        {t('devTools.vulnerabilityScanning.noResults')}
                      </Typography>
                    )}
                  </Box>
                  {vulnerabilityData.owasp_zap && vulnerabilityData.owasp_zap.summary && (
                    <Box sx={{ mt: 2 }}>
                      <Typography variant="body2" sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                        <span>{language === 'tr' ? 'K' : 'C'}:{vulnerabilityData.owasp_zap.summary.critical || 0}</span>
                        <span>{language === 'tr' ? 'Y' : 'H'}:{vulnerabilityData.owasp_zap.summary.high || 0}</span>
                        <span>{language === 'tr' ? 'O' : 'M'}:{vulnerabilityData.owasp_zap.summary.medium || 0}</span>
                        <span>{language === 'tr' ? 'D' : 'L'}:{vulnerabilityData.owasp_zap.summary.low || 0}</span>
                      </Typography>
                      <Typography variant="body2" sx={{ mt: 1 }}>
                        {t('devTools.vulnerabilityScanning.total')}: {vulnerabilityData.owasp_zap.summary.total || 0}
                      </Typography>
                    </Box>
                  )}
                </CardContent>
              </Card>
            </Grid>

            {/* Nuclei */}
            <Grid item xs={12} md={4}>
              <Card sx={{ height: '100%' }}>
                  <CardContent>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
                      <Typography variant="h6">
                        {t('devTools.vulnerabilityScanning.nuclei')}
                      </Typography>
                      <Tooltip title={t('devTools.vulnerabilityScanning.nuclei.description')} arrow>
                        <IconButton size="small" sx={{ p: 0.5 }}>
                          <InfoIcon fontSize="small" />
                        </IconButton>
                      </Tooltip>
                    </Box>
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2 }}>
                      {vulnerabilityData.nuclei ? (
                        <>
                          <Typography variant="body2" sx={{ fontWeight: 500 }}>
                            {t('devTools.vulnerabilityScanning.status')}:
                          </Typography>
                          <Chip
                            label={vulnerabilityData.nuclei.status}
                            size="small"
                            color={
                              vulnerabilityData.nuclei.status === 'completed' ? 'success' :
                              vulnerabilityData.nuclei.status === 'running' ? 'info' :
                              vulnerabilityData.nuclei.status === 'failed' ? 'error' : 'default'
                            }
                            sx={{
                              fontWeight: 600,
                              ...(theme.palette.mode === 'dark' && {
                                '&.MuiChip-colorSuccess': {
                                  backgroundColor: '#2e7d32',
                                  color: '#ffffff',
                                  border: '1px solid #4caf50',
                                },
                                '&.MuiChip-colorInfo': {
                                  backgroundColor: '#0288d1',
                                  color: '#ffffff',
                                  border: '1px solid #03a9f4',
                                },
                                '&.MuiChip-colorError': {
                                  backgroundColor: '#d32f2f',
                                  color: '#ffffff',
                                  border: '1px solid #f44336',
                                },
                                '&.MuiChip-colorDefault': {
                                  backgroundColor: theme.palette.grey[500],
                                  color: theme.palette.common.white,
                                  border: `1px solid ${theme.palette.grey[400]}`,
                                },
                              }),
                            }}
                          />
                        </>
                      ) : (
                        <Typography variant="body2" color="text.secondary">
                          {t('devTools.vulnerabilityScanning.noResults')}
                        </Typography>
                      )}
                    </Box>
                    {vulnerabilityData.nuclei && vulnerabilityData.nuclei.summary && (
                      <Box sx={{ mt: 2 }}>
                      <Typography variant="body2" sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                        <span>{language === 'tr' ? 'K' : 'C'}:{vulnerabilityData.nuclei.summary.critical || 0}</span>
                        <span>{language === 'tr' ? 'Y' : 'H'}:{vulnerabilityData.nuclei.summary.high || 0}</span>
                        <span>{language === 'tr' ? 'O' : 'M'}:{vulnerabilityData.nuclei.summary.medium || 0}</span>
                        <span>{language === 'tr' ? 'D' : 'L'}:{vulnerabilityData.nuclei.summary.low || 0}</span>
                      </Typography>
                      <Typography variant="body2" sx={{ mt: 1 }}>
                          {t('devTools.vulnerabilityScanning.total')}: {vulnerabilityData.nuclei.summary.total || 0}
                        </Typography>
                      </Box>
                    )}
                  </CardContent>
                </Card>
              </Grid>

            {/* Trivy */}
            <Grid item xs={12} md={4}>
              <Card sx={{ height: '100%' }}>
                  <CardContent>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
                      <Typography variant="h6">
                        {t('devTools.vulnerabilityScanning.trivy')}
                      </Typography>
                      <Tooltip title={t('devTools.vulnerabilityScanning.trivy.description')} arrow>
                        <IconButton size="small" sx={{ p: 0.5 }}>
                          <InfoIcon fontSize="small" />
                        </IconButton>
                      </Tooltip>
                    </Box>
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2 }}>
                      {vulnerabilityData.trivy ? (
                        <>
                          <Typography variant="body2" sx={{ fontWeight: 500 }}>
                            {t('devTools.vulnerabilityScanning.status')}:
                          </Typography>
                          <Chip
                            label={vulnerabilityData.trivy.status}
                            size="small"
                            color={
                              vulnerabilityData.trivy.status === 'completed' ? 'success' :
                              vulnerabilityData.trivy.status === 'running' ? 'info' :
                              vulnerabilityData.trivy.status === 'failed' ? 'error' : 'default'
                            }
                            sx={{
                              fontWeight: 600,
                              ...(theme.palette.mode === 'dark' && {
                                '&.MuiChip-colorSuccess': {
                                  backgroundColor: '#2e7d32',
                                  color: '#ffffff',
                                  border: '1px solid #4caf50',
                                },
                                '&.MuiChip-colorInfo': {
                                  backgroundColor: '#0288d1',
                                  color: '#ffffff',
                                  border: '1px solid #03a9f4',
                                },
                                '&.MuiChip-colorError': {
                                  backgroundColor: '#d32f2f',
                                  color: '#ffffff',
                                  border: '1px solid #f44336',
                                },
                                '&.MuiChip-colorDefault': {
                                  backgroundColor: theme.palette.grey[500],
                                  color: theme.palette.common.white,
                                  border: `1px solid ${theme.palette.grey[400]}`,
                                },
                              }),
                            }}
                          />
                        </>
                      ) : (
                        <Typography variant="body2" color="text.secondary">
                          {t('devTools.vulnerabilityScanning.noResults')}
                        </Typography>
                      )}
                    </Box>
                    {vulnerabilityData.trivy && vulnerabilityData.trivy.summary && (
                      <Box sx={{ mt: 2 }}>
                      <Typography variant="body2" sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                        <span>{language === 'tr' ? 'K' : 'C'}:{vulnerabilityData.trivy.summary.critical || 0}</span>
                        <span>{language === 'tr' ? 'Y' : 'H'}:{vulnerabilityData.trivy.summary.high || 0}</span>
                        <span>{language === 'tr' ? 'O' : 'M'}:{vulnerabilityData.trivy.summary.medium || 0}</span>
                        <span>{language === 'tr' ? 'D' : 'L'}:{vulnerabilityData.trivy.summary.low || 0}</span>
                      </Typography>
                      <Typography variant="body2" sx={{ mt: 1 }}>
                          {t('devTools.vulnerabilityScanning.total')}: {vulnerabilityData.trivy.summary.total || 0}
                        </Typography>
                      </Box>
                    )}
                  </CardContent>
                </Card>
              </Grid>

          </Grid>
        )}

        {/* Scan History */}
        <Box sx={{ mt: 4 }}>
          <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
            <Typography variant="h6">
              {t('devTools.vulnerabilityScanning.scanHistory')}
            </Typography>
            <Box sx={{ display: 'flex', gap: 1 }}>
              <Button
                variant="outlined"
                startIcon={<FileDownloadIcon />}
                onClick={(e) => setExportMenuAnchor(e.currentTarget)}
                disabled={exporting || selectedScans.size === 0}
                size="small"
              >
                {t('devTools.vulnerabilityScanning.export')}
              </Button>
              <Menu
                anchorEl={exportMenuAnchor}
                open={Boolean(exportMenuAnchor)}
                onClose={() => setExportMenuAnchor(null)}
              >
                <MenuItem onClick={() => handleExport('json')}>JSON</MenuItem>
                <MenuItem onClick={() => handleExport('csv')}>CSV</MenuItem>
                <MenuItem onClick={() => handleExport('pdf')}>PDF</MenuItem>
              </Menu>
              <Button
                variant="outlined"
                color="warning"
                startIcon={<RefreshIcon />}
                onClick={cleanupStuckScans}
                size="small"
                title={t('devTools.vulnerabilityScanning.cleanupStuck')}
              >
                {t('devTools.vulnerabilityScanning.cleanupStuck')}
              </Button>
              <Button
                variant="outlined"
                color="error"
                startIcon={<DeleteIcon />}
                onClick={deleteAllScans}
                disabled={selectedScans.size === 0}
                size="small"
              >
                {t('devTools.vulnerabilityScanning.deleteSelected', { count: selectedScans.size })}
              </Button>
            </Box>
          </Box>
          {scanHistoryLoading ? (
            <Box sx={{ display: 'flex', justifyContent: 'center', p: 2 }}>
              <CircularProgress />
            </Box>
          ) : scanHistory.length > 0 ? (
            <TableContainer component={Paper}>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell padding="checkbox">
                      <Checkbox
                        checked={selectedScans.size > 0 && selectedScans.size === scanHistory.length}
                        indeterminate={selectedScans.size > 0 && selectedScans.size < scanHistory.length}
                        onChange={() => {
                          if (selectedScans.size === scanHistory.length) {
                            setSelectedScans(new Set());
                          } else {
                            setSelectedScans(new Set(scanHistory.map(s => s.id)));
                          }
                        }}
                      />
                    </TableCell>
                    <TableCell>{t('devTools.vulnerabilityScanning.scanDate')}</TableCell>
                    <TableCell>{t('devTools.vulnerabilityScanning.status')}</TableCell>
                    <TableCell>{t('devTools.vulnerabilityScanning.total')}</TableCell>
                    <TableCell>{t('devTools.vulnerabilityScanning.critical')}</TableCell>
                    <TableCell>{t('devTools.vulnerabilityScanning.high')}</TableCell>
                    <TableCell>{t('devTools.vulnerabilityScanning.medium')}</TableCell>
                    <TableCell>{t('devTools.vulnerabilityScanning.low')}</TableCell>
                    <TableCell align="right">{t('devTools.vulnerabilityScanning.actions')}</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {scanHistory.map((scan) => (
                    <TableRow key={scan.id}>
                      <TableCell padding="checkbox">
                        <Checkbox
                          checked={selectedScans.has(scan.id)}
                          onChange={() => {
                            const newSelected = new Set(selectedScans);
                            if (newSelected.has(scan.id)) {
                              newSelected.delete(scan.id);
                            } else {
                              newSelected.add(scan.id);
                            }
                            setSelectedScans(newSelected);
                          }}
                        />
                      </TableCell>
                      <TableCell>
                        {scan.completed_at
                          ? new Date(scan.completed_at).toLocaleString()
                          : scan.started_at
                          ? new Date(scan.started_at).toLocaleString()
                          : '-'}
                      </TableCell>
                      <TableCell>
                        <Chip
                          label={scan.status}
                          size="small"
                          color={
                            scan.status === 'completed' ? 'success' :
                            scan.status === 'running' ? 'info' :
                            scan.status === 'failed' ? 'error' : 'default'
                          }
                          sx={{
                            fontWeight: 600,
                            ...(theme.palette.mode === 'dark' && {
                              '&.MuiChip-colorSuccess': {
                                backgroundColor: '#2e7d32',
                                color: '#ffffff',
                                border: '1px solid #4caf50',
                              },
                              '&.MuiChip-colorInfo': {
                                backgroundColor: '#0288d1',
                                color: '#ffffff',
                                border: '1px solid #03a9f4',
                              },
                              '&.MuiChip-colorError': {
                                backgroundColor: '#d32f2f',
                                color: '#ffffff',
                                border: '1px solid #f44336',
                              },
                              '&.MuiChip-colorDefault': {
                                backgroundColor: theme.palette.grey[500],
                                color: theme.palette.common.white,
                                border: `1px solid ${theme.palette.grey[400]}`,
                              },
                            }),
                          }}
                        />
                      </TableCell>
                      <TableCell>{scan.total_vulnerabilities || 0}</TableCell>
                      <TableCell>{scan.critical_count || 0}</TableCell>
                      <TableCell>{scan.high_count || 0}</TableCell>
                      <TableCell>{scan.medium_count || 0}</TableCell>
                      <TableCell>{scan.low_count || 0}</TableCell>
                      <TableCell align="right">
                        <IconButton
                          size="small"
                          color="primary"
                          onClick={() => loadScanDetails(scan.id)}
                          title={t('devTools.vulnerabilityScanning.viewDetails')}
                          disabled={scanDetailsLoading}
                        >
                          <VisibilityIcon fontSize="small" />
                        </IconButton>
                        <IconButton
                          size="small"
                          color="error"
                          onClick={() => deleteScan(scan.id)}
                          title={t('devTools.vulnerabilityScanning.delete')}
                        >
                          <DeleteIcon fontSize="small" />
                        </IconButton>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          ) : (
            <Typography variant="body2" color="text.secondary">
              {t('devTools.vulnerabilityScanning.noScanHistory')}
            </Typography>
          )}
        </Box>
      </Box>
    );
  };

  const renderLogs = () => {
    const config = serviceMap[activeMainTab];
    if (!config) return null;

    const currentService = config.services.includes(selectedService) ? selectedService : config.services[0];
    const counts = logCounts[currentService] || { all: 0, error: 0, warning: 0, info: 0, debug: 0 };

    return (
      <Box>
        {/* Service seçimi ve kontroller */}
        <Box sx={{ display: 'flex', gap: 2, mb: 2, flexWrap: 'wrap', alignItems: 'center' }}>
          <Typography variant="h6" sx={{ flexGrow: 1 }}>
            {config.label}
          </Typography>
          
          {/* Search input */}
          <TextField
            size="small"
            placeholder={t('devTools.logs.search')}
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            InputProps={{
              startAdornment: <SearchIcon sx={{ mr: 1, color: 'text.secondary' }} />,
            }}
            sx={{ flexGrow: 1, maxWidth: 300 }}
          />
          
          {/* Seconds back filter */}
          <TextField
            size="small"
            type="number"
            label={t('devTools.logs.secondsBack')}
            value={secondsBack || ''}
            onChange={(e) => {
              const value = e.target.value;
              setSecondsBack(value ? parseInt(value) || null : null);
              setPage(1); // Filter değiştiğinde sayfayı sıfırla
            }}
            inputProps={{ min: 1, max: 3600 }}
            sx={{ width: 150 }}
            helperText={secondsBack ? t('devTools.logs.secondsBackLabel', { seconds: secondsBack }) : ''}
          />
          
          <Tooltip title={t('devTools.logs.maxLinesHelper')} arrow>
            <TextField
              size="small"
              type="number"
              label={t('devTools.logs.maxLines')}
              value={logLines}
              onChange={(e) => setLogLines(parseInt(e.target.value) || 1000)}
              inputProps={{ min: 1, max: 10000 }}
              sx={{ width: 150 }}
            />
          </Tooltip>
          
          <Button
            variant="contained"
            startIcon={logLoading ? <CircularProgress size={20} /> : <RefreshIcon />}
            onClick={() => {
              setPage(1);
              loadLogs();
            }}
            disabled={logLoading}
          >
            {t('devTools.logs.refresh')}
          </Button>
        </Box>

        {/* Service seçimi için alt tab'lar */}
        <Paper sx={{ mb: 2, bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper }}>
          <Tabs
            value={config.services.indexOf(currentService)}
            onChange={(_, newValue) => {
              const newService = config.services[newValue];
              setSelectedService(newService);
              setActiveSubTab(0); // Service değiştiğinde alt tab'ı sıfırla
            }}
            sx={{ borderBottom: 1, borderColor: 'divider' }}
          >
            {config.services.map((service) => {
              const serviceCounts = logCounts[service] || { all: 0, error: 0, warning: 0, info: 0, debug: 0 };
              const serviceLabel = t(`devTools.logs.${service}`) !== `devTools.logs.${service}` 
                ? t(`devTools.logs.${service}`) 
                : service;
              return (
                <Tab
                  key={service}
                  label={
                    <Badge badgeContent={serviceCounts.all} color="primary" max={9999}>
                      <span>{serviceLabel}</span>
                    </Badge>
                  }
                />
              );
            })}
          </Tabs>
        </Paper>

        {/* Log type alt tab'ları */}
        <Paper sx={{ mb: 2, bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper }}>
          <Tabs
            value={activeSubTab}
            onChange={(_, newValue) => {
              setActiveSubTab(newValue);
            }}
            sx={{ borderBottom: 1, borderColor: 'divider' }}
          >
            {logTypeTabs.map((logType) => {
              const count = counts[logType as keyof typeof counts] || 0;
              const label = t(`devTools.logs.${logType}`);
              // Sadece error ve warning için count göster
              const showBadge = logType === 'error' || logType === 'warning';
              return (
                <Tab
                  key={logType}
                  label={
                    showBadge ? (
                      <Badge badgeContent={count} color={logType === 'error' ? 'error' : 'warning'} max={9999}>
                        <span>{label}</span>
                      </Badge>
                    ) : (
                      <span>{label}</span>
                    )
                  }
                />
              );
            })}
          </Tabs>
        </Paper>

        {logError && (
          <Alert severity="error" sx={{ mb: 2 }}>{logError}</Alert>
        )}

        {/* Loading indicator */}
        {logLoading && (
          <Box sx={{ mb: 2 }}>
            <LinearProgress />
            <Typography variant="body2" color="text.secondary" sx={{ mt: 1, textAlign: 'center' }}>
              {t('devTools.logs.loading')}
            </Typography>
          </Box>
        )}

        {!logLoading && logData && (
          <>
            <TableContainer component={Paper}>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>
                      <TableSortLabel
                        active={orderBy === 'timestamp'}
                        direction={orderBy === 'timestamp' ? order : 'desc'}
                        onClick={() => handleSort('timestamp')}
                      >
                        Timestamp
                      </TableSortLabel>
                    </TableCell>
                    <TableCell>Level</TableCell>
                    <TableCell>
                      <TableSortLabel
                        active={orderBy === 'message'}
                        direction={orderBy === 'message' ? order : 'asc'}
                        onClick={() => handleSort('message')}
                      >
                        Message
                      </TableSortLabel>
                    </TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {logData.logs.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={3} align="center">
                        {t('devTools.logs.noLogs')}
                      </TableCell>
                    </TableRow>
                  ) : (
                    logData.logs.map((log, index) => (
                      <TableRow key={index}>
                        <TableCell>
                          <Typography
                            variant="body2"
                            sx={{
                              fontFamily: 'monospace',
                              fontSize: '0.875rem',
                              userSelect: 'text',
                              cursor: 'text',
                              '&:hover': {
                                backgroundColor: theme.palette.mode === 'dark' 
                                  ? theme.palette.grey[700] 
                                  : theme.palette.grey[100],
                                borderRadius: '4px',
                                padding: '2px 4px',
                              },
                            }}
                            title="Kopyalamak için tıklayın ve seçin"
                          >
                            {log.timestamp ? formatTimestamp(log.timestamp) : '-'}
                          </Typography>
                        </TableCell>
                        <TableCell>
                          {log.level && (
                            <Chip
                              label={log.level}
                              size="small"
                              color={
                                log.level.toLowerCase() === 'error' ? 'error' :
                                log.level.toLowerCase() === 'warning' ? 'warning' :
                                log.level.toLowerCase() === 'info' ? 'info' : 'default'
                              }
                              sx={{
                                fontWeight: 600,
                                // Dark mode için daha belirgin ve parlak renkler
                                ...(theme.palette.mode === 'dark' && {
                                  '&.MuiChip-colorError': {
                                    backgroundColor: '#d32f2f', // Daha parlak kırmızı
                                    color: '#ffffff',
                                    border: '1px solid #f44336',
                                  },
                                  '&.MuiChip-colorWarning': {
                                    backgroundColor: '#ed6c02', // Daha parlak turuncu
                                    color: '#ffffff',
                                    border: '1px solid #ff9800',
                                  },
                                  '&.MuiChip-colorInfo': {
                                    backgroundColor: '#0288d1', // Daha parlak mavi
                                    color: '#ffffff',
                                    border: '1px solid #03a9f4',
                                  },
                                  '&.MuiChip-colorDefault': {
                                    backgroundColor: theme.palette.grey[500], // Daha açık gri
                                    color: theme.palette.common.white,
                                    border: `1px solid ${theme.palette.grey[400]}`,
                                  },
                                }),
                              }}
                            />
                          )}
                        </TableCell>
                        <TableCell>
                          <Typography
                            variant="body2"
                            component="pre"
                            sx={{
                              fontFamily: 'monospace',
                              fontSize: '0.875rem',
                              whiteSpace: 'pre-wrap',
                              wordBreak: 'break-word',
                              userSelect: 'text', // Kopyalanabilir yap
                              cursor: 'text',
                              margin: 0,
                              padding: '4px',
                              borderRadius: '4px',
                              '&:hover': {
                                backgroundColor: theme.palette.mode === 'dark' 
                                  ? theme.palette.grey[700] 
                                  : theme.palette.grey[100],
                              },
                            }}
                            title="Kopyalamak için tıklayın ve seçin"
                          >
                            {log.message}
                          </Typography>
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </TableContainer>
            
            {/* Pagination */}
            {logData.total_pages && logData.total_pages > 1 && (
              <TablePagination
                component="div"
                count={logData.total_lines}
                page={page - 1}
                onPageChange={(_, newPage) => {
                  setPage(newPage + 1);
                  loadLogs();
                }}
                rowsPerPage={pageSize}
                onRowsPerPageChange={(e) => {
                  const newPageSize = parseInt(e.target.value, 10);
                  setPageSize(newPageSize);
                  setPage(1);
                  loadLogs();
                }}
                rowsPerPageOptions={[50, 100, 200, 500]}
                labelRowsPerPage={t('devTools.logs.rowsPerPage')}
                labelDisplayedRows={({ from, to, count }) => 
                  `${from}-${to} ${t('devTools.logs.of')} ${count !== -1 ? count : `more than ${to}`}`
                }
              />
            )}
          </>
        )}
      </Box>
    );
  };

  if (!isDeveloper(user)) {
    return null;
  }

  return (
    <Box>
      <Typography variant="h4" gutterBottom>
        {t('devTools.title')}
      </Typography>

      <Paper
        sx={{
          bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
          border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}`,
        }}
      >
        {/* Ana tab'lar */}
        <Tabs
          value={activeMainTab}
          onChange={(_, newValue) => {
            setActiveMainTab(newValue);
            setActiveSubTab(0); // Ana tab değiştiğinde alt tab'ı sıfırla
          }}
          sx={{ borderBottom: 1, borderColor: 'divider' }}
        >
          <Tab
            icon={<SecurityIcon />}
            iconPosition="start"
            label={
              <Tooltip title={t('devTools.tab.vulnerabilityScanning.description')} arrow placement="top">
                <span>{t('devTools.tab.vulnerabilityScanning')}</span>
              </Tooltip>
            }
          />
          <Tab
            icon={<CodeIcon />}
            iconPosition="start"
            label={
              <Tooltip title={t('devTools.tab.applicationLogs.description')} arrow placement="top">
                <span>{t('devTools.tab.applicationLogs')}</span>
              </Tooltip>
            }
          />
          <Tab
            icon={<StorageIcon />}
            iconPosition="start"
            label={
              <Tooltip title={t('devTools.tab.infrastructureLogs.description')} arrow placement="top">
                <span>{t('devTools.tab.infrastructureLogs')}</span>
              </Tooltip>
            }
          />
          <Tab
            icon={<LockIcon />}
            iconPosition="start"
            label={
              <Tooltip title={t('devTools.tab.securityLogs.description')} arrow placement="top">
                <span>{t('devTools.tab.securityLogs')}</span>
              </Tooltip>
            }
          />
          <Tab
            icon={<ComputerIcon />}
            iconPosition="start"
            label={
              <Tooltip title={t('devTools.tab.systemLogs.description')} arrow placement="top">
                <span>{t('devTools.tab.systemLogs')}</span>
              </Tooltip>
            }
          />
        </Tabs>

        <Box sx={{ p: 3 }}>
          {activeMainTab === 0 && renderVulnerabilityScanning()}
          {activeMainTab > 0 && renderLogs()}
        </Box>
      </Paper>

      {/* Confirmation Dialog */}
      <Dialog
        open={confirmDialogOpen}
        onClose={() => {
          setConfirmDialogOpen(false);
          setConfirmDialogConfig(null);
        }}
      >
        <DialogTitle>
          {confirmDialogConfig?.title || ''}
        </DialogTitle>
        <DialogContent>
          <Typography>
            {confirmDialogConfig?.message || ''}
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button
            onClick={() => {
              setConfirmDialogOpen(false);
              setConfirmDialogConfig(null);
            }}
          >
            {t('common.cancel')}
          </Button>
          <Button
            onClick={handleConfirm}
            color="error"
            variant="contained"
          >
            {t('common.confirm')}
          </Button>
        </DialogActions>
      </Dialog>

      {/* Vulnerability Scan Details Dialog */}
      <Dialog
        open={scanDetailsDialogOpen}
        onClose={() => setScanDetailsDialogOpen(false)}
        maxWidth="md"
        fullWidth
      >
        <DialogTitle>
          {t('devTools.vulnerabilityScanning.scanDetails')}
        </DialogTitle>
        <DialogContent>
          {scanDetailsLoading ? (
            <Box sx={{ display: 'flex', justifyContent: 'center', p: 3 }}>
              <CircularProgress />
            </Box>
          ) : selectedScanDetails ? (
            <Box>
              {selectedScanDetails.frontend && (
                <Accordion defaultExpanded>
                  <AccordionSummary expandIcon={<InfoIcon />}>
                    <Typography variant="h6">
                      {t('devTools.vulnerabilityScanning.frontend')} ({selectedScanDetails.frontend.vulnerabilities.length} {t('devTools.vulnerabilityScanning.vulnerabilities')})
                    </Typography>
                  </AccordionSummary>
                  <AccordionDetails>
                    {selectedScanDetails.frontend.vulnerabilities.length > 0 ? (
                      <List dense>
                        {selectedScanDetails.frontend.vulnerabilities.map((vuln: any, index: number) => (
                          <React.Fragment key={index}>
                            <ListItem>
                              <ListItemText
                                primary={
                                  <Box>
                                    <Typography variant="subtitle2" color="error">
                                      {vuln.name || vuln.package || 'Unknown'}
                                    </Typography>
                                    <Typography variant="body2" color="text.secondary">
                                      {vuln.severity && (
                                        <Chip
                                          label={vuln.severity}
                                          size="small"
                                          color={
                                            vuln.severity === 'critical' || vuln.severity === 'high' ? 'error' :
                                            vuln.severity === 'moderate' || vuln.severity === 'medium' ? 'warning' : 'default'
                                          }
                                          sx={{
                                            mr: 1,
                                            fontWeight: 600,
                                            ...(theme.palette.mode === 'dark' && {
                                              '&.MuiChip-colorError': {
                                                backgroundColor: '#d32f2f',
                                                color: '#ffffff',
                                                border: '1px solid #f44336',
                                              },
                                              '&.MuiChip-colorWarning': {
                                                backgroundColor: '#ed6c02',
                                                color: '#ffffff',
                                                border: '1px solid #ff9800',
                                              },
                                              '&.MuiChip-colorDefault': {
                                                backgroundColor: theme.palette.grey[500],
                                                color: theme.palette.common.white,
                                                border: `1px solid ${theme.palette.grey[400]}`,
                                              },
                                            }),
                                          }}
                                        />
                                      )}
                                      {vuln.title || vuln.description || 'No description'}
                                    </Typography>
                                    {vuln.fixAvailable && (
                                      <Typography variant="caption" color="success.main" sx={{ display: 'block', mt: 0.5 }}>
                                        Fix: {vuln.fixAvailable}
                                      </Typography>
                                    )}
                                  </Box>
                                }
                                secondary={
                                  <Box sx={{ mt: 1 }}>
                                    {vuln.range && (
                                      <Typography variant="caption" color="text.secondary">
                                        Version: {vuln.range}
                                      </Typography>
                                    )}
                                    {vuln.url && (
                                      <Typography variant="caption" color="primary" component="a" href={vuln.url} target="_blank" rel="noopener noreferrer" sx={{ display: 'block', mt: 0.5 }}>
                                        More info
                                      </Typography>
                                    )}
                                  </Box>
                                }
                              />
                            </ListItem>
                            {index < selectedScanDetails.frontend.vulnerabilities.length - 1 && <Divider />}
                          </React.Fragment>
                        ))}
                      </List>
                    ) : (
                      <Typography variant="body2" color="text.secondary">
                        {t('devTools.vulnerabilityScanning.noVulnerabilities')}
                      </Typography>
                    )}
                  </AccordionDetails>
                </Accordion>
              )}

              {selectedScanDetails.backend && (
                <Accordion defaultExpanded={!selectedScanDetails.frontend}>
                  <AccordionSummary expandIcon={<InfoIcon />}>
                    <Typography variant="h6">
                      {t('devTools.vulnerabilityScanning.backend')} ({selectedScanDetails.backend.vulnerabilities.length} {t('devTools.vulnerabilityScanning.vulnerabilities')})
                    </Typography>
                  </AccordionSummary>
                  <AccordionDetails>
                    {selectedScanDetails.backend.vulnerabilities.length > 0 ? (
                      <List dense>
                        {selectedScanDetails.backend.vulnerabilities.map((vuln: any, index: number) => (
                          <React.Fragment key={index}>
                            <ListItem>
                              <ListItemText
                                primary={
                                  <Box>
                                    <Typography variant="subtitle2" color="error">
                                      {vuln.name || vuln.package || 'Unknown'}
                                    </Typography>
                                    <Typography variant="body2" color="text.secondary">
                                      {vuln.severity && (
                                        <Chip
                                          label={vuln.severity}
                                          size="small"
                                          color={
                                            vuln.severity === 'critical' || vuln.severity === 'high' ? 'error' :
                                            vuln.severity === 'moderate' || vuln.severity === 'medium' ? 'warning' : 'default'
                                          }
                                          sx={{
                                            mr: 1,
                                            fontWeight: 600,
                                            ...(theme.palette.mode === 'dark' && {
                                              '&.MuiChip-colorError': {
                                                backgroundColor: '#d32f2f',
                                                color: '#ffffff',
                                                border: '1px solid #f44336',
                                              },
                                              '&.MuiChip-colorWarning': {
                                                backgroundColor: '#ed6c02',
                                                color: '#ffffff',
                                                border: '1px solid #ff9800',
                                              },
                                              '&.MuiChip-colorDefault': {
                                                backgroundColor: theme.palette.grey[500],
                                                color: theme.palette.common.white,
                                                border: `1px solid ${theme.palette.grey[400]}`,
                                              },
                                            }),
                                          }}
                                        />
                                      )}
                                      {vuln.description || vuln.title || 'No description'}
                                    </Typography>
                                    {vuln.fixAvailable && (
                                      <Typography variant="caption" color="success.main" sx={{ display: 'block', mt: 0.5 }}>
                                        Fix: {vuln.fixAvailable}
                                      </Typography>
                                    )}
                                  </Box>
                                }
                                secondary={
                                  <Box sx={{ mt: 1 }}>
                                    {vuln.installed_version && (
                                      <Typography variant="caption" color="text.secondary">
                                        Installed: {vuln.installed_version}
                                      </Typography>
                                    )}
                                    {vuln.fixed_version && (
                                      <Typography variant="caption" color="success.main" sx={{ display: 'block', mt: 0.5 }}>
                                        Fixed in: {vuln.fixed_version}
                                      </Typography>
                                    )}
                                    {vuln.url && (
                                      <Typography variant="caption" color="primary" component="a" href={vuln.url} target="_blank" rel="noopener noreferrer" sx={{ display: 'block', mt: 0.5 }}>
                                        More info
                                      </Typography>
                                    )}
                                  </Box>
                                }
                              />
                            </ListItem>
                            {index < selectedScanDetails.backend.vulnerabilities.length - 1 && <Divider />}
                          </React.Fragment>
                        ))}
                      </List>
                    ) : (
                      <Typography variant="body2" color="text.secondary">
                        {t('devTools.vulnerabilityScanning.noVulnerabilities')}
                      </Typography>
                    )}
                  </AccordionDetails>
                </Accordion>
              )}

              {selectedScanDetails.owasp_zap && (
                <Accordion defaultExpanded={!selectedScanDetails.frontend && !selectedScanDetails.backend}>
                  <AccordionSummary expandIcon={<InfoIcon />}>
                    <Typography variant="h6">
                      OWASP ZAP ({selectedScanDetails.owasp_zap.vulnerabilities.length} {t('devTools.vulnerabilityScanning.vulnerabilities')})
                    </Typography>
                  </AccordionSummary>
                  <AccordionDetails>
                    {selectedScanDetails.owasp_zap.vulnerabilities.length > 0 ? (
                      <List dense>
                        {selectedScanDetails.owasp_zap.vulnerabilities.map((vuln: any, index: number) => (
                          <React.Fragment key={index}>
                            <ListItem>
                              <ListItemText
                                primary={
                                  <Box>
                                    <Typography variant="subtitle2" color="error">
                                      {vuln.name || 'Unknown'}
                                    </Typography>
                                    <Typography variant="body2" color="text.secondary">
                                      {vuln.severity && (
                                        <Chip
                                          label={vuln.severity}
                                          size="small"
                                          color={
                                            vuln.severity === 'critical' || vuln.severity === 'high' ? 'error' :
                                            vuln.severity === 'medium' ? 'warning' : 'default'
                                          }
                                          sx={{
                                            mr: 1,
                                            fontWeight: 600,
                                            ...(theme.palette.mode === 'dark' && {
                                              '&.MuiChip-colorError': {
                                                backgroundColor: '#d32f2f',
                                                color: '#ffffff',
                                                border: '1px solid #f44336',
                                              },
                                              '&.MuiChip-colorWarning': {
                                                backgroundColor: '#ed6c02',
                                                color: '#ffffff',
                                                border: '1px solid #ff9800',
                                              },
                                              '&.MuiChip-colorDefault': {
                                                backgroundColor: theme.palette.grey[500],
                                                color: theme.palette.common.white,
                                                border: `1px solid ${theme.palette.grey[400]}`,
                                              },
                                            }),
                                          }}
                                        />
                                      )}
                                      {vuln.description || 'No description'}
                                    </Typography>
                                  </Box>
                                }
                                secondary={
                                  <Box sx={{ mt: 1 }}>
                                    {vuln.url && (
                                      <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>
                                        URL: {vuln.url}
                                      </Typography>
                                    )}
                                    {vuln.parameter && (
                                      <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>
                                        Parameter: {vuln.parameter}
                                      </Typography>
                                    )}
                                    {vuln.solution && (
                                      <Typography variant="caption" color="success.main" sx={{ display: 'block', mt: 0.5 }}>
                                        Solution: {vuln.solution}
                                      </Typography>
                                    )}
                                  </Box>
                                }
                              />
                            </ListItem>
                            {index < selectedScanDetails.owasp_zap.vulnerabilities.length - 1 && <Divider />}
                          </React.Fragment>
                        ))}
                      </List>
                    ) : (
                      <Typography variant="body2" color="text.secondary">
                        {t('devTools.vulnerabilityScanning.noVulnerabilities')}
                      </Typography>
                    )}
                  </AccordionDetails>
                </Accordion>
              )}

              {selectedScanDetails.nuclei && (
                <Accordion defaultExpanded={!selectedScanDetails.frontend && !selectedScanDetails.backend && !selectedScanDetails.owasp_zap && !selectedScanDetails.trivy}>
                  <AccordionSummary expandIcon={<InfoIcon />}>
                    <Typography variant="h6">
                      Nuclei ({selectedScanDetails.nuclei.vulnerabilities.length} {t('devTools.vulnerabilityScanning.vulnerabilities')})
                    </Typography>
                  </AccordionSummary>
                  <AccordionDetails>
                    {selectedScanDetails.nuclei.vulnerabilities.length > 0 ? (
                      <List dense>
                        {selectedScanDetails.nuclei.vulnerabilities.map((vuln: any, index: number) => (
                          <React.Fragment key={index}>
                            <ListItem>
                              <ListItemText
                                primary={
                                  <Box>
                                    <Typography variant="subtitle2" color="error">
                                      {vuln.name || vuln.template_id || 'Unknown'}
                                    </Typography>
                                    <Typography variant="body2" color="text.secondary">
                                      {vuln.severity && (
                                        <Chip
                                          label={vuln.severity}
                                          size="small"
                                          color={
                                            vuln.severity === 'critical' || vuln.severity === 'high' ? 'error' :
                                            vuln.severity === 'medium' ? 'warning' : 'default'
                                          }
                                          sx={{
                                            mr: 1,
                                            fontWeight: 600,
                                          }}
                                        />
                                      )}
                                      {vuln.description && (
                                        <Typography variant="body2" sx={{ mt: 0.5 }}>
                                          {vuln.description.substring(0, 200)}
                                          {vuln.description.length > 200 ? '...' : ''}
                                        </Typography>
                                      )}
                                      {vuln.template_id && (
                                        <Typography variant="body2" sx={{ mt: 0.5, fontFamily: 'monospace', fontSize: '0.75rem' }}>
                                          Template: {vuln.template_id}
                                        </Typography>
                                      )}
                                      {vuln.matched_at && (
                                        <Typography variant="body2" sx={{ mt: 0.5 }}>
                                          Matched At: {vuln.matched_at}
                                        </Typography>
                                      )}
                                      {vuln.cve_id && Array.isArray(vuln.cve_id) && vuln.cve_id.length > 0 && (
                                        <Typography variant="body2" sx={{ mt: 0.5, fontFamily: 'monospace' }}>
                                          CVE: {vuln.cve_id.join(', ')}
                                        </Typography>
                                      )}
                                    </Typography>
                                  </Box>
                                }
                              />
                            </ListItem>
                            {index < selectedScanDetails.nuclei.vulnerabilities.length - 1 && <Divider />}
                          </React.Fragment>
                        ))}
                      </List>
                    ) : (
                      <Typography variant="body2" color="text.secondary">
                        {t('devTools.vulnerabilityScanning.noVulnerabilities')}
                      </Typography>
                    )}
                  </AccordionDetails>
                </Accordion>
              )}

              {selectedScanDetails.trivy && (
                <Accordion defaultExpanded={!selectedScanDetails.frontend && !selectedScanDetails.backend && !selectedScanDetails.owasp_zap && !selectedScanDetails.nuclei}>
                  <AccordionSummary expandIcon={<InfoIcon />}>
                    <Typography variant="h6">
                      Trivy ({selectedScanDetails.trivy.vulnerabilities.length} {t('devTools.vulnerabilityScanning.vulnerabilities')})
                    </Typography>
                  </AccordionSummary>
                  <AccordionDetails>
                    {selectedScanDetails.trivy.vulnerabilities.length > 0 ? (
                      <List dense>
                        {selectedScanDetails.trivy.vulnerabilities.map((vuln: any, index: number) => (
                          <React.Fragment key={index}>
                            <ListItem>
                              <ListItemText
                                primary={
                                  <Box>
                                    <Typography variant="subtitle2" color="error">
                                      {vuln.name || vuln.cve_id || 'Unknown'}
                                    </Typography>
                                    <Typography variant="body2" color="text.secondary">
                                      {vuln.severity && (
                                        <Chip
                                          label={vuln.severity}
                                          size="small"
                                          color={
                                            vuln.severity === 'critical' || vuln.severity === 'high' ? 'error' :
                                            vuln.severity === 'medium' ? 'warning' : 'default'
                                          }
                                          sx={{
                                            mr: 1,
                                            fontWeight: 600,
                                          }}
                                        />
                                      )}
                                      {vuln.description && (
                                        <Typography variant="body2" sx={{ mt: 0.5 }}>
                                          {vuln.description.substring(0, 200)}
                                          {vuln.description.length > 200 ? '...' : ''}
                                        </Typography>
                                      )}
                                      {vuln.package && (
                                        <Typography variant="body2" sx={{ mt: 0.5 }}>
                                          Package: {vuln.package} ({vuln.installed_version || 'N/A'})
                                          {vuln.fixed_version && ` → ${vuln.fixed_version}`}
                                        </Typography>
                                      )}
                                      {vuln.target && (
                                        <Typography variant="body2" sx={{ mt: 0.5 }}>
                                          Target: {vuln.target}
                                        </Typography>
                                      )}
                                    </Typography>
                                  </Box>
                                }
                              />
                            </ListItem>
                            {index < selectedScanDetails.trivy.vulnerabilities.length - 1 && <Divider />}
                          </React.Fragment>
                        ))}
                      </List>
                    ) : (
                      <Typography variant="body2" color="text.secondary">
                        {t('devTools.vulnerabilityScanning.noVulnerabilities')}
                      </Typography>
                    )}
                  </AccordionDetails>
                </Accordion>
              )}

              {!selectedScanDetails.frontend && !selectedScanDetails.backend && !selectedScanDetails.owasp_zap && !selectedScanDetails.nuclei && !selectedScanDetails.trivy && (
                <Typography variant="body2" color="text.secondary">
                  {t('devTools.vulnerabilityScanning.noScanResults')}
                </Typography>
              )}
            </Box>
          ) : (
            <Typography variant="body2" color="text.secondary">
              {t('devTools.vulnerabilityScanning.noScanResults')}
            </Typography>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setScanDetailsDialogOpen(false)}>
            {t('common.close')}
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
};

export default DevTools;
