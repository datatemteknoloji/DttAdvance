import React, { useEffect, useState, useMemo, useRef, useCallback } from 'react';
import {
  Box,
  Typography,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Paper,
  IconButton,
  Button,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  TextField,
  TableSortLabel,
  InputAdornment,
  Pagination,
  CircularProgress,
  Alert,
  Snackbar,
  LinearProgress,
  Backdrop,
  Tooltip,
  Drawer,
  List,
  ListItem,
  ListItemText,
  Divider,
  Badge,
  Chip,
  Checkbox,
  FormControlLabel,
  FormGroup,
  FormControl,
  InputLabel,
  Select,
  MenuItem,
  useMediaQuery,
  useTheme as useMuiTheme,
} from '@mui/material';
import * as DropdownMenu from '@radix-ui/react-dropdown-menu';
import { styled, Theme } from '@mui/material/styles';
import {
  MoreVert as MoreIcon,
  PowerSettingsNew as PowerIcon,
  RestartAlt as RestartIcon,
  CameraAlt as SnapshotIcon,
  Computer as ConsoleIcon,
  InsertDriveFile as ISOMountIcon,
  CloudUpload as ISOUploadIcon,
  GetApp as ExportIcon,
  Refresh as RefreshIcon,
  Search as SearchIcon,
  ArrowUpward as ArrowUpIcon,
  ArrowDownward as ArrowDownIcon,
  Terminal as TerminalIcon,
  OpenInNew as OpenInNewIcon,
  Notifications as NotificationsIcon,
  Close as CloseIcon,
  DeleteOutline as DeleteIcon,
  ViewColumn as ViewColumnIcon,
  Visibility as VisibilityIcon,
  ShowChart as ShowChartIcon,
  FirstPage as FirstPageIcon,
  NavigateBefore as NavigateBeforeIcon,
  NavigateNext as NavigateNextIcon,
  WrapText as WrapTextIcon,
} from '@mui/icons-material';
import api from '../../services/api';
import { useLanguage } from '../../contexts/LanguageContext';
import { useTheme } from '../../contexts/ThemeContext';
import { useConnectionStatus } from '../../hooks/useConnectionStatus';
import { useUploadProgress } from '../../contexts/UploadProgressContext';
import { useSnapshotProgress } from '../../contexts/SnapshotProgressContext';
import ExistingISOMountDialog from '../../components/ExistingISOMountDialog';
import ISOUploadDialog from '../../components/ISOUploadDialog';
import VMContextMenu from '../../components/common/VMContextMenu';
import { formatMemoryGB } from '../../utils/vmFormat';
import OSIcon from '../../components/OSIcon';
import SnapshotDialog from '../../components/SnapshotDialog';
// SnapshotProgressDialog kaldırıldı - snapshot'lar notification history'de takip ediliyor

// Plotly grafikleri için require kullanıyoruz; default export'u almayı unutma
// eslint-disable-next-line @typescript-eslint/no-var-requires
const Plot = require('react-plotly.js').default || require('react-plotly.js');

interface VM {
  id: number;
  name: string;
  vcenter_name: string | null;
  ip_address: string | null;
  power_state: string;
  cpu_count: number;
  memory_mb: number;
  disk_count?: number | null;
  disk_total_gb?: number | null;
  os_version: string | null;
  vm_tools_version?: string | null;
  tags: any[];
  iso_mounted?: boolean;
  iso_mounted_path?: string | null;
}

type SortField = 'name' | 'tags' | 'vcenter_name' | 'ip_address' | 'power_state' | 'cpu_count' | 'memory_mb' | 'disk_total_gb' | 'os_version' | 'vm_tools_version';
type SortOrder = 'asc' | 'desc';

// Radix UI Styled Components
const StyledDropdownMenuContent = styled(DropdownMenu.Content)(({ theme }: { theme: Theme }) => ({
  minWidth: 220,
  backgroundColor: theme.palette.background.paper,
  borderRadius: theme.shape.borderRadius,
  padding: '4px',
  boxShadow: theme.shadows[8],
  border: `1px solid ${theme.palette.divider}`,
  zIndex: theme.zIndex.modal,
}));

const StyledDropdownMenuItem = styled(DropdownMenu.Item)(({ theme }: { theme: Theme }) => ({
  fontSize: theme.typography.body2.fontSize,
  lineHeight: '1.5',
  borderRadius: theme.shape.borderRadius,
  display: 'flex',
  alignItems: 'center',
  padding: '8px 12px',
  position: 'relative',
  userSelect: 'none',
  outline: 'none',
  cursor: 'pointer',
  color: theme.palette.text.primary,
  '&[data-disabled]': {
    color: theme.palette.action.disabled,
    pointerEvents: 'none',
  },
  '&[data-highlighted]': {
    backgroundColor: theme.palette.action.hover,
  },
  '& svg': {
    marginRight: theme.spacing(1),
  },
}));

const StyledDropdownMenuSubContent = styled(DropdownMenu.SubContent)(({ theme }: { theme: Theme }) => ({
  minWidth: 220,
  backgroundColor: theme.palette.background.paper,
  borderRadius: theme.shape.borderRadius,
  padding: '4px',
  boxShadow: theme.shadows[8],
  border: `1px solid ${theme.palette.divider}`,
  marginLeft: '4px',
}));

// OS version kısaltma fonksiyonu (sadece görüntüleme için, filtreleme etkilenmez)
const shortenOSVersion = (osVersion: string | null): string => {
  if (!osVersion) return '-';
  
  let shortened = osVersion;
  
  // Red Hat Enterprise Linux => RHEL
  shortened = shortened.replace(/Red Hat Enterprise Linux/g, 'RHEL');
  
  // Ubuntu => Ubuntu (zaten kısa)
  // Windows => Windows (zaten kısa)
  // CentOS => CentOS (zaten kısa)
  
  // SUSE Linux Enterprise Server => SLES
  shortened = shortened.replace(/SUSE Linux Enterprise Server/g, 'SLES');
  
  // Oracle Linux => Oracle Linux (zaten kısa)
  
  // Debian => Debian (zaten kısa)
  
  // VMware ESXi => ESXi
  shortened = shortened.replace(/VMware ESXi/g, 'ESXi');
  
  // Microsoft Windows => Windows
  shortened = shortened.replace(/Microsoft Windows/g, 'Windows');
  
  // Windows Server => Win Server
  shortened = shortened.replace(/Windows Server/g, 'Win Server');
  
  return shortened;
};

const StyledDropdownMenuSubTrigger = styled(DropdownMenu.SubTrigger)(({ theme }: { theme: Theme }) => ({
  fontSize: theme.typography.body2.fontSize,
  lineHeight: '1.5',
  borderRadius: theme.shape.borderRadius,
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'space-between',
  padding: '8px 12px',
  position: 'relative',
  userSelect: 'none',
  outline: 'none',
  cursor: 'pointer',
  color: theme.palette.text.primary,
  '&[data-disabled]': {
    color: theme.palette.action.disabled,
    pointerEvents: 'none',
  },
  '&[data-highlighted]': {
    backgroundColor: theme.palette.action.hover,
  },
  '& svg': {
    marginRight: theme.spacing(1),
  },
  '&[data-state="open"]': {
    backgroundColor: theme.palette.action.selected,
  },
}));

const VMList: React.FC = () => {
  const { t } = useLanguage();
  const { actualMode } = useTheme();
  const theme = useMuiTheme();
  const isMobile = useMediaQuery(theme.breakpoints.down('sm'));
  const [vms, setVms] = useState<VM[]>([]);
  const [totalVmCount, setTotalVmCount] = useState(0);
  const { disconnectedCount, disconnectedVcenters } = useConnectionStatus();
  const { addUpload, updateProgress, removeUpload } = useUploadProgress();
  const { addSnapshot } = useSnapshotProgress();
  const [selectedVM, setSelectedVM] = useState<VM | null>(null);
  const [hoveredVM, setHoveredVM] = useState<VM | null>(null);
  const [openContextMenuId, setOpenContextMenuId] = useState<number | null>(null);
  const tableContainerRef = useRef<HTMLDivElement>(null);
  const [existingIsoDialogOpen, setExistingIsoDialogOpen] = useState(false);
  const [isoUploadDialogOpen, setIsoUploadDialogOpen] = useState(false);
  const [snapshotDialogOpen, setSnapshotDialogOpen] = useState(false);
  // SnapshotProgressDialog kaldırıldı - snapshot'lar notification history'de takip ediliyor
  const [searchTerm, setSearchTerm] = useState('');
  const [searchType, setSearchType] = useState<'name_or_ip' | 'name' | 'tags' | 'vcenter' | 'ip_address' | 'power_state' | 'os_version' | 'vm_tools_version'>('name_or_ip');
  const [sortField, setSortField] = useState<SortField>('name');
  const [sortOrder, setSortOrder] = useState<SortOrder>('asc');
  const [page, setPage] = useState(1);
  const [pageInput, setPageInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false); // Quick refresh
  const [fullSyncing, setFullSyncing] = useState(false); // Full sync (vCenter)
  const [syncProgress, setSyncProgress] = useState<{ message: string; vmsSynced?: number; vcentersCompleted?: number; totalVcenters?: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [snackbar, setSnackbar] = useState({ open: false, message: '', severity: 'success' as 'success' | 'error' | 'info' | 'warning' });
  // Snackbar history'yi localStorage'dan yükle
  const loadHistoryFromStorage = (): Array<{ message: string; severity: 'success' | 'error' | 'info' | 'warning'; timestamp: Date }> => {
    try {
      const stored = localStorage.getItem('snackbarHistory');
      if (stored) {
        const parsed = JSON.parse(stored);
        return parsed.map((item: any) => ({
          ...item,
          timestamp: new Date(item.timestamp)
        }));
      }
    } catch (e) {
      console.error('Failed to load snackbar history from storage:', e);
    }
    return [];
  };

  const [snackbarHistory, setSnackbarHistory] = useState<Array<{ message: string; severity: 'success' | 'error' | 'info' | 'warning'; timestamp: Date }>>(loadHistoryFromStorage());
  
  // History değiştiğinde localStorage'a kaydet
  useEffect(() => {
    try {
      localStorage.setItem('snackbarHistory', JSON.stringify(snackbarHistory));
    } catch (e) {
      console.error('Failed to save snackbar history to storage:', e);
    }
  }, [snackbarHistory]);
  const [selectedVmMountedIso, setSelectedVmMountedIso] = useState<{ mounted: boolean; iso_name?: string | null } | null>(null);
  const [itemsPerPage, setItemsPerPage] = useState<number>(20);
  // Checkbox işaretli DEĞİLKEN sadece poweredOn VM'ler, işaretliyken tümü
  // Load from localStorage or default to false
  const [showAll, setShowAll] = useState(false);
  const [wrapText, setWrapText] = useState<boolean>(() => {
    try {
      return localStorage.getItem('vmList_wrapText') === 'true';
    } catch (e) {
      return false;
    }
  });

  // Kolon göster/gizle özelliği
  interface ColumnConfig {
    key: string;
    label: string;
    defaultVisible: boolean;
  }

  const columnDefinitions: ColumnConfig[] = useMemo(() => [
    { key: 'vcenter_name', label: t('vmList.vcenter'), defaultVisible: true },
    { key: 'name', label: t('vmList.name'), defaultVisible: true },
    { key: 'ip_address', label: t('vmList.ipAddress'), defaultVisible: true },
    { key: 'tags', label: t('vmList.tags'), defaultVisible: true },
    { key: 'power_state', label: t('vmList.powerState'), defaultVisible: true },
    { key: 'cpu_count', label: t('vmList.cpu'), defaultVisible: true },
    { key: 'memory_mb', label: t('vmList.memory'), defaultVisible: true },
    { key: 'disk_total_gb', label: t('vmList.diskSize'), defaultVisible: true },
    { key: 'os_version', label: t('vmList.osVersion'), defaultVisible: true },
    { key: 'vm_tools_version', label: t('vmList.vmToolsVersion'), defaultVisible: true },
  ], [t]);

  const [columnVisibility, setColumnVisibility] = useState<Record<string, boolean>>(() => {
    // Default değerler (ilk açılışta yeni kullanıcılar için)
    const defaults = {
      name: true,
      tags: true,
      vcenter_name: true,
      ip_address: true,
      power_state: true,
      cpu_count: true,
      memory_mb: true,
      disk_total_gb: true,
      os_version: true,
      vm_tools_version: false,
    };
    
    try {
      const stored = localStorage.getItem('vmListColumnVisibility');
      if (stored) {
        const parsed = JSON.parse(stored);
        // Stored değerleri default değerlerle birleştir (yeni kolonlar için default değerleri kullan)
        return { ...defaults, ...parsed };
      }
    } catch (e) {
      console.error('Failed to load column visibility from storage:', e);
    }
    // Default değerleri döndür
    return defaults;
  });
  const [columnDialogOpen, setColumnDialogOpen] = useState(false);
  const [exportMenuOpen, setExportMenuOpen] = useState(false);
  const [summaryOpen, setSummaryOpen] = useState(false);
  const [summaryLoading, setSummaryLoading] = useState(false);
  const [summaryData, setSummaryData] = useState<any | null>(null);
  const [summaryError, setSummaryError] = useState<string | null>(null);
  const [summaryGeneratedAt, setSummaryGeneratedAt] = useState<string | null>(null);
  const [snapshotLoading, setSnapshotLoading] = useState(false);
  const [snapshotItems, setSnapshotItems] = useState<any[]>([]);
  const [debouncedSearchTerm, setDebouncedSearchTerm] = useState('');
  const [listHasMore, setListHasMore] = useState(false);
  const vmRequestAbortRef = useRef<AbortController | null>(null);
  const lastVmRequestKeyRef = useRef<string>('');
  /** Keyset: sayfa p sonrası için next_cursor (p yanıtından). */
  const nextCursorByPageRef = useRef<Record<number, string>>({});

  useEffect(() => {
    try {
      localStorage.setItem('vmListColumnVisibility', JSON.stringify(columnVisibility));
    } catch (e) {
      console.error('Failed to save column visibility to storage:', e);
    }
  }, [columnVisibility]);

  const handleColumnVisibilityChange = (key: string) => {
    setColumnVisibility(prev => ({
      ...prev,
      [key]: !prev[key]
    }));
  };

  const filteredVms = useMemo(() => (Array.isArray(vms) ? vms : []), [vms]);
  const paginatedVms = useMemo(() => (Array.isArray(vms) ? vms : []), [vms]);
  const safeVms = useMemo(() => (Array.isArray(vms) ? vms : []), [vms]);
  const totalPages = Math.max(1, Math.ceil(totalVmCount / itemsPerPage));
  const useKeysetPagination = useMemo(
    () => sortField !== 'ip_address' && sortField !== 'disk_total_gb',
    [sortField],
  );

  useEffect(() => {
    setPageInput(page.toString());
  }, [page]);

  useEffect(() => {
    const timeoutId = window.setTimeout(() => {
      setDebouncedSearchTerm(searchTerm);
    }, 400);
    return () => window.clearTimeout(timeoutId);
  }, [searchTerm]);

  useEffect(() => {
    setPage(1);
    nextCursorByPageRef.current = {};
  }, [searchTerm, searchType, showAll, itemsPerPage, sortField, sortOrder]);

  const handlePageInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setPageInput(e.target.value);
  };

  const handlePageInputKeyPress = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') {
      const pageNum = parseInt(pageInput);
      if (pageNum >= 1 && pageNum <= totalPages) {
        setPage(pageNum);
      } else {
        setPageInput(page.toString());
      }
    }
  };

  const handlePageInputBlur = () => {
    const pageNum = parseInt(pageInput);
    if (pageNum >= 1 && pageNum <= totalPages) {
      setPage(pageNum);
    } else {
      setPageInput(page.toString());
    }
  };

  const fetchVMs = useCallback(async (options?: { force?: boolean }) => {
    const force = options?.force === true;
    const useKeyset = sortField !== 'ip_address' && sortField !== 'disk_total_gb';
    const cursorToken = useKeyset && page > 1 ? nextCursorByPageRef.current[page - 1] : undefined;
    const requestParams: Record<string, unknown> = {
      pagination: useKeyset ? 'keyset' : 'offset',
      page,
      page_size: itemsPerPage,
      sort_field: sortField,
      sort_order: sortOrder,
      search_term: debouncedSearchTerm || undefined,
      search_type: searchType,
      show_all: showAll,
    };
    if (useKeyset && cursorToken) {
      requestParams.cursor = cursorToken;
    }
    const requestKey = JSON.stringify(requestParams);
    if (!force && requestKey === lastVmRequestKeyRef.current) {
      return;
    }

    if (vmRequestAbortRef.current) {
      vmRequestAbortRef.current.abort();
    }
    const abortController = new AbortController();
    vmRequestAbortRef.current = abortController;

    setLoading(true);
    setError(null);
    try {
      const response = await api.get('/vms', {
        params: requestParams,
        signal: abortController.signal,
      });
      const payload = response.data || {};
      const vmItems = Array.isArray(payload?.items)
        ? payload.items
        : (Array.isArray(response.data) ? response.data : []);
      setVms(vmItems);
      const total = typeof payload?.total === 'number' ? payload.total : vmItems.length;
      setTotalVmCount(total);
      if (useKeyset) {
        if (typeof payload?.next_cursor === 'string' && payload.next_cursor) {
          nextCursorByPageRef.current[page] = payload.next_cursor;
        }
        setListHasMore(!!payload?.has_more);
      } else {
        setListHasMore(page * itemsPerPage < total);
      }
      lastVmRequestKeyRef.current = requestKey;
    } catch (error: any) {
      if (error?.code === 'ERR_CANCELED') {
        return;
      }

      console.error('VM fetch failed:', error);
      const status = error?.response?.status;
      if (status === 429) {
        const retryAfter = Number(error?.response?.headers?.['retry-after'] ?? error?.response?.data?.retry_after);
        const retryMessage = Number.isFinite(retryAfter) && retryAfter > 0
          ? ` Lütfen ${retryAfter} sn sonra tekrar deneyin.`
          : '';
        setError('VM listesi yüklenemedi: Rate limit exceeded.' + retryMessage);
      } else {
        setError('VM listesi yüklenemedi: ' + (error.response?.data?.detail || 'Bilinmeyen hata'));
        setVms([]);
        setTotalVmCount(0);
        setListHasMore(false);
      }
    } finally {
      if (vmRequestAbortRef.current === abortController) {
        vmRequestAbortRef.current = null;
      }
      setLoading(false);
    }
  }, [page, itemsPerPage, sortField, sortOrder, debouncedSearchTerm, searchType, showAll]);

  useEffect(() => {
    fetchVMs();
  }, [fetchVMs]);

  useEffect(() => {
    return () => {
      if (vmRequestAbortRef.current) {
        vmRequestAbortRef.current.abort();
      }
    };
  }, []);

  useEffect(() => {
    const loadUserPreferences = async () => {
      try {
        const response = await api.get('/profile/me');
        if (response.data?.items_per_page) {
          setItemsPerPage(response.data.items_per_page);
        }
      } catch (error) {
        console.error('Failed to load user preferences:', error);
        setItemsPerPage(20);
      }
    };
    loadUserPreferences();
  }, []);

  const handleRefresh = useCallback(async () => {
    // Quick refresh: yalnızca mevcut veriyi çek
    setRefreshing(true);
    setError(null);
    setSyncProgress(null);
    try {
      await fetchVMs({ force: true });
      setSnackbar({
        open: true,
        message: t('vmList.refresh'),
        severity: 'success',
      });
    } catch (error: any) {
      console.error('Quick refresh failed:', error);
      setSnackbar({
        open: true,
        message: t('common.error'),
        severity: 'error',
      });
    } finally {
      setRefreshing(false);
    }
  }, [t, fetchVMs]);

  const handleFullSync = async () => {
    setFullSyncing(true);
    setError(null);
    setSyncProgress({ message: t('vmList.fullSyncInitial') });

    try {
      // Trigger vCenter sync - job_id al
      const syncResponse = await api.post('/vms/sync');
      const jobId = syncResponse.data.job_id;

      if (!jobId) {
        // Eski format - direkt sonuç dönmüş
        setSyncProgress({
          message: t('vmList.fullSyncUpdating'),
          vmsSynced: syncResponse.data.vms_synced || 0,
        });
        await fetchVMs();
        setSyncProgress(null);
        setSnackbar({
          open: true,
          message: t('vmList.fullSyncCompleted', {
            vms: syncResponse.data.vms_synced || 0,
            ok: 1,
            total: 1,
          }),
          severity: 'success',
        });
        return;
      }

      // Polling ile sync durumunu kontrol et
      let pollCount = 0;
      const maxPolls = 120; // 120 saniye (her 1 saniyede bir)
      let timeoutId: NodeJS.Timeout | null = null;
      let isCancelled = false;

      const pollSyncStatus = async (): Promise<void> => {
        if (isCancelled) {
          return;
        }

        try {
          const statusResponse = await api.get(`/vms/sync/status/${jobId}`);
          const status = statusResponse.data;

          if (isCancelled) return;

          setSyncProgress({
            message: t('vmList.fullSyncProgress', {
              completed: status.completed || 0,
              total: status.vcenters || 0,
            }),
            vcentersCompleted: status.completed || 0,
            totalVcenters: status.vcenters || 0,
            vmsSynced: status.total_vms || 0,
          });

          if (status.status === 'completed') {
            setSyncProgress({
              message: t('vmList.fullSyncUpdating'),
              vmsSynced: status.total_vms || 0,
            });
            await fetchVMs();
            setSyncProgress(null);
            const successCount = status.results?.filter((r: any) => r.status === 'success').length || 0;
            setSnackbar({
              open: true,
              message: t('vmList.fullSyncCompleted', {
                vms: status.total_vms || 0,
                ok: successCount,
                total: status.vcenters || 0,
              }),
              severity: 'success',
            });
            return;
          } else if (status.status === 'failed') {
            throw new Error(status.error || t('vmList.fullSyncFailed'));
          } else if (status.status === 'running' && pollCount < maxPolls && !isCancelled) {
            pollCount++;
            timeoutId = setTimeout(() => {
              pollSyncStatus().catch((error) => {
                if (!isCancelled) {
                  console.error('Polling error:', error);
                }
              });
            }, 1000); // 1 saniye aralıkla poll et
          } else {
            if (!isCancelled) {
              throw new Error(t('vmList.fullSyncTimeout'));
            }
          }
        } catch (pollError: any) {
          if (isCancelled) return;

          if (pollError.response?.status === 404) {
            setSyncProgress({
              message: t('vmList.fullSyncUpdating'),
            });
            await fetchVMs();
            setSyncProgress(null);
            setSnackbar({
              open: true,
              message: t('vmList.vmListUpdated'),
              severity: 'success',
            });
            return;
          }
          throw pollError;
        }
      };

      await pollSyncStatus();
    } catch (error: any) {
      console.error('VM sync failed:', error);
      setError(t('vmList.fullSyncFailed') + ': ' + (error.response?.data?.detail || error.message || t('common.unknownError')));
      setSyncProgress(null);
      setSnackbar({
        open: true,
        message: t('vmList.fullSyncFailed'),
        severity: 'error',
      });
    } finally {
      setFullSyncing(false);
    }
  };


  const fetchSnapshots = async (vmId: number) => {
    setSnapshotLoading(true);
    try {
      const res = await api.get(`/vms/${vmId}/snapshots`);
      setSnapshotItems(res.data || []);
    } catch (err) {
      console.error('Snapshots fetch failed:', err);
      setSnapshotItems([]);
    } finally {
      setSnapshotLoading(false);
    }
  };

  const openSummary = async (vm: VM) => {
    setSelectedVM(vm);
    setSummaryOpen(true);
    setSummaryLoading(true);
    setSummaryError(null);
    setSnapshotItems([]);
    setSnapshotLoading(true);
    try {
      const res = await api.get(`/vms/${vm.id}/summary`);
      setSummaryData(res.data);
      setSummaryGeneratedAt(res.headers?.['x-generated-at'] || null);
      await fetchSnapshots(vm.id);
    } catch (error: any) {
      console.error('Summary fetch failed:', error);
      setSummaryError(error?.response?.data?.detail || t('common.error'));
      setSnapshotLoading(false);
    } finally {
      setSummaryLoading(false);
    }
  };

  const handleSort = (field: SortField) => {
    if (sortField === field) {
      setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc');
    } else {
      setSortField(field);
      setSortOrder('asc');
    }
  };

  const handleMenuClose = () => {
    setSelectedVM(null);
    setSelectedVmMountedIso(null);
  };

  const loadMountedIsoForVm = async (vmId: number) => {
    try {
      const response = await api.get(`/vms/${vmId}/mounted-iso`);
      const data = response.data;
      // Response geldiğinde selectedVM hala aynı VM mi kontrol et
      // Eğer kullanıcı başka bir VM seçtiyse, state'i güncelleme
      if (selectedVM?.id !== vmId) {
        return;
      }
      if (data && data.mounted) {
        setSelectedVmMountedIso({ mounted: true, iso_name: data.iso_name || data.datastore_path });
      } else {
        setSelectedVmMountedIso({ mounted: false });
      }
    } catch (err) {
      console.error('Mounted ISO bilgisi alınamadı:', err);
      // Hata durumunda da selectedVM kontrolü yap
      if (selectedVM?.id === vmId) {
        setSelectedVmMountedIso(null);
      }
    }
  };

  const handleExistingISOUnmount = () => {
    // ISO Unmount işlemi artık yapılmıyor - yeni ISO mount edildiğinde eski otomatik değişir
  };

  const showSnackbar = (message: string, severity: 'success' | 'error' | 'info' | 'warning') => {
    setSnackbar({ open: true, message, severity });
    
    // History'ye ekle (sınırsız) - localStorage'a kaydedilecek
    setSnackbarHistory((prev) => {
      return [{ message, severity, timestamp: new Date() }, ...prev];
    });
  };

  const refreshSingleVM = async (vmId: number): Promise<VM | null> => {
    try {
      const response = await api.post(`/vms/${vmId}/refresh`);
      return response.data;
    } catch (error: any) {
      console.error('VM refresh failed:', error);
      return null;
    }
  };

  const pollVMRefresh = (vmId: number, maxAttempts: number = 15, intervalMs: number = 2000, onPowerStateChange?: (oldState: string, newState: string, vm: VM) => void): (() => void) => {
    // VM açılması/kapanması için polling yap (örn. 30 saniye)
    let attempts = 0;
    let timeoutId: NodeJS.Timeout | null = null;
    let isCancelled = false;
    let lastPowerState: string | null = null;
    
    const poll = async (): Promise<void> => {
      if (isCancelled || attempts >= maxAttempts) {
        return; // Polling süresi doldu veya iptal edildi
      }
      
      attempts++;
      try {
        // Refresh butonu gibi çalış: refreshSingleVM kullan
        const updatedVM = await refreshSingleVM(vmId);
        
        if (isCancelled) return; // Component unmount olduysa durdur
        
        if (updatedVM) {
          // Power state değişikliğini kontrol et
          if (lastPowerState !== null && lastPowerState !== updatedVM.power_state && onPowerStateChange) {
            const vm = safeVms.find(v => v.id === vmId);
            if (vm) {
              onPowerStateChange(lastPowerState, updatedVM.power_state, vm);
            }
          }
          lastPowerState = updatedVM.power_state;
          
          // VM'yi state'te güncelle (refresh butonu gibi)
          setVms((prevVms) => 
            (Array.isArray(prevVms) ? prevVms : []).map((vm) => (vm.id === vmId ? updatedVM : vm))
          );
          
          // Eğer VM açıldıysa ve IP adresi varsa polling'i durdur
          if (updatedVM.power_state === 'poweredOn' && updatedVM.ip_address) {
            isCancelled = true;
            if (timeoutId) {
              clearTimeout(timeoutId);
            }
            return; // VM açıldı ve IP aldı, polling'i durdur
          }
        } else {
          // Refresh başarısız oldu, bir sonraki denemede tekrar dene
          console.warn(`VM refresh failed for VM ${vmId}, attempt ${attempts}`);
        }
        
        // Belirli aralıklarla tekrar dene
        if (attempts < maxAttempts && !isCancelled) {
          timeoutId = setTimeout(() => {
            poll().catch((error) => {
              if (!isCancelled) {
                console.error('VM refresh polling error:', error);
              }
            });
          }, intervalMs);
        } else {
          // Polling tamamlandı
          isCancelled = true;
        }
      } catch (error) {
        if (!isCancelled) {
          console.error('VM refresh error:', error);
          // Hata olsa bile bir sonraki denemede tekrar dene (maxAttempts'a kadar)
          if (attempts < maxAttempts && !isCancelled) {
            timeoutId = setTimeout(() => {
              poll().catch((error) => {
                if (!isCancelled) {
                  console.error('VM refresh polling error:', error);
                }
              });
            }, intervalMs);
          } else {
            isCancelled = true;
          }
        }
      }
    };
    
    // Polling'i başlat
    poll().catch((error) => {
      if (!isCancelled) {
        console.error('Polling start error:', error);
      }
    });
    
    // Cleanup function döndür
    return () => {
      isCancelled = true;
      if (timeoutId) {
        clearTimeout(timeoutId);
        timeoutId = null;
      }
    };
  };

  const handlePowerAction = async (action: string) => {
    if (!selectedVM) return;
    const vmId = selectedVM.id;
    handleMenuClose();
    
    // Action mapping
    const actionConfig: Record<string, { 
      displayName: string, 
      startMessage: string, 
      successMessage: string,
      requiresPoweredOn?: boolean,
      requiresPoweredOff?: boolean,
      requiresGuestTools?: boolean
    }> = {
      power_on: {
        displayName: t('vmList.powerOn'),
        startMessage: t('vmList.powerOnStarting', { name: selectedVM.name }),
        successMessage: t('vmList.powerOnSuccess', { name: selectedVM.name }),
        requiresPoweredOff: true
      },
      power_off: {
        displayName: t('vmList.powerOff'),
        startMessage: t('vmList.powerOffStarting', { name: selectedVM.name }),
        successMessage: t('vmList.powerOffSuccess', { name: selectedVM.name }),
        requiresPoweredOn: true
      },
      shutdown_guest: {
        displayName: t('vmList.shutdownGuest'),
        startMessage: t('vmList.shutdownGuestStarting', { name: selectedVM.name }),
        successMessage: t('vmList.shutdownGuestSuccess', { name: selectedVM.name }),
        requiresPoweredOn: true,
        requiresGuestTools: true
      },
      hard_stop: {
        displayName: t('vmList.hardStop'),
        startMessage: t('vmList.hardStopStarting', { name: selectedVM.name }),
        successMessage: t('vmList.hardStopSuccess', { name: selectedVM.name }),
        requiresPoweredOn: true
      },
      reset: {
        displayName: t('vmList.reset'),
        startMessage: t('vmList.resetStarting', { name: selectedVM.name }),
        successMessage: t('vmList.resetSuccess', { name: selectedVM.name }),
        requiresPoweredOn: true
      },
      restart_guest: {
        displayName: t('vmList.restartGuest'),
        startMessage: t('vmList.restartGuestStarting', { name: selectedVM.name }),
        successMessage: t('vmList.restartGuestSuccess', { name: selectedVM.name }),
        requiresPoweredOn: true,
        requiresGuestTools: true
      }
    };
    
    const config = actionConfig[action];
    if (!config) {
      showSnackbar(t('vmList.invalidPowerAction'), 'error');
      return;
    }
    
    // Validation
    if (config.requiresPoweredOn && selectedVM.power_state !== 'poweredOn') {
      showSnackbar(t('vmList.vmMustBeOn'), 'error');
      return;
    }
    
    if (config.requiresPoweredOff && selectedVM.power_state !== 'poweredOff') {
      showSnackbar(t('vmList.vmMustBeOff'), 'error');
      return;
    }
    
    // İlk mesaj: İşlem başladı
    showSnackbar(config.startMessage, 'info');
    
    try {
      // Backend'de _wait_for_task ile task tamamlanana kadar bekleniyor
      const response = await api.post('/vms/power', { 
        vm_id: vmId,
        action: action
      });
      
      // VM bilgilerini güncelle
      const updatedVM = response.data.vm;
      if (updatedVM) {
        setVms((prevVms) => 
          (Array.isArray(prevVms) ? prevVms : []).map((vm) => (vm.id === vmId ? { ...vm, ...updatedVM } : vm))
        );
      } else {
        // Fallback: refresh yap
        const refreshedVM = await refreshSingleVM(vmId);
        if (refreshedVM) {
          setVms((prevVms) => 
            (Array.isArray(prevVms) ? prevVms : []).map((vm) => (vm.id === vmId ? refreshedVM : vm))
          );
        }
      }
      
      // Power on için özel işlem
      if (action === 'power_on') {
        // "VM açıldı" mesajını 5 saniye sonra göster
        setTimeout(() => {
          showSnackbar(config.successMessage, 'success');
        }, 5000);
        
        // Polling'i 5 saniye sonra başlat (IP alması için)
        // VM'nin açılması ve IP alması için daha sık kontrol et
        setTimeout(() => {
          pollVMRefresh(vmId, 30, 1000); // 30 saniye boyunca her 1 saniyede bir kontrol et (daha hızlı)
        }, 5000); // 5 saniye bekle (VM'nin açılması için)
      } else {
        // Diğer işlemler için mesajı hemen göster
        showSnackbar(config.successMessage, 'success');
      }
      
      // Shutdown guest için polling başlat (power state'in poweredOff'a dönmesi için)
      if (action === 'shutdown_guest') {
        pollVMRefresh(vmId, 20, 2000);
      }
      
      // Restart guest için özel polling - IP'nin gitmesi ve geri gelmesi için
      if (action === 'restart_guest') {
        const initialIP = updatedVM?.ip_address || selectedVM.ip_address;
        pollVMRefresh(vmId, 20, 2000, (oldState, newState, vm) => {
          // IP değişikliklerini izle
          const currentVM = safeVms.find(v => v.id === vmId);
          if (currentVM) {
            // IP kayboldu mu kontrol et
            if (initialIP && !currentVM.ip_address) {
              // IP kayboldu, state'i güncelle (pollVMRefresh zaten güncelliyor ama emin olmak için)
              setVms((prevVms) => 
                (Array.isArray(prevVms) ? prevVms : []).map((v) => (v.id === vmId ? { ...v, ip_address: null } : v))
              );
            }
            // IP geri geldi mi kontrol et (pollVMRefresh zaten güncelliyor)
          }
        });
      }
      
    } catch (error: any) {
      console.error('Power action failed:', error);
      showSnackbar(`${config.displayName} ${t('common.error')}: ${error.response?.data?.detail || t('common.error')}`, 'error');
    }
  };

  const handleRefreshVM = async () => {
    if (!selectedVM) return;
    const vmId = selectedVM.id;
    const vmName = selectedVM.name; // Store name before closing menu
    handleMenuClose();
    
    showSnackbar(t('vmList.vmRefreshing', { name: vmName }), 'info');
    
    try {
      const refreshedVM = await refreshSingleVM(vmId);
      if (refreshedVM) {
        setVms((prevVms) => 
          (Array.isArray(prevVms) ? prevVms : []).map((vm) => (vm.id === vmId ? refreshedVM : vm))
        );
        showSnackbar(t('vmList.vmRefreshed', { name: vmName }), 'success');
      } else {
        showSnackbar(t('vmList.vmRefreshFailed'), 'error');
      }
    } catch (error: any) {
      console.error('VM refresh failed:', error);
      showSnackbar(`${t('vmList.vmRefreshFailed')}: ${error.response?.data?.detail || t('common.error')}`, 'error');
    }
  };

  const handleSnapshot = () => {
    if (!selectedVM) return;
    // Don't close menu here - keep selectedVM for dialog
    setSnapshotDialogOpen(true);
  };

  const handleSnapshotConfirm = async (snapshotName: string, includeMemory: boolean) => {
    if (!selectedVM) return;
    
    // Başlangıç bildirimi (hem memory'li hem memory'siz için)
    const startMessage = includeMemory 
      ? t('vmList.snapshotStartingWithMemory', { snapshotName, vmName: selectedVM.name })
      : t('vmList.snapshotStarting', { snapshotName, vmName: selectedVM.name });
    showSnackbar(startMessage, 'info');
    
    // Snapshot'ı context'e ekle (hem memory'li hem memory'siz için)
    // Memory'siz snapshot için task_id yerine geçici ID kullan
    const tempTaskId = includeMemory ? undefined : `snapshot-${selectedVM.id}-${Date.now()}`;
    
    try {
      // Memory dahil snapshot'lar async task olarak çalışır, progress dialog göster
      const response = await api.post('/vms/snapshot', {
        vm_id: selectedVM.id,
        snapshot_name: snapshotName,
        include_memory: includeMemory,
      });
      
      // Async task başlatıldıysa context'e ekle (notification history'de gösterilecek)
      if (response.data.async && response.data.task_id) {
        const taskId = response.data.task_id;
        const newSnapshot = {
          vmId: selectedVM.id,
          vmName: selectedVM.name,
          snapshotName: snapshotName,
          taskId: taskId,
        };
        addSnapshot(taskId, newSnapshot); // Context'e ekle - AdminDashboard notification history'de gösterilecek
        handleMenuClose(); // Menu'yu kapat
      } else {
        // Sync snapshot (memory olmadan) hızlı, direkt başarı mesajı göster
        const vmName = response.data.vm_name || selectedVM.name;
        showSnackbar(t('vmList.snapshotCreated', { name: snapshotName, vmName }), 'success');
        handleMenuClose(); // Close menu after successful snapshot
      }
    } catch (error: any) {
      console.error('Snapshot failed:', error);
      showSnackbar(`${t('vmList.snapshotCreateFailed')}: ${error.response?.data?.detail || t('common.error')}`, 'error');
    }
  };

  // handleSnapshotUpdate ve handleSnapshotRemove kaldırıldı
  // Snapshot progress takibi AdminDashboard'da yapılıyor (notification history'de)

  const handleConsole = async (type: 'text' | 'vmrc' | 'html5') => {
    const vmToUse = selectedVM || hoveredVM;
    if (!vmToUse || !vmToUse.id) {
      showSnackbar(t('vmList.selectVM'), 'error');
      handleMenuClose();
      return;
    }
    setOpenContextMenuId(null);
    handleMenuClose();
    
    // Text console kaldırıldı - artık desteklenmiyor
    if (type === 'text') {
      return;
    }
    
    // HTML5 Console için direkt yeni sekmede aç (customer panel ile aynı)
    if (type === 'html5') {
      try {
        const response = await api.get(`/vms/${vmToUse.id}/console-ticket`);
        if (response.data?.webmks_url) {
          window.open(response.data.webmks_url, '_blank');
        } else {
          showSnackbar(t('vmList.html5ConsoleUrlFailed'), 'error');
        }
      } catch (error: any) {
        console.error('Console ticket failed:', error);
        showSnackbar(`${t('vmList.consoleTicketFailed')}: ${error.response?.data?.detail || t('common.error')}`, 'error');
      }
      return;
    }

    // VMRC için de direkt yeni sekmede aç (dialog kullanma)
    if (type === 'vmrc') {
      try {
        const response = await api.get(`/vms/${vmToUse.id}/console-ticket`);
        if (response.data?.vmrc_url) {
          window.open(response.data.vmrc_url, '_blank');
        } else {
          showSnackbar(t('vmList.consoleTicketFailed'), 'error');
        }
      } catch (error: any) {
        console.error('VMRC console ticket failed:', error);
        showSnackbar(`${t('vmList.consoleTicketFailed')}: ${error.response?.data?.detail || t('common.error')}`, 'error');
      }
      return;
    }
  };

  const handleExistingISOMountOpen = () => {
    if (!selectedVM) {
      showSnackbar(t('vmList.selectVM'), 'error');
      return;
    }
    setOpenContextMenuId(null);
    setExistingIsoDialogOpen(true);
  };

  const handleDisconnectISO = async () => {
    const vmToUse = selectedVM || hoveredVM;
    if (!vmToUse || !vmToUse.id) {
      showSnackbar(t('vmList.selectVM'), 'error');
      return;
    }
    
    if (!vmToUse.iso_mounted) {
      showSnackbar(t('vmList.noIsoMounted') || 'ISO mounted değil', 'warning');
      return;
    }
    
    setOpenContextMenuId(null);
    
    // İşlem başladığında kullanıcıya bildir
    const startingMessage = t('vmList.isoDisconnectStarting', { name: vmToUse.name });
    showSnackbar(startingMessage, 'info');
    
    try {
      const response = await api.post('/vms/disconnect-iso', {
        vm_id: vmToUse.id,
      });
      
      if (response.data.status === 'success') {
        showSnackbar(t('vmList.isoDisconnected'), 'success');
        
        // VM listesini refresh et ve state'i güncelle
        const refreshedVM = await refreshSingleVM(vmToUse.id);
        if (refreshedVM) {
          setVms((prevVms) => 
            (Array.isArray(prevVms) ? prevVms : []).map((vm) => (vm.id === vmToUse.id ? refreshedVM : vm))
          );
        }
        
        // WebSocket mesajı bekleniyor (vm_updated) ama manuel refresh de yapıyoruz
      } else {
        showSnackbar(t('vmList.isoDisconnectError'), 'error');
      }
    } catch (error: any) {
      console.error('ISO disconnect error:', error);
      const errorMessage = error.response?.data?.detail || error.message || t('vmList.isoDisconnectError');
      
      // InvalidDeviceBacking hatası olsa bile başarılı sayılabilir (disconnect yapılmış)
      if (errorMessage.includes('InvalidDeviceBacking') || errorMessage.includes('Incompatible device backing')) {
        showSnackbar(t('vmList.isoDisconnected'), 'success');
        // VM listesini refresh et ve state'i güncelle
        const refreshedVM = await refreshSingleVM(vmToUse.id);
        if (refreshedVM) {
          setVms((prevVms) => 
            (Array.isArray(prevVms) ? prevVms : []).map((vm) => (vm.id === vmToUse.id ? refreshedVM : vm))
          );
        }
      } else {
        showSnackbar(errorMessage, 'error');
      }
    }
  };

  const handleHTML5Console = async () => {
    const vmToUse = selectedVM || hoveredVM;
    if (!vmToUse || !vmToUse.id) {
      showSnackbar(t('vmList.selectVM'), 'error');
      return;
    }
    setOpenContextMenuId(null);
    handleMenuClose();

    if (vmToUse.power_state !== 'poweredOn') {
      showSnackbar(t('vmList.html5ConsoleRequiresOn'), 'error');
      return;
    }

    try {
      // Console ticket al
      const response = await api.get(`/vms/${vmToUse.id}/console-ticket`, {
        params: { console_type: 'html5' }
      });

      const consoleInfo = response.data;
      if (!consoleInfo?.webmks_url) {
        showSnackbar(t('vmList.html5ConsoleUrlNotFound'), 'error');
        return;
      }

      // Backend'den HTML5 console sayfasını fetch et (vCenter REST API session ile)
      // Token olarak user ID kullan (basit token)
      const token = localStorage.getItem('token') || '';
      const html5ConsolePageUrl = `/api/v1/vms/${vmToUse.id}/html5-console-page?token=${token}`;
      
      // HTML5 console sayfasını fetch et
      const htmlResponse = await fetch(html5ConsolePageUrl, {
        method: 'GET',
        headers: {
          'Authorization': `Bearer ${token}`,
        },
      });

      if (!htmlResponse.ok) {
        throw new Error(`HTML5 Console sayfası alınamadı: ${htmlResponse.status}`);
      }

      // HTML içeriğini al
      const htmlContent = await htmlResponse.text();

      // Blob URL oluştur
      const blob = new Blob([htmlContent], { type: 'text/html' });
      const blobUrl = URL.createObjectURL(blob);

      // Yeni sekmede aç
      const newWindow = window.open(blobUrl, '_blank');
      
      if (newWindow) {
        // Blob URL'i temizle (window kapatıldığında)
        newWindow.addEventListener('beforeunload', () => {
          URL.revokeObjectURL(blobUrl);
        });
        showSnackbar(t('vmList.html5ConsoleOpened'), 'success');
      } else {
        URL.revokeObjectURL(blobUrl);
        showSnackbar(t('vmList.html5ConsoleFailed') + ': Popup blocked', 'error');
      }
    } catch (error: any) {
      console.error('HTML5 Console hatası:', error);
      showSnackbar(`${t('vmList.html5ConsoleFailed')}: ${error.response?.data?.detail || t('common.error')}`, 'error');
    }
  };

  const handleISOUploadOpen = (e?: React.MouseEvent) => {
    if (e) {
      e.stopPropagation();
    }
    if (!selectedVM) {
      showSnackbar(t('vmList.selectVM'), 'error');
      return;
    }
    setOpenContextMenuId(null);
    setIsoUploadDialogOpen(true);
  };

  const handleUploadStart = (uploadId: string) => {
    if (!selectedVM) return;
    
    addUpload(uploadId, {
      vmId: selectedVM.id,
      vmName: selectedVM.name,
      uploadId,
    });
    
    showSnackbar(t('vmList.isoUploadStarted'), 'success');
  };

  const handleUploadUpdate = (uploadId: string, progress: any) => {
    // Sadece progress güncellemesi yap, notification AdminDashboard.tsx'te ekleniyor
    updateProgress(uploadId, progress);
  };

  const handleExport = async (format: string) => {
    try {
      // Use canonical column order from columnDefinitions so exports
      // match the on-screen table order regardless of object key insertion order.
      const visibleColumns = columnDefinitions
        .map((c) => c.key)
        .filter((key) => columnVisibility[key]);

      const response = await api.post(`/export/${format === 'excel' ? 'excel' : format === 'word' ? 'word' : format}`, {
        columns: visibleColumns,
        sort_field: sortField,
        sort_order: sortOrder,
        search_term: debouncedSearchTerm || undefined,
        search_type: searchType,
        show_all: showAll,
      }, { responseType: 'blob' });
      
      const url = window.URL.createObjectURL(new Blob([response.data]));
      const link = document.createElement('a');
      link.href = url;
      const fileExtension = format === 'excel' ? 'xlsx' : format === 'word' ? 'docx' : format;
      link.setAttribute('download', `vms_${new Date().toISOString().split('T')[0]}.${fileExtension}`);
      document.body.appendChild(link);
      link.click();
      link.remove();
    } catch (error) {
      console.error('Export failed:', error);
    }
  };

  const getSortIcon = (field: SortField) => {
    if (sortField !== field) return null;
    return sortOrder === 'asc' ? <ArrowUpIcon fontSize="small" /> : <ArrowDownIcon fontSize="small" />;
  };

  const getPowerStateChip = (powerState: string) => {
    const stateMap: Record<string, { label: string; bgColor: string }> = {
      poweredOn:  { label: t('powerState.powerOn'),  bgColor: '#4caf50' },
      poweredOff: { label: t('powerState.powerOff'), bgColor: '#f44336' },
      suspended:  { label: t('powerState.suspend'),  bgColor: '#ff9800' },
    };

    const state = stateMap[powerState] || { label: powerState, bgColor: '#9e9e9e' };

    return (
      <Tooltip title={state.label} placement="top">
        <Box
          role="img"
          aria-label={`Power: ${state.label}`}
          sx={{
            display: 'inline-block',
            width: 12,
            height: 12,
            borderRadius: '50%',
            backgroundColor: state.bgColor,
            verticalAlign: 'middle',
            boxShadow: (theme) =>
              theme.palette.mode === 'dark'
                ? `0 0 0 1px rgba(255,255,255,0.15)`
                : `0 0 0 1px rgba(0,0,0,0.1)`,
          }}
        />
      </Tooltip>
    );
  };

  return (
    <Box sx={{ position: 'relative' }}>
      <Backdrop
        open={fullSyncing}
        sx={{
          color: '#fff',
          zIndex: (theme) => theme.zIndex.drawer + 1,
          backdropFilter: 'blur(4px)',
          backgroundColor: 'rgba(0, 0, 0, 0.5)',
        }}
      >
        <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 2 }}>
          <CircularProgress color="inherit" size={60} />
          <Typography variant="h6" sx={{ fontWeight: 'bold' }}>
            {t('vmList.vmDiscoveryRunning')}
          </Typography>
        </Box>
      </Backdrop>

      <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 2, alignItems: 'center' }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <Typography variant="h4">{t('vmList.title')}</Typography>
          {disconnectedCount > 0 && (
            <Tooltip 
              title={
                <Box>
                  <Typography variant="body2" sx={{ mb: 0.5 }}>
                    {t('vmList.vcenterConnectionWarning')}
                  </Typography>
                  <Typography variant="caption">
                    {disconnectedVcenters.map(v => v.vcenter_name).join(', ')}
                  </Typography>
                </Box>
              }
            >
              <Badge badgeContent={disconnectedCount} color="error">
                <NotificationsIcon />
              </Badge>
            </Tooltip>
          )}
          <Tooltip title={t('vmList.showHideColumns')}>
            <IconButton
              onClick={() => {
                setOpenContextMenuId(null);
                setColumnDialogOpen(true);
              }}
              size="small"
              sx={{ ml: 1 }}
            >
              <ViewColumnIcon />
            </IconButton>
          </Tooltip>
        </Box>
        <Box sx={{ 
          display: 'flex', 
          gap: 1,
          flexWrap: { xs: 'wrap', sm: 'nowrap' },
          alignItems: 'center'
        }}>
          <Button
            variant="outlined"
            startIcon={refreshing ? <CircularProgress size={16} /> : <RefreshIcon />}
            onClick={handleRefresh}
            disabled={refreshing || fullSyncing}
            size={isMobile ? 'small' : 'medium'}
          >
            {refreshing ? t('vmList.refreshing') : t('vmList.refresh')}
          </Button>
          <Button
            variant="contained"
            startIcon={fullSyncing ? <CircularProgress size={16} /> : <RefreshIcon />}
            onClick={handleFullSync}
            disabled={fullSyncing || refreshing}
            size={isMobile ? 'small' : 'medium'}
          >
            {fullSyncing ? t('vmList.fullSyncing') : t('vmList.fullSync')}
          </Button>
          <DropdownMenu.Root open={exportMenuOpen} onOpenChange={setExportMenuOpen}>
            <DropdownMenu.Trigger asChild>
              <Button
                startIcon={<ExportIcon />}
                variant="outlined"
                size={isMobile ? 'small' : 'medium'}
              >
                {t('vmList.export')}
              </Button>
            </DropdownMenu.Trigger>
            <DropdownMenu.Portal>
              <StyledDropdownMenuContent>
                <StyledDropdownMenuItem onClick={() => { handleExport('csv'); setExportMenuOpen(false); }}>
                  <ExportIcon /> CSV
                </StyledDropdownMenuItem>
                <StyledDropdownMenuItem onClick={() => { handleExport('excel'); setExportMenuOpen(false); }}>
                  <ExportIcon /> Excel
                </StyledDropdownMenuItem>
                <StyledDropdownMenuItem onClick={() => { handleExport('pdf'); setExportMenuOpen(false); }}>
                  <ExportIcon /> PDF
                </StyledDropdownMenuItem>
                <StyledDropdownMenuItem onClick={() => { handleExport('word'); setExportMenuOpen(false); }}>
                  <ExportIcon /> Word
                </StyledDropdownMenuItem>
              </StyledDropdownMenuContent>
            </DropdownMenu.Portal>
          </DropdownMenu.Root>
        </Box>
      </Box>

      {error && (
        <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError(null)}>
          {error}
        </Alert>
      )}

      {syncProgress && (
        <Alert 
          severity="info" 
          sx={{ mb: 2 }}
          icon={refreshing ? <CircularProgress size={20} /> : undefined}
        >
          <Box>
            <Typography variant="body2" sx={{ mb: 1 }}>
              {syncProgress.message}
            </Typography>
            {syncProgress.vcentersCompleted !== undefined && syncProgress.totalVcenters !== undefined && (
              <Box sx={{ mb: 1 }}>
                <LinearProgress 
                  variant="determinate" 
                  value={(syncProgress.vcentersCompleted / syncProgress.totalVcenters) * 100}
                  sx={{ height: 6, borderRadius: 3 }}
                />
                <Typography variant="caption" sx={{ mt: 0.5, display: 'block' }}>
                  {syncProgress.vcentersCompleted}/{syncProgress.totalVcenters} vCenter tamamlandı
                  {syncProgress.vmsSynced !== undefined && ` • ${syncProgress.vmsSynced} VM senkronize edildi`}
                </Typography>
              </Box>
            )}
            {syncProgress.vmsSynced !== undefined && syncProgress.vcentersCompleted === undefined && (
              <Typography variant="caption" sx={{ display: 'block' }}>
                {syncProgress.vmsSynced} VM senkronize edildi
              </Typography>
            )}
          </Box>
        </Alert>
      )}

      <Box
        sx={{
          mb: 2,
          display: 'flex',
          flexDirection: 'row',
          flexWrap: 'wrap',
          gap: 2,
          alignItems: 'center',
        }}
      >
        <FormControl sx={{ minWidth: 200 }}>
          <InputLabel>{t('vmList.searchType')}</InputLabel>
          <Select
            value={searchType}
            label={t('vmList.searchType')}
            onChange={(e) => { setSearchType(e.target.value as typeof searchType); setPage(1); }}
          >
            <MenuItem value="name_or_ip">{t('vmList.searchTypeNameOrIp')}</MenuItem>
            <MenuItem value="name">{t('vmList.searchTypeName')}</MenuItem>
            <MenuItem value="tags">{t('vmList.searchTypeTags')}</MenuItem>
            <MenuItem value="ip_address">{t('vmList.searchTypeIpAddress')}</MenuItem>
            <MenuItem value="vcenter">{t('vmList.searchTypeVcenter')}</MenuItem>
            <MenuItem value="power_state">{t('vmList.searchTypePowerState')}</MenuItem>
            <MenuItem value="os_version">{t('vmList.searchTypeOS')}</MenuItem>
            <MenuItem value="vm_tools_version">{t('vmList.searchTypeVmToolsVersion')}</MenuItem>
          </Select>
        </FormControl>
        <Box sx={{ minWidth: 220, maxWidth: '100%', flexGrow: 1 }}>
          <TextField
            fullWidth
            placeholder={t('vmList.searchPlaceholder')}
            value={searchTerm}
            onChange={(e) => { setSearchTerm(e.target.value); setPage(1); }}
            InputProps={{
              startAdornment: (
                <InputAdornment position="start">
                  <SearchIcon />
                </InputAdornment>
              ),
            }}
          />
        </Box>
        <TextField
          type="number"
          size="small"
          label={t('vmList.itemsPerPage')}
          value={itemsPerPage}
          onChange={(e) => {
            const value = parseInt(e.target.value);
            if (!isNaN(value) && value >= 1 && value <= 1000) {
              setItemsPerPage(value);
            }
          }}
          onBlur={(e) => {
            const value = parseInt(e.target.value);
            if (!isNaN(value) && value >= 1 && value <= 1000) {
              // Only update if value actually changed
              if (value !== itemsPerPage) {
                setItemsPerPage(value);
                setPage(1); // Reset to first page when items per page changes
                // Update user preferences on blur
                api.put('/profile/preferences', {
                  items_per_page: value,
                }).catch((error) => {
                  console.error('Failed to update items_per_page preference:', error);
                });
              }
            } else {
              // Reset to current value if invalid
              e.target.value = itemsPerPage.toString();
            }
          }}
          inputProps={{ min: 1, max: 1000, style: { width: '80px', textAlign: 'center' } }}
          sx={{ ml: 1, width: '140px' }}
        />
        <FormControlLabel
          control={
            <Checkbox
              checked={showAll}
              onChange={(e) => {
                const newValue = e.target.checked;
                setShowAll(newValue);
                localStorage.setItem('vmList_showAll', String(newValue));
              }}
              color="primary"
            />
          }
          label={t('vmList.showAll')}
          sx={{ whiteSpace: 'nowrap', ml: 1 }}
        />
        <Tooltip title={t(wrapText ? 'vmList.wrapTextOff' : 'vmList.wrapTextOn')} placement="top">
          <IconButton
            size="small"
            onClick={() => {
              const newValue = !wrapText;
              setWrapText(newValue);
              try { localStorage.setItem('vmList_wrapText', String(newValue)); } catch (e) { /* ignore */ }
            }}
            color={wrapText ? 'primary' : 'default'}
            sx={{ ml: 1, border: 1, borderColor: wrapText ? 'primary.main' : 'divider', borderRadius: 1 }}
            aria-label={t('vmList.wrapTextAria')}
          >
            <WrapTextIcon fontSize="small" />
          </IconButton>
        </Tooltip>
      </Box>

      {loading ? (
        <Box sx={{ display: 'flex', justifyContent: 'center', p: 4 }}>
          <CircularProgress />
        </Box>
      ) : (
        <>
          <TableContainer 
            ref={tableContainerRef}
            component={Paper}
            onWheel={() => {
              if (openContextMenuId !== null) {
                setOpenContextMenuId(null);
              }
            }}
            sx={{
              overflowX: 'auto',
              '& .MuiTable-root': {
                minWidth: 650,
              },
              '& .MuiTableCell-root': {
                fontSize: '0.8125rem',
                paddingTop: '6px',
                paddingBottom: '6px',
                paddingLeft: '8px',
                paddingRight: '8px',
              },
              '& .MuiTableSortLabel-root': {
                fontSize: '0.8125rem',
              },
            }}
          >
            <Table>
              <TableHead>
                <TableRow sx={{ backgroundColor: 'primary.main' }}>
                  {columnVisibility.vcenter_name && (
                    <TableCell align="center" sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>
                      <TableSortLabel
                        active={sortField === 'vcenter_name'}
                        direction={sortField === 'vcenter_name' ? sortOrder : 'asc'}
                        onClick={() => handleSort('vcenter_name')}
                        IconComponent={() => getSortIcon('vcenter_name') || <></>}
                        sx={{ color: 'primary.contrastText', '&:hover': { color: 'primary.contrastText', opacity: 0.8 }, '& .MuiTableSortLabel-icon': { color: 'primary.contrastText !important' } }}
                      >
                        {t('vmList.vcenter')}
                      </TableSortLabel>
                    </TableCell>
                  )}
                  {columnVisibility.name && (
                    <TableCell
                      align="center"
                      sx={{
                        backgroundColor: 'primary.main',
                        color: 'primary.contrastText',
                        fontWeight: 600,
                        maxWidth: 220,
                      }}
                    >
                      <TableSortLabel
                        active={sortField === 'name'}
                        direction={sortField === 'name' ? sortOrder : 'asc'}
                        onClick={() => handleSort('name')}
                        IconComponent={() => getSortIcon('name') || <></>}
                        sx={{ 
                          color: 'primary.contrastText !important', 
                          '&:hover': { color: 'primary.contrastText !important', opacity: 0.8 },
                          '& .MuiTableSortLabel-icon': { color: 'primary.contrastText !important' }
                        }}
                      >
                        {t('vmList.name')}
                      </TableSortLabel>
                    </TableCell>
                  )}
                  {columnVisibility.ip_address && (
                    <TableCell align="center" sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>
                      <TableSortLabel
                        active={sortField === 'ip_address'}
                        direction={sortField === 'ip_address' ? sortOrder : 'asc'}
                        onClick={() => handleSort('ip_address')}
                        IconComponent={() => getSortIcon('ip_address') || <></>}
                        sx={{ color: 'primary.contrastText', '&:hover': { color: 'primary.contrastText', opacity: 0.8 }, '& .MuiTableSortLabel-icon': { color: 'primary.contrastText !important' } }}
                      >
                        {t('vmList.ipAddress')}
                      </TableSortLabel>
                    </TableCell>
                  )}
                  {columnVisibility.tags && (
                    <TableCell
                      align="center"
                      sx={{
                        backgroundColor: 'primary.main',
                        color: 'primary.contrastText',
                        fontWeight: 600,
                        maxWidth: 240,
                      }}
                    >
                      <TableSortLabel
                        active={sortField === 'tags'}
                        direction={sortField === 'tags' ? sortOrder : 'asc'}
                        onClick={() => handleSort('tags')}
                        IconComponent={() => getSortIcon('tags') || <></>}
                        sx={{ color: 'primary.contrastText', '&:hover': { color: 'primary.contrastText', opacity: 0.8 }, '& .MuiTableSortLabel-icon': { color: 'primary.contrastText !important' } }}
                      >
                        {t('vmList.tags')}
                      </TableSortLabel>
                    </TableCell>
                  )}
                  {columnVisibility.power_state && (
                    <TableCell align="center" sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>
                      <TableSortLabel
                        active={sortField === 'power_state'}
                        direction={sortField === 'power_state' ? sortOrder : 'asc'}
                        onClick={() => handleSort('power_state')}
                        IconComponent={() => getSortIcon('power_state') || <></>}
                        sx={{ color: 'primary.contrastText', '&:hover': { color: 'primary.contrastText', opacity: 0.8 }, '& .MuiTableSortLabel-icon': { color: 'primary.contrastText !important' } }}
                      >
                        {t('vmList.powerState')}
                      </TableSortLabel>
                    </TableCell>
                  )}
                  {columnVisibility.cpu_count && (
                    <TableCell align="center" sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>
                      <TableSortLabel
                        active={sortField === 'cpu_count'}
                        direction={sortField === 'cpu_count' ? sortOrder : 'asc'}
                        onClick={() => handleSort('cpu_count')}
                        IconComponent={() => getSortIcon('cpu_count') || <></>}
                        sx={{ color: 'primary.contrastText', '&:hover': { color: 'primary.contrastText', opacity: 0.8 }, '& .MuiTableSortLabel-icon': { color: 'primary.contrastText !important' } }}
                      >
                        {t('vmList.cpu')}
                      </TableSortLabel>
                    </TableCell>
                  )}
                  {columnVisibility.memory_mb && (
                    <TableCell align="center" sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>
                      <TableSortLabel
                        active={sortField === 'memory_mb'}
                        direction={sortField === 'memory_mb' ? sortOrder : 'asc'}
                        onClick={() => handleSort('memory_mb')}
                        IconComponent={() => getSortIcon('memory_mb') || <></>}
                        sx={{ color: 'primary.contrastText', '&:hover': { color: 'primary.contrastText', opacity: 0.8 }, '& .MuiTableSortLabel-icon': { color: 'primary.contrastText !important' } }}
                      >
                        {t('vmList.memory')}
                      </TableSortLabel>
                    </TableCell>
                  )}
                  {columnVisibility.disk_total_gb && (
                    <TableCell align="center" sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>
                      <TableSortLabel
                        active={sortField === 'disk_total_gb'}
                        direction={sortField === 'disk_total_gb' ? sortOrder : 'asc'}
                        onClick={() => handleSort('disk_total_gb')}
                        IconComponent={() => getSortIcon('disk_total_gb') || <></>}
                        sx={{ color: 'primary.contrastText', '&:hover': { color: 'primary.contrastText', opacity: 0.8 }, '& .MuiTableSortLabel-icon': { color: 'primary.contrastText !important' } }}
                      >
                        {t('vmList.diskSize')}
                      </TableSortLabel>
                    </TableCell>
                  )}
                  {columnVisibility.os_version && (
                    <TableCell align="center" sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>
                      <TableSortLabel
                        active={sortField === 'os_version'}
                        direction={sortField === 'os_version' ? sortOrder : 'asc'}
                        onClick={() => handleSort('os_version')}
                        IconComponent={() => getSortIcon('os_version') || <></>}
                        sx={{ color: 'primary.contrastText', '&:hover': { color: 'primary.contrastText', opacity: 0.8 }, '& .MuiTableSortLabel-icon': { color: 'primary.contrastText !important' } }}
                      >
                        {t('vmList.osVersion')}
                      </TableSortLabel>
                    </TableCell>
                  )}
                  {columnVisibility.vm_tools_version && (
                    <TableCell align="center" sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>
                      <TableSortLabel
                        active={sortField === 'vm_tools_version'}
                        direction={sortField === 'vm_tools_version' ? sortOrder : 'asc'}
                        onClick={() => handleSort('vm_tools_version')}
                        IconComponent={() => getSortIcon('vm_tools_version') || <></>}
                        sx={{ color: 'primary.contrastText', '&:hover': { color: 'primary.contrastText', opacity: 0.8 }, '& .MuiTableSortLabel-icon': { color: 'primary.contrastText !important' } }}
                      >
                        {t('vmList.vmToolsVersion')}
                      </TableSortLabel>
                    </TableCell>
                  )}
                  <TableCell
                    align="center"
                    sx={{
                      position: 'sticky',
                      right: 0,
                      zIndex: 3,
                      minWidth: 120,
                      backgroundColor: 'primary.main',
                      color: 'primary.contrastText',
                      fontWeight: 600,
                      borderLeft: '1px solid rgba(255,255,255,0.22)',
                      boxShadow: (t) => (t.palette.mode === 'dark' ? '-4px 0 12px rgba(0,0,0,0.45)' : '-4px 0 12px rgba(0,0,0,0.12)'),
                    }}
                  >
                    {t('vmList.actions')}
                  </TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {paginatedVms.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={Object.values(columnVisibility).filter(v => v).length + 1} align="center">
                      {searchTerm ? t('vmList.noResults') : t('vmList.noVMs')}
                    </TableCell>
                  </TableRow>
                ) : (
                  paginatedVms.map((vm) => {
                    const tagLabels = (vm.tags || []).map((tag: any) =>
                      typeof tag === 'string'
                        ? tag
                        : (tag.value || tag.tag_name || tag.name || '')
                    ).filter(Boolean);
                    const tagsJoined = tagLabels.length ? tagLabels.join(', ') : '-';

                    const actionsBg =
                      selectedVM?.id === vm.id
                        ? hoveredVM?.id === vm.id
                          ? 'rgba(25, 118, 210, 0.16)'
                          : 'rgba(25, 118, 210, 0.12)'
                        : hoveredVM?.id === vm.id
                          ? 'rgba(25, 118, 210, 0.08)'
                          : null;

                    return (
                    <VMContextMenu
                      key={vm.id}
                      vm={vm}
                      vmId={openContextMenuId ?? undefined}
                      onOpenChange={(isOpen: boolean) => {
                        if (isOpen) {
                          setOpenContextMenuId(vm.id);
                        } else {
                          setOpenContextMenuId(null);
                        }
                      }}
                      onPowerAction={handlePowerAction}
                      onRefreshVM={handleRefreshVM}
                      onSnapshot={handleSnapshot}
                      onConsole={handleConsole}
                      onExistingISOMountOpen={handleExistingISOMountOpen}
                      onDisconnectISO={handleDisconnectISO}
                      onSummary={() => {
                        if (selectedVM) {
                          openSummary(selectedVM);
                        }
                      }}
                      onISOUploadOpen={handleISOUploadOpen}
                      onHTML5Console={handleHTML5Console}
                      onSelectVM={setSelectedVM}
                      onSelectVmMountedIso={setSelectedVmMountedIso}
                      hostPermissions={{ console: true, power: true, iso: true, snapshot: true }}
                    >
                      <TableRow 
                        onMouseEnter={() => setHoveredVM(vm)}
                        onMouseLeave={() => setHoveredVM(null)}
                        onClick={() => setSelectedVM(vm)}
                        selected={selectedVM?.id === vm.id || hoveredVM?.id === vm.id}
                        sx={{ 
                          cursor: 'context-menu',
                          '&.Mui-selected': {
                            backgroundColor: 'rgba(25, 118, 210, 0.12)',
                            '&:hover': {
                              backgroundColor: 'rgba(25, 118, 210, 0.16)',
                            },
                          },
                          ...(hoveredVM?.id === vm.id && selectedVM?.id !== vm.id && {
                            backgroundColor: 'rgba(25, 118, 210, 0.08)',
                          }),
                        }}
                      >
                        {columnVisibility.vcenter_name && <TableCell align="center">{vm.vcenter_name || '-'}</TableCell>}
                        {columnVisibility.name && (
                          <Tooltip title={vm.name} placement="top" disableHoverListener={wrapText}>
                            <TableCell
                              align="center"
                              sx={{
                                maxWidth: wrapText ? 360 : 220,
                                overflow: wrapText ? 'visible' : 'hidden',
                                textOverflow: wrapText ? 'clip' : 'ellipsis',
                                whiteSpace: wrapText ? 'normal' : 'nowrap',
                                wordBreak: wrapText ? 'break-word' : 'normal',
                              }}
                            >
                              {vm.name}
                            </TableCell>
                          </Tooltip>
                        )}
                        {columnVisibility.ip_address && <TableCell align="center">{vm.ip_address || '-'}</TableCell>}
                        {columnVisibility.tags && (
                          <TableCell
                            align="center"
                            sx={{
                              maxWidth: wrapText ? 360 : 240,
                              overflow: wrapText ? 'visible' : 'hidden',
                              whiteSpace: wrapText ? 'normal' : 'nowrap',
                            }}
                          >
                            {tagLabels.length === 0 ? (
                              '-'
                            ) : wrapText ? (
                              <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5, justifyContent: 'center' }}>
                                {tagLabels.map((tagLabel: string, idx: number) => (
                                  <Chip
                                    key={`${vm.id}-tag-${idx}-${tagLabel}`}
                                    label={tagLabel}
                                    size="small"
                                    variant="outlined"
                                    sx={{
                                      height: 20,
                                      fontSize: '0.7rem',
                                      '& .MuiChip-label': { px: 0.75 },
                                    }}
                                  />
                                ))}
                              </Box>
                            ) : (
                              <Tooltip title={tagsJoined} placement="top">
                                <Box sx={{ display: 'inline-flex', gap: 0.5, alignItems: 'center', maxWidth: '100%', verticalAlign: 'middle' }}>
                                  {tagLabels.slice(0, 2).map((tagLabel: string, idx: number) => (
                                    <Chip
                                      key={`${vm.id}-tag-${idx}-${tagLabel}`}
                                      label={tagLabel}
                                      size="small"
                                      variant="outlined"
                                      sx={{
                                        height: 20,
                                        fontSize: '0.7rem',
                                        maxWidth: 110,
                                        '& .MuiChip-label': {
                                          px: 0.75,
                                          overflow: 'hidden',
                                          textOverflow: 'ellipsis',
                                          whiteSpace: 'nowrap',
                                        },
                                      }}
                                    />
                                  ))}
                                  {tagLabels.length > 2 && (
                                    <Chip
                                      label={`+${tagLabels.length - 2}`}
                                      size="small"
                                      sx={{
                                        height: 20,
                                        fontSize: '0.7rem',
                                        '& .MuiChip-label': { px: 0.75 },
                                      }}
                                    />
                                  )}
                                </Box>
                              </Tooltip>
                            )}
                          </TableCell>
                        )}
                        {columnVisibility.power_state && <TableCell align="center">{getPowerStateChip(vm.power_state)}</TableCell>}
                        {columnVisibility.cpu_count && <TableCell align="center">{vm.cpu_count}</TableCell>}
                        {columnVisibility.memory_mb && (
                          <Tooltip title={vm.memory_mb !== undefined && vm.memory_mb !== null ? `${vm.memory_mb} MB` : ''} placement="top" disableHoverListener={vm.memory_mb === undefined || vm.memory_mb === null}>
                            <TableCell align="center">{formatMemoryGB(vm.memory_mb)}</TableCell>
                          </Tooltip>
                        )}
                        {columnVisibility.disk_total_gb && <TableCell align="center">{vm.disk_total_gb !== undefined && vm.disk_total_gb !== null ? vm.disk_total_gb : '-'}</TableCell>}
                        {columnVisibility.os_version && (
                          <TableCell align="center">
                            <Tooltip title={vm.os_version || ''} placement="top" disableHoverListener={!vm.os_version}>
                              <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 0.5 }}>
                                <OSIcon osVersion={vm.os_version} size={18} />
                                <Typography variant="body2" sx={{ fontSize: '0.75rem' }}>{shortenOSVersion(vm.os_version)}</Typography>
                              </Box>
                            </Tooltip>
                          </TableCell>
                        )}
                        {columnVisibility.vm_tools_version && <TableCell align="center">{vm.vm_tools_version || 'None'}</TableCell>}
                        <TableCell
                          sx={{
                            position: 'sticky',
                            right: 0,
                            zIndex: 2,
                            whiteSpace: 'nowrap',
                            backgroundColor: actionsBg ?? theme.palette.background.paper,
                            borderLeft: (t) => `1px solid ${t.palette.divider}`,
                            boxShadow: theme.palette.mode === 'dark' ? '-4px 0 12px rgba(0,0,0,0.35)' : '-4px 0 12px rgba(0,0,0,0.08)',
                          }}
                        >
                          <IconButton
                            size="small"
                            onClick={(e) => {
                              e.stopPropagation();
                              openSummary(vm);
                            }}
                            sx={{ mr: 0.5 }}
                            title={t('vmList.summary')}
                          >
                            <VisibilityIcon fontSize="small" />
                          </IconButton>
                          <DropdownMenu.Root>
                            <DropdownMenu.Trigger asChild>
                              <IconButton onClick={(e) => {
                                e.stopPropagation();
                                setSelectedVM(vm);
                                if (vm.iso_mounted) {
                                  const isoName = vm.iso_mounted_path?.split('/').pop() || vm.iso_mounted_path || null;
                                  setSelectedVmMountedIso({ mounted: true, iso_name: isoName });
                                } else {
                                  setSelectedVmMountedIso({ mounted: false });
                                }
                              }}>
                                <MoreIcon />
                              </IconButton>
                            </DropdownMenu.Trigger>
                            <DropdownMenu.Portal>
                              <StyledDropdownMenuContent align="end">
                                <DropdownMenu.Sub>
                                  <StyledDropdownMenuSubTrigger>
                                    <PowerIcon /> {t('vmList.power')}
                                    <OpenInNewIcon sx={{ ml: 'auto', fontSize: 'small' }} />
                                  </StyledDropdownMenuSubTrigger>
                                  <DropdownMenu.Portal>
                                    <StyledDropdownMenuSubContent>
                                      <StyledDropdownMenuItem 
                                        onClick={() => { handlePowerAction('power_on'); }}
                                        disabled={vm.power_state === 'poweredOn'}
                                      >
                                        <PowerIcon /> {t('vmList.powerOn')}
                                      </StyledDropdownMenuItem>
                                      <StyledDropdownMenuItem 
                                        onClick={() => { handlePowerAction('power_off'); }}
                                        disabled={vm.power_state !== 'poweredOn'}
                                      >
                                        <PowerIcon /> {t('vmList.powerOff')}
                                      </StyledDropdownMenuItem>
                                      <StyledDropdownMenuItem 
                                        onClick={() => { handlePowerAction('shutdown_guest'); }}
                                        disabled={vm.power_state !== 'poweredOn'}
                                      >
                                        <PowerIcon /> {t('vmList.shutdownGuest')}
                                      </StyledDropdownMenuItem>
                                      <StyledDropdownMenuItem 
                                        onClick={() => { handlePowerAction('hard_stop'); }}
                                        disabled={vm.power_state !== 'poweredOn'}
                                      >
                                        <PowerIcon /> {t('vmList.hardStop')}
                                      </StyledDropdownMenuItem>
                                      <StyledDropdownMenuItem 
                                        onClick={() => { handlePowerAction('reset'); }}
                                        disabled={vm.power_state !== 'poweredOn'}
                                      >
                                        <PowerIcon /> {t('vmList.reset')}
                                      </StyledDropdownMenuItem>
                                      <StyledDropdownMenuItem 
                                        onClick={() => { handlePowerAction('restart_guest'); }}
                                        disabled={vm.power_state !== 'poweredOn'}
                                      >
                                        <RestartIcon /> {t('vmList.restartGuest')}
                                      </StyledDropdownMenuItem>
                                    </StyledDropdownMenuSubContent>
                                  </DropdownMenu.Portal>
                                </DropdownMenu.Sub>
                                <StyledDropdownMenuItem onClick={() => {
                                  setSelectedVM(vm);
                                  handleRefreshVM();
                                }}>
                                  <RefreshIcon /> {t('common.refresh')}
                                </StyledDropdownMenuItem>
                                <StyledDropdownMenuItem onClick={() => {
                                  setSelectedVM(vm);
                                  handleSnapshot();
                                }}>
                                  <SnapshotIcon /> {t('vmList.snapshot')}
                                </StyledDropdownMenuItem>
                                <DropdownMenu.Sub>
                                  <StyledDropdownMenuSubTrigger
                                    disabled={vm.power_state !== 'poweredOn'}
                                  >
                                    <ConsoleIcon /> {t('vmList.console')}
                                    <OpenInNewIcon sx={{ ml: 'auto', fontSize: 'small' }} />
                                  </StyledDropdownMenuSubTrigger>
                                  <DropdownMenu.Portal>
                                    <StyledDropdownMenuSubContent>
                                      <StyledDropdownMenuItem onClick={() => {
                                        setSelectedVM(vm);
                                        handleConsole('vmrc');
                                      }}>
                                        <OpenInNewIcon /> {t('vmList.vmrcConsole')}
                                      </StyledDropdownMenuItem>
                                      <StyledDropdownMenuItem onClick={() => {
                                        setSelectedVM(vm);
                                        handleHTML5Console();
                                      }}>
                                        <OpenInNewIcon /> {t('vmList.html5Console')}
                                      </StyledDropdownMenuItem>
                                    </StyledDropdownMenuSubContent>
                                  </DropdownMenu.Portal>
                                </DropdownMenu.Sub>
                                <StyledDropdownMenuItem onClick={() => {
                                  setSelectedVM(vm);
                                  openSummary(vm);
                                }}>
                                  <VisibilityIcon /> {t('vmList.summary')}
                                </StyledDropdownMenuItem>
                                <Tooltip
                                  title={
                                    vm.iso_mounted && vm.power_state === 'poweredOn'
                                      ? 'Bir ISO mounted durumdadır. VM power off duruma getirilerek yeni ISO mount sağlanabilir.'
                                      : ''
                                  }
                                  placement="left"
                                  arrow
                                  disableInteractive
                                >
                                  <span>
                                    <StyledDropdownMenuItem 
                                      onClick={() => {
                                        setSelectedVM(vm);
                                        handleExistingISOMountOpen();
                                      }}
                                      disabled={vm.iso_mounted && vm.power_state === 'poweredOn'}
                                    >
                                      <ISOMountIcon /> {t('vmList.connectISO')}
                                    </StyledDropdownMenuItem>
                                  </span>
                                </Tooltip>
                                <Tooltip
                                  title={t('vmList.uploadISOTooltip')}
                                  placement="left"
                                  arrow
                                  disableInteractive
                                >
                                  <span>
                                    <StyledDropdownMenuItem onClick={() => {
                                      setSelectedVM(vm);
                                      handleISOUploadOpen();
                                    }}>
                                      <ISOUploadIcon /> {t('vmList.uploadISO')}
                                    </StyledDropdownMenuItem>
                                  </span>
                                </Tooltip>
                                {vm.iso_mounted && (
                                  <Tooltip
                                    title=""
                                    placement="left"
                                    arrow
                                    disableInteractive
                                  >
                                    <span>
                                      <StyledDropdownMenuItem 
                                        onClick={() => {
                                          setSelectedVM(vm);
                                          handleDisconnectISO();
                                        }}
                                      >
                                        <ISOMountIcon /> {t('vmList.disconnectISO')}
                                      </StyledDropdownMenuItem>
                                    </span>
                                  </Tooltip>
                                )}
                              </StyledDropdownMenuContent>
                            </DropdownMenu.Portal>
                          </DropdownMenu.Root>
                        </TableCell>
                      </TableRow>
                    </VMContextMenu>
                    );
                  })
                )}
              </TableBody>
            </Table>
          </TableContainer>

          {/* Context menu açıkken scroll overlay - görünmez overlay sadece event yakalamak için */}
          {openContextMenuId !== null && (
            <Box
              sx={{
                position: 'fixed',
                top: 0,
                left: 0,
                right: 0,
                bottom: 0,
                zIndex: 1300, // Context menu'dan düşük ama yeterince yüksek
                pointerEvents: 'none', // Tıklamaları engelleme
                backgroundColor: 'transparent',
              }}
            />
          )}

          {(totalPages > 1 || (useKeysetPagination && (page > 1 || listHasMore))) && (
            <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 2, mt: 2, flexWrap: 'wrap' }}>
              {useKeysetPagination ? (
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                  <IconButton
                    aria-label={t('vmList.paginationFirst')}
                    onClick={() => {
                      nextCursorByPageRef.current = {};
                      setPage(1);
                    }}
                    disabled={page <= 1 || loading}
                    size="small"
                  >
                    <FirstPageIcon />
                  </IconButton>
                  <IconButton
                    aria-label={t('vmList.paginationPrev')}
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                    disabled={page <= 1 || loading}
                    size="small"
                  >
                    <NavigateBeforeIcon />
                  </IconButton>
                  <Typography variant="body2" sx={{ minWidth: 100, textAlign: 'center' }}>
                    {page} / {totalPages}
                  </Typography>
                  <IconButton
                    aria-label={t('vmList.paginationNext')}
                    onClick={() => setPage((p) => p + 1)}
                    disabled={!listHasMore || loading}
                    size="small"
                  >
                    <NavigateNextIcon />
                  </IconButton>
                </Box>
              ) : (
                <>
                  <Pagination
                    count={totalPages}
                    page={page}
                    onChange={(_, value) => setPage(value)}
                    color="primary"
                  />
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                    <Typography variant="body2">{t('vmList.goToPage')}</Typography>
                    <TextField
                      size="small"
                      type="number"
                      value={pageInput}
                      onChange={handlePageInputChange}
                      onKeyPress={handlePageInputKeyPress}
                      onBlur={handlePageInputBlur}
                      inputProps={{ min: 1, max: totalPages, style: { width: '60px', textAlign: 'center' } }}
                    />
                    <Typography variant="body2">/ {totalPages}</Typography>
                  </Box>
                </>
              )}
            </Box>
          )}

          <Box sx={{ mt: 2, textAlign: 'center', color: 'text.secondary' }}>
            {(() => {
              const startIndex = (page - 1) * itemsPerPage + 1;
              const endIndex = Math.min(page * itemsPerPage, totalVmCount);
              const total = totalVmCount;
              
              if (total === 0) {
                return t('vmList.showingNoResults');
              }
              
              if (startIndex === endIndex) {
                return t('vmList.showingSingle').replace('{start}', startIndex.toString()).replace('{total}', total.toString());
              }
              
              return t('vmList.showingRange').replace('{start}', startIndex.toString()).replace('{end}', endIndex.toString()).replace('{total}', total.toString());
            })()}
            {searchTerm && ` (${vms.length} ${t('vmList.total')})`}
          </Box>
        </>
      )}

      {selectedVM && selectedVM.id && (
        <ExistingISOMountDialog
          open={existingIsoDialogOpen}
          onClose={() => {
            setExistingIsoDialogOpen(false);
            // VM listesini yenile (DB'den güncel ISO durumu gelecek)
            if (selectedVM) {
              fetchVMs();
            }
          }}
          vmId={selectedVM.id}
          vmName={selectedVM.name}
          vmPowerState={selectedVM.power_state}
          onMountSuccess={async () => {
            showSnackbar(t('vmList.isoMounted'), 'success');
            // VM listesini yenile (DB'den güncel ISO durumu gelecek)
            if (selectedVM) {
              const refreshedVM = await refreshSingleVM(selectedVM.id);
              if (refreshedVM) {
                setVms((prevVms) => 
                  (Array.isArray(prevVms) ? prevVms : []).map((vm) => (vm.id === selectedVM.id ? refreshedVM : vm))
                );
              }
            } else {
              fetchVMs();
            }
          }}
          onMountError={(error: string) => {
            showSnackbar(`${t('vmList.isoMountError')}: ${error}`, 'error');
          }}
        />
      )}

      <SnapshotDialog
        open={snapshotDialogOpen}
        onClose={() => {
          setSnapshotDialogOpen(false);
          handleMenuClose(); // Close menu when dialog closes
        }}
        onConfirm={handleSnapshotConfirm}
        vmName={selectedVM?.name}
      />
      {/* SnapshotProgressDialog kaldırıldı - snapshot'lar notification history'de takip ediliyor */}

      {selectedVM && selectedVM.id && (
        <ISOUploadDialog
          open={isoUploadDialogOpen}
          onClose={() => {
            setIsoUploadDialogOpen(false);
            setSelectedVM(null);
          }}
          vmId={selectedVM.id}
          vmName={selectedVM.name}
          onUploadStart={handleUploadStart}
        />
      )}


      {/* Kolon Göster/Gizle Dialog */}
      <Dialog
        open={columnDialogOpen}
        onClose={() => setColumnDialogOpen(false)}
        maxWidth="sm"
        fullWidth
        fullScreen={isMobile}
      >
        <DialogTitle>
          <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <Typography variant="h6">{t('vmList.showHideColumns')}</Typography>
            <IconButton
              onClick={() => setColumnDialogOpen(false)}
              size="small"
            >
              <CloseIcon />
            </IconButton>
          </Box>
        </DialogTitle>
        <DialogContent>
          <FormGroup>
            {columnDefinitions.map((column) => (
              <FormControlLabel
                key={column.key}
                control={
                  <Checkbox
                    checked={columnVisibility[column.key] ?? column.defaultVisible}
                    onChange={() => handleColumnVisibilityChange(column.key)}
                  />
                }
                label={column.label}
              />
            ))}
          </FormGroup>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setColumnDialogOpen(false)} variant="contained">
            {t('common.save')}
          </Button>
        </DialogActions>
      </Dialog>

      <Snackbar
        open={snackbar.open}
        autoHideDuration={5000}
        onClose={() => setSnackbar({ ...snackbar, open: false })}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
      >
        <Alert onClose={() => setSnackbar({ ...snackbar, open: false })} severity={snackbar.severity} sx={{ width: '100%' }}>
          {snackbar.message}
        </Alert>
      </Snackbar>

      {/* VM Summary Drawer */}
      <Drawer
        anchor="right"
        open={summaryOpen}
        onClose={() => setSummaryOpen(false)}
        PaperProps={{ sx: { width: { xs: '100%', sm: 480 } } }}
      >
        <Box sx={{ p: 2, display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <Typography variant="h6">{t('vmList.summaryTitle')}</Typography>
          <IconButton onClick={() => setSummaryOpen(false)} size="small">
            <CloseIcon />
          </IconButton>
        </Box>
        <Divider />
        <Box sx={{ p: 2, pt: 1, display: 'flex', flexDirection: 'column', gap: 2 }}>
          {summaryGeneratedAt && (
            <Typography variant="caption" color="text.secondary">
              {t('vmList.generatedAt', { time: summaryGeneratedAt })}
            </Typography>
          )}
          {summaryLoading && (
            <Box sx={{ display: 'flex', justifyContent: 'center', py: 4 }}>
              <CircularProgress />
            </Box>
          )}
          {summaryError && (
            <Alert severity="error" onClose={() => setSummaryError(null)}>
              {summaryError}
            </Alert>
          )}
          {!summaryLoading && !summaryError && summaryData && (
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
              <Paper variant="outlined" sx={{ p: 2 }}>
                <Typography variant="subtitle1" gutterBottom>{t('vmList.guestOS')}</Typography>
                <Typography variant="body2">{t('vmList.name')}: {summaryData.name || '-'}</Typography>
                <Typography variant="body2">{t('vmList.power')}: {summaryData.power_state || '-'}</Typography>
                <Typography variant="body2">{t('vmList.guest')}: {summaryData.guest_full_name || summaryData.guest_os || '-'}</Typography>
                <Typography variant="body2">{t('vmList.toolsStatus')}: {summaryData.vmware_tools || '-'}</Typography>
                <Typography variant="body2">{t('vmList.toolsVersion')}: {summaryData.vmware_tools_version || 'None'}</Typography>
                <Typography variant="body2">{t('vmList.dns')}: {summaryData.dns_name || '-'}</Typography>
                <Typography variant="body2">{t('vmList.ip')}: {(summaryData.ip_addresses || []).join(', ') || '-'}</Typography>
                <Typography variant="body2">{t('vmList.host')}: {summaryData.host_name || '-'}</Typography>
              </Paper>

              <Paper variant="outlined" sx={{ p: 2 }}>
                <Typography variant="subtitle1" gutterBottom>{t('vmList.usage')}</Typography>
                <Typography variant="body2">{t('vmList.cpuMhz', { value: summaryData.usage?.cpu_mhz_used ?? '-' })}</Typography>
                <Typography variant="body2">{t('vmList.memoryMb', { value: summaryData.usage?.memory_mb_used ?? '-' })}</Typography>
                <Typography variant="body2">{t('vmList.storageGb', { value: summaryData.usage?.storage_gb_used ? summaryData.usage.storage_gb_used.toFixed(2) : '-' })}</Typography>
                <Typography variant="caption" color="text.secondary">{t('vmList.lastUpdated', { time: summaryData.usage?.last_updated || '-' })}</Typography>
              </Paper>

              <Paper variant="outlined" sx={{ p: 2 }}>
                <Typography variant="subtitle1" gutterBottom>{t('vmList.vmHardware')}</Typography>
                <Typography variant="body2">{t('vmList.cpuCount', { value: summaryData.hardware?.cpu ?? '-' })}</Typography>
                <Typography variant="body2">{t('vmList.memoryMbHardware', { value: summaryData.hardware?.memory_mb ?? '-' })}</Typography>
                <Typography variant="body2">{t('vmList.version')}: {summaryData.hardware?.version || '-'}</Typography>
                <Typography variant="body2">{t('vmList.iso')}: {summaryData.hardware?.iso || '-'}</Typography>
                <Typography variant="body2">{t('vmList.datastores')}: {(summaryData.hardware?.datastores || []).join(', ') || '-'}</Typography>
                <Divider sx={{ my: 1 }} />
                <Typography variant="subtitle2" gutterBottom>{t('vmList.disks')}</Typography>
                {(summaryData.hardware?.disks || []).map((d: any, idx: number) => (
                  <Typography key={idx} variant="body2" sx={{ pl: 1 }}>
                    {d.label || `${t('vmList.disks')} ${idx + 1}`}: {d.capacity_gb} GB {d.datastore ? `(${d.datastore})` : ''}
                  </Typography>
                ))}
                {(summaryData.hardware?.disks || []).length === 0 && (
                  <Typography variant="body2" color="text.secondary">-</Typography>
                )}
                <Divider sx={{ my: 1 }} />
                <Typography variant="subtitle2" gutterBottom>{t('vmList.nics')}</Typography>
                {(summaryData.hardware?.nics || []).map((n: any, idx: number) => (
                  <Typography key={idx} variant="body2" sx={{ pl: 1 }}>
                    {n.label || `${t('vmList.nics')} ${idx + 1}`} • {n.mac || '-'} • {n.network || '-'} {n.connected === false ? t('vmList.disconnected') : ''}
                  </Typography>
                ))}
                {(summaryData.hardware?.nics || []).length === 0 && (
                  <Typography variant="body2" color="text.secondary">-</Typography>
                )}
              </Paper>

              <Paper variant="outlined" sx={{ p: 2 }}>
                <Typography variant="subtitle1" gutterBottom>{t('vmList.tags')}</Typography>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                  {(summaryData.tags || []).map((tag: any, idx: number) => (
                    <Chip key={idx} label={tag.value || tag.tag_name || '-'} size="small" />
                  ))}
                  {(summaryData.tags || []).length === 0 && (
                    <Typography variant="body2" color="text.secondary">-</Typography>
                  )}
                </Box>
              </Paper>

              <Paper variant="outlined" sx={{ p: 2 }}>
                <Typography variant="subtitle1" gutterBottom>{t('vmList.snapshots')}</Typography>
                <Typography variant="body2" sx={{ mb: 1 }}>{t('vmList.snapshotsCount', { count: snapshotItems.length })}</Typography>
                {snapshotLoading ? (
                  <Box sx={{ display: 'flex', justifyContent: 'center', py: 2 }}>
                    <CircularProgress size={20} />
                  </Box>
                ) : (
                  <>
                    {snapshotItems.length === 0 ? (
                      <Typography variant="body2" color="text.secondary">{t('vmList.snapshotsEmpty')}</Typography>
                    ) : (
                      <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
                        {snapshotItems.map((snap: any) => (
                          <Paper key={snap.id} variant="outlined" sx={{ p: 1.5, display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                            <Box sx={{ mr: 1 }}>
                              <Typography variant="subtitle2">{snap.name || '-'}</Typography>
                              <Typography variant="caption" color="text.secondary">
                                {snap.create_time ? new Date(snap.create_time).toLocaleString('tr-TR') : '-'}
                              </Typography>
                              <Typography variant="body2" sx={{ mt: 0.5 }}>
                                {snap.description || '-'}
                              </Typography>
                            </Box>
                            <IconButton
                              size="small"
                              color="error"
                              onClick={async () => {
                                if (!selectedVM) return;
                                if (!window.confirm(t('vmList.snapshotDeleteConfirm', { name: snap.name || 'Snapshot' }))) return;
                                try {
                                    showSnackbar(t('vmList.snapshotDeleting'), 'info');
                                  await api.delete(`/vms/${selectedVM.id}/snapshots/${snap.id}`);
                                  await openSummary(selectedVM);
                                  setSnackbar({
                                    open: true,
                                    message: t('vmList.snapshotsDeleted'),
                                    severity: 'success',
                                  });
                                } catch (err) {
                                  console.error('Snapshot delete failed:', err);
                                  setSnackbar({
                                    open: true,
                                    message: t('vmList.snapshotsDeleteAllFailed'),
                                    severity: 'error',
                                  });
                                }
                              }}
                            >
                              <DeleteIcon fontSize="small" />
                            </IconButton>
                          </Paper>
                        ))}
                        <Box sx={{ display: 'flex', justifyContent: 'flex-end' }}>
                          <Button
                            variant="outlined"
                            color="error"
                            startIcon={<DeleteIcon fontSize="small" />}
                            onClick={async () => {
                              if (!selectedVM) return;
                              if (!window.confirm(t('vmList.snapshotsDeleteAllConfirm'))) return;
                              try {
                                showSnackbar(t('vmList.snapshotsTaking'), 'info');
                                const res = await api.delete(`/vms/${selectedVM.id}/snapshots`);
                                await openSummary(selectedVM);
                                setSnackbar({
                                  open: true,
                                  message: t('vmList.snapshotsDeletedAll'),
                                  severity: 'success',
                                });
                              } catch (err) {
                                console.error('Delete all snapshots failed:', err);
                                setSnackbar({
                                  open: true,
                                  message: t('vmList.snapshotsDeleteAllFailed'),
                                  severity: 'error',
                                });
                              }
                            }}
                          >
                            {t('vmList.deleteAllSnapshots')}
                          </Button>
                        </Box>
                      </Box>
                    )}
                  </>
                )}
              </Paper>

              {(() => {
                const cpuData = summaryData.perf_series?.cpu_percent || [];
                const memData = summaryData.perf_series?.mem_percent || [];
                const netData = summaryData.perf_series?.net_kbps || [];

                // Plotly için veri formatı
                const createPlotlyData = (data: any[], isNetwork: boolean = false) => {
                  if (!data || data.length === 0) return [];
                  
                  if (isNetwork) {
                    // Network için rx ve tx ayrı trace'ler
                    const rxData = data.map((d: any) => d.rx_kbps ?? 0);
                    const txData = data.map((d: any) => d.tx_kbps ?? 0);
                    const timestamps = data.map((d: any, idx: number) => {
                      if (d.timestamp) return new Date(d.timestamp);
                      // Eğer timestamp yoksa, idx'e göre zaman oluştur
                      const now = new Date();
                      return new Date(now.getTime() - (data.length - idx) * 60000); // Her örnek 1 dakika arayla
                    });
                    
                    return [
                      {
                        x: timestamps,
                        y: rxData,
                        type: 'scatter' as const,
                        mode: 'lines' as const,
                        name: 'RX',
                        line: { color: '#42a5f5', width: 1.5 },
                        hovertemplate: '<b>RX</b><br>Time: %{x|%Y-%m-%d %H:%M:%S}<br>Value: %{y:.2f} kbps<extra></extra>',
                      },
                      {
                        x: timestamps,
                        y: txData,
                        type: 'scatter' as const,
                        mode: 'lines' as const,
                        name: 'TX',
                        line: { color: '#ffa726', width: 1.5 },
                        hovertemplate: '<b>TX</b><br>Time: %{x|%Y-%m-%d %H:%M:%S}<br>Value: %{y:.2f} kbps<extra></extra>',
                      },
                    ];
                  } else {
                    // CPU ve Memory için tek trace
                    const values = data.map((d: any) => Math.min(100, Math.max(0, d.percent ?? 0)));
                    const timestamps = data.map((d: any, idx: number) => {
                      if (d.timestamp) return new Date(d.timestamp);
                      const now = new Date();
                      return new Date(now.getTime() - (data.length - idx) * 60000);
                    });
                    
                    return [{
                      x: timestamps,
                      y: values,
                      type: 'scatter' as const,
                      mode: 'lines' as const,
                      name: summaryData.name || 'VM',
                      line: { color: isNetwork ? '#42a5f5' : '#1976d2', width: 1.5 },
                      hovertemplate: '<b>' + (summaryData.name || 'VM') + '</b><br>Time: %{x|%Y-%m-%d %H:%M:%S}<br>Value: %{y:.2f}%<extra></extra>',
                    }];
                  }
                };

                const createPlotlyLayout = (title: string, yAxisTitle: string): any => {
                  const isDark = actualMode === 'dark';
                  const textColor = isDark ? '#d8d9da' : '#1f1f23';
                  const gridColor = isDark ? 'rgba(255, 255, 255, 0.1)' : 'rgba(0, 0, 0, 0.1)';
                  const bgColor = isDark ? '#1f1f23' : '#ffffff';
                  
                  return {
                    xaxis: {
                      title: { text: 'Time', font: { color: textColor, size: 12 } },
                      type: 'date',
                      showgrid: true,
                      gridcolor: gridColor,
                      zeroline: false,
                      tickfont: { color: isDark ? '#8e8e93' : '#666666', size: 11 },
                    },
                    yaxis: {
                      title: { text: yAxisTitle, font: { color: textColor, size: 12 } },
                      showgrid: true,
                      gridcolor: gridColor,
                      zeroline: false,
                      tickfont: { color: isDark ? '#8e8e93' : '#666666', size: 11 },
                    },
                    hovermode: 'x unified',
                    plot_bgcolor: 'rgba(0,0,0,0)',
                    paper_bgcolor: bgColor,
                    font: { color: textColor },
                    margin: { l: 60, r: 20, t: 10, b: 50 },
                    showlegend: true,
                    legend: {
                      orientation: 'h',
                      yanchor: 'bottom',
                      y: -0.25,
                      xanchor: 'right',
                      x: 1,
                      font: { color: textColor, size: 11 },
                    },
                    dragmode: 'pan',
                  };
                };

                return (
                  <>
              <Paper variant="outlined" sx={{ p: 2 }}>
                <Typography variant="subtitle1" gutterBottom><ShowChartIcon fontSize="small" sx={{ mr: 0.5 }} /> {t('vmList.cpuUsage')}</Typography>
                {cpuData.length === 0 ? (
                  <Typography variant="body2" color="text.secondary">-</Typography>
                ) : (
                  <Box sx={{ height: 300 }}>
                    <Plot
                      data={createPlotlyData(cpuData)}
                      layout={createPlotlyLayout(t('vmList.cpuUsage'), 'CPU Usage (%)')}
                      config={{
                        displayModeBar: true,
                        displaylogo: false,
                        modeBarButtonsToRemove: ['lasso2d', 'select2d'],
                        doubleClick: 'reset',
                      }}
                      style={{ width: '100%', height: '100%' }}
                      useResizeHandler={true}
                    />
                  </Box>
                )}
              </Paper>

              <Paper variant="outlined" sx={{ p: 2 }}>
                <Typography variant="subtitle1" gutterBottom><ShowChartIcon fontSize="small" sx={{ mr: 0.5 }} /> {t('vmList.memoryUsage')}</Typography>
                {memData.length === 0 ? (
                  <Typography variant="body2" color="text.secondary">-</Typography>
                ) : (
                  <Box sx={{ height: 300 }}>
                    <Plot
                      data={createPlotlyData(memData)}
                      layout={createPlotlyLayout(t('vmList.memoryUsage'), 'Memory Usage (%)')}
                      config={{
                        displayModeBar: true,
                        displaylogo: false,
                        modeBarButtonsToRemove: ['lasso2d', 'select2d'],
                        doubleClick: 'reset',
                      }}
                      style={{ width: '100%', height: '100%' }}
                      useResizeHandler={true}
                    />
                  </Box>
                )}
              </Paper>

              <Paper variant="outlined" sx={{ p: 2 }}>
                <Typography variant="subtitle1" gutterBottom><ShowChartIcon fontSize="small" sx={{ mr: 0.5 }} /> {t('vmList.networkUsage')}</Typography>
                {netData.length === 0 ? (
                  <Typography variant="body2" color="text.secondary">-</Typography>
                ) : (
                  <Box sx={{ height: 300 }}>
                    <Plot
                      data={createPlotlyData(netData, true)}
                      layout={createPlotlyLayout(t('vmList.networkUsage'), 'Network Usage (kbps)')}
                      config={{
                        displayModeBar: true,
                        displaylogo: false,
                        modeBarButtonsToRemove: ['lasso2d', 'select2d'],
                        doubleClick: 'reset',
                      }}
                      style={{ width: '100%', height: '100%' }}
                      useResizeHandler={true}
                    />
                  </Box>
                )}
              </Paper>
                  </>
                );
              })()}
            </Box>
          )}
        </Box>
      </Drawer>

    </Box>
  );
};

export default VMList;
