import React, { useEffect, useState } from 'react';
import {
  Box,
  Typography,
  Button,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Paper,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  TextField,
  Alert,
  IconButton,
  Snackbar,
  Chip,
  Backdrop,
  CircularProgress,
} from '@mui/material';
import { Add as AddIcon, Edit as EditIcon, Delete as DeleteIcon, CloudUpload as UploadIcon, Refresh as RefreshIcon, CheckCircle as CheckCircleIcon, Error as ErrorIcon } from '@mui/icons-material';
import api from '../../services/api';
import { useLanguage } from '../../contexts/LanguageContext';
import { useConnectionStatus } from '../../hooks/useConnectionStatus';
import { useTheme as useMuiTheme } from '@mui/material/styles';

interface VCenter {
  id: number;
  environment_name: string;
  hostname: string;
  port: number;
  iso_path: string | null;
  is_active: boolean;
}

const VCenterManagement: React.FC = () => {
  const { t } = useLanguage();
  const theme = useMuiTheme();
  const isDarkMode = theme.palette.mode === 'dark';
  const [vcenters, setVcenters] = useState<VCenter[]>([]);
  const { statuses, refresh: refreshConnectionStatus } = useConnectionStatus();
  const [open, setOpen] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [formData, setFormData] = useState({
    environment_name: '',
    hostname: '',
    port: 443,
    username: '',
    password: '',
    iso_path: '',
  });
  const [error, setError] = useState('');
  const [testingCredentials, setTestingCredentials] = useState(false);
  const [credentialsTestResult, setCredentialsTestResult] = useState<{ success: boolean; message: string } | null>(null);
  const [snackbar, setSnackbar] = useState({ open: false, message: '', severity: 'success' as 'success' | 'error' | 'info' | 'warning' });
  const [certStatuses, setCertStatuses] = useState<Record<number, boolean>>({});
  const [certFile, setCertFile] = useState<File | null>(null);
  const [uploadingCert, setUploadingCert] = useState(false);
  const [syncingVcenters, setSyncingVcenters] = useState<Record<number, boolean>>({});
  const [creatingVcenter, setCreatingVcenter] = useState(false);
  const [loading, setLoading] = useState(false); // Başlangıçta false - sayfa hemen görünsün
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);
  const [vcenterToDelete, setVcenterToDelete] = useState<number | null>(null);

  useEffect(() => {
    // Component mount olduğunda hemen yükle
    fetchVCenters();
  }, []);

  useEffect(() => {
    // Her vCenter için sertifika durumunu kontrol et
    const checkCertStatuses = async () => {
      const statuses: Record<number, boolean> = {};
      for (const vc of vcenters) {
        try {
          const res = await api.get(`/iam/certificates/vcenter/status?vcenter_id=${vc.id}`);
          statuses[vc.id] = res.data.exists;
        } catch (error) {
          statuses[vc.id] = false;
        }
      }
      setCertStatuses(statuses);
    };
    if (vcenters.length > 0) {
      checkCertStatuses();
    }
  }, [vcenters]);

  const fetchVCenters = async () => {
    setLoading(true);
    try {
      // Aktif olmayan vCenter'ları da dahil et (hata durumunda görülebilmeli)
      // Timeout ekle - 10 saniye içinde cevap gelmezse hata say
      const response = await Promise.race([
        api.get('/vcenters?include_inactive=true'),
        new Promise((_, reject) => 
          setTimeout(() => reject(new Error('Request timeout')), 10000)
        )
      ]) as any;
      
      // Başarılı response - her zaman state'i güncelle
      if (response && response.data && Array.isArray(response.data)) {
        setVcenters(response.data);
      } else {
        // Response formatı beklenmedik
        console.error('Unexpected response format:', response?.data);
        setVcenters([]);
        showSnackbar(t('vcenter.loadFailed'), 'error');
      }
    } catch (error: any) {
      console.error('vCenter fetch failed:', error);
      
      // CRITICAL: Backend artık exception fırlatmıyor, direkt DB'den çekiyor
      // Ama yine de network/timeout hataları olabilir
      // Bu durumda boş liste göster ama retry butonu ile tekrar dene
      setVcenters([]);
      const errorMsg = error.response?.data?.detail || error.message || t('vcenter.loadFailed');
      const isTimeout = error.message === 'Request timeout';
      const displayMsg = isTimeout 
        ? `${t('vcenter.loadFailed')}: Timeout - Backend yanıt vermiyor`
        : `${t('vcenter.loadFailed')}: ${errorMsg}`;
      showSnackbar(displayMsg, 'error');
      
      // Eğer 401/403 hatası varsa, authentication sorunu olabilir
      if (error.response?.status === 401 || error.response?.status === 403) {
        console.error('Authentication error - user may need to re-login');
      }
    } finally {
      // Her durumda loading'i kapat - sayfa görünsün
      setLoading(false);
    }
  };

  const handleSubmit = async () => {
    try {
      setError('');
      let newVcenterId = editingId;
      
      if (editingId) {
        // Update existing vCenter
        await api.put(`/vcenters/${editingId}`, formData);
        showSnackbar(t('vcenter.updated'), 'success');
        newVcenterId = editingId;
      } else {
        // Create new vCenter - bağlantı backend'de doğrulanır; başarısızsa diyalog AÇIK kalır
        // ve neden (port kapalı, şifre yanlış vb.) formda gösterilir, girilen veriler kaybolmaz.
        setCreatingVcenter(true);
        try {
          const response = await api.post('/vcenters', formData);
          setOpen(false);
          // Warning varsa göster (vCenter eklenmiş ama sync başarısız)
          if (response.data.warning) {
            showSnackbar(response.data.warning, 'warning');
          } else {
            showSnackbar(t('vcenter.added'), 'success');
          }
          // Yeni oluşturulan vCenter'ın ID'sini al
          newVcenterId = response.data.id;
        } catch (err: any) {
          const errorMsg = err.response?.data?.detail || t('vcenter.operationFailed');
          setError(errorMsg);
          showSnackbar(errorMsg, 'error');
          setCreatingVcenter(false);
          // Hata durumunda bile vCenter listesini refresh et (vCenter eklenmiş olabilir)
          // Backend'de vCenter commit edilmiş olabilir, bu yüzden her zaman refresh et
          try {
            await fetchVCenters();
            await refreshConnectionStatus();
          } catch (refreshErr) {
            // Refresh hatası kritik değil, sadece log
            console.error('Failed to refresh vCenter list after error:', refreshErr);
          }
          return;
        } finally {
          setCreatingVcenter(false);
        }
      }

      // Sertifika yükleme (varsa) - sadece başarılı durumda
      if (certFile && newVcenterId) {
        setUploadingCert(true);
        try {
          const certFormData = new FormData();
          certFormData.append('file', certFile);
          await api.post(`/iam/certificates/upload/vcenter?vcenter_id=${newVcenterId}`, certFormData, {
            headers: {
              'Content-Type': 'multipart/form-data',
            },
          });
          showSnackbar(t('settings.security.certificateUploadedSuccess'), 'success');
        } catch (err: any) {
          showSnackbar(
            err.response?.data?.detail || t('settings.security.certificateUploadFailed'),
            'error'
          );
        } finally {
          setUploadingCert(false);
        }
      }

      // Form'u temizle (sadece başarılı durumda)
      if (!editingId) {
        setEditingId(null);
        setCertFile(null);
        setFormData({
          environment_name: '',
          hostname: '',
          port: 443,
          username: '',
          password: '',
          iso_path: '',
        });
      } else {
        // Update durumunda dialog'u kapat
        setOpen(false);
        setEditingId(null);
        setCertFile(null);
        setFormData({
          environment_name: '',
          hostname: '',
          port: 443,
          username: '',
          password: '',
          iso_path: '',
        });
      }
      
      await fetchVCenters();
      // Connection status'ü refresh et (yeni vCenter için)
      await refreshConnectionStatus();
    } catch (err: any) {
      // Hata durumunda
      const errorMsg = err.response?.data?.detail || t('vcenter.operationFailed');
      setError(errorMsg);
      // Snackbar göster (create sırasında hata olsa bile)
      showSnackbar(errorMsg, 'error');
      setUploadingCert(false);
      setCreatingVcenter(false); // Güvenlik için - loading'i kapat
      
      // Hata durumunda bile vCenter listesini refresh et (vCenter eklenmiş olabilir)
      // Backend'de vCenter commit edilmiş olabilir, bu yüzden her zaman refresh et
      try {
        await fetchVCenters();
        await refreshConnectionStatus();
      } catch (refreshErr) {
        // Refresh hatası kritik değil, sadece log
        console.error('Failed to refresh vCenter list after error:', refreshErr);
      }
    }
  };

  const handleTestCredentials = async () => {
    setCredentialsTestResult(null);
    setTestingCredentials(true);
    try {
      const response = await api.post('/vcenters/test-credentials', {
        hostname: formData.hostname,
        port: formData.port,
        username: formData.username,
        password: formData.password || undefined,
        vcenter_id: editingId || undefined,
      });
      setCredentialsTestResult({ success: !!response.data?.success, message: response.data?.message || '' });
    } catch (err: any) {
      setCredentialsTestResult({
        success: false,
        message: err.response?.data?.detail || t('vcenter.operationFailed'),
      });
    } finally {
      setTestingCredentials(false);
    }
  };

  const canTestCredentials = editingId
    ? !!(formData.hostname.trim() && formData.username.trim())
    : !!(formData.hostname.trim() && formData.username.trim() && formData.password);

  const handleEdit = (vc: VCenter) => {
    setEditingId(vc.id);
    setFormData({
      environment_name: vc.environment_name,
      hostname: vc.hostname,
      port: vc.port,
      username: '', // Password is encrypted, so we don't pre-fill it
      password: '',
      iso_path: vc.iso_path || '',
    });
    setError('');
    setCredentialsTestResult(null);
    setOpen(true);
  };

  const handleDelete = (id: number) => {
    setVcenterToDelete(id);
    setDeleteDialogOpen(true);
  };

  const confirmDelete = async () => {
    if (!vcenterToDelete) return;
    
    try {
      await api.delete(`/vcenters/${vcenterToDelete}`);
      showSnackbar(t('vcenter.deleted'), 'success');
      setDeleteDialogOpen(false);
      setVcenterToDelete(null);
      fetchVCenters();
    } catch (err: any) {
      showSnackbar(err.response?.data?.detail || t('vcenter.deleteFailed'), 'error');
      setDeleteDialogOpen(false);
      setVcenterToDelete(null);
    }
  };

  const handleTestConnection = async (id: number) => {
    try {
      await api.post(`/vcenters/${id}/test-connection`);
      showSnackbar(t('vcenter.connectionSuccess'), 'success');
      // Cache'i hemen refresh et - backend cache'i güncelledi, frontend state'i de güncelle
      await refreshConnectionStatus();
    } catch (err: any) {
      const errorMsg = err.response?.data?.detail || t('common.error');
      showSnackbar(`${t('vcenter.connectionFailed')}: ${errorMsg}`, 'error');
    }
  };

  const handleSyncVCenter = async (vcenterId: number) => {
    setSyncingVcenters(prev => ({ ...prev, [vcenterId]: true }));
    try {
      const response = await api.post(`/vcenters/${vcenterId}/sync`);
      showSnackbar(
        response.data.message || `${response.data.vms_synced} ${t('vcenter.vmsSynced')}`,
        'success'
      );
      // Cache'i hemen refresh et - backend cache'i güncelledi, frontend state'i de güncelle
      await refreshConnectionStatus();
    } catch (err: any) {
      showSnackbar(err.response?.data?.detail || t('vcenter.syncFailed'), 'error');
    } finally {
      setSyncingVcenters(prev => ({ ...prev, [vcenterId]: false }));
    }
  };

  const showSnackbar = (message: string, severity: 'success' | 'error' | 'info' | 'warning') => {
    setSnackbar({ open: true, message, severity });
  };

  const handleCloseDialog = () => {
    setOpen(false);
    setEditingId(null);
    setError('');
    setCredentialsTestResult(null);
    setCertFile(null);
    setFormData({
      environment_name: '',
      hostname: '',
      port: 443,
      username: '',
      password: '',
      iso_path: '',
    });
  };

  return (
    <Box sx={{ position: 'relative' }}>
      <Backdrop
        open={creatingVcenter}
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
            {t('vcenter.creating')}
          </Typography>
          <Typography variant="body2" sx={{ textAlign: 'center', maxWidth: 400 }}>
            {t('vcenter.creatingMessage')}
          </Typography>
        </Box>
      </Backdrop>

      <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 2 }}>
        <Typography variant="h4">{t('vcenter.title')}</Typography>
        <Button
          variant="contained"
          startIcon={<AddIcon />}
          onClick={() => {
            setEditingId(null);
            setFormData({
              environment_name: '',
              hostname: '',
              port: 443,
              username: '',
              password: '',
              iso_path: '',
            });
            setError('');
            setCredentialsTestResult(null);
            setOpen(true);
          }}
        >
          {t('vcenter.addNew')}
        </Button>
      </Box>

      <TableContainer component={Paper}>
        <Table>
          <TableHead>
            <TableRow sx={{ backgroundColor: 'primary.main' }}>
              <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }} align="center">{t('vcenter.environment')}</TableCell>
              <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }} align="center">{t('vcenter.hostname')}</TableCell>
              <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }} align="center">{t('vcenter.port')}</TableCell>
              <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }} align="center">{t('vcenter.isoPath')}</TableCell>
              <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }} align="center">{t('vcenter.status')}</TableCell>
              <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }} align="center">{t('vcenter.useSSL')}</TableCell>
              <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }} align="center">{t('vcenter.actions')}</TableCell>
            </TableRow>
          </TableHead>
          {loading ? (
            <TableBody>
              <TableRow>
                <TableCell colSpan={7} align="center" sx={{ py: 4 }}>
                  <CircularProgress />
                </TableCell>
              </TableRow>
            </TableBody>
          ) : vcenters.length === 0 ? (
            <TableBody>
              <TableRow>
                <TableCell colSpan={7} align="center" sx={{ py: 4 }}>
                  <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 2 }}>
                    <Typography variant="body1" color="text.secondary">
                      {t('vcenter.noVcenters')}
                    </Typography>
                    <Button
                      variant="outlined"
                      onClick={() => fetchVCenters()}
                      startIcon={<RefreshIcon />}
                    >
                      {t('common.retry')}
                    </Button>
                  </Box>
                </TableCell>
              </TableRow>
            </TableBody>
          ) : (
            <TableBody>
              {vcenters.map((vc) => (
              <TableRow key={vc.id}>
                <TableCell align="center">{vc.environment_name}</TableCell>
                <TableCell align="center">{vc.hostname}</TableCell>
                <TableCell align="center">{vc.port}</TableCell>
                <TableCell align="center">{vc.iso_path || '-'}</TableCell>
                <TableCell align="center">
                  <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 1 }}>
                    {(() => {
                      const connectionStatus = statuses.find(s => s.vcenter_id === vc.id);
                      const isConnected = connectionStatus?.connected ?? false;
                      const statusText = connectionStatus?.status || (vc.is_active ? t('vcenter.active') : t('vcenter.inactive'));
                      
                      return (
                        <>
                          <Chip
                            icon={isConnected ? <CheckCircleIcon /> : <ErrorIcon />}
                            label={statusText}
                            color={isConnected ? 'success' : 'error'}
                            size="small"
                            title={connectionStatus?.error || ''}
                            sx={{
                              ...(isDarkMode && {
                                backgroundColor: isConnected ? '#2e7d32' : '#d32f2f',
                                color: '#ffffff',
                                fontWeight: 600,
                                '& .MuiChip-icon': {
                                  color: '#ffffff',
                                },
                              }),
                            }}
                          />
                          {!isConnected && (
                            <IconButton
                              size="small"
                              onClick={async () => {
                                await refreshConnectionStatus();
                              }}
                              title={t('dashboard.retryConnection')}
                            >
                              <RefreshIcon fontSize="small" />
                            </IconButton>
                          )}
                        </>
                      );
                    })()}
                  </Box>
                </TableCell>
                <TableCell align="center">
                  {certStatuses[vc.id] ? (
                    <Chip 
                      label={t('vcenter.certificateApproved')} 
                      color="success" 
                      size="small"
                      sx={{
                        ...(isDarkMode && {
                          backgroundColor: '#2e7d32',
                          color: '#ffffff',
                          fontWeight: 600,
                        }),
                      }}
                    />
                  ) : (
                    <Chip 
                      label={t('vcenter.certificateUnapproved')} 
                      color="warning" 
                      size="small"
                      sx={{
                        ...(isDarkMode && {
                          backgroundColor: '#ed6c02',
                          color: '#ffffff',
                          fontWeight: 600,
                        }),
                      }}
                    />
                  )}
                </TableCell>
                <TableCell align="center">
                  <IconButton
                    size="small"
                    onClick={() => handleSyncVCenter(vc.id)}
                    title={t('vcenter.syncTooltip')}
                    color="primary"
                    disabled={syncingVcenters[vc.id]}
                    sx={{ mr: 0.5 }}
                  >
                    <RefreshIcon />
                  </IconButton>
                  <Button
                    size="small"
                    variant="outlined"
                    onClick={() => handleTestConnection(vc.id)}
                    sx={{ mr: 1 }}
                  >
                    {t('vcenter.test')}
                  </Button>
                  <IconButton
                    size="small"
                    onClick={() => handleEdit(vc)}
                    title={t('vcenter.edit')}
                    color="primary"
                    sx={{ mr: 0.5 }}
                  >
                    <EditIcon />
                  </IconButton>
                  <IconButton
                    size="small"
                    onClick={() => handleDelete(vc.id)}
                    title={t('vcenter.delete')}
                    color="error"
                  >
                    <DeleteIcon />
                  </IconButton>
                </TableCell>
              </TableRow>
              ))}
            </TableBody>
          )}
        </Table>
      </TableContainer>

      {/* Delete Confirmation Dialog */}
      <Dialog
        open={deleteDialogOpen}
        onClose={() => {
          setDeleteDialogOpen(false);
          setVcenterToDelete(null);
        }}
      >
        <DialogTitle>
          {t('vcenter.deleteConfirm')}
        </DialogTitle>
        <DialogContent>
          <Typography>
            {t('vcenter.deleteConfirm')}
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button
            onClick={() => {
              setDeleteDialogOpen(false);
              setVcenterToDelete(null);
            }}
          >
            {t('common.cancel')}
          </Button>
          <Button
            onClick={confirmDelete}
            color="error"
            variant="contained"
          >
            {t('common.delete')}
          </Button>
        </DialogActions>
      </Dialog>

      <Dialog open={open} onClose={handleCloseDialog} maxWidth="sm" fullWidth>
        <DialogTitle>{editingId ? t('vcenter.editTitle') : t('vcenter.addTitle')}</DialogTitle>
        <DialogContent>
          {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
          {credentialsTestResult && (
            <Alert severity={credentialsTestResult.success ? 'success' : 'error'} sx={{ mb: 2 }}>
              {credentialsTestResult.message}
            </Alert>
          )}
          <Alert severity="info" sx={{ mb: 2 }}>
            {editingId 
              ? t('vcenter.passwordNote')
              : t('vcenter.testNote')
            }
          </Alert>
          <TextField
            fullWidth
            label={t('vcenter.environmentName')}
            margin="normal"
            required
            value={formData.environment_name}
            onChange={(e) => setFormData({ ...formData, environment_name: e.target.value })}
          />
          <TextField
            fullWidth
            label={t('vcenter.hostnameIp')}
            margin="normal"
            required
            value={formData.hostname}
            onChange={(e) => setFormData({ ...formData, hostname: e.target.value })}
          />
          <TextField
            fullWidth
            label={t('vcenter.port')}
            type="number"
            margin="normal"
            required
            value={formData.port}
            onChange={(e) => setFormData({ ...formData, port: parseInt(e.target.value) || 443 })}
          />
          <TextField
            fullWidth
            label={t('vcenter.username')}
            margin="normal"
            required
            value={formData.username}
            onChange={(e) => setFormData({ ...formData, username: e.target.value })}
          />
          <TextField
            fullWidth
            label={t('vcenter.password')}
            type="password"
            margin="normal"
            required={!editingId}
            helperText={editingId ? t('vcenter.passwordHelper') : ''}
            value={formData.password}
            onChange={(e) => setFormData({ ...formData, password: e.target.value })}
          />
          <TextField
            fullWidth
            label={t('vcenter.uploadIsoPath')}
            margin="normal"
            placeholder={t('vcenter.uploadIsoPathPlaceholder')}
            helperText={t('vcenter.uploadIsoPathHelper')}
            value={formData.iso_path}
            onChange={(e) => setFormData({ ...formData, iso_path: e.target.value })}
          />

          {/* CA Sertifikası Yükleme */}
          <Box sx={{ mt: 2, p: 2, bgcolor: 'info.light', borderRadius: 1 }}>
            <Typography variant="subtitle2" sx={{ mb: 1 }}>
              {t('settings.security.vcenterCertificates')} ({t('settings.security.optional')})
            </Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
              {t('settings.security.certificateInfo')}
            </Typography>
            <input
              accept=".pem,.crt,.cer"
              style={{ display: 'none' }}
              id={`vcenter-cert-upload-${editingId || 'new'}`}
              type="file"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) {
                  setCertFile(file);
                }
              }}
            />
            <label htmlFor={`vcenter-cert-upload-${editingId || 'new'}`}>
              <Button 
                variant="outlined" 
                component="span" 
                size="small" 
                startIcon={<UploadIcon />}
                disabled={uploadingCert}
              >
                {certFile 
                  ? certFile.name 
                  : (certStatuses[editingId || 0] 
                      ? t('settings.security.updateCertificate') 
                      : t('settings.security.uploadCertificate')
                    )
                }
              </Button>
            </label>
            {certFile && (
              <Alert severity="info" sx={{ mt: 1 }}>
                {certFile.name} ({(certFile.size / 1024).toFixed(2)} KB)
              </Alert>
            )}
            {editingId && certStatuses[editingId] && !certFile && (
              <Chip 
                label={t('settings.security.certificateUploaded')} 
                color="success" 
                size="small" 
                sx={{
                  ml: 1,
                  ...(isDarkMode && {
                    backgroundColor: '#2e7d32',
                    color: '#ffffff',
                    fontWeight: 600,
                  }),
                }}
              />
            )}
          </Box>
        </DialogContent>
        <DialogActions>
          <Button onClick={handleCloseDialog}>{t('common.cancel')}</Button>
          <Button
            onClick={handleTestCredentials}
            variant="outlined"
            disabled={testingCredentials || creatingVcenter || !canTestCredentials}
            startIcon={testingCredentials ? <CircularProgress size={16} /> : undefined}
            title={canTestCredentials ? undefined : (editingId ? t('vcenter.testNeedFieldsEdit') : t('vcenter.testNeedFields'))}
          >
            {testingCredentials ? t('vcenter.testingCredentials') : t('vcenter.testCredentials')}
          </Button>
          <Button onClick={handleSubmit} variant="contained" disabled={testingCredentials || creatingVcenter}>
            {editingId ? t('dashboard.update') : t('dashboard.add')}
          </Button>
        </DialogActions>
      </Dialog>

      <Snackbar
        open={snackbar.open}
        autoHideDuration={6000}
        onClose={() => setSnackbar({ ...snackbar, open: false })}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
      >
        <Alert onClose={() => setSnackbar({ ...snackbar, open: false })} severity={snackbar.severity} sx={{ width: '100%' }}>
          {snackbar.message}
        </Alert>
      </Snackbar>
    </Box>
  );
};

export default VCenterManagement;
