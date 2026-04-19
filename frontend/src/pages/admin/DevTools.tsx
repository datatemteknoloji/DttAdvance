import React, { useState, useEffect, useCallback } from 'react';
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
  Tooltip,
  Badge,
  TablePagination,
  LinearProgress,
  TableSortLabel,
} from '@mui/material';
import {
  Refresh as RefreshIcon,
  Code as CodeIcon,
  Storage as StorageIcon,
  Lock as LockIcon,
  Computer as ComputerIcon,
  Search as SearchIcon,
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

const DevTools: React.FC = () => {
  const { t } = useLanguage();
  const { user } = useAuth();
  const theme = useTheme();
  const [activeMainTab, setActiveMainTab] = useState(0);
  const [activeSubTab, setActiveSubTab] = useState(0);

  const [selectedService, setSelectedService] = useState('backend');
  const [logLines, setLogLines] = useState(1000);
  const [logData, setLogData] = useState<LogResponse | null>(null);
  const [logLoading, setLogLoading] = useState(false);
  const [logError, setLogError] = useState('');
  const [logCounts, setLogCounts] = useState<Record<string, LogCountResponse['counts']>>({});
  const [searchTerm, setSearchTerm] = useState('');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(100);
  const [secondsBack, setSecondsBack] = useState<number | null>(null);
  const [orderBy, setOrderBy] = useState<'timestamp' | 'message'>('timestamp');
  const [order, setOrder] = useState<'asc' | 'desc'>('desc');

  useEffect(() => {
    if (!isDeveloper(user)) {
      window.location.href = '/admin/dashboard';
    }
  }, [user]);

  const formatTimestamp = (timestamp: string): string => {
    try {
      const date = new Date(timestamp);
      if (isNaN(date.getTime())) {
        return timestamp;
      }
      const year = date.getFullYear();
      const month = String(date.getMonth() + 1).padStart(2, '0');
      const day = String(date.getDate()).padStart(2, '0');
      const hours = String(date.getHours()).padStart(2, '0');
      const minutes = String(date.getMinutes()).padStart(2, '0');
      const seconds = String(date.getSeconds()).padStart(2, '0');
      const milliseconds = String(date.getMilliseconds()).padStart(3, '0');
      return `${year}-${month}-${day} ${hours}:${minutes}:${seconds}.${milliseconds}`;
    } catch {
      return timestamp;
    }
  };

  const serviceMap: Record<number, { services: string[]; label: string }> = {
    0: { services: ['backend', 'frontend'], label: t('devTools.tab.applicationLogs') },
    1: {
      services: ['nginx', 'celery', 'celery-beat', 'postgresql', 'redis'],
      label: t('devTools.tab.infrastructureLogs'),
    },
    2: { services: ['audit', 'security'], label: t('devTools.tab.securityLogs') },
    3: { services: ['docker', 'monitoring'], label: t('devTools.tab.systemLogs') },
  };

  const logTypeTabs = ['all', 'error', 'warning', 'info', 'debug'];

  useEffect(() => {
    if (activeMainTab >= 0 && activeMainTab <= 3) {
      const config = serviceMap[activeMainTab];
      if (config && !config.services.includes(selectedService)) {
        setSelectedService(config.services[0]);
      }
    }
  }, [activeMainTab]);

  const loadLogCounts = useCallback(
    async (service: string) => {
      if (!service) return;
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
      }
    },
    [logLines]
  );

  useEffect(() => {
    if (activeMainTab >= 0 && selectedService) {
      loadLogCounts(selectedService);
    }
  }, [selectedService, activeMainTab, loadLogCounts]);

  const loadLogs = useCallback(async () => {
    if (!selectedService) return;

    setLogLoading(true);
    setLogError('');
    try {
      const logType = logTypeTabs[activeSubTab];
      const params: Record<string, string | number> = {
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
    } catch (error: unknown) {
      const err = error as { response?: { data?: { detail?: string } } };
      setLogError(err.response?.data?.detail || 'Failed to load logs');
    } finally {
      setLogLoading(false);
    }
  }, [selectedService, activeSubTab, logLines, page, pageSize, searchTerm, secondsBack, orderBy, order]);

  useEffect(() => {
    if (activeMainTab >= 0 && selectedService) {
      const timer = setTimeout(() => {
        setPage(1);
        loadLogs();
      }, 500);
      return () => clearTimeout(timer);
    }
  }, [searchTerm]);

  useEffect(() => {
    if (activeMainTab >= 0 && selectedService) {
      loadLogs();
    }
  }, [activeMainTab, activeSubTab, selectedService, page, pageSize, secondsBack, logLines, orderBy, order]);

  const handleSort = (property: 'timestamp' | 'message') => {
    const isAsc = orderBy === property && order === 'asc';
    setOrder(isAsc ? 'desc' : 'asc');
    setOrderBy(property);
    setPage(1);
  };

  useEffect(() => {
    if (activeMainTab >= 0) {
      setPage(1);
    }
  }, [selectedService, activeMainTab]);

  const renderLogs = () => {
    const config = serviceMap[activeMainTab];
    if (!config) return null;

    const currentService = config.services.includes(selectedService) ? selectedService : config.services[0];
    const counts = logCounts[currentService] || { all: 0, error: 0, warning: 0, info: 0, debug: 0 };

    return (
      <Box>
        <Box sx={{ display: 'flex', gap: 2, mb: 2, flexWrap: 'wrap', alignItems: 'center' }}>
          <Typography variant="h6" sx={{ flexGrow: 1 }}>
            {config.label}
          </Typography>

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

          <TextField
            size="small"
            type="number"
            label={t('devTools.logs.secondsBack')}
            value={secondsBack || ''}
            onChange={(e) => {
              const value = e.target.value;
              setSecondsBack(value ? parseInt(value, 10) || null : null);
              setPage(1);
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
              onChange={(e) => setLogLines(parseInt(e.target.value, 10) || 1000)}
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

        <Paper sx={{ mb: 2, bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper }}>
          <Tabs
            value={config.services.indexOf(currentService)}
            onChange={(_, newValue) => {
              const newService = config.services[newValue];
              setSelectedService(newService);
              setActiveSubTab(0);
            }}
            sx={{ borderBottom: 1, borderColor: 'divider' }}
          >
            {config.services.map((service) => {
              const serviceCounts = logCounts[service] || { all: 0, error: 0, warning: 0, info: 0, debug: 0 };
              const serviceLabel =
                t(`devTools.logs.${service}`) !== `devTools.logs.${service}` ? t(`devTools.logs.${service}`) : service;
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
          <Alert severity="error" sx={{ mb: 2 }}>
            {logError}
          </Alert>
        )}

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
                                backgroundColor:
                                  theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[100],
                                borderRadius: '4px',
                                padding: '2px 4px',
                              },
                            }}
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
                                log.level.toLowerCase() === 'error'
                                  ? 'error'
                                  : log.level.toLowerCase() === 'warning'
                                    ? 'warning'
                                    : log.level.toLowerCase() === 'info'
                                      ? 'info'
                                      : 'default'
                              }
                              sx={{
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
                                  '&.MuiChip-colorInfo': {
                                    backgroundColor: '#0288d1',
                                    color: '#ffffff',
                                    border: '1px solid #03a9f4',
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
                              userSelect: 'text',
                              cursor: 'text',
                              margin: 0,
                              padding: '4px',
                              borderRadius: '4px',
                              '&:hover': {
                                backgroundColor:
                                  theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[100],
                              },
                            }}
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
        <Tabs
          value={activeMainTab}
          onChange={(_, newValue) => {
            setActiveMainTab(newValue);
            setActiveSubTab(0);
          }}
          sx={{ borderBottom: 1, borderColor: 'divider' }}
        >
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

        <Box sx={{ p: 3 }}>{renderLogs()}</Box>
      </Paper>
    </Box>
  );
};

export default DevTools;
