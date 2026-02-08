import React, { useState } from 'react';
import { IconButton, Menu, MenuItem, Tooltip, Typography, Box } from '@mui/material';
import {
  Language as LanguageIcon,
} from '@mui/icons-material';
import { useLanguage } from '../contexts/LanguageContext';

const LanguageToggleButton: React.FC = () => {
  const { language, setLanguage } = useLanguage();
  const [anchorEl, setAnchorEl] = useState<null | HTMLElement>(null);
  const open = Boolean(anchorEl);

  const handleClick = (event: React.MouseEvent<HTMLElement>) => {
    setAnchorEl(event.currentTarget);
  };

  const handleClose = () => {
    setAnchorEl(null);
  };

  const handleLanguageChange = (newLanguage: 'tr' | 'en') => {
    setLanguage(newLanguage);
    handleClose();
  };

  const getCurrentLanguageLabel = () => {
    return language === 'tr' ? 'TR' : 'En';
  };

  return (
    <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
      <Tooltip title="Dil Seçimi">
        <Box
          onClick={handleClick}
          sx={{
            display: 'flex',
            alignItems: 'center',
            gap: 1,
            cursor: 'pointer',
            padding: '4px 8px',
            borderRadius: '4px',
            '&:hover': {
              backgroundColor: 'rgba(255, 255, 255, 0.1)',
            },
          }}
          aria-label="language selection"
          aria-controls={open ? 'language-menu' : undefined}
          aria-haspopup="true"
        >
          <LanguageIcon fontSize="small" />
          <Typography variant="body1" sx={{ color: 'inherit', minWidth: '22px', userSelect: 'none' }}>
            {getCurrentLanguageLabel()}
          </Typography>
        </Box>
      </Tooltip>
      <Menu
        id="language-menu"
        anchorEl={anchorEl}
        open={open}
        onClose={handleClose}
        MenuListProps={{
          'aria-labelledby': 'language-button',
        }}
      >
        <MenuItem onClick={() => handleLanguageChange('tr')}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, width: '100%' }}>
            <Typography>🇹🇷</Typography>
            <Typography>Türkçe</Typography>
            {language === 'tr' && <Typography sx={{ ml: 'auto', fontSize: '0.75rem' }}>✓</Typography>}
          </Box>
        </MenuItem>
        <MenuItem onClick={() => handleLanguageChange('en')}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, width: '100%' }}>
            <Typography>🇬🇧</Typography>
            <Typography>English</Typography>
            {language === 'en' && <Typography sx={{ ml: 'auto', fontSize: '0.75rem' }}>✓</Typography>}
          </Box>
        </MenuItem>
      </Menu>
    </Box>
  );
};

export default LanguageToggleButton;




