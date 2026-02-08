import React, { useEffect, useState } from 'react';
import {
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Button,
  Box,
  Typography,
  LinearProgress,
  List,
  ListItem,
  ListItemText,
  IconButton,
  Alert,
} from '@mui/material';
import { Cancel as CancelIcon, CheckCircle as CheckCircleIcon, Error as ErrorIcon } from '@mui/icons-material';
import api from '../services/api';

interface UploadProgress {
  status: 'uploading' | 'completed' | 'error' | 'cancelled';
  progress: number;
  message: string;
}

interface UploadProgressDialogProps {
  open: boolean;
  onClose: () => void;
  uploads: Map<string, { vmId: number; vmName: string; uploadId: string }>;
  onUploadUpdate: (uploadId: string, progress: UploadProgress) => void;
  onUploadRemove: (uploadId: string) => void;
}

const UploadProgressDialog: React.FC<UploadProgressDialogProps> = ({
  open,
  onClose,
  uploads,
  onUploadUpdate,
  onUploadRemove,
}) => {
  const [uploadProgresses, setUploadProgresses] = useState<Map<string, UploadProgress>>(new Map());

  useEffect(() => {
    if (!open || uploads.size === 0) return;

    const interval = setInterval(async () => {
      const newProgresses = new Map(uploadProgresses);
      
      for (const [uploadId, uploadInfo] of uploads.entries()) {
        try {
          const response = await api.get(`/vms/upload-iso/${uploadId}/progress`);
          const progress: UploadProgress = response.data;
          newProgresses.set(uploadId, progress);
          
          // Progress güncellemesini parent'a bildir
          onUploadUpdate(uploadId, progress);
          
          // Tamamlanan veya hata alan upload'ları kaldır
          if (progress.status === 'completed' || progress.status === 'error' || progress.status === 'cancelled') {
            setTimeout(() => {
              onUploadRemove(uploadId);
            }, 3000); // 3 saniye sonra kaldır
          }
        } catch (error) {
          console.error(`Upload progress kontrolü hatası (${uploadId}):`, error);
        }
      }
      
      setUploadProgresses(newProgresses);
    }, 1000); // Her saniye kontrol et

    return () => clearInterval(interval);
  }, [open, uploads, uploadProgresses, onUploadUpdate, onUploadRemove]);

  const handleCancel = async (uploadId: string) => {
    try {
      await api.post(`/vms/upload-iso/${uploadId}/cancel`);
      // Cancel işlemi başarılı, progress güncellemesi interval'de yapılacak
    } catch (error: any) {
      console.error('Upload iptal hatası:', error);
    }
  };

  const getStatusIcon = (status: string) => {
    switch (status) {
      case 'completed':
        return <CheckCircleIcon color="success" />;
      case 'error':
        return <ErrorIcon color="error" />;
      case 'cancelled':
        return <CancelIcon color="disabled" />;
      default:
        return null;
    }
  };

  const getStatusColor = (status: string) => {
    switch (status) {
      case 'completed':
        return 'success';
      case 'error':
        return 'error';
      case 'cancelled':
        return 'default';
      default:
        return 'primary';
    }
  };

  return (
    <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>ISO Upload Durumu</DialogTitle>
      <DialogContent>
        {uploads.size === 0 ? (
          <Alert severity="info">Aktif upload işlemi yok</Alert>
        ) : (
          <List>
            {Array.from(uploads.entries()).map(([uploadId, uploadInfo]) => {
              const progress = uploadProgresses.get(uploadId) || {
                status: 'uploading' as const,
                progress: 0,
                message: 'Başlatılıyor...',
              };

              return (
                <ListItem key={uploadId}>
                  <Box sx={{ width: '100%' }}>
                    <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 1 }}>
                      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                        {getStatusIcon(progress.status)}
                        <Typography variant="body1" fontWeight="bold">
                          {uploadInfo.vmName}
                        </Typography>
                      </Box>
                      {progress.status === 'uploading' && (
                        <IconButton
                          size="small"
                          color="error"
                          onClick={() => handleCancel(uploadId)}
                        >
                          <CancelIcon />
                        </IconButton>
                      )}
                    </Box>
                    {progress.status === 'uploading' && (
                      <>
                        <LinearProgress
                          variant="determinate"
                          value={progress.progress}
                          sx={{ mb: 1 }}
                        />
                        <Typography variant="body2" color="text.secondary">
                          {progress.progress}% - {progress.message}
                        </Typography>
                      </>
                    )}
                    {progress.status === 'completed' && (
                      <Alert severity="success" sx={{ mt: 1 }}>
                        {progress.message || 'Upload tamamlandı'}
                      </Alert>
                    )}
                    {progress.status === 'error' && (
                      <Alert severity="error" sx={{ mt: 1 }}>
                        {progress.message || 'Upload hatası'}
                      </Alert>
                    )}
                    {progress.status === 'cancelled' && (
                      <Alert severity="info" sx={{ mt: 1 }}>
                        Upload iptal edildi
                      </Alert>
                    )}
                  </Box>
                </ListItem>
              );
            })}
          </List>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Kapat</Button>
      </DialogActions>
    </Dialog>
  );
};

export default UploadProgressDialog;

