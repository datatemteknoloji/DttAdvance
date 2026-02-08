import React, { useEffect } from 'react';
import {
  Dialog,
  DialogTitle,
  DialogContent,
  IconButton,
} from '@mui/material';
import { Close as CloseIcon } from '@mui/icons-material';
import { useLocation, useNavigate } from 'react-router-dom';
import { useLanguage } from '../contexts/LanguageContext';
import ProfileContent from './ProfileContent';

interface ProfileDialogProps {
  open: boolean;
  onClose: () => void;
}

const ProfileDialog: React.FC<ProfileDialogProps> = ({ open, onClose }) => {
  const { t } = useLanguage();
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    // Dialog açıldığında mevcut path'i kaydet (dialog içindeyken location.pathname değişmez)
    if (open) {
      const currentPath = location.pathname;
      // Sadece admin panel içindeki sayfalardan geliyorsa kaydet
      if (currentPath.startsWith('/admin/') && currentPath !== '/admin/settings') {
        sessionStorage.setItem('previousPath', currentPath);
      }
    }
  }, [open, location.pathname]);

  const handleSaveSuccess = () => {
    // Dialog'u kapat
    onClose();
    // Kısa bir delay sonra önceki sayfaya dön (dialog kapanma animasyonu için)
    setTimeout(() => {
      const savedPath = sessionStorage.getItem('previousPath');
      if (savedPath && savedPath !== '/admin/settings') {
        navigate(savedPath);
      } else {
        // Önceki path yoksa, navigate(-1) ile geri dön
        navigate(-1);
      }
    }, 300); // Dialog kapanma animasyonu için kısa delay
  };

  return (
    <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>
        {t('profile.title')}
        <IconButton
          aria-label="close"
          onClick={onClose}
          sx={{
            position: 'absolute',
            right: 8,
            top: 8,
            color: (theme) => theme.palette.grey[500],
          }}
        >
          <CloseIcon />
        </IconButton>
      </DialogTitle>
      <DialogContent dividers>
        <ProfileContent isDialog={true} onSaveSuccess={handleSaveSuccess} />
      </DialogContent>
    </Dialog>
  );
};

export default ProfileDialog;

