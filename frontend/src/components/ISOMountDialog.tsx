import React, { useState, useRef } from 'react';
import {
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Button,
  Box,
  Typography,
  Alert,
  LinearProgress,
} from '@mui/material';
import { InsertDriveFile as ISOMountIcon } from '@mui/icons-material';
import api from '../services/api';

interface ISOMountDialogProps {
  open: boolean;
  onClose: () => void;
  vmId: number;
  vmName: string;
}

const ISOMountDialog: React.FC<ISOMountDialogProps> = ({
  open,
  onClose,
  vmId,
  vmName,
}) => {
  const [isoFile, setIsoFile] = useState<File | null>(null);
  const [isoMountLoading, setIsoMountLoading] = useState(false);
  const [isoMountError, setIsoMountError] = useState<string | null>(null);
  const [isoMountSuccess, setIsoMountSuccess] = useState<string | null>(null);
  const [isoMountProgress, setIsoMountProgress] = useState<{
    percentage: number;
    uploadedMB: number;
    totalMB: number;
  } | null>(null);
  const isoMountCancelTokenRef = useRef<AbortController | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const handleISOMount = async () => {
    if (!isoFile) {
      setIsoMountError('Lütfen bir ISO dosyası seçin');
      return;
    }

    setIsoMountLoading(true);
    setIsoMountError(null);
    setIsoMountSuccess(null);

    const cancelToken = new AbortController();
    isoMountCancelTokenRef.current = cancelToken;

    try {
      const formData = new FormData();
      formData.append('iso_file', isoFile);
      formData.append('mount_point', '/mnt/cdrom');

      // API base URL'ini al
      const apiBaseUrl = api.defaults.baseURL || '';

      // XMLHttpRequest ile progress tracking
      const xhr = new XMLHttpRequest();

      // Progress event handler
      xhr.upload.addEventListener('progress', (e) => {
        if (e.lengthComputable) {
          const percentage = Math.round((e.loaded / e.total) * 100);
          const uploadedMB = e.loaded / (1024 * 1024);
          const totalMB = e.total / (1024 * 1024);

          setIsoMountProgress({
            percentage,
            uploadedMB,
            totalMB,
          });
        }
      });

      // Load event handler
      xhr.addEventListener('load', () => {
        if (xhr.status === 200) {
          try {
            const response = JSON.parse(xhr.responseText);
            setIsoMountSuccess(`ISO başarıyla mount edildi: ${response.mount_point || '/mnt/cdrom'}`);
            setIsoMountLoading(false);
            setIsoMountProgress(null);
            isoMountCancelTokenRef.current = null;
            // Başarılı olduğunda dosya seçimini sıfırla
            setIsoFile(null);
            if (fileInputRef.current) {
              fileInputRef.current.value = '';
            }
          } catch (e) {
            setIsoMountError('Yanıt parse edilemedi');
            setIsoMountLoading(false);
            setIsoMountProgress(null);
            isoMountCancelTokenRef.current = null;
          }
        } else {
          try {
            const errorResponse = JSON.parse(xhr.responseText);
            setIsoMountError(errorResponse.detail || `HTTP ${xhr.status}: ${xhr.statusText}`);
          } catch (e) {
            setIsoMountError(`HTTP ${xhr.status}: ${xhr.statusText}`);
          }
          setIsoMountLoading(false);
          setIsoMountProgress(null);
          isoMountCancelTokenRef.current = null;
        }
      });

      // Error event handler
      xhr.addEventListener('error', () => {
        if (!cancelToken.signal.aborted) {
          setIsoMountError('Network hatası oluştu');
          setIsoMountLoading(false);
          setIsoMountProgress(null);
          isoMountCancelTokenRef.current = null;
        }
      });

      // Abort event handler
      xhr.addEventListener('abort', () => {
        setIsoMountError('ISO mount işlemi iptal edildi');
        setIsoMountLoading(false);
        setIsoMountProgress(null);
        isoMountCancelTokenRef.current = null;
      });

      // Request'i başlat
      xhr.open('POST', `${apiBaseUrl}/vms/${vmId}/mount-iso-direct`);
      
      // Authorization header'ını ekle
      const token = localStorage.getItem('token');
      if (token) {
        xhr.setRequestHeader('Authorization', `Bearer ${token}`);
      }

      // Abort signal'ı dinle
      cancelToken.signal.addEventListener('abort', () => {
        xhr.abort();
        // Backend'e iptal isteği gönder
        api.delete(`/vms/${vmId}/mount-iso-direct-cancel`).catch(() => {
          // İptal isteği başarısız olsa bile devam et
        });
      });

      xhr.send(formData);
    } catch (error: any) {
      if (!cancelToken.signal.aborted) {
        const errorMessage = error.response?.data?.detail || error.message || 'ISO mount edilemedi';
        setIsoMountError(errorMessage);
        setIsoMountLoading(false);
        setIsoMountProgress(null);
        isoMountCancelTokenRef.current = null;
      }
    }
  };

  const handleISOMountCancel = () => {
    if (isoMountCancelTokenRef.current) {
      isoMountCancelTokenRef.current.abort();
      setIsoMountLoading(false);
      setIsoMountError('ISO mount işlemi iptal edildi');
      setIsoMountProgress(null);
      isoMountCancelTokenRef.current = null;
    }
  };

  const handleClose = () => {
    if (isoMountLoading) {
      handleISOMountCancel();
    }
    setIsoFile(null);
    setIsoMountError(null);
    setIsoMountSuccess(null);
    setIsoMountProgress(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
    onClose();
  };

  return (
    <Dialog open={open} onClose={handleClose} maxWidth="sm" fullWidth>
      <DialogTitle>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <ISOMountIcon />
          <Typography variant="h6">SCP ISO - {vmName}</Typography>
        </Box>
      </DialogTitle>
      <DialogContent>
        <Box sx={{ mt: 2 }}>
          <input
            accept=".iso,.img"
            style={{ display: 'none' }}
            id="iso-file-input"
            type="file"
            ref={fileInputRef}
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) {
                setIsoFile(file);
                setIsoMountError(null);
                setIsoMountSuccess(null);
              }
            }}
            disabled={isoMountLoading}
          />
          <label htmlFor="iso-file-input">
            <Button
              variant="outlined"
              component="span"
              disabled={isoMountLoading}
              startIcon={<ISOMountIcon />}
              fullWidth
              sx={{ mb: 2 }}
            >
              ISO Dosyası Seç
            </Button>
          </label>

          {isoFile && (
            <Box sx={{ mb: 2 }}>
              <Typography variant="body2" color="text.secondary">
                Seçilen dosya: {isoFile.name}
              </Typography>
              <Typography variant="body2" color="text.secondary">
                Boyut: {(isoFile.size / (1024 * 1024)).toFixed(2)} MB
              </Typography>
            </Box>
          )}

          {isoMountLoading && isoMountProgress && (
            <Box sx={{ mb: 2 }}>
              <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 1 }}>
                <Typography variant="body2" color="text.secondary">
                  İlerleme: {isoMountProgress.percentage}%
                </Typography>
                <Typography variant="body2" color="text.secondary">
                  {isoMountProgress.uploadedMB.toFixed(2)} / {isoMountProgress.totalMB.toFixed(2)} MB
                </Typography>
              </Box>
              <LinearProgress
                variant="determinate"
                value={isoMountProgress.percentage}
                sx={{ height: 8, borderRadius: 1 }}
              />
            </Box>
          )}

          {isoMountError && (
            <Alert severity="error" sx={{ mb: 2 }}>
              {isoMountError}
            </Alert>
          )}

          {isoMountSuccess && (
            <Alert severity="success" sx={{ mb: 2 }}>
              {isoMountSuccess}
            </Alert>
          )}
        </Box>
      </DialogContent>
      <DialogActions>
        {isoMountLoading && (
          <Button onClick={handleISOMountCancel} color="error">
            İptal
          </Button>
        )}
        <Button onClick={handleClose} disabled={isoMountLoading}>
          {isoMountSuccess ? 'Kapat' : 'İptal'}
        </Button>
        <Button
          onClick={handleISOMount}
          disabled={!isoFile || isoMountLoading}
          variant="contained"
          startIcon={<ISOMountIcon />}
        >
          {isoMountLoading ? 'Yükleniyor...' : 'Mount Et'}
        </Button>
      </DialogActions>
    </Dialog>
  );
};

export default ISOMountDialog;

