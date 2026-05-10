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
  Alert,
} from '@mui/material';
import { Cancel as CancelIcon, CheckCircle as CheckCircleIcon, Error as ErrorIcon } from '@mui/icons-material';
import api from '../services/api';
import { useLanguage } from '../contexts/LanguageContext';
import { useTheme } from '@mui/material/styles';
import type { SnapshotProgress } from '../contexts/SnapshotProgressContext';

interface SnapshotProgressDialogProps {
  open: boolean;
  onClose: () => void;
  snapshots: Map<string, { vmId: number; vmName: string; snapshotName: string; taskId: string }>;
  onSnapshotUpdate: (taskId: string, progress: SnapshotProgress) => void;
  onSnapshotRemove: (taskId: string) => void;
}

const SnapshotProgressDialog: React.FC<SnapshotProgressDialogProps> = ({
  open,
  onClose,
  snapshots,
  onSnapshotUpdate,
  onSnapshotRemove,
}) => {
  const { t } = useLanguage();
  const theme = useTheme();
  const [snapshotProgresses, setSnapshotProgresses] = useState<Map<string, SnapshotProgress>>(new Map());

  useEffect(() => {
    if (!open || snapshots.size === 0) return;

    const interval = setInterval(async () => {
      const newProgresses = new Map(snapshotProgresses);
      
      for (const [taskId, snapshotInfo] of snapshots.entries()) {
        try {
          const response = await api.get(`/vms/snapshot/status/${taskId}`);
          const progress: SnapshotProgress = response.data;
          newProgresses.set(taskId, progress);
          
          // Progress güncellemesini parent'a bildir
          onSnapshotUpdate(taskId, progress);
          
          // Tamamlanan / hata alan / iptal edilen snapshot'ları kaldır
          if (progress.status === 'completed' || progress.status === 'error' || progress.status === 'cancelled') {
            setTimeout(() => {
              onSnapshotRemove(taskId);
            }, 3000); // 3 saniye sonra kaldır
          }
        } catch (error) {
          console.error(`Snapshot progress kontrolü hatası (${taskId}):`, error);
        }
      }
      
      setSnapshotProgresses(newProgresses);
    }, 1000); // Her saniye kontrol et

    return () => clearInterval(interval);
  }, [open, snapshots, snapshotProgresses, onSnapshotUpdate, onSnapshotRemove]);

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
    <Dialog 
      open={open} 
      onClose={onClose} 
      maxWidth="md" 
      fullWidth
      PaperProps={{
        sx: {
          bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
        },
      }}
    >
      <DialogTitle>
        {t('vmList.snapshotProgressTitle')}
      </DialogTitle>
      <DialogContent>
        {snapshots.size === 0 ? (
          <Alert severity="info">{t('vmList.noActiveSnapshots')}</Alert>
        ) : (
          <List>
            {Array.from(snapshots.entries()).map(([taskId, snapshotInfo]) => {
              const progress = snapshotProgresses.get(taskId) || {
                status: 'starting' as const,
                progress: 0,
                message: t('vmList.snapshotStarting'),
              };

              return (
                <ListItem key={taskId}>
                  <Box sx={{ width: '100%' }}>
                    <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 1 }}>
                      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                        {getStatusIcon(progress.status)}
                        <Typography variant="body1" fontWeight="bold">
                          {snapshotInfo.vmName} - {snapshotInfo.snapshotName}
                        </Typography>
                      </Box>
                    </Box>
                    {(progress.status === 'starting' || progress.status === 'connecting' || progress.status === 'creating' || progress.status === 'running') && (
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
                        {progress.message || t('vmList.snapshotCompleted')}
                      </Alert>
                    )}
                    {progress.status === 'error' && (
                      <Alert severity="error" sx={{ mt: 1 }}>
                        {progress.message || t('vmList.snapshotError')}
                      </Alert>
                    )}
                    {progress.status === 'cancelled' && (
                      <Alert severity="info" sx={{ mt: 1 }}>
                        {progress.message || t('vmList.snapshotCancelled')}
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
        <Button onClick={onClose}>{t('common.close')}</Button>
      </DialogActions>
    </Dialog>
  );
};

export default SnapshotProgressDialog;



