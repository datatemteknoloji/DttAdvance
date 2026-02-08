import React, { useState, useRef } from 'react';
import {
  DialogContent,
  DialogActions,
  TextField,
  Button,
  FormControlLabel,
  Checkbox,
} from '@mui/material';
import { useLanguage } from '../contexts/LanguageContext';
import api from '../services/api';

interface Announcement {
  id: number;
  title: string;
  content: string;
  is_active: boolean;
  created_at: string;
  created_by?: string;
}

interface AnnouncementDialogContentProps {
  initialAnnouncement: Announcement | null;
  onSave: () => void;
  onCancel: () => void;
}

const AnnouncementDialogContent: React.FC<AnnouncementDialogContentProps> = ({
  initialAnnouncement,
  onSave,
  onCancel,
}) => {
  const { t } = useLanguage();
  
  // State'leri başlangıç değerleriyle başlat - sadece ilk mount'ta initialAnnouncement kullanılacak
  // ÖNEMLİ: initialAnnouncement prop'u değişse bile state güncellenmeyecek
  // Çünkü useState lazy initialization kullanıyoruz
  // Ayrıca useRef ile initialAnnouncement'ı saklıyoruz, böylece prop değişse bile state etkilenmez
  const initialAnnouncementRef = useRef(initialAnnouncement);
  
  // State'leri sadece ilk mount'ta initialize et
  const [title, setTitle] = useState(() => initialAnnouncementRef.current?.title || '');
  const [content, setContent] = useState(() => initialAnnouncementRef.current?.content || '');
  const [isActive, setIsActive] = useState(() => initialAnnouncementRef.current?.is_active ?? true);
  const [saving, setSaving] = useState(false);

  const handleSave = async () => {
    if (!title.trim() || !content.trim()) {
      alert(t('dashboard.announcementTitle') + ' ve ' + t('dashboard.announcementContent') + ' alanları zorunludur.');
      return;
    }

    setSaving(true);
    try {
      if (initialAnnouncement) {
        await api.put(`/announcements/${initialAnnouncement.id}`, {
          title: title.trim(),
          content: content.trim(),
          is_active: isActive,
        });
        alert(t('dashboard.announcementUpdated'));
      } else {
        await api.post('/announcements', {
          title: title.trim(),
          content: content.trim(),
          is_active: isActive,
        });
        alert(t('dashboard.announcementCreated'));
      }
      onSave();
    } catch (error: any) {
      console.error('Announcement save failed:', error);
      alert((initialAnnouncement ? t('dashboard.announcementUpdateFailed') : t('dashboard.announcementCreateFailed')) + ': ' + (error.response?.data?.detail || 'Bilinmeyen hata'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <DialogContent>
        <TextField
          fullWidth
          label={t('dashboard.announcementTitle')}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          margin="normal"
          required
          autoFocus
          disabled={saving}
        />
        <TextField
          fullWidth
          label={t('dashboard.announcementContent')}
          value={content}
          onChange={(e) => setContent(e.target.value)}
          margin="normal"
          multiline
          rows={6}
          required
          disabled={saving}
        />
        <FormControlLabel
          control={
            <Checkbox
              checked={isActive}
              onChange={(e) => setIsActive(e.target.checked)}
              disabled={saving}
            />
          }
          label={t('dashboard.announcementActive')}
          sx={{ mt: 2 }}
        />
      </DialogContent>
      <DialogActions>
        <Button onClick={onCancel} disabled={saving}>
          {t('common.cancel')}
        </Button>
        <Button onClick={handleSave} variant="contained" disabled={saving || !title.trim() || !content.trim()}>
          {saving ? t('common.loading') : t('dashboard.announcementSave')}
        </Button>
      </DialogActions>
    </>
  );
};

export default React.memo(AnnouncementDialogContent);

