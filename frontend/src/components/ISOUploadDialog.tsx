import React, { useState, useRef } from 'react';
import {
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Button,
  TextField,
  Alert,
  Box,
  Typography,
  LinearProgress,
} from '@mui/material';
import { CloudUpload as UploadIcon } from '@mui/icons-material';
import api from '../services/api';

interface ISOUploadDialogProps {
  open: boolean;
  onClose: () => void;
  vmId: number;
  vmName: string;
  onUploadStart: (uploadId: string) => void;
}

const ISOUploadDialog: React.FC<ISOUploadDialogProps> = ({
  open,
  onClose,
  vmId,
  vmName,
  onUploadStart,
}) => {
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const handleFileSelect = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (file) {
      // ISO/IMG dosya uzantısı kontrolü
      if (!file.name.toLowerCase().endsWith('.iso') && !file.name.toLowerCase().endsWith('.img')) {
        setError('Lütfen geçerli bir ISO veya IMG dosyası seçin');
        return;
      }
      setSelectedFile(file);
      setError(null);
    }
  };

  const handleUpload = async () => {
    console.log('handleUpload called', { selectedFile, vmId, vmName });
    
    if (!selectedFile) {
      setError('Lütfen bir dosya seçin');
      return;
    }

    setError(null);
    setUploading(true);

    try {
      console.log('Starting upload process...');
      const formData = new FormData();
      formData.append('iso_file', selectedFile);

      // Debug: FormData içeriğini kontrol et
      console.log('FormData created:', {
        hasFile: selectedFile !== null,
        fileName: selectedFile?.name,
        fileSize: selectedFile?.size,
        formDataEntries: Array.from(formData.entries()).map(([key, value]) => ({
          key,
          value: value instanceof File ? { name: value.name, size: value.size, type: value.type } : value
        }))
      });

      // Upload timeout'unu dosya boyutuna göre ayarla (MB başına 10 saniye, minimum 60 saniye, maksimum 30 dakika)
      // 15GB dosya için: 15 * 1024 * 10 = 153,600 saniye = 2,560 dakika (çok fazla)
      // Ama maksimum 30 dakika (1,800,000 ms) olarak sınırlandırılmış
      const fileSizeMB = selectedFile.size / 1024 / 1024;
      const timeout = Math.min(Math.max(fileSizeMB * 10000, 60000), 1800000); // 30 dakika max
      
      // api servisini kullan (CSRF token otomatik eklenir)
      // FormData için api servisi otomatik olarak multipart/form-data boundary ekler
      console.log('Sending request:', {
        url: `/vms/${vmId}/upload-iso`,
        method: 'POST',
        hasFormData: formData instanceof FormData,
        timeout: timeout,
        vmId: vmId,
        fileName: selectedFile.name,
        fileSize: selectedFile.size,
      });
      
      const response = await api.post(`/vms/${vmId}/upload-iso`, formData, {
        timeout: timeout,
        // FormData için maxContentLength ve maxBodyLength ayarla
        maxContentLength: Infinity,
        maxBodyLength: Infinity,
        // Request progress tracking için
        onUploadProgress: (progressEvent) => {
          if (progressEvent.total) {
            const percentCompleted = Math.round((progressEvent.loaded * 100) / progressEvent.total);
            console.log(`Upload progress: ${percentCompleted}%`);
          }
        },
      });
      
      console.log('Response received:', {
        status: response.status,
        data: response.data,
      });

      if (response.data.upload_id) {
        onUploadStart(response.data.upload_id);
        onClose();
        setSelectedFile(null);
        if (fileInputRef.current) {
          fileInputRef.current.value = '';
        }
      }
    } catch (err: any) {
      console.error('ISO Upload Error:', {
        error: err,
        message: err.message,
        response: err.response,
        code: err.code,
        stack: err.stack,
      });
      
      let errorMsg = 'Upload başlatılamadı';
      if (err.response?.data?.detail) {
        const detail = err.response.data.detail;
        // FastAPI validation errors bir array olabilir
        if (Array.isArray(detail)) {
          // Array içindeki validation error'ları string'e çevir
          errorMsg = detail.map((item: any) => {
            if (typeof item === 'string') {
              return item;
            } else if (item.msg) {
              return `${item.loc?.join('.') || ''}: ${item.msg}`;
            } else {
              return JSON.stringify(item);
            }
          }).join(', ');
        } else if (typeof detail === 'string') {
          errorMsg = detail;
        } else {
          errorMsg = JSON.stringify(detail);
        }
      } else if (err.code === 'ECONNABORTED' || err.message?.includes('timeout')) {
        errorMsg = 'Upload başlatma zaman aşımına uğradı. Dosya çok büyük olabilir veya ağ bağlantısı yavaş olabilir.';
      } else if (err.code === 'ERR_NETWORK' || err.message?.includes('Network Error')) {
        errorMsg = 'Ağ hatası: Backend\'e bağlanılamadı. Lütfen bağlantınızı kontrol edin.';
      } else if (err.message) {
        errorMsg = err.message;
      } else {
        errorMsg = `Bilinmeyen hata: ${JSON.stringify(err)}`;
      }
      setError(errorMsg);
    } finally {
      setUploading(false);
    }
  };

  const handleClose = () => {
    if (!uploading) {
      onClose();
      setSelectedFile(null);
      setError(null);
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
    }
  };

  return (
    <Dialog open={open} onClose={handleClose} maxWidth="sm" fullWidth>
      <DialogTitle>ISO Upload - {vmName}</DialogTitle>
      <DialogContent>
        {error && (
          <Alert severity="error" sx={{ mb: 2 }}>
            {error}
          </Alert>
        )}
        <Box sx={{ mt: 2 }}>
          <input
            ref={fileInputRef}
            type="file"
            accept=".iso,.img"
            onChange={handleFileSelect}
            style={{ display: 'none' }}
            id="iso-upload-input"
          />
          <label htmlFor="iso-upload-input">
            <Button
              variant="outlined"
              component="span"
              startIcon={<UploadIcon />}
              fullWidth
              sx={{ mb: 2 }}
              disabled={uploading}
            >
              {selectedFile ? selectedFile.name : 'ISO Dosyası Seç'}
            </Button>
          </label>
          {selectedFile && (
            <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
              Dosya: {selectedFile.name} ({(selectedFile.size / 1024 / 1024).toFixed(2)} MB)
            </Typography>
          )}
          {uploading && (
            <Box sx={{ mt: 2 }}>
              <LinearProgress />
              <Typography variant="body2" sx={{ mt: 1, textAlign: 'center' }}>
                Upload başlatılıyor...
              </Typography>
            </Box>
          )}
        </Box>
      </DialogContent>
      <DialogActions>
        <Button onClick={handleClose} disabled={uploading}>
          İptal
        </Button>
        <Button
          onClick={handleUpload}
          variant="contained"
          disabled={!selectedFile || uploading}
        >
          Upload Başlat
        </Button>
      </DialogActions>
    </Dialog>
  );
};

export default ISOUploadDialog;

