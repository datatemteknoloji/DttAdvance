import React, { useEffect, useState } from 'react';
import {
  Box,
  Typography,
  Paper,
  Chip,
  Alert,
  Button,
  useTheme,
} from '@mui/material';
import {
  CheckCircle as CheckIcon,
  Error as ErrorIcon,
  Warning as WarningIcon,
  Refresh as RefreshIcon,
} from '@mui/icons-material';
import { useLanguage } from '../../contexts/LanguageContext';
import api from '../../services/api';

interface LicenseStatus {
  status: 'active' | 'expired' | 'grace_period' | 'locked';
  grace_period_days?: number;
  grace_period_end?: string;
  expires_at?: string;
  days_until_expiry?: number;
  days_remaining?: number;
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
  expires_at: string;
}

interface LicenseStatusCardProps {
  status: LicenseStatus | null;
  licenseInfo: LicenseInfo | null;
  onRefresh: () => void;
}

const LicenseStatusCard: React.FC<LicenseStatusCardProps> = ({
  status,
  licenseInfo,
  onRefresh,
}) => {
  const { t } = useLanguage();
  const theme = useTheme();
  const [refreshing, setRefreshing] = useState(false);

  const handleRefresh = async () => {
    setRefreshing(true);
    try {
      await onRefresh();
    } finally {
      setRefreshing(false);
    }
  };

  const getStatusColor = (status: string) => {
    switch (status) {
      case 'active':
        return 'success';
      case 'grace_period':
        return 'warning';
      case 'expired':
      case 'locked':
        return 'error';
      default:
        return 'default';
    }
  };

  const getStatusIcon = (status: string) => {
    switch (status) {
      case 'active':
        return <CheckIcon />;
      case 'grace_period':
        return <WarningIcon />;
      case 'expired':
      case 'locked':
        return <ErrorIcon />;
      default:
        return null;
    }
  };

  const getStatusLabel = (status: string) => {
    switch (status) {
      case 'active':
        return t('license.statusActive');
      case 'grace_period':
        return t('license.statusGracePeriod');
      case 'expired':
        return t('license.statusExpired');
      case 'locked':
        return t('license.statusLocked');
      default:
        return status;
    }
  };

  const getWarningLevel = () => {
    if (!status) return null;

    if (status.status === 'grace_period' && status.grace_period_days !== undefined) {
      if (status.grace_period_days <= 1) return 'error';
      if (status.grace_period_days <= 3) return 'error';
      if (status.grace_period_days <= 7) return 'warning';
    }


    if (status.status === 'active' && status.days_until_expiry !== undefined) {
      if (status.days_until_expiry <= 1) return 'error';
      if (status.days_until_expiry <= 3) return 'error';
      if (status.days_until_expiry <= 7) return 'warning';
    }

    return null;
  };

  const getWarningMessage = () => {
    if (!status) return null;

    const warningLevel = getWarningLevel();
    if (!warningLevel) return null;

    if (status.status === 'grace_period' && status.grace_period_days !== undefined) {
      if (status.grace_period_days <= 1) {
        return t('license.gracePeriodExpiringToday');
      }
      if (status.grace_period_days <= 3) {
        return t('license.gracePeriodExpiringSoon', { days: status.grace_period_days });
      }
      if (status.grace_period_days <= 7) {
        return t('license.gracePeriodExpiringWarning', { days: status.grace_period_days });
      }
    }


    if (status.status === 'active' && status.days_until_expiry !== undefined) {
      if (status.days_until_expiry <= 1) {
        return t('license.licenseExpiringToday');
      }
      if (status.days_until_expiry <= 3) {
        return t('license.licenseExpiringSoon', { days: status.days_until_expiry });
      }
      if (status.days_until_expiry <= 7) {
        return t('license.licenseExpiringWarning', { days: status.days_until_expiry });
      }
    }

    return null;
  };

  if (!status) {
    return null;
  }

  const warningMessage = getWarningMessage();
  const warningSeverity = getWarningLevel() as 'error' | 'warning' | null;

  return (
    <Paper
      sx={{
        p: 3,
        bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
        border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}`,
      }}
    >
      <Box display="flex" justifyContent="space-between" alignItems="center" mb={2}>
        <Typography variant="h6">
          {t('license.licenseStatus')}
        </Typography>
        <Button
          size="small"
          startIcon={<RefreshIcon />}
          onClick={handleRefresh}
          disabled={refreshing}
        >
          {t('common.refresh')}
        </Button>
      </Box>

      <Box display="flex" alignItems="center" gap={2} mb={2}>
        <Chip
          icon={getStatusIcon(status.status) ?? undefined}
          label={getStatusLabel(status.status)}
          color={getStatusColor(status.status) as any}
          variant="filled"
          size="medium"
          sx={{
            ...(status.status === 'active' && theme.palette.mode === 'dark' && {
              backgroundColor: theme.palette.success.main,
              color: theme.palette.success.contrastText,
              fontWeight: 600,
            }),
          }}
        />
        {status.status === 'grace_period' && status.grace_period_days !== undefined && (
          <Typography variant="body1">
            {t('license.daysRemaining')}: {status.grace_period_days} {t('common.days')}
          </Typography>
        )}
        {status.status === 'active' && status.days_until_expiry !== undefined && (
          <Typography variant="body1">
            {t('license.daysUntilExpiry')}: {status.days_until_expiry} {t('common.days')}
          </Typography>
        )}
      </Box>

      {warningMessage && warningSeverity && (
        <Alert severity={warningSeverity} sx={{ mb: 2 }}>
          {warningMessage}
        </Alert>
      )}

      {status.status === 'locked' && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {t('license.systemLocked')}
        </Alert>
      )}


      {status.status === 'expired' && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {t('license.licenseExpired')}
        </Alert>
      )}

      {status.expires_at && (
        <Typography variant="body2" color="text.secondary">
          {t('license.expiresAt')}: {new Date(status.expires_at).toLocaleString()}
        </Typography>
      )}
    </Paper>
  );
};

export default LicenseStatusCard;

