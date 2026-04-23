import React, { useCallback, useEffect, useState } from 'react';
import {
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Button,
  Box,
  Typography,
  Alert,
  CircularProgress,
  List,
  ListItemButton,
  ListItemText,
} from '@mui/material';
import { InsertDriveFile as ISOMountIcon } from '@mui/icons-material';
import api from '../services/api';
import { useLanguage } from '../contexts/LanguageContext';

interface ExistingISOMountDialogProps {
  open: boolean;
  onClose: () => void;
  vmId: number;
  vmName: string;
  vmPowerState?: string;
  onMountSuccess?: () => void;
  onMountError?: (error: string) => void;
}

interface ISOFile {
  name: string;
  datastore_path: string;
  size?: number | null;
  modified?: string | null;
  file_type?: string | null;
}

const ExistingISOMountDialog: React.FC<ExistingISOMountDialogProps> = ({
  open,
  onClose,
  vmId,
  vmName,
  vmPowerState,
  onMountSuccess,
  onMountError,
}) => {
  const { t, language } = useLanguage();
  const [isos, setIsos] = useState<ISOFile[]>([]);
  const [loading, setLoading] = useState(false);
  const [mounting, setMounting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [selectedPath, setSelectedPath] = useState<string | null>(null);

  const emptyMeta = t('vmList.isoMetaEmpty');
  const dateLocale = language === 'en' ? 'en-US' : 'tr-TR';

  const formatIsoSize = useCallback(
    (bytes: number | null | undefined): string => {
      if (bytes == null || bytes <= 0) return emptyMeta;
      const mb = bytes / (1024 * 1024);
      if (mb >= 1024) return `${(mb / 1024).toFixed(2)} GB`;
      return `${mb.toFixed(2)} MB`;
    },
    [emptyMeta]
  );

  const formatIsoModified = useCallback(
    (iso: string | null | undefined): string => {
      if (!iso) return emptyMeta;
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return emptyMeta;
      return d.toLocaleString(dateLocale);
    },
    [emptyMeta, dateLocale]
  );

  const isoListSecondary = useCallback(
    (iso: ISOFile) =>
      `${t('vmList.isoMetaSize')}: ${formatIsoSize(iso.size ?? null)} · ${t('vmList.isoMetaModified')}: ${formatIsoModified(iso.modified ?? null)} · ${t('vmList.isoMetaType')}: ${iso.file_type || t('vmList.iso')}`,
    [t, formatIsoSize, formatIsoModified]
  );

  const loadIsos = useCallback(async () => {
    setLoading(true);
    setError(null);
    setSuccess(null);
    try {
      const response = await api.get(`/vms/${vmId}/available-isos`);
      setIsos(response.data || []);
      if (response.data && response.data.length > 0) {
        setSelectedPath(response.data[0].datastore_path);
      }
    } catch (err: any) {
      console.error('ISO listesi alınamadı:', err);
      setError(err?.response?.data?.detail || t('vmList.existingIsoListLoadFailed'));
    } finally {
      setLoading(false);
    }
  }, [vmId, t]);

  useEffect(() => {
    if (!open) {
      setIsos([]);
      setError(null);
      setSuccess(null);
      setSelectedPath(null);
      setLoading(false);
      setMounting(false);
      return;
    }
    if (vmId) {
      void loadIsos();
    }
  }, [open, vmId, loadIsos]);

  const handleMount = async () => {
    if (!selectedPath) {
      setError(t('vmList.existingIsoSelectIso'));
      return;
    }

    if (vmPowerState === 'poweredOn') {
      const confirmMount = window.confirm(t('vmList.existingIsoMountPowerOnConfirm'));
      if (!confirmMount) {
        return;
      }
    }

    setMounting(true);
    setError(null);
    setSuccess(null);

    try {
      await api.post('/vms/mount-iso', {
        vm_id: vmId,
        datastore_path: selectedPath,
      }, {
        timeout: 360000,
      });
      setSuccess(t('vmList.isoMounted'));
      if (onMountSuccess) {
        onMountSuccess();
      }
      setTimeout(() => {
        onClose();
      }, 1500);
    } catch (err: any) {
      console.error('ISO mount edilemedi:', err);
      const errorMessage = err?.response?.data?.detail || t('vmList.isoMountError');
      setError(errorMessage);
      if (onMountError) {
        onMountError(errorMessage);
      }
    } finally {
      setMounting(false);
    }
  };

  const handleClose = () => {
    if (mounting) {
      return;
    }
    onClose();
  };

  return (
    <Dialog open={open} onClose={handleClose} maxWidth="sm" fullWidth>
      <DialogTitle>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <ISOMountIcon />
          <Typography variant="h6">{t('vmList.existingIsoDialogTitle', { vmName })}</Typography>
        </Box>
      </DialogTitle>
      <DialogContent>
        {loading ? (
          <Box sx={{ display: 'flex', justifyContent: 'center', p: 3 }}>
            <CircularProgress />
          </Box>
        ) : (
          <Box sx={{ mt: 2 }}>
            {vmPowerState === 'poweredOn' && (
              <Alert severity="warning" sx={{ mb: 2 }}>
                <strong>{t('common.warning')}:</strong> {t('vmList.existingIsoMountWarning')}
              </Alert>
            )}
            {error && (
              <Alert severity="error" sx={{ mb: 2 }}>
                {error}
              </Alert>
            )}
            {success && (
              <Alert severity="success" sx={{ mb: 2 }}>
                {success}
              </Alert>
            )}
            {isos.length === 0 && !error && (
              <Alert severity="info">
                {t('vmList.existingIsoNoFiles')}
              </Alert>
            )}
            {isos.length > 0 && (
              <>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
                  {t('vmList.existingIsoListCaption')}
                </Typography>
                <List dense sx={{ maxHeight: 260, overflow: 'auto', border: '1px solid #eee', borderRadius: 1 }}>
                  {isos.map((iso) => (
                    <ListItemButton
                      key={iso.datastore_path}
                      selected={selectedPath === iso.datastore_path}
                      onClick={() => setSelectedPath(iso.datastore_path)}
                    >
                      <ListItemText
                        primary={iso.name}
                        secondary={isoListSecondary(iso)}
                        secondaryTypographyProps={{ variant: 'caption', color: 'text.secondary' }}
                      />
                    </ListItemButton>
                  ))}
                </List>
              </>
            )}
          </Box>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={handleClose} disabled={mounting}>
          {t('common.close')}
        </Button>
        <Button
          onClick={handleMount}
          variant="contained"
          startIcon={<ISOMountIcon />}
          disabled={!selectedPath || mounting || isos.length === 0}
        >
          {mounting ? t('vmList.existingIsoMounting') : t('vmList.existingIsoMountButton')}
        </Button>
      </DialogActions>
    </Dialog>
  );
};

export default ExistingISOMountDialog;
