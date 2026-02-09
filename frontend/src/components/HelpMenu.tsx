import React, { useState, useEffect } from 'react';
import {
  Box,
  IconButton,
  Menu,
  MenuItem,
  ListItemIcon,
  ListItemText,
  Divider,
  Typography,
} from '@mui/material';
import {
  Help as HelpIcon,
  Download as DownloadIcon,
  Security as SecurityIcon,
  VpnKey as MfaIcon,
  MenuBook as GuideIcon,
  Book as BookIcon,
} from '@mui/icons-material';
import { useLanguage } from '../contexts/LanguageContext';
import api from '../services/api';

interface HelpMenuProps {
  collapsed?: boolean;
  isCustomer?: boolean;
}

const HelpMenu: React.FC<HelpMenuProps> = ({ collapsed = false, isCustomer = false }) => {
  const { language } = useLanguage();
  const [anchorEl, setAnchorEl] = useState<null | HTMLElement>(null);
  const [appInfo, setAppInfo] = useState<{ app_name: string; app_version: string } | null>(null);

  const handleClick = (event: React.MouseEvent<HTMLElement>) => {
    setAnchorEl(event.currentTarget);
  };

  const handleClose = () => {
    setAnchorEl(null);
  };

  useEffect(() => {
    // Load app info when component mounts
    const loadAppInfo = async () => {
      try {
        const response = await api.get('/about');
        setAppInfo({
          app_name: response.data.app_name,
          app_version: response.data.app_version,
        });
      } catch (err) {
        console.error('Failed to load app info:', err);
        // Set default values if API fails
        setAppInfo({
          app_name: 'DttAdvance Enterprise Platform',
          app_version: '1.0.0',
        });
      }
    };
    loadAppInfo();
  }, []);

  const handleDownload = (type: 'general-setup-guide' | 'sso' | 'sso-admin' | 'mfa') => {
    const lang = language === 'tr' ? 'tr' : 'en';
    // Determine the correct API base URL
    const hostname = window.location.hostname;
    const isNetworkAccess = hostname !== 'localhost' && hostname !== '127.0.0.1';
    let baseUrl = '/api/v1';
    if (isNetworkAccess) {
      const protocol = window.location.protocol;
      const port = window.location.port ? `:${window.location.port}` : '';
      baseUrl = `${protocol}//${hostname}${port}/api/v1`;
    }
    const endpoint = type === 'sso-admin' ? 'sso-admin-setup' : type === 'general-setup-guide' ? 'general-setup-guide' : `${type}-setup`;
    window.open(`${baseUrl}/docs/${endpoint}?lang=${lang}`, '_blank');
    handleClose();
  };

  return (
    <>
      <Box
        onClick={handleClick}
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: 2,
          px: 2,
          py: 1.5,
          cursor: 'pointer',
          borderRadius: 1,
          mr: 1, // Add right margin to match spacing between Settings and Logout buttons
          '&:hover': {
            backgroundColor: 'action.hover',
          },
        }}
      >
        <HelpIcon sx={{ color: 'text.secondary' }} />
        {!collapsed && (
          <Typography variant="body2" color="text.secondary">
            {language === 'tr' ? 'Yardım' : 'Help'}
          </Typography>
        )}
      </Box>

      <Menu
        anchorEl={anchorEl}
        open={Boolean(anchorEl)}
        onClose={handleClose}
        anchorOrigin={{
          vertical: 'top',
          horizontal: 'right',
        }}
        transformOrigin={{
          vertical: 'bottom',
          horizontal: 'left',
        }}
      >
        {appInfo && (
          <>
            <Box sx={{ px: 2, py: 1.5 }}>
              <Typography variant="body2" sx={{ fontWeight: 600, color: 'text.primary' }}>
                {appInfo.app_name}
              </Typography>
              <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                {language === 'tr' ? 'Versiyon' : 'Version'} {appInfo.app_version}
              </Typography>
            </Box>
            <Divider />
          </>
        )}
        <Typography variant="subtitle2" sx={{ px: 2, py: 1, color: 'text.secondary' }}>
          {language === 'tr' ? 'Kurulum Rehberleri' : 'Setup Guides'}
        </Typography>
        <Divider />
        
        <MenuItem onClick={() => handleDownload('general-setup-guide')}>
          <ListItemIcon>
            <BookIcon fontSize="small" />
          </ListItemIcon>
          <ListItemText>
            {language === 'tr' ? 'Genel Kurulum ve Kullanım Rehberi' : 'General Setup and User Guide'}
          </ListItemText>
          <DownloadIcon fontSize="small" sx={{ ml: 1, color: 'text.secondary' }} />
        </MenuItem>
        
        {!isCustomer && (
          <>
            <MenuItem onClick={() => handleDownload('sso-admin')}>
              <ListItemIcon>
                <SecurityIcon fontSize="small" />
              </ListItemIcon>
              <ListItemText>
                {language === 'tr' ? 'SSO Admin Kurulum Rehberi' : 'SSO Admin Setup Guide'}
              </ListItemText>
              <DownloadIcon fontSize="small" sx={{ ml: 1, color: 'text.secondary' }} />
            </MenuItem>
            <MenuItem onClick={() => handleDownload('sso')}>
              <ListItemIcon>
                <SecurityIcon fontSize="small" />
              </ListItemIcon>
              <ListItemText>
                {language === 'tr' ? 'SSO Müşteri Kurulum Rehberi' : 'SSO Customer Setup Guide'}
              </ListItemText>
              <DownloadIcon fontSize="small" sx={{ ml: 1, color: 'text.secondary' }} />
            </MenuItem>
          </>
        )}
        
        <MenuItem onClick={() => handleDownload('mfa')}>
          <ListItemIcon>
            <MfaIcon fontSize="small" />
          </ListItemIcon>
          <ListItemText>
            {language === 'tr' ? 'MFA Kurulum Rehberi' : 'MFA Setup Guide'}
          </ListItemText>
          <DownloadIcon fontSize="small" sx={{ ml: 1, color: 'text.secondary' }} />
        </MenuItem>
      </Menu>
    </>
  );
};

export default HelpMenu;

