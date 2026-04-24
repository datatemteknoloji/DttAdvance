import React, { useState, useEffect } from 'react';
import {
  Box,
  Typography,
  Paper,
  Button,
  Alert,
  CircularProgress,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Chip,
  IconButton,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  TextField,
  Switch,
  FormControlLabel,
  Tooltip,
  useTheme,
} from '@mui/material';
import {
  Info as InfoIcon,
  Refresh as RefreshIcon,
  VpnKey as KeyIcon,
  Autorenew as RotateIcon,
} from '@mui/icons-material';
import api from '../../services/api';
import { useLanguage } from '../../contexts/LanguageContext';
import { useAuth } from '../../services/auth';
import { isDeveloper } from '../../utils/userUtils';

interface EncryptionKey {
  id: number;
  key_id: string;
  key_version: number;
  is_active: boolean;
  is_deprecated: boolean;
  created_at: string;
  deprecated_at: string | null;
  created_by: number | null;
  description: string | null;
  usage_count: number;
  last_used_at: string | null;
}

interface RotationStatus {
  rotation_enabled: boolean;
  rotation_interval_days: number;
  has_active_key: boolean;
  should_rotate: boolean;
  key_age_days?: number;
  days_until_rotation?: number;
}

const KeyManagement: React.FC = () => {
  const { t, language } = useLanguage();
  const { user } = useAuth();
  const theme = useTheme();
  const isRoot = isDeveloper(user);
  
  const [keys, setKeys] = useState<EncryptionKey[]>([]);
  const [rotationStatus, setRotationStatus] = useState<RotationStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [infoDialogOpen, setInfoDialogOpen] = useState(false);
  
  // Create/Rotate dialog
  const [keyDialogOpen, setKeyDialogOpen] = useState(false);
  const [keyDescription, setKeyDescription] = useState('');
  const [processing, setProcessing] = useState(false);
  
  // Rotation settings
  const [rotationInterval, setRotationInterval] = useState(90);
  const [rotationEnabled, setRotationEnabled] = useState(false);
  const [updatingRotation, setUpdatingRotation] = useState(false);

  const loadKeys = async () => {
    try {
      setError(null);
      const response = await api.get('/settings/encryption-keys');
      setKeys(response.data || []);
    } catch (err: any) {
      console.error('Failed to load keys:', err);
      setError(t('keyManagement.loadKeysError'));
    } finally {
      setLoading(false);
    }
  };

  const loadRotationStatus = async () => {
    try {
      const response = await api.get('/settings/encryption-keys/rotation-status');
      setRotationStatus(response.data);
      if (response.data) {
        setRotationEnabled(response.data.rotation_enabled || false);
        setRotationInterval(response.data.rotation_interval_days || 90);
      }
    } catch (err: any) {
      console.error('Failed to load rotation status:', err);
      setError(t('keyManagement.loadStatusError'));
    }
  };

  useEffect(() => {
    loadKeys();
    loadRotationStatus();
  }, []);

  const handleCreateOrRotateKey = async () => {
    try {
      setProcessing(true);
      // Aktif key varsa rotate, yoksa create
      const endpoint = activeKey ? '/settings/encryption-keys/rotate' : '/settings/encryption-keys';
      await api.post(endpoint, {
        description: keyDescription || (activeKey ? 'Key rotation' : undefined),
      });
      setKeyDialogOpen(false);
      setKeyDescription('');
      await loadKeys();
      await loadRotationStatus();
      // Show success notification (you can add snackbar here)
    } catch (err: any) {
      console.error('Failed to create/rotate key:', err);
      setError(activeKey ? t('keyManagement.rotateKeyError') : t('keyManagement.createKeyError'));
    } finally {
      setProcessing(false);
    }
  };

  const handleToggleRotation = async (enabled: boolean) => {
    try {
      setUpdatingRotation(true);
      await api.put('/settings/encryption-keys/rotation-toggle', { enabled });
      setRotationEnabled(enabled);
      await loadRotationStatus();
      // Show success notification
    } catch (err: any) {
      console.error('Failed to toggle rotation:', err);
      setError(t('keyManagement.rotationToggleError'));
    } finally {
      setUpdatingRotation(false);
    }
  };

  const handleUpdateRotationInterval = async () => {
    try {
      setUpdatingRotation(true);
      setError(null);
      
      // Validate interval
      if (rotationInterval < 1) {
        setError(t('keyManagement.rotationIntervalError') + ': ' + (language === 'tr' ? 'Aralık en az 1 gün olmalıdır' : 'Interval must be at least 1 day'));
        return;
      }
      
      const response = await api.put('/settings/encryption-keys/rotation-interval', {
        interval_days: rotationInterval,
      });
      
      await loadRotationStatus();
      
      // Show success notification (you can add snackbar here)
      console.log('Rotation interval updated successfully:', response.data);
    } catch (err: any) {
      console.error('Failed to update rotation interval:', err);
      const errorMessage = err.response?.data?.detail || err.message || t('keyManagement.rotationIntervalError');
      setError(errorMessage);
    } finally {
      setUpdatingRotation(false);
    }
  };

  const getStatusChip = (key: EncryptionKey) => {
    if (key.is_active && !key.is_deprecated) {
      return (
        <Chip
          label={t('keyManagement.statusActive')}
          color="success"
          size="small"
          sx={{
            bgcolor: theme.palette.mode === 'dark' ? theme.palette.success.dark : theme.palette.success.light,
            color: theme.palette.mode === 'dark' ? theme.palette.success.contrastText : theme.palette.success.contrastText,
          }}
        />
      );
    } else if (key.is_deprecated) {
      return (
        <Chip
          label={t('keyManagement.statusDeprecated')}
          color="warning"
          size="small"
          sx={{
            bgcolor: theme.palette.mode === 'dark' ? theme.palette.warning.dark : theme.palette.warning.light,
            color: theme.palette.mode === 'dark' ? theme.palette.warning.contrastText : theme.palette.warning.contrastText,
          }}
        />
      );
    } else {
      return (
        <Chip
          label={t('keyManagement.statusInactive')}
          color="default"
          size="small"
          sx={{
            bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300],
            color: theme.palette.mode === 'dark' ? theme.palette.grey[100] : theme.palette.grey[800],
          }}
        />
      );
    }
  };

  const formatDate = (dateString: string | null) => {
    if (!dateString) return '-';
    try {
      return new Date(dateString).toLocaleString();
    } catch {
      return dateString;
    }
  };

  const activeKey = keys.find(k => k.is_active && !k.is_deprecated);

  return (
    <Box>
      {/* Header with Info Button */}
      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 3 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <Typography variant="h5" component="h2">
            {t('keyManagement.title')}
          </Typography>
          <Tooltip title={t('keyManagement.description')}>
            <IconButton
              size="small"
              onClick={() => setInfoDialogOpen(true)}
              sx={{
                color: theme.palette.mode === 'dark' ? theme.palette.info.light : theme.palette.info.main,
              }}
            >
              <InfoIcon />
            </IconButton>
          </Tooltip>
        </Box>
        {isRoot && (
          <Box sx={{ display: 'flex', gap: 1 }}>
            <Tooltip
              title={t('keyManagement.createOrRotateKeyTooltip')}
              arrow
              enterDelay={300}
              leaveDelay={200}
            >
              <span>
                <Button
                  variant="outlined"
                  startIcon={activeKey ? <RotateIcon /> : <KeyIcon />}
                  onClick={() => setKeyDialogOpen(true)}
                  sx={{
                    borderColor: theme.palette.mode === 'dark' ? theme.palette.primary.light : theme.palette.primary.main,
                    color: theme.palette.mode === 'dark' ? theme.palette.primary.light : theme.palette.primary.main,
                  }}
                >
                  {activeKey ? t('keyManagement.rotateKey') : t('keyManagement.createKey')}
                </Button>
              </span>
            </Tooltip>
            <Button
              variant="outlined"
              startIcon={<RefreshIcon />}
              onClick={() => {
                setLoading(true);
                loadKeys();
                loadRotationStatus();
              }}
              sx={{
                borderColor: theme.palette.mode === 'dark' ? theme.palette.grey[400] : theme.palette.grey[600],
                color: theme.palette.mode === 'dark' ? theme.palette.grey[300] : theme.palette.grey[700],
              }}
            >
              {t('common.refresh')}
            </Button>
          </Box>
        )}
      </Box>

      {!isRoot && (
        <Alert severity="info" sx={{ mb: 3 }}>
          {t('keyManagement.readonlyWarning')}
        </Alert>
      )}

      {error && (
        <Alert severity="error" sx={{ mb: 3 }} onClose={() => setError(null)}>
          {error}
        </Alert>
      )}

      {/* Rotation Status Card */}
      {rotationStatus && (
        <Paper
          sx={{
            p: 3,
            mb: 3,
            bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.grey[50],
            border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}`,
          }}
        >
          <Typography variant="h6" gutterBottom>
            {t('keyManagement.rotationStatus')}
          </Typography>
          <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 2, mt: 2 }}>
            <Box>
              <Typography variant="body2" color="text.secondary">
                {t('keyManagement.hasActiveKey')}
              </Typography>
              <Typography variant="body1" fontWeight="medium">
                {rotationStatus.has_active_key ? (language === 'tr' ? 'Evet' : 'Yes') : (language === 'tr' ? 'Hayır' : 'No')}
              </Typography>
            </Box>
            {rotationStatus.key_age_days !== undefined && (
              <Box>
                <Typography variant="body2" color="text.secondary">
                  {t('keyManagement.keyAgeDays')}
                </Typography>
                <Typography variant="body1" fontWeight="medium">
                  {rotationStatus.key_age_days} {language === 'tr' ? 'gün' : 'days'}
                </Typography>
              </Box>
            )}
            {rotationStatus.days_until_rotation !== undefined && (
              <Box>
                <Typography variant="body2" color="text.secondary">
                  {t('keyManagement.daysUntilRotation')}
                </Typography>
                <Typography variant="body1" fontWeight="medium">
                  {rotationStatus.days_until_rotation} {language === 'tr' ? 'gün' : 'days'}
                </Typography>
              </Box>
            )}
          </Box>

          {isRoot && (
            <Box sx={{ mt: 3 }}>
              <Typography variant="subtitle2" gutterBottom>
                {t('keyManagement.rotationSettings')}
              </Typography>
              <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 2 }}>
                <FormControlLabel
                  control={
                    <Switch
                      checked={rotationEnabled}
                      onChange={(e) => handleToggleRotation(e.target.checked)}
                      disabled={updatingRotation}
                    />
                  }
                  label={rotationEnabled ? t('keyManagement.rotationEnabled') : t('keyManagement.rotationDisabled')}
                />
                <Box sx={{ display: 'flex', gap: 2, alignItems: 'center' }}>
                  <TextField
                    label={t('keyManagement.rotationInterval')}
                    type="number"
                    value={rotationInterval}
                    onChange={(e) => setRotationInterval(parseInt(e.target.value) || 90)}
                    helperText={t('keyManagement.rotationIntervalHelper')}
                    disabled={updatingRotation || !isRoot}
                    size="small"
                    sx={{ width: 200 }}
                  />
                  <Button
                    variant="contained"
                    onClick={handleUpdateRotationInterval}
                    disabled={updatingRotation || !isRoot}
                    size="small"
                  >
                    {t('common.save')}
                  </Button>
                </Box>
              </Box>
            </Box>
          )}
        </Paper>
      )}

      {/* Active Key Card */}
      {activeKey && (
        <Paper
          sx={{
            p: 3,
            mb: 3,
            bgcolor: theme.palette.mode === 'dark' ? theme.palette.success.dark : theme.palette.success.light,
            border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.success.main : theme.palette.success.main}`,
          }}
        >
          <Typography variant="h6" gutterBottom>
            {t('keyManagement.activeKey')}
          </Typography>
          <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 2, mt: 2 }}>
            <Box>
              <Typography variant="body2" color="text.secondary">
                {t('keyManagement.keyId')}
              </Typography>
              <Typography variant="body1" fontWeight="medium" sx={{ fontFamily: 'monospace' }}>
                {activeKey.key_id}
              </Typography>
            </Box>
            <Box>
              <Typography variant="body2" color="text.secondary">
                {t('keyManagement.keyVersion')}
              </Typography>
              <Typography variant="body1" fontWeight="medium">
                {activeKey.key_version}
              </Typography>
            </Box>
            <Box>
              <Typography variant="body2" color="text.secondary">
                {t('keyManagement.usageCount')}
              </Typography>
              <Typography variant="body1" fontWeight="medium">
                {activeKey.usage_count}
              </Typography>
            </Box>
            <Box>
              <Typography variant="body2" color="text.secondary">
                {t('keyManagement.createdAt')}
              </Typography>
              <Typography variant="body1" fontWeight="medium">
                {formatDate(activeKey.created_at)}
              </Typography>
            </Box>
          </Box>
        </Paper>
      )}

      {/* Keys List */}
      <Paper
        sx={{
          bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
          border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}`,
        }}
      >
        <Box sx={{ p: 2, borderBottom: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}` }}>
          <Typography variant="h6">
            {t('keyManagement.keysList')}
          </Typography>
        </Box>
        {loading ? (
          <Box sx={{ display: 'flex', justifyContent: 'center', p: 4 }}>
            <CircularProgress />
          </Box>
        ) : keys.length === 0 ? (
          <Box sx={{ p: 4, textAlign: 'center' }}>
            <Typography color="text.secondary">
              {t('keyManagement.noKeys')}
            </Typography>
          </Box>
        ) : (
          <TableContainer>
            <Table>
              <TableHead>
                <TableRow>
                  <TableCell>{t('keyManagement.keyId')}</TableCell>
                  <TableCell>{t('keyManagement.keyVersion')}</TableCell>
                  <TableCell>{t('keyManagement.status')}</TableCell>
                  <TableCell>{t('keyManagement.createdAt')}</TableCell>
                  <TableCell>{t('keyManagement.deprecatedAt')}</TableCell>
                  <TableCell>{t('keyManagement.usageCount')}</TableCell>
                  <TableCell>{t('keyManagement.lastUsedAt')}</TableCell>
                  <TableCell>{t('keyManagement.columnDescription')}</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {keys.map((key) => (
                  <TableRow key={key.id}>
                    <TableCell sx={{ fontFamily: 'monospace', fontSize: '0.875rem' }}>
                      {key.key_id}
                    </TableCell>
                    <TableCell>{key.key_version}</TableCell>
                    <TableCell>{getStatusChip(key)}</TableCell>
                    <TableCell>{formatDate(key.created_at)}</TableCell>
                    <TableCell>{formatDate(key.deprecated_at)}</TableCell>
                    <TableCell>{key.usage_count}</TableCell>
                    <TableCell>{formatDate(key.last_used_at)}</TableCell>
                    <TableCell>{key.description || '-'}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </Paper>

      {/* Info Dialog */}
      <Dialog open={infoDialogOpen} onClose={() => setInfoDialogOpen(false)} maxWidth="md" fullWidth>
        <DialogTitle>{t('keyManagement.whatIsThis')}</DialogTitle>
        <DialogContent>
          <Typography variant="body1" paragraph>
            {t('keyManagement.whatIsThisContent')}
          </Typography>
          <Typography variant="h6" sx={{ mt: 2, mb: 1 }}>
            {t('keyManagement.howItWorks')}
          </Typography>
          <Typography variant="body1">
            {t('keyManagement.howItWorksContent')}
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setInfoDialogOpen(false)}>{t('common.close')}</Button>
        </DialogActions>
      </Dialog>

      {/* Create/Rotate Key Dialog */}
      <Dialog open={keyDialogOpen} onClose={() => setKeyDialogOpen(false)} maxWidth="sm" fullWidth>
        <DialogTitle>{t('keyManagement.createOrRotateKeyDialogTitle')}</DialogTitle>
        <DialogContent>
          <Typography variant="body2" color="text.secondary" paragraph>
            {t('keyManagement.createOrRotateKeyDescription')}
          </Typography>
          <TextField
            fullWidth
            label={t('keyManagement.keyDescription')}
            helperText={t('keyManagement.keyDescriptionHelper')}
            value={keyDescription}
            onChange={(e) => setKeyDescription(e.target.value)}
            margin="normal"
          />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => {
            setKeyDialogOpen(false);
            setKeyDescription('');
          }}>
            {t('keyManagement.cancel')}
          </Button>
          <Button onClick={handleCreateOrRotateKey} variant="contained" disabled={processing}>
            {processing ? <CircularProgress size={20} /> : t('keyManagement.save')}
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
};

export default KeyManagement;

