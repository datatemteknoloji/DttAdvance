import React from 'react';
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
  IconButton,
  Alert,
} from '@mui/material';
import { Cancel as CancelIcon, CheckCircle as CheckCircleIcon, Error as ErrorIcon } from '@mui/icons-material';
import api from '../services/api';
import { useUploadProgress } from '../contexts/UploadProgressContext';

interface UploadProgressDialogProps {
  open: boolean;
  onClose: () => void;
}

const UploadProgressDialog: React.FC<UploadProgressDialogProps> = ({ open, onClose }) => {
  const { activeUploads, uploadProgresses } = useUploadProgress();

  const handleCancel = async (uploadId: string) => {
    try {
      await api.post(`/vms/upload-iso/${uploadId}/cancel`);
    } catch (error) {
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

  return (
    <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>ISO Upload Durumu</DialogTitle>
      <DialogContent>
        {activeUploads.size === 0 ? (
          <Alert severity="info">Aktif upload işlemi yok</Alert>
        ) : (
          <List>
            {Array.from(activeUploads.entries()).map(([uploadId, uploadInfo]) => {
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
