import React, { useState } from 'react';
import { Box, Typography, Paper, Button, Alert, Dialog, DialogTitle, DialogContent, DialogActions } from '@mui/material';
import { CloudUpload as UploadIcon, Logout as LogoutIcon } from '@mui/icons-material';
import api from '../../services/api';
import { useAuth } from '../../services/auth';
import { useLanguage } from '../../contexts/LanguageContext';
import { canManageLicense } from '../../utils/licenseRecovery';

const LicenseRequired: React.FC = () => {
  const { t } = useLanguage();
  const { user, logout } = useAuth();
  const [uploadOpen, setUploadOpen] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const manage = canManageLicense(user);

  const handleFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.json')) {
      setError(t('license.invalidFileType'));
      return;
    }
    setError('');
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append('file', file);
      await api.post('/license/upload', fd);
      window.location.href = '/admin';
    } catch (err: unknown) {
      const d = err as { response?: { data?: { detail?: string } } };
      setError(d.response?.data?.detail || t('license.uploadError'));
    } finally {
      setBusy(false);
      setUploadOpen(false);
    }
  };

  return (
    <Box sx={{ p: 4, maxWidth: 720, mx: 'auto' }}>
      <Paper sx={{ p: 4 }}>
        <Typography variant="h4" gutterBottom>
          {t('license.required.title')}
        </Typography>
        <Typography variant="body1" color="text.secondary" sx={{ mb: 2 }}>
          {t('license.required.body')}
        </Typography>
        {!manage && (
          <Alert severity="warning" sx={{ mb: 2 }}>
            {t('license.required.contactAdmin')}
          </Alert>
        )}
        {error && (
          <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError('')}>
            {error}
          </Alert>
        )}
        <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 2, mt: 2 }}>
          {manage && (
            <>
              <Button variant="contained" startIcon={<UploadIcon />} onClick={() => setUploadOpen(true)}>
                {t('license.required.upload')}
              </Button>
              <Dialog open={uploadOpen} onClose={() => !busy && setUploadOpen(false)} maxWidth="sm" fullWidth>
                <DialogTitle>{t('license.uploadLicense')}</DialogTitle>
                <DialogContent>
                  <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
                    {t('license.uploadDescription')}
                  </Typography>
                  <Button variant="outlined" component="label">
                    {t('license.selectFile')}
                    <input type="file" accept=".json,application/json" hidden onChange={handleFile} disabled={busy} />
                  </Button>
                </DialogContent>
                <DialogActions>
                  <Button onClick={() => setUploadOpen(false)} disabled={busy}>
                    {t('common.cancel')}
                  </Button>
                </DialogActions>
              </Dialog>
            </>
          )}
          <Button variant="outlined" color="inherit" startIcon={<LogoutIcon />} onClick={() => logout()}>
            {t('license.required.logout')}
          </Button>
        </Box>
      </Paper>
    </Box>
  );
};

export default LicenseRequired;
