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
  TextField,
  TableSortLabel,
  InputAdornment,
  Pagination,
  CircularProgress,
  Alert,
  Snackbar,
  TextField as PageNumberField,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Button,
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
  Popover,
  MenuList,
  MenuItem,
  Link,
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
  Info as InfoIcon,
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
  GetApp as ExportIcon,
  FirstPage as FirstPageIcon,
  NavigateBefore as NavigateBeforeIcon,
  NavigateNext as NavigateNextIcon,
  WrapText as WrapTextIcon,
} from '@mui/icons-material';
import api from '../../services/api';
import { useLanguage } from '../../contexts/LanguageContext';
import { useTheme } from '../../contexts/ThemeContext';
import ISOMountDialog from '../../components/ISOMountDialog';
import ExistingISOMountDialog from '../../components/ExistingISOMountDialog';
import ISOUploadDialog from '../../components/ISOUploadDialog';
import UploadProgressDialog from '../../components/UploadProgressDialog';
import SnapshotDialog from '../../components/SnapshotDialog';
import SnapshotProgressDialog from '../../components/SnapshotProgressDialog';
import OSIcon from '../../components/OSIcon';
import { websocketService } from '../../services/websocket';
import VMContextMenu from '../../components/common/VMContextMenu';
import { formatMemoryGB } from '../../utils/vmFormat';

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
  tags: any[];
  iso_mounted?: boolean;
  iso_mounted_path?: string | null;
}

type SortField = 'name' | 'vcenter_name' | 'ip_address' | 'power_state' | 'cpu_count' | 'memory_mb' | 'disk_total_gb' | 'os_version';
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
  
  // SUSE Linux Enterprise Server => SLES
  shortened = shortened.replace(/SUSE Linux Enterprise Server/g, 'SLES');
  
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
  const [selectedVM, setSelectedVM] = useState<VM | null>(null);
  const [hoveredVM, setHoveredVM] = useState<VM | null>(null);
  const [openContextMenuId, setOpenContextMenuId] = useState<number | null>(null);
  const [isoDialogOpen, setIsoDialogOpen] = useState(false);
  const [existingIsoDialogOpen, setExistingIsoDialogOpen] = useState(false);
  const [isoUploadDialogOpen, setIsoUploadDialogOpen] = useState(false);
  const [activeUploads, setActiveUploads] = useState<Map<string, { vmId: number; vmName: string; uploadId: string }>>(new Map());
  const [uploadProgressDialogOpen, setUploadProgressDialogOpen] = useState(false);
  const [snapshotDialogOpen, setSnapshotDialogOpen] = useState(false);
  const [snapshotProgressDialogOpen, setSnapshotProgressDialogOpen] = useState(false);
  const [activeSnapshots, setActiveSnapshots] = useState<Map<string, { vmId: number; vmName: string; snapshotName: string; taskId: string }>>(new Map());
  const [snapshotProgresses, setSnapshotProgresses] = useState<Map<string, any>>(new Map());
  const [searchTerm, setSearchTerm] = useState('');
  const [sortField, setSortField] = useState<SortField>('name');
  const [sortOrder, setSortOrder] = useState<SortOrder>('asc');
  const [page, setPage] = useState(1);
  const [pageInput, setPageInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [snackbar, setSnackbar] = useState({ open: false, message: '', severity: 'success' as 'success' | 'error' | 'info' | 'warning' });
  const [announcementCount, setAnnouncementCount] = useState(0);
  const [announcements, setAnnouncements] = useState<Array<{ id: number; title: string; content: string; is_active: boolean; created_at: string; updated_at?: string; created_by?: string }>>([]);
  const [announcementAnchorEl, setAnnouncementAnchorEl] = useState<HTMLElement | null>(null);
  const announcementPopoverOpen = Boolean(announcementAnchorEl);
  
  const [selectedVmMountedIso, setSelectedVmMountedIso] = useState<{ mounted: boolean; iso_name?: string | null } | null>(null);
  const [hostPermissions, setHostPermissions] = useState({
    console: true,
    power: false,
    iso: false,
    snapshot: false,
  });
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
  const nextCursorByPageRef = useRef<Record<number, string>>({});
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
  const [searchType, setSearchType] = useState<'name_or_ip' | 'name' | 'vcenter' | 'ip_address'>('name_or_ip');

  // Kolon göster/gizle özelliği
  interface ColumnConfig {
    key: string;
    label: string;
    defaultVisible: boolean;
  }

  const columnDefinitions: ColumnConfig[] = useMemo(() => [
    { key: 'name', label: t('vmList.name'), defaultVisible: true },
    { key: 'vcenter_name', label: t('vmList.vcenter'), defaultVisible: true },
    { key: 'ip_address', label: t('vmList.ipAddress'), defaultVisible: true },
    { key: 'power_state', label: t('vmList.powerState'), defaultVisible: true },
    { key: 'cpu_count', label: t('vmList.cpu'), defaultVisible: true },
    { key: 'memory_mb', label: t('vmList.memory'), defaultVisible: true },
    { key: 'disk_total_gb', label: t('vmList.diskSize'), defaultVisible: true },
    { key: 'os_version', label: t('vmList.osVersion'), defaultVisible: true },
  ], [t]);

  const [columnVisibility, setColumnVisibility] = useState<Record<string, boolean>>(() => {
    try {
      const stored = localStorage.getItem('vmListColumnVisibility');
      if (stored) {
        return JSON.parse(stored);
      }
    } catch (e) {
      console.error('Failed to load column visibility from storage:', e);
    }
    // Default değerleri döndür
    return {
      name: true,
      vcenter_name: true,
      ip_address: true,
      power_state: true,
      cpu_count: true,
      memory_mb: true,
      disk_total_gb: true,
      os_version: true,
    };
  });
  const [columnDialogOpen, setColumnDialogOpen] = useState(false);
  const [exportMenuOpen, setExportMenuOpen] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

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

  useEffect(() => {
    const timeoutId = window.setTimeout(() => {
      setDebouncedSearchTerm(searchTerm);
    }, 400);
    return () => window.clearTimeout(timeoutId);
  }, [searchTerm]);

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
      console.log('VM list refreshed, count:', payload.total || 0);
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

  const handleRefresh = async () => {
    setRefreshing(true);
    setError(null);
    try {
      await fetchVMs({ force: true });
      showSnackbar(t('vmList.refreshButton'), 'success');
    } catch (error: any) {
      console.error('Quick refresh failed:', error);
      showSnackbar(t('common.error'), 'error');
    } finally {
      setRefreshing(false);
    }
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
      }, {
        responseType: 'blob',
      });

      const blob = new Blob([response.data]);
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      
      const extension = format === 'excel' ? 'xlsx' : format === 'word' ? 'docx' : format;
      link.download = `vm_list.${extension}`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.URL.revokeObjectURL(url);

      showSnackbar(t('vmList.exportSuccess', { format: format.toUpperCase() }), 'success');
    } catch (error: any) {
      console.error('Export failed:', error);
      showSnackbar(t('vmList.exportFailed'), 'error');
    }
  };

  const fetchHostPermissions = useCallback(async () => {
    try {
      const response = await api.get('/iam/current-user/host-permissions');
      console.log('[VMList] Host permissions response:', response.data);
      setHostPermissions({
        console: response.data.console_permission ?? true,
        power: response.data.power_permission ?? false,
        iso: response.data.iso_permission ?? false,
        snapshot: response.data.snapshot_permission ?? false,
      });
      console.log('[VMList] Host permissions set:', {
        console: response.data.console_permission ?? true,
        power: response.data.power_permission ?? false,
        iso: response.data.iso_permission ?? false,
        snapshot: response.data.snapshot_permission ?? false,
      });
    } catch (error) {
      console.error('[VMList] Failed to fetch host permissions:', error);
      // Hata durumunda default değerler
      setHostPermissions({
        console: true,
        power: false,
        iso: false,
        snapshot: false,
      });
    }
  }, []);

  useEffect(() => {
    fetchVMs();
    fetchAnnouncements();
    fetchHostPermissions();
  }, [fetchVMs, fetchHostPermissions]);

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

  const fetchAnnouncements = useCallback(async () => {
    try {
      // Duyuruları ve okunmamış sayısını al
      const [announcementsRes, countRes] = await Promise.all([
        api.get('/announcements?active_only=true'),
        api.get('/announcements/unread/count')
      ]);
      const activeAnnouncements = (announcementsRes.data || []).filter((a: any) => a.is_active);
      setAnnouncements(activeAnnouncements);
      setAnnouncementCount(countRes.data.count || 0);
    } catch (error) {
      console.error('Announcements fetch failed:', error);
      setAnnouncements([]);
      setAnnouncementCount(0);
    }
  }, []);

  const handleAnnouncementClick = async (event: React.MouseEvent<HTMLElement>) => {
    setAnnouncementAnchorEl(event.currentTarget);
    // Tüm duyuruları okundu olarak işaretle
    try {
      await api.post('/announcements/mark-all-read');
      // Sayacı sıfırla
      setAnnouncementCount(0);
      // Duyuruları yeniden yükle (okunma durumu güncellenmiş olabilir)
      await fetchAnnouncements();
    } catch (error) {
      console.error('Failed to mark announcements as read:', error);
    }
  };

  const handleAnnouncementPopoverClose = () => {
    setAnnouncementAnchorEl(null);
  };

  const handleAnnouncementDetailClick = () => {
    handleAnnouncementPopoverClose();
    window.location.href = '/customer/dashboard';
  };

  // Host target / rol değişikliklerini ve duyuruları dinle (WebSocket bağlantısı CustomerDashboard'da kuruluyor)
  useEffect(() => {
    console.log('[VMList] Setting up WebSocket message listener...');

    // Host target değişikliklerini ve duyuruları dinle
    const handleWebSocketMessage = (message: { type: string; data: any }) => {
      console.log('[VMList] 📨 WebSocket message received:', message);

      // Host target ataması / silinmesi
      if (message.type === 'host_targets_updated') {
        console.log('[VMList] 🔄 Host targets updated, refreshing VM list...', message.data);
        // force: true → fetchVMs içindeki requestKey-cache'i bypass et,
        // çünkü istemci parametreleri (sayfa/sort/search) değişmedi ama
        // server-side RBAC değişti.
        fetchVMs({ force: true });
        return;
      }

      // Rol değişikliği (none -> customer gibi)
      if (message.type === 'role_updated') {
        console.log('[VMList] 🔄 Role updated, refreshing VM list...', message.data);
        fetchVMs({ force: true });
        return;
      }

      // Host permissions değişikliği
      if (message.type === 'host_permissions_updated') {
        console.log('[VMList] 🔄 Host permissions updated, refreshing permissions...', message.data);
        fetchHostPermissions();
        return;
      }

      // Duyuru değişiklikleri
      if (message.type === 'announcement_created' || message.type === 'announcement_updated' || message.type === 'announcement_deleted') {
        console.log('[VMList] 🔄 Announcement changed, refreshing announcements...', message.data);
        fetchAnnouncements();
        return;
      }
    };

    websocketService.addListener(handleWebSocketMessage);

    // Cleanup
    return () => {
      console.log('[VMList] 🧹 Cleaning up WebSocket listener');
      websocketService.removeListener(handleWebSocketMessage);
    };
  }, [fetchVMs, fetchAnnouncements, fetchHostPermissions]);

  const filteredVms = useMemo(() => (Array.isArray(vms) ? vms : []), [vms]);
  const paginatedVms = useMemo(() => (Array.isArray(vms) ? vms : []), [vms]);
  const totalPages = Math.max(1, Math.ceil(totalVmCount / itemsPerPage));
  const useKeysetPagination = useMemo(
    () => sortField !== 'ip_address' && sortField !== 'disk_total_gb',
    [sortField],
  );

  useEffect(() => {
    setPageInput(page.toString());
  }, [page]);

  useEffect(() => {
    setPage(1);
    nextCursorByPageRef.current = {};
  }, [searchTerm, searchType, showAll, sortField, sortOrder]);

  const handleSort = (field: SortField) => {
    if (sortField === field) {
      setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc');
    } else {
      setSortField(field);
      setSortOrder('asc');
    }
  };


  const showSnackbar = (message: string, severity: 'success' | 'error' | 'info' | 'warning') => {
    setSnackbar({ open: true, message, severity });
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
            const vm = vms.find(v => v.id === vmId);
            if (vm) {
              onPowerStateChange(lastPowerState, updatedVM.power_state, vm);
            }
          }
          lastPowerState = updatedVM.power_state;
          
          // VM'yi state'te güncelle (refresh butonu gibi)
          setVms((prevVms) => 
            prevVms.map((vm) => (vm.id === vmId ? updatedVM : vm))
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
          prevVms.map((vm) => (vm.id === vmId ? { ...vm, ...updatedVM } : vm))
        );
      } else {
        // Fallback: refresh yap
        const refreshedVM = await refreshSingleVM(vmId);
        if (refreshedVM) {
          setVms((prevVms) => 
            prevVms.map((vm) => (vm.id === vmId ? refreshedVM : vm))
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
      
      // Reset için polling başlat (IP'nin gitmesi ve geri gelmesi için)
      if (action === 'reset') {
        const initialIP = updatedVM?.ip_address || selectedVM.ip_address;
        pollVMRefresh(vmId, 20, 2000);
      }
      
      // Restart guest için özel polling - IP'nin gitmesi ve geri gelmesi için
      if (action === 'restart_guest') {
        const initialIP = updatedVM?.ip_address || selectedVM.ip_address;
        pollVMRefresh(vmId, 20, 2000, (oldState, newState, vm) => {
          // IP değişikliklerini izle
          const currentVM = vms.find(v => v.id === vmId);
          if (currentVM) {
            // IP kayboldu mu kontrol et
            if (initialIP && !currentVM.ip_address) {
              // IP kayboldu, state'i güncelle (pollVMRefresh zaten güncelliyor ama emin olmak için)
              setVms((prevVms) => 
                prevVms.map((v) => (v.id === vmId ? { ...v, ip_address: null } : v))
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
          prevVms.map((vm) => (vm.id === vmId ? refreshedVM : vm))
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

  const handleSnapshot = () => {
    if (!selectedVM) return;
    // Don't close menu here - keep selectedVM for dialog
    setSnapshotDialogOpen(true);
  };

  const handleSnapshotConfirm = async (snapshotName: string, includeMemory: boolean) => {
    if (!selectedVM) return;
    try {
      // Memory dahil snapshot'lar async task olarak çalışır, progress dialog göster
      const response = await api.post('/vms/snapshot', {
        vm_id: selectedVM.id,
        snapshot_name: snapshotName,
        include_memory: includeMemory,
      });
      
      // Async task başlatıldıysa progress dialog'u aç
      if (response.data.async && response.data.task_id) {
        const taskId = response.data.task_id;
        const newSnapshot = {
          vmId: selectedVM.id,
          vmName: selectedVM.name,
          snapshotName: snapshotName,
          taskId: taskId,
        };
        setActiveSnapshots(prev => new Map(prev).set(taskId, newSnapshot));
        setSnapshotProgressDialogOpen(true);
        showSnackbar(t('vmList.snapshotsTaking'), 'info');
      } else {
        // Sync snapshot (memory olmadan) hızlı, direkt başarı mesajı göster
        showSnackbar(t('vmList.snapshotCreated', { name: snapshotName }), 'success');
        handleMenuClose(); // Close menu after successful snapshot
      }
    } catch (error: any) {
      console.error('Snapshot failed:', error);
      showSnackbar(`${t('vmList.snapshotCreateFailed')}: ${error.response?.data?.detail || t('common.error')}`, 'error');
    }
  };

  const handleSnapshotUpdate = (taskId: string, progress: any) => {
    setSnapshotProgresses(prev => {
      const newMap = new Map(prev);
      newMap.set(taskId, progress);
      return newMap;
    });
    
    // Başarılı veya hata durumunda snackbar göster
    if (progress.status === 'completed') {
      const snapshotInfo = activeSnapshots.get(taskId);
      if (snapshotInfo) {
        showSnackbar(t('vmList.snapshotCreated', { name: snapshotInfo.snapshotName }), 'success');
      }
      handleMenuClose(); // Close menu after successful snapshot
    } else if (progress.status === 'error') {
      const snapshotInfo = activeSnapshots.get(taskId);
      if (snapshotInfo) {
        showSnackbar(`${t('vmList.snapshotCreateFailed')}: ${progress.message || t('common.error')}`, 'error');
      }
    }
  };

  const handleSnapshotRemove = (taskId: string) => {
    setActiveSnapshots(prev => {
      const newMap = new Map(prev);
      newMap.delete(taskId);
      
      // Eğer tüm snapshot'lar tamamlandıysa dialog'u kapat
      if (newMap.size === 0) {
        setSnapshotProgressDialogOpen(false);
      }
      
      return newMap;
    });
    setSnapshotProgresses(prev => {
      const newMap = new Map(prev);
      newMap.delete(taskId);
      return newMap;
    });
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
    
    // HTML5 Console için direkt yeni sekmede aç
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
        
        // VM listesini refresh et
        fetchVMs();
      } else {
        showSnackbar(t('vmList.isoDisconnectError'), 'error');
      }
    } catch (error: any) {
      console.error('ISO disconnect error:', error);
      const errorMessage = error.response?.data?.detail || error.message || t('vmList.isoDisconnectError');
      
      // InvalidDeviceBacking hatası olsa bile başarılı sayılabilir (disconnect yapılmış)
      if (errorMessage.includes('InvalidDeviceBacking') || errorMessage.includes('Incompatible device backing')) {
        showSnackbar(t('vmList.isoDisconnected'), 'success');
        // VM listesini refresh et
        fetchVMs();
      } else {
        showSnackbar(errorMessage, 'error');
      }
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
    
    const newUploads = new Map(activeUploads);
    newUploads.set(uploadId, {
      vmId: selectedVM.id,
      vmName: selectedVM.name,
      uploadId,
    });
    setActiveUploads(newUploads);
    
    showSnackbar(t('vmList.isoUploadStarted'), 'success');
  };

  const handleUploadUpdate = (uploadId: string, progress: any) => {
    if (progress.status === 'completed') {
      showSnackbar(t('vmList.isoUploadSuccess'), 'success');
      setTimeout(() => {
        const uploads = new Map(activeUploads);
        uploads.delete(uploadId);
        setActiveUploads(uploads);
      }, 3000);
    } else if (progress.status === 'cancelled') {
      showSnackbar(t('vmList.isoUploadCancelled'), 'error');
      setTimeout(() => {
        const uploads = new Map(activeUploads);
        uploads.delete(uploadId);
        setActiveUploads(uploads);
      }, 3000);
    } else if (progress.status === 'error') {
      showSnackbar(`${t('vmList.isoUploadError')}: ${progress.message || t('common.error')}`, 'error');
      setTimeout(() => {
        const uploads = new Map(activeUploads);
        uploads.delete(uploadId);
        setActiveUploads(uploads);
      }, 3000);
    }
  };

  const handleUploadRemove = (uploadId: string) => {
    const uploads = new Map(activeUploads);
    uploads.delete(uploadId);
    setActiveUploads(uploads);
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

  return (
    <Box>
      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <Typography variant="h4">
            {t('vmList.title')}
          </Typography>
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
            disabled={refreshing || loading}
            size={isMobile ? 'small' : 'medium'}
          >
            {refreshing ? t('vmList.refreshingButton') : t('vmList.refreshButton')}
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
          <IconButton
            color="primary"
            onClick={() => {
              setOpenContextMenuId(null);
              setUploadProgressDialogOpen(true);
            }}
            disabled={activeUploads.size === 0}
            sx={{
              width: 40,
              height: 40,
              borderRadius: '50%',
              border: activeUploads.size > 0 ? '2px solid' : 'none',
            }}
            title={activeUploads.size > 0 ? `${activeUploads.size} aktif upload` : 'Aktif upload yok'}
          >
            <InfoIcon />
          </IconButton>
          {announcements.length > 0 && (
            <>
              <IconButton
                color="warning"
                onClick={handleAnnouncementClick}
                sx={{
                  width: 40,
                  height: 40,
                  borderRadius: '50%',
                  position: 'relative',
                }}
                title={t('dashboard.unreadAnnouncements') + ': ' + announcements.length}
              >
                <Badge badgeContent={announcementCount > 0 ? announcementCount : undefined} color="error">
                  <NotificationsIcon />
                </Badge>
              </IconButton>
              <Popover
                open={announcementPopoverOpen}
                anchorEl={announcementAnchorEl}
                onClose={handleAnnouncementPopoverClose}
                anchorOrigin={{
                  vertical: 'bottom',
                  horizontal: 'right',
                }}
                transformOrigin={{
                  vertical: 'top',
                  horizontal: 'right',
                }}
              >
                <Box sx={{ p: 2, minWidth: 300, maxWidth: 400 }}>
                  <Typography variant="h6" sx={{ mb: 1 }}>
                    {t('dashboard.announcements')}
                  </Typography>
                  <Divider sx={{ mb: 1 }} />
                  <List dense>
                    {announcements.map((announcement, index) => (
                      <React.Fragment key={announcement.id}>
                        <ListItem sx={{ flexDirection: 'column', alignItems: 'flex-start', px: 0, py: 1.5 }}>
                          <Typography variant="subtitle2" sx={{ fontWeight: 'bold', mb: 0.5, width: '100%' }}>
                            {announcement.title}
                          </Typography>
                          <Link
                            component="button"
                            variant="caption"
                            onClick={handleAnnouncementDetailClick}
                            sx={{
                              cursor: 'pointer',
                              textDecoration: 'underline',
                              color: 'primary.main',
                              fontSize: '0.75rem',
                              '&:hover': {
                                color: 'primary.dark',
                              },
                            }}
                          >
                            {t('dashboard.viewDetails')}
                          </Link>
                        </ListItem>
                        {index < announcements.length - 1 && <Divider sx={{ my: 0.5 }} />}
                      </React.Fragment>
                    ))}
                  </List>
                </Box>
              </Popover>
            </>
          )}
        </Box>
      </Box>

      {error && (
        <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError(null)}>
          {error}
        </Alert>
      )}

      <Box sx={{ mb: 2 }}>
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
              <MenuItem value="ip_address">{t('vmList.searchTypeIpAddress')}</MenuItem>
              <MenuItem value="vcenter">{t('vmList.searchTypeVcenter')}</MenuItem>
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
                if (value !== itemsPerPage) {
                  setItemsPerPage(value);
                  setPage(1);
                  api.put('/profile/preferences', {
                    items_per_page: value,
                  }).catch((error) => {
                    console.error('Failed to update items_per_page preference:', error);
                  });
                }
              } else {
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
      </Box>

      {loading ? (
        <Box sx={{ display: 'flex', justifyContent: 'center', p: 4 }}>
          <CircularProgress />
        </Box>
      ) : (
        <>
          <TableContainer 
            component={Paper}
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
                  {columnVisibility.name && (
                    <TableCell align="center" sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>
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
                  <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>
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
                  paginatedVms.map((vm) => (
                    <VMContextMenu
                      key={vm.id}
                      vm={vm}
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
                      onISOUploadOpen={handleISOUploadOpen}
                      onHTML5Console={handleHTML5Console}
                      onSelectVM={setSelectedVM}
                      onSelectVmMountedIso={setSelectedVmMountedIso}
                      hostPermissions={hostPermissions}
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
                        {columnVisibility.vcenter_name && <TableCell align="center">{vm.vcenter_name || '-'}</TableCell>}
                        {columnVisibility.ip_address && <TableCell align="center">{vm.ip_address || '-'}</TableCell>}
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
                        <TableCell>
                          <Box sx={{ display: 'flex', gap: 0.5 }}>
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
                                  <StyledDropdownMenuSubTrigger disabled={!hostPermissions.power}>
                                    <PowerIcon /> {t('vmList.power')}
                                    <OpenInNewIcon sx={{ ml: 'auto', fontSize: 'small' }} />
                                  </StyledDropdownMenuSubTrigger>
                                  <DropdownMenu.Portal>
                                    <StyledDropdownMenuSubContent>
                                      <StyledDropdownMenuItem 
                                        onClick={() => { handlePowerAction('power_on'); }}
                                        disabled={vm.power_state === 'poweredOn' || !hostPermissions.power}
                                      >
                                        <PowerIcon /> {t('vmList.powerOn')}
                                      </StyledDropdownMenuItem>
                                      <StyledDropdownMenuItem 
                                        onClick={() => { handlePowerAction('power_off'); }}
                                        disabled={vm.power_state !== 'poweredOn' || !hostPermissions.power}
                                      >
                                        <PowerIcon /> {t('vmList.powerOff')}
                                      </StyledDropdownMenuItem>
                                      <StyledDropdownMenuItem 
                                        onClick={() => { handlePowerAction('shutdown_guest'); }}
                                        disabled={vm.power_state !== 'poweredOn' || !hostPermissions.power}
                                      >
                                        <PowerIcon /> {t('vmList.shutdownGuest')}
                                      </StyledDropdownMenuItem>
                                      <StyledDropdownMenuItem 
                                        onClick={() => { handlePowerAction('hard_stop'); }}
                                        disabled={vm.power_state !== 'poweredOn' || !hostPermissions.power}
                                      >
                                        <PowerIcon /> {t('vmList.hardStop')}
                                      </StyledDropdownMenuItem>
                                      <StyledDropdownMenuItem 
                                        onClick={() => { handlePowerAction('reset'); }}
                                        disabled={vm.power_state !== 'poweredOn' || !hostPermissions.power}
                                      >
                                        <PowerIcon /> {t('vmList.reset')}
                                      </StyledDropdownMenuItem>
                                      <StyledDropdownMenuItem 
                                        onClick={() => { handlePowerAction('restart_guest'); }}
                                        disabled={vm.power_state !== 'poweredOn' || !hostPermissions.power}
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
                                <StyledDropdownMenuItem 
                                  onClick={() => {
                                    setSelectedVM(vm);
                                    handleSnapshot();
                                  }}
                                  disabled={!hostPermissions.snapshot}
                                >
                                  <SnapshotIcon /> {t('vmList.snapshot')}
                                </StyledDropdownMenuItem>
                                <DropdownMenu.Sub>
                                  <StyledDropdownMenuSubTrigger
                                    disabled={vm.power_state !== 'poweredOn' || !hostPermissions.console}
                                  >
                                    <ConsoleIcon /> {t('vmList.console')}
                                    <OpenInNewIcon sx={{ ml: 'auto', fontSize: 'small' }} />
                                  </StyledDropdownMenuSubTrigger>
                                  <DropdownMenu.Portal>
                                    <StyledDropdownMenuSubContent>
                                      <StyledDropdownMenuItem 
                                        onClick={() => {
                                          setSelectedVM(vm);
                                          handleConsole('vmrc');
                                        }}
                                        disabled={!hostPermissions.console}
                                      >
                                        <OpenInNewIcon /> {t('vmList.vmrcConsole')}
                                      </StyledDropdownMenuItem>
                                      <StyledDropdownMenuItem onClick={() => {
                                        setSelectedVM(vm);
                                        handleHTML5Console();
                                      }}
                                      disabled={!hostPermissions.console}
                                      >
                                        <OpenInNewIcon /> {t('vmList.html5Console')}
                                      </StyledDropdownMenuItem>
                                    </StyledDropdownMenuSubContent>
                                  </DropdownMenu.Portal>
                                </DropdownMenu.Sub>
                                <Tooltip
                                  title={
                                    vm.iso_mounted && vm.power_state === 'poweredOn'
                                      ? 'Bir ISO mounted durumdadır. VM power off duruma getirilerek yeni ISO mount sağlanabilir.'
                                      : !hostPermissions?.iso
                                      ? 'ISO yetkisi yok'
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
                                      disabled={(vm.iso_mounted && vm.power_state === 'poweredOn') || !hostPermissions?.iso}
                                    >
                                      <ISOMountIcon /> {t('vmList.connectISO')}
                                    </StyledDropdownMenuItem>
                                  </span>
                                </Tooltip>
                                {vm.iso_mounted && (
                                  <Tooltip
                                    title={!hostPermissions?.iso ? t('vmList.isoPermissionDenied') || 'ISO yetkisi yok' : ''}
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
                                        disabled={!hostPermissions?.iso}
                                      >
                                        <ISOMountIcon /> {t('vmList.disconnectISO')}
                                      </StyledDropdownMenuItem>
                                    </span>
                                  </Tooltip>
                                )}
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
                                    }}
                                    disabled={!hostPermissions?.iso}
                                    >
                                      <ISOUploadIcon /> {t('vmList.uploadISO')}
                                    </StyledDropdownMenuItem>
                                  </span>
                                </Tooltip>
                              </StyledDropdownMenuContent>
                            </DropdownMenu.Portal>
                          </DropdownMenu.Root>
                          </Box>
                        </TableCell>
                      </TableRow>
                    </VMContextMenu>
                  ))
                )}
              </TableBody>
            </Table>
          </TableContainer>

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
                    <PageNumberField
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
            {t('vmList.totalShowing').replace('{count}', totalVmCount.toString())}
            {searchTerm && ` (${vms.length} toplam)`}
          </Box>
        </>
      )}

      {selectedVM && selectedVM.id && (
        <ISOMountDialog
          open={isoDialogOpen}
          onClose={() => {
            setIsoDialogOpen(false);
            setSelectedVM(null);
          }}
          vmId={selectedVM.id}
          vmName={selectedVM.name}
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
      <SnapshotProgressDialog
        open={snapshotProgressDialogOpen}
        onClose={() => setSnapshotProgressDialogOpen(false)}
        snapshots={activeSnapshots}
        onSnapshotUpdate={handleSnapshotUpdate}
        onSnapshotRemove={handleSnapshotRemove}
      />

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
          onMountSuccess={() => {
            showSnackbar('ISO başarıyla mount edildi', 'success');
            // VM listesini yenile (DB'den güncel ISO durumu gelecek)
            fetchVMs();
          }}
          onMountError={(error: string) => {
            showSnackbar(`ISO mount hatası: ${error}`, 'error');
          }}
        />
      )}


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

      <UploadProgressDialog
        open={uploadProgressDialogOpen}
        onClose={() => setUploadProgressDialogOpen(false)}
        uploads={activeUploads}
        onUploadUpdate={handleUploadUpdate}
        onUploadRemove={handleUploadRemove}
      />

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
                          <Paper key={snap.id} variant="outlined" sx={{ p: 1.5 }}>
                            <Typography variant="subtitle2">{snap.name || '-'}</Typography>
                            <Typography variant="caption" color="text.secondary">
                              {snap.create_time ? new Date(snap.create_time).toLocaleString('tr-TR') : '-'}
                            </Typography>
                            <Typography variant="body2" sx={{ mt: 0.5 }}>
                              {snap.description || '-'}
                            </Typography>
                          </Paper>
                        ))}
                      </Box>
                    )}
                  </>
                )}
              </Paper>

              {(() => {
                const cpuData = summaryData.perf_series?.cpu_percent || [];
                const memData = summaryData.perf_series?.mem_percent || [];
                const netData = summaryData.perf_series?.net_kbps || [];

                const createPlotlyData = (data: any[], isNetwork: boolean = false) => {
                  if (!data || data.length === 0) return [];
                  
                  if (isNetwork) {
                    const rxData = data.map((d: any) => d.rx_kbps ?? 0);
                    const txData = data.map((d: any) => d.tx_kbps ?? 0);
                    const timestamps = data.map((d: any, idx: number) => {
                      if (d.timestamp) return new Date(d.timestamp);
                      const now = new Date();
                      return new Date(now.getTime() - (data.length - idx) * 60000);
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
                      line: { color: '#1976d2', width: 1.5 },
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
