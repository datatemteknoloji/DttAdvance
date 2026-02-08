import React, { useState } from 'react';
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
} from '@mui/icons-material';
import { useLanguage } from '../contexts/LanguageContext';

interface HelpMenuProps {
  collapsed?: boolean;
  isCustomer?: boolean;
}

const HelpMenu: React.FC<HelpMenuProps> = ({ collapsed = false, isCustomer = false }) => {
  const { language } = useLanguage();
  const [anchorEl, setAnchorEl] = useState<null | HTMLElement>(null);

  const handleClick = (event: React.MouseEvent<HTMLElement>) => {
    setAnchorEl(event.currentTarget);
  };

  const handleClose = () => {
    setAnchorEl(null);
  };

  const handleDownload = (type: 'sso' | 'mfa') => {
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
    window.open(`${baseUrl}/docs/${type}-setup?lang=${lang}`, '_blank');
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
        <Typography variant="subtitle2" sx={{ px: 2, py: 1, color: 'text.secondary' }}>
          {language === 'tr' ? 'Kurulum Rehberleri' : 'Setup Guides'}
        </Typography>
        <Divider />
        
        {!isCustomer && (
          <MenuItem onClick={() => handleDownload('sso')}>
            <ListItemIcon>
              <SecurityIcon fontSize="small" />
            </ListItemIcon>
            <ListItemText>
              {language === 'tr' ? 'SSO Kurulum Rehberi' : 'SSO Setup Guide'}
            </ListItemText>
            <DownloadIcon fontSize="small" sx={{ ml: 1, color: 'text.secondary' }} />
          </MenuItem>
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

