import React, { useEffect, useState } from 'react';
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

function formatIsoSize(bytes: number | null | undefined): string {
  if (bytes == null || bytes <= 0) return '—';
  const mb = bytes / (1024 * 1024);
  if (mb >= 1024) return `${(mb / 1024).toFixed(2)} GB`;
  return `${mb.toFixed(2)} MB`;
}

function formatIsoModified(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString();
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
  const [isos, setIsos] = useState<ISOFile[]>([]);
  const [loading, setLoading] = useState(false);
  const [mounting, setMounting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [selectedPath, setSelectedPath] = useState<string | null>(null);

  useEffect(() => {
    if (open && vmId) {
      loadIsos();
    }
    if (!open) {
      setIsos([]);
      setError(null);
      setSuccess(null);
      setSelectedPath(null);
      setLoading(false);
      setMounting(false);
    }
  }, [open, vmId]);

  const loadIsos = async () => {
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
      setError(
        err?.response?.data?.detail ||
          'ISO listesi alınamadı. Lütfen vCenter ISO path ayarlarını kontrol edin.'
      );
    } finally {
      setLoading(false);
    }
  };

  const handleMount = async () => {
    if (!selectedPath) {
      setError('Lütfen listeden bir ISO seçin');
      return;
    }

    // VM açıksa kullanıcıya uyarı göster
    if (vmPowerState === 'poweredOn') {
      const confirmMount = window.confirm(
        'ISO mount işlemi VM power on durumda iken yavaş olabilir ve ya timeout hatası alabilir. ' +
        'Bu nedenle VM power off duruma getirilmesi önerilir.\n\n' +
        'Yine de devam etmek istiyor musunuz?'
      );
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
        timeout: 360000, // 6 dakika timeout (vCenter VM reconfig işlemleri uzun sürebilir)
      });
      setSuccess('ISO başarıyla mount edildi');
      if (onMountSuccess) {
        onMountSuccess();
      }
      // Başarılı mount sonrası dialog'u kapat
      setTimeout(() => {
        onClose();
      }, 1500);
    } catch (err: any) {
      console.error('ISO mount edilemedi:', err);
      const errorMessage = err?.response?.data?.detail || 'ISO mount edilemedi';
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
      // Aktif işlem varken pencereyi kapatma
      return;
    }
    onClose();
  };

  return (
    <Dialog open={open} onClose={handleClose} maxWidth="sm" fullWidth>
      <DialogTitle>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <ISOMountIcon />
          <Typography variant="h6">ISO Mount (vCenter) - {vmName}</Typography>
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
                <strong>Uyarı:</strong> ISO mount işlemi VM power on durumda iken yavaş olabilir ve ya timeout hatası alabilir. 
                Bu nedenle VM power off duruma getirilmesi önerilir.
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
                Tanımlı ISO path altında ISO dosyası bulunamadı. Lütfen vCenter üzerindeki ISO klasörünü kontrol edin.
              </Alert>
            )}
            {isos.length > 0 && (
              <>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
                  vCenter ISO path altında bulunan ISO dosyaları:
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
                        secondary={`Boyut: ${formatIsoSize(iso.size ?? null)} · Güncellenme: ${formatIsoModified(iso.modified ?? null)} · Tür: ${iso.file_type || 'ISO'}`}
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
          Kapat
        </Button>
        <Button
          onClick={handleMount}
          variant="contained"
          startIcon={<ISOMountIcon />}
          disabled={!selectedPath || mounting || isos.length === 0}
        >
          {mounting ? 'Mount ediliyor...' : 'Mount Et'}
        </Button>
      </DialogActions>
    </Dialog>
  );
};

export default ExistingISOMountDialog;


