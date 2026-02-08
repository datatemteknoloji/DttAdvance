import React, { useState, useRef } from 'react';
import {
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Button,
  TextField,
  Alert,
  CircularProgress,
  Box,
  Typography,
  Paper,
} from '@mui/material';
import api from '../../services/api';
import { useLanguage } from '../../contexts/LanguageContext';

interface LicenseUploadDialogProps {
  open: boolean;
  onClose: () => void;
  onSuccess: () => void;
}

const LicenseUploadDialog: React.FC<LicenseUploadDialogProps> = ({
  open,
  onClose,
  onSuccess,
}) => {
  const { t } = useLanguage();
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const handleFileSelect = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const selectedFile = event.target.files?.[0];
    if (!selectedFile) return;

    if (!selectedFile.name.endsWith('.json')) {
      setError(t('license.invalidFileType'));
      return;
    }

    setFile(selectedFile);
    setError(null);
    setSuccess(false);

    // Preview file content
    try {
      const text = await selectedFile.text();
      const json = JSON.parse(text);
      setPreview(json);
    } catch (err) {
      setError(t('license.invalidJsonFormat'));
      setPreview(null);
    }
  };

  const handleUpload = async () => {
    if (!file) {
      setError(t('license.noFileSelected'));
      return;
    }

    setLoading(true);
    setError(null);

    try {
      const formData = new FormData();
      formData.append('file', file);

      await api.post('/license/upload', formData, {
        headers: {
          'Content-Type': 'multipart/form-data',
        },
      });

      setSuccess(true);
      setTimeout(() => {
        onSuccess();
        handleClose();
      }, 1500);
    } catch (err: any) {
      console.error('License upload error:', err);
      setError(err.response?.data?.detail || t('license.uploadError'));
    } finally {
      setLoading(false);
    }
  };

  const handleClose = () => {
    setFile(null);
    setPreview(null);
    setError(null);
    setSuccess(false);
    // Reset file input
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
    onClose();
  };

  // Auto-open file picker when dialog is fully opened
  const handleDialogEntered = () => {
    // Use requestAnimationFrame to ensure DOM is ready
    requestAnimationFrame(() => {
      setTimeout(() => {
        fileInputRef.current?.click();
      }, 50);
    });
  };

  return (
    <Dialog 
      open={open} 
      onClose={handleClose} 
      maxWidth="md" 
      fullWidth
      TransitionProps={{
        onEntered: handleDialogEntered
      }}
    >
      <DialogTitle>{t('license.uploadLicense')}</DialogTitle>
      <DialogContent>
        {error && (
          <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError(null)}>
            {error}
          </Alert>
        )}

        {success && (
          <Alert severity="success" sx={{ mb: 2 }}>
            {t('license.uploadSuccess')}
          </Alert>
        )}

        <Box sx={{ mb: 2 }}>
          <input
            ref={fileInputRef}
            accept=".json"
            style={{ display: 'none' }}
            id="license-file-input"
            type="file"
            onChange={handleFileSelect}
          />
          {file && (
            <Typography variant="body2" sx={{ mt: 1, mb: 2 }}>
              {t('license.selectedFile')}: {file.name}
            </Typography>
          )}
          {!file && (
            <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
              {t('license.selectFilePrompt')}
            </Typography>
          )}
        </Box>

        {preview && (
          <Paper
            sx={{
              p: 2,
              bgcolor: 'background.default',
              maxHeight: 400,
              overflow: 'auto',
            }}
          >
            <Typography variant="subtitle2" gutterBottom>
              {t('license.preview')}:
            </Typography>
            <pre style={{ margin: 0, fontSize: '0.875rem' }}>
              {JSON.stringify(preview, null, 2)}
            </pre>
          </Paper>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={handleClose} disabled={loading}>
          {t('common.cancel')}
        </Button>
        <Button
          onClick={handleUpload}
          variant="contained"
          disabled={!file || loading || success}
          startIcon={loading ? <CircularProgress size={20} /> : null}
        >
          {loading ? t('license.uploading') : t('license.upload')}
        </Button>
      </DialogActions>
    </Dialog>
  );
};

export default LicenseUploadDialog;

