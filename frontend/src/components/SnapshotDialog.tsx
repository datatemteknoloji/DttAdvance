import React, { useState } from 'react';
import {
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Button,
  TextField,
  Checkbox,
  FormControlLabel,
  Box,
  Typography,
} from '@mui/material';
import { useLanguage } from '../contexts/LanguageContext';
import { useTheme } from '@mui/material/styles';

interface SnapshotDialogProps {
  open: boolean;
  onClose: () => void;
  onConfirm: (snapshotName: string, includeMemory: boolean) => void;
  vmName?: string;
}

const SnapshotDialog: React.FC<SnapshotDialogProps> = ({
  open,
  onClose,
  onConfirm,
  vmName,
}) => {
  const { t } = useLanguage();
  const theme = useTheme();
  const [snapshotName, setSnapshotName] = useState('');
  const [includeMemory, setIncludeMemory] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleClose = () => {
    setSnapshotName('');
    setIncludeMemory(false);
    setError(null);
    onClose();
  };

  const handleConfirm = () => {
    if (!snapshotName.trim()) {
      setError(t('vmList.snapshotNameRequired'));
      return;
    }
    onConfirm(snapshotName.trim(), includeMemory);
    handleClose();
  };

  return (
    <Dialog 
      open={open} 
      onClose={handleClose} 
      maxWidth="sm" 
      fullWidth
      PaperProps={{
        sx: {
          bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
        },
      }}
    >
      <DialogTitle>
        <Typography variant="h6">
          {t('vmList.snapshotDialogTitle')}
          {vmName && ` - ${vmName}`}
        </Typography>
      </DialogTitle>
      <DialogContent>
        <Box sx={{ mt: 2 }}>
          <TextField
            fullWidth
            label={t('vmList.snapshotName')}
            value={snapshotName}
            onChange={(e) => {
              setSnapshotName(e.target.value);
              setError(null);
            }}
            error={!!error}
            helperText={error}
            required
            autoFocus
            sx={{
              mb: 2,
              '& .MuiOutlinedInput-root': {
                bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[900] : theme.palette.background.paper,
              },
            }}
          />
          <FormControlLabel
            control={
              <Checkbox
                checked={includeMemory}
                onChange={(e) => setIncludeMemory(e.target.checked)}
                sx={{
                  color: theme.palette.mode === 'dark' ? theme.palette.grey[300] : theme.palette.text.primary,
                  '&.Mui-checked': {
                    color: theme.palette.primary.main,
                  },
                }}
              />
            }
            label={t('vmList.includeMemory')}
            sx={{
              color: theme.palette.mode === 'dark' ? theme.palette.grey[300] : theme.palette.text.primary,
            }}
          />
        </Box>
      </DialogContent>
      <DialogActions>
        <Button onClick={handleClose}>
          {t('common.cancel')}
        </Button>
        <Button
          onClick={handleConfirm}
          variant="contained"
          disabled={!snapshotName.trim()}
        >
          {t('common.confirm')}
        </Button>
      </DialogActions>
    </Dialog>
  );
};

export default SnapshotDialog;

