import React, { useState, useEffect } from 'react';
import {
  Box,
  Typography,
  Paper,
  Button,
  Alert,
  CircularProgress,
  Chip,
  useTheme,
} from '@mui/material';
import {
  CloudUpload as UploadIcon,
  Info as InfoIcon,
} from '@mui/icons-material';
import api from '../../services/api';
import { useLanguage } from '../../contexts/LanguageContext';
import LicenseUploadDialog from '../../components/admin/LicenseUploadDialog';
import LicenseStatusCard from '../../components/admin/LicenseStatusCard';

interface LicenseStatus {
  status: 'active' | 'expired' | 'grace_period' | 'locked';
  grace_period_days?: number;
  grace_period_end?: string;
  expires_at?: string;
  days_until_expiry?: number;
  license?: {
    license_type: string;
    subscription_period: string;
  };
}

interface LicenseInfo {
  license_id: string;
  license_type: string;
  subscription_period: string;
  customer_name: string;
  issued_at: string;
  starts_at: string;
  expires_at: string;
  activated_at: string | null;
  last_validated_at: string | null;
}

const LicenseTab: React.FC = () => {
  const { t } = useLanguage();
  const theme = useTheme();
  
  const [licenseStatus, setLicenseStatus] = useState<LicenseStatus | null>(null);
  const [licenseInfo, setLicenseInfo] = useState<LicenseInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [uploadDialogOpen, setUploadDialogOpen] = useState(false);

  const loadLicenseStatus = async () => {
    try {
      setError(null);
      const response = await api.get('/license/status');
      setLicenseStatus(response.data);
    } catch (err: any) {
      console.error('Failed to load license status:', err);
      setError(err.response?.data?.detail || t('license.loadStatusError'));
    } finally {
      setLoading(false);
    }
  };

  const loadLicenseInfo = async () => {
    try {
      const response = await api.get('/license/info');
      setLicenseInfo(response.data);
    } catch (err: any) {
      // 404 is OK (no license)
      if (err.response?.status !== 404) {
        console.error('Failed to load license info:', err);
      }
    }
  };

  useEffect(() => {
    loadLicenseStatus();
    loadLicenseInfo();
  }, []);

  const handleUploadSuccess = () => {
    setUploadDialogOpen(false);
    loadLicenseStatus();
    loadLicenseInfo();
  };

  if (loading) {
    return (
      <Box display="flex" justifyContent="center" alignItems="center" minHeight={200}>
        <CircularProgress />
      </Box>
    );
  }

  return (
    <Box>
      {error && (
        <Alert severity="error" sx={{ mb: 3 }} onClose={() => setError(null)}>
          {error}
        </Alert>
      )}

      <LicenseStatusCard
        status={licenseStatus}
        licenseInfo={licenseInfo}
        onRefresh={loadLicenseStatus}
      />

      <Paper
        sx={{
          p: 3,
          mt: 3,
          bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
          border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}`,
        }}
      >
        <Box display="flex" justifyContent="space-between" alignItems="center" mb={2}>
          <Typography variant="h6">
            {t('license.uploadLicense')}
          </Typography>
          <Button
            variant="contained"
            startIcon={<UploadIcon />}
            onClick={() => setUploadDialogOpen(true)}
          >
            {t('license.upload')}
          </Button>
        </Box>
        <Typography variant="body2" color="text.secondary">
          {t('license.uploadDescription')}
        </Typography>
      </Paper>

      {licenseInfo && (
        <Paper
          sx={{
            p: 3,
            mt: 3,
            bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
            border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}`,
          }}
        >
          <Typography variant="h6" gutterBottom>
            {t('license.licenseInfo')}
          </Typography>
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
            <Box>
              <Typography variant="body2" color="text.secondary">
                {t('license.licenseId')}
              </Typography>
              <Typography variant="body1">{licenseInfo.license_id}</Typography>
            </Box>
            <Box>
              <Typography variant="body2" color="text.secondary">
                {t('license.customerName')}
              </Typography>
              <Typography variant="body1">{licenseInfo.customer_name}</Typography>
            </Box>
            <Box>
              <Typography variant="body2" color="text.secondary">
                {t('license.licenseType')}
              </Typography>
              <Chip
                label={licenseInfo.license_type}
                size="small"
                sx={{ mt: 0.5 }}
              />
            </Box>
            <Box>
              <Typography variant="body2" color="text.secondary">
                {t('license.subscriptionPeriod')}
              </Typography>
              <Typography variant="body1">{licenseInfo.subscription_period}</Typography>
            </Box>
            <Box>
              <Typography variant="body2" color="text.secondary">
                {t('license.expiresAt')}
              </Typography>
              <Typography variant="body1">
                {new Date(licenseInfo.expires_at).toLocaleString()}
              </Typography>
            </Box>
          </Box>
        </Paper>
      )}

      <LicenseUploadDialog
        open={uploadDialogOpen}
        onClose={() => setUploadDialogOpen(false)}
        onSuccess={handleUploadSuccess}
      />
    </Box>
  );
};

export default LicenseTab;

