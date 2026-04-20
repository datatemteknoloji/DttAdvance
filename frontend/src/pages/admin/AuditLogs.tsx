import React, { useEffect, useState, useMemo } from 'react';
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
  Pagination,
  Tabs,
  Tab,
  TableSortLabel,
  TextField,
  InputAdornment,
  TextField as PageNumberField,
  Chip,
  IconButton,
  Tooltip,
  Button,
  Menu,
  MenuItem,
  Select,
  FormControl,
  InputLabel,
  Popover,
  Checkbox,
  FormControlLabel,
  Alert,
  Snackbar,
} from '@mui/material';
import { Search as SearchIcon, DragIndicator as DragIndicatorIcon, GetApp as ExportIcon } from '@mui/icons-material';
import api from '../../services/api';
import { useLanguage } from '../../contexts/LanguageContext';
import { useAuth } from '../../services/auth';
import { useTheme } from '@mui/material/styles';

interface AuditLog {
  id: number;
  username: string;
  user_id: number;
  action: string;
  resource_type: string;
  resource_id: string | null;
  details: any;
  timestamp: string;
}

type Order = 'asc' | 'desc';
type OrderBy = keyof AuditLog;

interface ColumnWidth {
  id: number;
  username: number;
  action: number;
  resource_type: number;
  details: number;
  timestamp: number;
}

const AuditLogs: React.FC = () => {
  const { t, language } = useLanguage();
  const { user } = useAuth();
  const theme = useTheme();
  const [logs, setLogs] = useState<AuditLog[]>([]);
  const [page, setPage] = useState(1);
  const [pageInput, setPageInput] = useState('');
  const [totalPages, setTotalPages] = useState(1);
  const [total, setTotal] = useState(0);
  const [tabValue, setTabValue] = useState(0); // 0: Admin, 1: Customer
  const [order, setOrder] = useState<Order>('desc');
  const [orderBy, setOrderBy] = useState<OrderBy>('timestamp');
  const [searchTerm, setSearchTerm] = useState('');
  const [searchType, setSearchType] = useState<'username' | 'action' | 'resource_type' | 'details'>('username');
  const [startDate, setStartDate] = useState<string>('');
  const [endDate, setEndDate] = useState<string>('');
  const [exportMenuAnchor, setExportMenuAnchor] = useState<null | HTMLElement>(null);
  const [vmCache, setVmCache] = useState<Map<number, string>>(new Map());
  const [detailsPopoverAnchor, setDetailsPopoverAnchor] = useState<{ element: HTMLElement; logId: number } | null>(null);
  const [syslogEnabled, setSyslogEnabled] = useState<boolean>(true);
  const [loadingSyslog, setLoadingSyslog] = useState<boolean>(false);
  const [snackbar, setSnackbar] = useState<{ open: boolean; message: string; severity: 'success' | 'error' }>({ open: false, message: '', severity: 'success' });
  
  const isRoot = user?.username === 'root';
  
  // Kolon genişlikleri (pixel cinsinden)
  const [columnWidths, setColumnWidths] = useState<ColumnWidth>({
    id: 80,
    username: 120,
    action: 300,
    resource_type: 140,
    details: 400,
    timestamp: 180,
  });
  
  const [resizingColumn, setResizingColumn] = useState<keyof ColumnWidth | null>(null);
  const [resizeStartX, setResizeStartX] = useState(0);
  const [resizeStartWidth, setResizeStartWidth] = useState(0);

  useEffect(() => {
    fetchLogs();
  }, [page, tabValue, searchTerm, searchType, startDate, endDate]);

  useEffect(() => {
    fetchSyslogSettings();
  }, []);

  useEffect(() => {
    setPageInput(page.toString());
  }, [page]);

  // VM bilgilerini cache'le
  useEffect(() => {
    const fetchVMNames = async () => {
      const vmIds = new Set<number>();
      logs.forEach(log => {
        // VM resource type'ından VM ID'lerini topla
        if (log.resource_type === 'vm' && log.resource_id) {
          const vmId = parseInt(log.resource_id);
          if (!isNaN(vmId) && !vmCache.has(vmId)) {
            vmIds.add(vmId);
          }
        }
        // Ansible execution ve node exporter gibi action'lardan target_vms'leri topla
        if (log.details && log.details.target_vms && Array.isArray(log.details.target_vms)) {
          log.details.target_vms.forEach((vmId: number) => {
            if (!isNaN(vmId) && !vmCache.has(vmId)) {
              vmIds.add(vmId);
            }
          });
        }
      });

      if (vmIds.size === 0) return;

      try {
        const response = await api.get('/vms');
        const vms = response.data?.items || [];
        const newCache = new Map(vmCache);
        
        vms.forEach((vm: any) => {
          if (vmIds.has(vm.id)) {
            newCache.set(vm.id, vm.name || `VM-${vm.id}`);
          }
        });
        
        setVmCache(newCache);
      } catch (error) {
        console.error('VM fetch failed:', error);
      }
    };

    fetchVMNames();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [logs]);

  const fetchSyslogSettings = async () => {
    try {
      const response = await api.get('/logs/syslog-settings');
      setSyslogEnabled(response.data.enabled);
    } catch (error) {
      console.error('Failed to fetch syslog settings:', error);
    }
  };

  const handleSyslogToggle = async (event: React.ChangeEvent<HTMLInputElement>) => {
    if (!isRoot) {
      return; // Sadece root editleyebilir
    }
    
    const newValue = event.target.checked;
    setLoadingSyslog(true);
    
    try {
      await api.put('/logs/syslog-settings', { enabled: newValue });
      setSyslogEnabled(newValue);
      setSnackbar({
        open: true,
        message: t('auditLogs.syslogSettingsUpdated'),
        severity: 'success'
      });
    } catch (error: any) {
      console.error('Failed to update syslog settings:', error);
      setSnackbar({
        open: true,
        message: error.response?.data?.detail || t('auditLogs.syslogSettingsUpdateFailed'),
        severity: 'error'
      });
      // Hata durumunda eski değere geri dön
      setSyslogEnabled(!newValue);
    } finally {
      setLoadingSyslog(false);
    }
  };

  const fetchLogs = async () => {
    try {
      const role = tabValue === 0 ? 'admin' : 'customer';
      
      const params: any = {
          skip: (page - 1) * 100,
          limit: 100,
        user_role: role,
      };
      
      if (searchTerm) {
        if (searchType === 'username') {
          params.username_search = searchTerm;
        } else if (searchType === 'action') {
          params.action = searchTerm;
        } else if (searchType === 'resource_type') {
          params.resource_type = searchTerm;
        } else if (searchType === 'details') {
          params.details_search = searchTerm;
        }
      }
      if (startDate) {
        // ISO formatına çevir (YYYY-MM-DD -> YYYY-MM-DDTHH:MM:SS)
        params.start_date = `${startDate}T00:00:00`;
      }
      if (endDate) {
        // ISO formatına çevir ve günün sonuna ayarla
        params.end_date = `${endDate}T23:59:59`;
      }
      
      const response = await api.get('/logs', { params });

      if (response.data) {
        if (response.data.logs && Array.isArray(response.data.logs)) {
          setLogs(response.data.logs);
          setTotalPages(response.data.total_pages || 1);
          setTotal(response.data.total || 0);
        } else if (Array.isArray(response.data)) {
          // Eğer direkt array dönerse
          setLogs(response.data);
          setTotalPages(Math.ceil(response.data.length / 100) || 1);
          setTotal(response.data.length);
        } else {
          console.warn('Unexpected response format:', response.data);
          setLogs([]);
          setTotalPages(1);
          setTotal(0);
        }
      } else {
        setLogs([]);
        setTotalPages(1);
        setTotal(0);
      }
    } catch (error: any) {
      console.error('Logs fetch failed:', error);
      console.error('Error response:', error.response?.data);
      setLogs([]);
      setTotalPages(1);
      setTotal(0);
    }
  };

  const handleExport = async (format: string) => {
    setExportMenuAnchor(null);
    try {
      const role = tabValue === 0 ? 'admin' : 'customer';
      const params: any = {
        user_role: role,
        limit: 10000, // Tüm logları al
      };
      
      if (searchTerm) {
        if (searchType === 'username') {
          params.username_search = searchTerm;
        } else if (searchType === 'action') {
          params.action = searchTerm;
        } else if (searchType === 'resource_type') {
          params.resource_type = searchTerm;
        } else if (searchType === 'details') {
          params.details_search = searchTerm;
        }
      }
      if (startDate) {
        params.start_date = startDate;
      }
      if (endDate) {
        params.end_date = endDate;
      }
      
      const response = await api.get(`/logs/export/${format}`, { 
        params,
        responseType: 'blob' 
      });
      
      const url = window.URL.createObjectURL(new Blob([response.data]));
      const link = document.createElement('a');
      link.href = url;
      const filename = `audit_logs_${new Date().toISOString().split('T')[0]}.${format === 'excel' ? 'xlsx' : format === 'word' ? 'docx' : format}`;
      link.setAttribute('download', filename);
      document.body.appendChild(link);
      link.click();
      link.remove();
    } catch (error) {
      console.error('Export failed:', error);
    }
  };

  const handleSort = (property: OrderBy) => {
    const isAsc = orderBy === property && order === 'asc';
    setOrder(isAsc ? 'desc' : 'asc');
    setOrderBy(property);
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

  // Kolon resize işlemleri
  const handleResizeStart = (e: React.MouseEvent, column: keyof ColumnWidth) => {
    e.preventDefault();
    e.stopPropagation();
    
    const startX = e.clientX;
    const startWidth = columnWidths[column];
    
    const handleMouseMove = (moveEvent: MouseEvent) => {
      const diff = moveEvent.clientX - startX;
      const newWidth = Math.max(60, startWidth + diff);
      setColumnWidths(prev => ({
        ...prev,
        [column]: newWidth,
      }));
    };

    const handleMouseUp = () => {
      document.removeEventListener('mousemove', handleMouseMove);
      document.removeEventListener('mouseup', handleMouseUp);
      setResizingColumn(null);
    };

    document.addEventListener('mousemove', handleMouseMove);
    document.addEventListener('mouseup', handleMouseUp);
    setResizingColumn(column);
  };

  // Action'ı daha açıklayıcı hale getir
  // Action'ları veritabanında tutulduğu gibi göster (hiçbir formatlama yapma)
  const formatAction = (log: AuditLog): string => {
    return log.action;
  };

  // Details'ı daha okunaklı hale getir (tam versiyon - tooltip için)
  const formatDetailsFull = (details: any): React.ReactNode => {
    if (!details || Object.keys(details).length === 0) {
      return <Typography variant="body2" color="text.secondary">-</Typography>;
    }

    const entries = Object.entries(details);
    
    return (
      <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.5 }}>
        {entries.map(([key, value], index) => {
          // Özel formatlamalar
          let displayKey = key.replace(/_/g, ' ').replace(/\b\w/g, l => l.toUpperCase());
          let displayValue: any = value;

          if (key === 'username') {
            displayKey = t('auditLogs.detailsUser');
          } else if (key === 'vms_synced') {
            displayKey = t('auditLogs.detailsVMsSynced');
            displayValue = t('auditLogs.detailsCount', { value: typeof value === 'number' ? value : Number(value) || 0 });
          } else if (key === 'target_vm_count') {
            displayKey = t('auditLogs.detailsTargetVMCount');
            displayValue = t('auditLogs.detailsCount', { value: typeof value === 'number' ? value : Number(value) || 0 });
          } else if (key === 'script_name') {
            displayKey = t('auditLogs.detailsScriptName');
          } else if (key === 'script_type') {
            displayKey = t('auditLogs.detailsScriptType');
          } else if (key === 'iso_name') {
            displayKey = t('auditLogs.detailsISOFile');
          } else if (key === 'mfa_type') {
            displayKey = t('auditLogs.detailsMFAType') || 'MFA Type';
          } else if (key === 'method') {
            displayKey = t('auditLogs.detailsMethod') || 'Method';
          } else if (key === 'session_id') {
            displayKey = t('auditLogs.detailsSessionID') || 'Session ID';
          } else if (key === 'ip_address') {
            displayKey = t('auditLogs.detailsIPAddress') || 'IP Address';
          } else if (key === 'reset_by') {
            displayKey = t('auditLogs.detailsResetBy') || 'Reset By';
          } else if (key === 'reason') {
            displayKey = t('auditLogs.detailsReason') || 'Reason';
          } else if (key === 'terminated_by') {
            displayKey = t('auditLogs.detailsTerminatedBy') || 'Terminated By';
          }

          return (
            <Box key={index} sx={{ display: 'flex', gap: 1, alignItems: 'flex-start' }}>
              <Typography variant="body2" sx={{ fontWeight: 600, minWidth: 100 }}>
                {displayKey}:
              </Typography>
              <Typography variant="body2" sx={{ flex: 1 }}>
                {typeof displayValue === 'object' && displayValue !== null
                  ? JSON.stringify(displayValue, null, 2)
                  : String(displayValue)}
              </Typography>
            </Box>
          );
        })}
      </Box>
    );
  };

  // Details'ı kısaltılmış versiyon olarak formatla (tablo için)
  const formatDetailsShort = (details: any): string => {
    if (!details || Object.keys(details).length === 0) {
      return '-';
    }

    const entries = Object.entries(details);
    const maxLength = 150; // Maksimum karakter sayısı
    
    let result = '';
    for (let index = 0; index < entries.length; index++) {
      const [key, value] = entries[index];
      if (index > 0) result += ', ';
      
      let displayKey = key.replace(/_/g, ' ').replace(/\b\w/g, l => l.toUpperCase());
      let displayValue: any = value;

      if (key === 'username') {
        displayKey = t('auditLogs.detailsUser');
      } else if (key === 'vms_synced') {
        displayKey = t('auditLogs.detailsVMsSynced');
        displayValue = t('auditLogs.detailsCount', { value: typeof value === 'number' ? value : Number(value) || 0 });
      } else if (key === 'target_vm_count') {
        displayKey = t('auditLogs.detailsTargetVMCount');
        displayValue = t('auditLogs.detailsCount', { value: typeof value === 'number' ? value : Number(value) || 0 });
      } else if (key === 'script_name') {
        displayKey = t('auditLogs.detailsScriptName');
      } else if (key === 'script_type') {
        displayKey = t('auditLogs.detailsScriptType');
      } else if (key === 'iso_name') {
        displayKey = t('auditLogs.detailsISOFile');
      } else if (key === 'mfa_type') {
        displayKey = t('auditLogs.detailsMFAType') || 'MFA Type';
      } else if (key === 'method') {
        displayKey = t('auditLogs.detailsMethod') || 'Method';
      } else if (key === 'session_id') {
        displayKey = t('auditLogs.detailsSessionID') || 'Session ID';
      } else if (key === 'ip_address') {
        displayKey = t('auditLogs.detailsIPAddress') || 'IP Address';
      } else if (key === 'reset_by') {
        displayKey = t('auditLogs.detailsResetBy') || 'Reset By';
      } else if (key === 'reason') {
        displayKey = t('auditLogs.detailsReason') || 'Reason';
      } else if (key === 'terminated_by') {
        displayKey = t('auditLogs.detailsTerminatedBy') || 'Terminated By';
      }

      const valueStr = typeof displayValue === 'object' && displayValue !== null
        ? JSON.stringify(displayValue)
        : String(displayValue);
      
      const pair = `${displayKey}: ${valueStr}`;
      
      if (result.length + pair.length > maxLength) {
        result += pair.substring(0, maxLength - result.length - 3) + '...';
        break;
      }
      
      result += pair;
    }
    
    return result.length > maxLength ? result.substring(0, maxLength) + '...' : result;
  };

  const sortedLogs = useMemo(() => {
    const sorted = [...logs];
    sorted.sort((a, b) => {
      let aVal: any;
      let bVal: any;

      if (orderBy === 'details') {
        aVal = JSON.stringify(a.details);
        bVal = JSON.stringify(b.details);
      } else {
        aVal = a[orderBy];
        bVal = b[orderBy];
      }

      if (aVal === null || aVal === undefined) return 1;
      if (bVal === null || bVal === undefined) return -1;
      
      if (typeof aVal === 'string' && typeof bVal === 'string') {
        return order === 'asc' 
          ? aVal.localeCompare(bVal, 'tr-TR')
          : bVal.localeCompare(aVal, 'tr-TR');
      }
      
      if (typeof aVal === 'number' && typeof bVal === 'number') {
        return order === 'asc' ? aVal - bVal : bVal - aVal;
      }
      
      return order === 'asc' 
        ? (aVal < bVal ? -1 : aVal > bVal ? 1 : 0)
        : (bVal < aVal ? -1 : bVal > aVal ? 1 : 0);
    });
    return sorted;
  }, [logs, order, orderBy]);

  const ResizableTableCell = ({ 
    children, 
    column, 
    width,
    sx
  }: { 
    children: React.ReactNode; 
    column: keyof ColumnWidth; 
    width: number;
    sx?: any;
  }) => (
    <TableCell
      sx={{
        width: `${width}px`,
        minWidth: `${width}px`,
        maxWidth: `${width}px`,
        position: 'relative',
        overflow: 'hidden',
        textOverflow: 'ellipsis',
        whiteSpace: 'nowrap',
        ...sx,
      }}
    >
      {children}
      <Box
        onMouseDown={(e) => handleResizeStart(e, column)}
        sx={{
          position: 'absolute',
          right: '-2px',
          top: 0,
          bottom: 0,
          width: '4px',
          cursor: 'col-resize',
          backgroundColor: 'transparent',
          transition: 'background-color 0.2s',
          '&:hover': {
            backgroundColor: 'primary.main',
            width: '6px',
          },
          zIndex: 1,
        }}
      />
    </TableCell>
  );

  return (
    <Box>
      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 2 }}>
          <Typography variant="h4">
            {t('auditLogs.title')}
          </Typography>
          <Tooltip title={t('auditLogs.syslogStatusTooltip')} arrow>
          <Chip 
            label={syslogEnabled ? t('auditLogs.syslogStatusActive') : t('auditLogs.syslogStatusInactive')}
            color={syslogEnabled ? 'success' : 'default'}
            size="small"
            sx={{
              ...(syslogEnabled ? {
                backgroundColor: theme.palette.mode === 'dark' ? theme.palette.success.dark : theme.palette.success.main,
                color: theme.palette.mode === 'dark' ? theme.palette.success.light : theme.palette.success.contrastText,
                fontWeight: 600,
              } : {
                backgroundColor: theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300],
                color: theme.palette.mode === 'dark' ? theme.palette.grey[200] : theme.palette.grey[800],
                fontWeight: 600,
              }),
            }}
          />
          </Tooltip>
        </Box>
        <FormControlLabel
          control={
            <Checkbox
              checked={syslogEnabled}
              onChange={handleSyslogToggle}
              disabled={!isRoot || loadingSyslog}
            />
          }
          label={t('auditLogs.enableSyslog')}
        />
      </Box>
      
      <Snackbar
        open={snackbar.open}
        autoHideDuration={6000}
        onClose={() => setSnackbar({ ...snackbar, open: false })}
        anchorOrigin={{ vertical: 'top', horizontal: 'right' }}
      >
        <Alert onClose={() => setSnackbar({ ...snackbar, open: false })} severity={snackbar.severity} sx={{ width: '100%' }}>
          {snackbar.message}
        </Alert>
      </Snackbar>
      
      <Tabs value={tabValue} onChange={(e, newValue) => { setTabValue(newValue); setPage(1); }} sx={{ mb: 2 }}>
        <Tab label={t('auditLogs.adminLogs')} />
        <Tab label={t('auditLogs.customerLogs')} />
      </Tabs>

      <Box sx={{ mb: 2, display: 'flex', gap: 2, alignItems: 'center' }}>
        <FormControl sx={{ minWidth: 200 }}>
          <InputLabel>{t('auditLogs.searchType')}</InputLabel>
          <Select
            value={searchType}
            label={t('auditLogs.searchType')}
            onChange={(e) => { setSearchType(e.target.value as typeof searchType); setPage(1); }}
          >
            <MenuItem value="username">{t('auditLogs.searchTypeUsername')}</MenuItem>
            <MenuItem value="action">{t('auditLogs.searchTypeAction')}</MenuItem>
            <MenuItem value="resource_type">{t('auditLogs.searchTypeResourceType')}</MenuItem>
            <MenuItem value="details">{t('auditLogs.searchTypeDetails')}</MenuItem>
          </Select>
        </FormControl>
        <TextField
          fullWidth
          placeholder={
            searchType === 'action' 
              ? (language === 'tr' ? 'Ara... (Örn: login, export_csv, vm_power_on)' : 'Search... (e.g., login, export_csv, vm_power_on)')
              : t('auditLogs.searchPlaceholder')
          }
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

      <Box sx={{ mb: 2, display: 'flex', gap: 2, alignItems: 'center' }}>
        <TextField
          type="date"
          label={t('auditLogs.startDate')}
          value={startDate}
          onChange={(e) => { setStartDate(e.target.value); setPage(1); }}
          InputLabelProps={{ shrink: true }}
          sx={{ flex: 1 }}
        />
        <TextField
          type="date"
          label={t('auditLogs.endDate')}
          value={endDate}
          onChange={(e) => { setEndDate(e.target.value); setPage(1); }}
          InputLabelProps={{ shrink: true }}
          sx={{ flex: 1 }}
        />
        <Button
          variant="outlined"
          startIcon={<ExportIcon />}
          onClick={(e) => setExportMenuAnchor(e.currentTarget)}
        >
          {t('auditLogs.export')}
        </Button>
        <Menu
          anchorEl={exportMenuAnchor}
          open={Boolean(exportMenuAnchor)}
          onClose={() => setExportMenuAnchor(null)}
        >
          <MenuItem onClick={() => handleExport('csv')}>{t('auditLogs.exportCSV')}</MenuItem>
          <MenuItem onClick={() => handleExport('excel')}>{t('auditLogs.exportExcel')}</MenuItem>
          <MenuItem onClick={() => handleExport('pdf')}>{t('auditLogs.exportPDF')}</MenuItem>
          <MenuItem onClick={() => handleExport('word')}>{t('auditLogs.exportWord')}</MenuItem>
        </Menu>
      </Box>

      <TableContainer component={Paper} sx={{ mt: 2, overflowX: 'auto' }}>
        <Table stickyHeader>
          <TableHead>
            <TableRow sx={{ backgroundColor: 'primary.main' }}>
              <ResizableTableCell column="id" width={columnWidths.id} sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>
                <TableSortLabel
                  active={orderBy === 'id'}
                  direction={orderBy === 'id' ? order : 'asc'}
                  onClick={() => handleSort('id')}
                  sx={{ color: 'primary.contrastText', '&:hover': { color: 'primary.contrastText', opacity: 0.8 }, '& .MuiTableSortLabel-icon': { color: 'primary.contrastText !important' } }}
                >
                  {t('auditLogs.id')}
                </TableSortLabel>
              </ResizableTableCell>
              <ResizableTableCell column="username" width={columnWidths.username} sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>
                <TableSortLabel
                  active={orderBy === 'username'}
                  direction={orderBy === 'username' ? order : 'asc'}
                  onClick={() => handleSort('username')}
                  sx={{ color: 'primary.contrastText', '&:hover': { color: 'primary.contrastText', opacity: 0.8 }, '& .MuiTableSortLabel-icon': { color: 'primary.contrastText !important' } }}
                >
                  {t('auditLogs.username')}
                </TableSortLabel>
              </ResizableTableCell>
              <ResizableTableCell column="action" width={columnWidths.action} sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>
                <TableSortLabel
                  active={orderBy === 'action'}
                  direction={orderBy === 'action' ? order : 'asc'}
                  onClick={() => handleSort('action')}
                  sx={{ color: 'primary.contrastText', '&:hover': { color: 'primary.contrastText', opacity: 0.8 }, '& .MuiTableSortLabel-icon': { color: 'primary.contrastText !important' } }}
                >
                  {t('auditLogs.action')}
                </TableSortLabel>
              </ResizableTableCell>
              <ResizableTableCell column="resource_type" width={columnWidths.resource_type} sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>
                <TableSortLabel
                  active={orderBy === 'resource_type'}
                  direction={orderBy === 'resource_type' ? order : 'asc'}
                  onClick={() => handleSort('resource_type')}
                  sx={{ color: 'primary.contrastText', '&:hover': { color: 'primary.contrastText', opacity: 0.8 }, '& .MuiTableSortLabel-icon': { color: 'primary.contrastText !important' } }}
                >
                  {t('auditLogs.resourceType')}
                </TableSortLabel>
              </ResizableTableCell>
              <ResizableTableCell column="details" width={columnWidths.details} sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>
                <TableSortLabel
                  active={orderBy === 'details'}
                  direction={orderBy === 'details' ? order : 'asc'}
                  onClick={() => handleSort('details')}
                  sx={{ color: 'primary.contrastText', '&:hover': { color: 'primary.contrastText', opacity: 0.8 }, '& .MuiTableSortLabel-icon': { color: 'primary.contrastText !important' } }}
                >
                  {t('auditLogs.details')}
                </TableSortLabel>
              </ResizableTableCell>
              <ResizableTableCell column="timestamp" width={columnWidths.timestamp} sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>
                <TableSortLabel
                  active={orderBy === 'timestamp'}
                  direction={orderBy === 'timestamp' ? order : 'asc'}
                  onClick={() => handleSort('timestamp')}
                  sx={{ color: 'primary.contrastText', '&:hover': { color: 'primary.contrastText', opacity: 0.8 }, '& .MuiTableSortLabel-icon': { color: 'primary.contrastText !important' } }}
                >
                  {t('auditLogs.timestamp')}
                </TableSortLabel>
              </ResizableTableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {sortedLogs.length === 0 ? (
              <TableRow>
                <TableCell colSpan={6} align="center">
                  {searchTerm ? t('auditLogs.noSearchResults') : t('auditLogs.noLogs')}
                </TableCell>
              </TableRow>
            ) : (
              sortedLogs.map((log) => {
                const actionText = formatAction(log);
                
                return (
                  <TableRow key={log.id} hover>
                    <TableCell sx={{ width: `${columnWidths.id}px`, minWidth: `${columnWidths.id}px`, maxWidth: `${columnWidths.id}px` }}>
                      {log.id}
                    </TableCell>
                    <TableCell sx={{ width: `${columnWidths.username}px`, minWidth: `${columnWidths.username}px`, maxWidth: `${columnWidths.username}px` }}>
                      {log.username}
                    </TableCell>
                    <TableCell sx={{ width: `${columnWidths.action}px`, minWidth: `${columnWidths.action}px`, maxWidth: `${columnWidths.action}px`, whiteSpace: 'normal', wordBreak: 'break-word' }}>
                      <Tooltip title={log.action}>
                        <Typography variant="body2">{actionText}</Typography>
                      </Tooltip>
                    </TableCell>
                    <TableCell sx={{ width: `${columnWidths.resource_type}px`, minWidth: `${columnWidths.resource_type}px`, maxWidth: `${columnWidths.resource_type}px` }}>
                      <Chip label={log.resource_type} size="small" />
                    </TableCell>
                    <TableCell sx={{ width: `${columnWidths.details}px`, minWidth: `${columnWidths.details}px`, maxWidth: `${columnWidths.details}px`, whiteSpace: 'normal', wordBreak: 'break-word' }}>
                      <Typography 
                        variant="body2" 
                        sx={{ 
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          display: '-webkit-box',
                          WebkitLineClamp: 3,
                          WebkitBoxOrient: 'vertical',
                          cursor: 'pointer',
                          '&:hover': {
                            textDecoration: 'underline',
                            color: 'primary.main',
                          }
                        }}
                        onClick={(e) => {
                          setDetailsPopoverAnchor({ element: e.currentTarget, logId: log.id });
                        }}
                      >
                        {formatDetailsShort(log.details)}
                      </Typography>
                      <Popover
                        open={detailsPopoverAnchor?.logId === log.id}
                        anchorEl={detailsPopoverAnchor?.element}
                        onClose={() => setDetailsPopoverAnchor(null)}
                        anchorOrigin={{
                          vertical: 'bottom',
                          horizontal: 'left',
                        }}
                        transformOrigin={{
                          vertical: 'top',
                          horizontal: 'left',
                        }}
                        PaperProps={{
                          sx: {
                            maxWidth: 600,
                            maxHeight: 500,
                            overflow: 'auto',
                            p: 2,
                          }
                        }}
                      >
                        <Box>
                          <Typography variant="h6" gutterBottom>
                            {t('auditLogs.details')}
                          </Typography>
                          {formatDetailsFull(log.details)}
                        </Box>
                      </Popover>
                    </TableCell>
                    <TableCell sx={{ width: `${columnWidths.timestamp}px`, minWidth: `${columnWidths.timestamp}px`, maxWidth: `${columnWidths.timestamp}px` }}>
                      {new Date(log.timestamp).toLocaleString('tr-TR')}
                    </TableCell>
                  </TableRow>
                );
              })
            )}
          </TableBody>
        </Table>
      </TableContainer>
      
      {totalPages > 1 && (
        <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 2, mt: 2 }}>
      <Pagination
        count={totalPages}
        page={page}
        onChange={(_, value) => setPage(value)}
            sx={{ mt: 2 }}
          />
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <Typography variant="body2">{t('auditLogs.goToPage')}</Typography>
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
        </Box>
      )}
      
      <Box sx={{ mt: 2, textAlign: 'center', color: 'text.secondary' }}>
        {t('auditLogs.totalLogs', { total })}
      </Box>
    </Box>
  );
};

export default AuditLogs;
