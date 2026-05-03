import React, { useState, useEffect } from 'react';
import {
  Box,
  Typography,
  Paper,
  Button,
  Checkbox,
  FormControlLabel,
  List,
  ListItem,
  Alert,
  CircularProgress,
  LinearProgress,
  Divider,
  Stack,
  useTheme,
} from '@mui/material';
import {
  CloudDownload,
  CloudUpload,
  CheckBox,
  CheckBoxOutlineBlank,
} from '@mui/icons-material';
import { useLanguage } from '../../contexts/LanguageContext';
import { useBackupImport } from '../../contexts/BackupImportContext';
import {
  getDatabases,
  exportDatabase,
  exportBulkDatabases,
  importDatabase,
  importBulkDatabases,
  getImportStatus,
  downloadBlob,
  DatabaseInfo,
  ImportResult,
  BulkImportResult,
} from '../../services/backupApi';

/** UI label only; API still uses internal names (e.g. datacop_db). */
function getBackupDbDisplayName(internalDbName: string): string {
  return internalDbName === 'datacop_db' ? 'main_db' : internalDbName;
}

const BackupSection: React.FC = () => {
  const { t, language } = useLanguage();
  const theme = useTheme();
  const { addImport, updateProgress, removeImport } = useBackupImport();
  const [databases, setDatabases] = useState<DatabaseInfo[]>([]);
  const [selectedDatabases, setSelectedDatabases] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [importing, setImporting] = useState(false);
  const [progress, setProgress] = useState(0);
  const [message, setMessage] = useState<{ type: 'success' | 'error' | 'info' | 'warning'; text: string } | null>(null);
  const [importFiles, setImportFiles] = useState<Record<string, File>>({}); // Her veritabanı için ayrı dosya
  const [bulkImportFiles, setBulkImportFiles] = useState<File[]>([]);

  useEffect(() => {
    loadDatabases();
  }, []);

  const loadDatabases = async () => {
    try {
      setLoading(true);
      const dbList = await getDatabases();
      // grafana_db'yi filtrele (grafana_vmware_db kalacak)
      const filteredDbList = dbList.filter(db => db.name !== 'grafana_db');
      setDatabases(filteredDbList);
      // Tüm veritabanlarını varsayılan olarak seç
      setSelectedDatabases(new Set(filteredDbList.map(db => db.name)));
    } catch (error: any) {
      setMessage({
        type: 'error',
        text: error.response?.data?.detail || t('backup.loadDatabasesError'),
      });
    } finally {
      setLoading(false);
    }
  };

  const handleSelectDatabase = (dbName: string) => {
    const newSelected = new Set(selectedDatabases);
    if (newSelected.has(dbName)) {
      newSelected.delete(dbName);
    } else {
      newSelected.add(dbName);
    }
    setSelectedDatabases(newSelected);
  };

  const handleSelectAll = () => {
    if (selectedDatabases.size === databases.length) {
      setSelectedDatabases(new Set());
    } else {
      setSelectedDatabases(new Set(databases.map(db => db.name)));
    }
  };

  const handleExportSingle = async (dbName: string) => {
    try {
      setExporting(true);
      setProgress(0);
      setMessage(null);

      const { blob, filename } = await exportDatabase(dbName, 'plain');
      
      downloadBlob(blob, filename);
      setProgress(100);
      setMessage({
        type: 'success',
        text: t('backup.exportSuccess', { db: getBackupDbDisplayName(dbName) }),
      });
    } catch (error: any) {
      setMessage({
        type: 'error',
        text: error.response?.data?.detail || t('backup.exportError'),
      });
    } finally {
      setExporting(false);
      setProgress(0);
    }
  };

  const handleExportSelected = async () => {
    if (selectedDatabases.size === 0) {
      setMessage({
        type: 'error',
        text: t('backup.noDatabaseSelected'),
      });
      return;
    }

    try {
      setExporting(true);
      setProgress(0);
      setMessage(null);

      const dbNames = Array.from(selectedDatabases);
      const { blob, filename } = await exportBulkDatabases(dbNames, 'plain');
      
      downloadBlob(blob, filename);
      setProgress(100);
      setMessage({
        type: 'success',
        text: t('backup.exportBulkSuccess', { count: dbNames.length }),
      });
    } catch (error: any) {
      setMessage({
        type: 'error',
        text: error.response?.data?.detail || t('backup.exportBulkError'),
      });
    } finally {
      setExporting(false);
      setProgress(0);
    }
  };

  const handleExportAll = async () => {
    try {
      setExporting(true);
      setProgress(0);
      setMessage(null);

      const dbNames = databases.map(db => db.name);
      const { blob, filename } = await exportBulkDatabases(dbNames, 'plain');
      
      downloadBlob(blob, filename);
      setProgress(100);
      setMessage({
        type: 'success',
        text: t('backup.exportAllSuccess', { count: dbNames.length }),
      });
    } catch (error: any) {
      setMessage({
        type: 'error',
        text: error.response?.data?.detail || t('backup.exportAllError'),
      });
    } finally {
      setExporting(false);
      setProgress(0);
    }
  };

  const handleImportFileChange = (dbName: string, event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (file) {
      setImportFiles(prev => ({
        ...prev,
        [dbName]: file
      }));
      setMessage(null);
    }
  };

  const handleBulkImportFilesChange = (event: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(event.target.files || []);
    setBulkImportFiles(files);
    setMessage(null);
  };

  // Notification ekleme fonksiyonu (localStorage'a yazar, AdminDashboard otomatik okur)
  const addNotification = (message: string, severity: 'success' | 'error' | 'info' | 'warning') => {
    try {
      const stored = localStorage.getItem('snackbarHistory');
      const history = stored ? JSON.parse(stored) : [];
      const newNotification = {
        message,
        severity,
        timestamp: new Date().toISOString()
      };
      history.push(newNotification);
      // Son 100 notification'ı tut
      const trimmedHistory = history.slice(-100);
      localStorage.setItem('snackbarHistory', JSON.stringify(trimmedHistory));
      // Storage event tetikle (AdminDashboard dinliyor)
      window.dispatchEvent(new StorageEvent('storage', {
        key: 'snackbarHistory',
        newValue: JSON.stringify(trimmedHistory)
      }));
    } catch (e) {
      console.error('Failed to add notification:', e);
    }
  };

  // Polling ile async import durumunu takip et
  const pollImportStatus = async (taskId: string, importId: string, dbName: string) => {
    let attempts = 0;
    const maxAttempts = 360; // 30 dakika (5 saniye aralıkla)
    const pollInterval = 5000; // 5 saniye
    const displayDb = getBackupDbDisplayName(dbName);

    const poll = async () => {
      try {
        const status = await getImportStatus(taskId);
        
        // Progress güncelle
        updateProgress(importId, {
          status: status.status === 'completed' ? 'completed' : status.status === 'error' ? 'error' : 'importing',
          progress: status.progress,
          message: status.message,
          errorCount: status.error_count,
        });
        setProgress(status.progress);
        
        if (status.status === 'completed') {
          // Kritik olmayan hatalar kontrolü
          const result = status.result;
          const nonCriticalErrors = result?.non_critical_errors || [];
          const errorCount = status.error_count || 0;
          
          let message: string;
          let notificationType: 'success' | 'warning' | 'info' = 'success';
          
          if (nonCriticalErrors.length > 0 && errorCount === 0) {
            // Sadece kritik olmayan hatalar varsa
            message = t('backup.importSuccessWithNonCriticalErrors', { 
              db: displayDb, 
              count: nonCriticalErrors.length 
            }) || `Database import completed: ${displayDb}. Note: ${nonCriticalErrors.length} non-critical errors (PostgreSQL version difference, data imported)`;
            notificationType = 'info';
          } else if (errorCount > 0) {
            // Kritik hatalar varsa
            message = t('backup.importSuccessWithErrors', { 
              db: displayDb, 
              count: errorCount 
            }) || `Import completed with ${errorCount} errors: ${displayDb}`;
            notificationType = 'warning';
          } else {
            // Tamamen başarılı
            message = t('backup.importSuccess', { db: displayDb }) || `Database import completed: ${displayDb}`;
            notificationType = 'success';
          }
          
          setMessage({ type: notificationType, text: message });
          addNotification(message, notificationType);
          
          // Dosyayı temizle
          setImportFiles(prev => {
            const newFiles = { ...prev };
            delete newFiles[dbName];
            return newFiles;
          });
          const fileInput = document.getElementById(`import-file-input-${dbName}`) as HTMLInputElement;
          if (fileInput) fileInput.value = '';
          
          setImporting(false);
          setTimeout(() => removeImport(importId), 3000);
          return;
        }
        
        if (status.status === 'error') {
          const errorMessage = status.message || t('backup.importError') || `Import failed: ${displayDb}`;
          setMessage({ type: 'error', text: errorMessage });
          addNotification(errorMessage, 'error');
          setImporting(false);
          setTimeout(() => removeImport(importId), 3000);
          return;
        }
        
        // Devam eden durumlar için tekrar poll
        attempts++;
        if (attempts < maxAttempts) {
          setTimeout(poll, pollInterval);
        } else {
          // Timeout
          const timeoutMsg = t('backup.importTimeout', { db: displayDb }) || `Import timeout: ${displayDb}`;
          setMessage({ type: 'error', text: timeoutMsg });
          updateProgress(importId, { status: 'error', progress: 100, message: timeoutMsg });
          setImporting(false);
          setTimeout(() => removeImport(importId), 3000);
        }
      } catch (error: any) {
        console.error('Poll error:', error);
        attempts++;
        if (attempts < maxAttempts) {
          setTimeout(poll, pollInterval);
        } else {
          const errorMessage = t('backup.importError') || `Import failed: ${displayDb}`;
          setMessage({ type: 'error', text: errorMessage });
          updateProgress(importId, { status: 'error', progress: 100, message: errorMessage });
          setImporting(false);
          setTimeout(() => removeImport(importId), 3000);
        }
      }
    };
    
    poll();
  };

  const handleImportSingle = async (dbName: string) => {
    const importFile = importFiles[dbName];
    if (!importFile) {
      setMessage({
        type: 'error',
        text: t('backup.noFileSelected'),
      });
      return;
    }

    const displayDb = getBackupDbDisplayName(dbName);

    // Import ID oluştur
    const importId = `import-${dbName}-${Date.now()}`;
    
    try {
      setImporting(true);
      setProgress(5);
      setMessage({
        type: 'info',
        text: t('backup.importStarting', { db: displayDb }) || `Importing ${displayDb}...`,
      });

      // Import başladı - context'e ekle
      addImport(importId, {
        dbName: displayDb,
        filename: importFile.name,
        importId,
        startTime: Date.now(),
      });
      
      updateProgress(importId, {
        status: 'importing',
        progress: 5,
        message: `Uploading ${displayDb}...`,
      });

      // Import başladı notification
      addNotification(
        t('backup.importStarted', { db: displayDb }) || `Database import started: ${displayDb}`,
        'info'
      );

      // Async import başlat (varsayılan olarak async_mode=true)
      const result: ImportResult = await importDatabase(dbName, importFile, true, language);
      
      if (result.async && result.task_id) {
        // Async mode: Polling ile durumu takip et
        setMessage({
          type: 'info',
          text: t('backup.importQueued', { db: displayDb }) || `Import queued: ${displayDb}`,
        });
        updateProgress(importId, {
          status: 'importing',
          progress: 10,
          message: `Import queued: ${displayDb}`,
        });
        
        // Polling başlat
        pollImportStatus(result.task_id, importId, dbName);
        return; // Polling devam edecek, fonksiyondan çık
      }
      
      // Sync mode (geriye uyumluluk): Sonuç direkt geldi
      setProgress(90);
      
      if (result.success) {
        setProgress(100);
        
        // Kritik olmayan hatalar kontrolü
        const nonCriticalErrors = (result as any).non_critical_errors || [];
        const errorCount = result.error_count || 0;
        
        let message: string;
        let notificationType: 'success' | 'warning' | 'info' = 'success';
        
        if (nonCriticalErrors.length > 0 && errorCount === 0) {
          // Sadece kritik olmayan hatalar varsa
          message = t('backup.importSuccessWithNonCriticalErrors', { 
            db: displayDb, 
            count: nonCriticalErrors.length 
          }) || `Database import completed: ${displayDb}. Note: ${nonCriticalErrors.length} non-critical errors (PostgreSQL version difference, data imported)`;
          notificationType = 'info';
        } else if (errorCount > 0) {
          // Kritik hatalar varsa
          message = t('backup.importSuccessWithErrors', { 
            db: displayDb, 
            count: errorCount 
          }) || `Import completed with ${errorCount} errors: ${displayDb}`;
          notificationType = 'warning';
        } else {
          // Tamamen başarılı
          message = t('backup.importSuccess', { db: displayDb }) || `Database import completed: ${displayDb}`;
          notificationType = 'success';
        }
        
        setMessage({ type: notificationType, text: message });
        updateProgress(importId, { status: 'completed', progress: 100, message, errorCount });
        addNotification(message, notificationType);
        
        // Dosyayı temizle
        setImportFiles(prev => {
          const newFiles = { ...prev };
          delete newFiles[dbName];
          return newFiles;
        });
        const fileInput = document.getElementById(`import-file-input-${dbName}`) as HTMLInputElement;
        if (fileInput) fileInput.value = '';
        
        setImporting(false);
        setTimeout(() => {
          setProgress(0);
          removeImport(importId);
        }, 3000);
      } else {
        setProgress(100);
        const errorMessage = result.message || t('backup.importError') || `Import failed: ${displayDb}`;
        setMessage({ type: 'error', text: errorMessage });
        updateProgress(importId, { status: 'error', progress: 100, message: errorMessage });
        addNotification(errorMessage, 'error');
        setImporting(false);
        setTimeout(() => {
          setProgress(0);
          removeImport(importId);
        }, 3000);
      }
    } catch (error: any) {
      setProgress(100);
      const errorMessage = error.response?.data?.detail || t('backup.importError') || `Import failed: ${displayDb}`;
      
      setMessage({
        type: 'error',
        text: errorMessage,
      });
      
      // Context'e hata olarak işaretle
      updateProgress(importId, {
        status: 'error',
        progress: 100,
        message: errorMessage,
      });
      
      // Import hata notification
      addNotification(errorMessage, 'error');
      
      // 3 saniye sonra context'ten kaldır
      setTimeout(() => {
        removeImport(importId);
      }, 3000);
      
      setImporting(false);
      setTimeout(() => setProgress(0), 2000);
    }
    // Not: finally bloğu kaldırıldı çünkü async mode'da polling devam ediyor
    // Sync mode ve error durumlarında setImporting(false) yukarıda yapılıyor
  };

  const handleImportBulk = async () => {
    if (bulkImportFiles.length === 0) {
      setMessage({
        type: 'error',
        text: t('backup.noFilesSelected'),
      });
      return;
    }

    try {
      setImporting(true);
      setProgress(10);
      setMessage({
        type: 'info',
        text: t('backup.importBulkStarting') || 'Starting bulk import...',
      });

      // Bulk import başladı notification
      addNotification(
        t('backup.importBulkStarted') || `Bulk import started: ${bulkImportFiles.length} file(s)`,
        'info'
      );

      const result: BulkImportResult = await importBulkDatabases(bulkImportFiles);
      
      setProgress(90);
      
      if (result.success) {
        setProgress(100);
        const message = t('backup.importBulkSuccess', { 
          success: result.success_count, 
          total: result.total 
        }) || `Bulk import completed: ${result.success_count}/${result.total} successful`;
        
        setMessage({
          type: 'success',
          text: message,
        });
        
        // Bulk import tamamlandı notification
        addNotification(message, 'success');
        
        setBulkImportFiles([]);
        // Reset file input
        const fileInput = document.getElementById('bulk-import-file-input') as HTMLInputElement;
        if (fileInput) fileInput.value = '';
      } else {
        setProgress(100);
        const errorMessage = result.message || t('backup.importBulkError') || 'Bulk import failed';
        
        setMessage({
          type: 'error',
          text: errorMessage,
        });
        
        // Bulk import başarısız notification
        addNotification(errorMessage, 'error');
      }
    } catch (error: any) {
      setProgress(100);
      const errorMessage = error.response?.data?.detail || t('backup.importBulkError') || 'Bulk import failed';
      
      setMessage({
        type: 'error',
        text: errorMessage,
      });
      
      // Bulk import hata notification
      addNotification(errorMessage, 'error');
    } finally {
      setImporting(false);
      // Progress'i biraz bekletip sıfırla (kullanıcı görebilsin)
      setTimeout(() => {
        setProgress(0);
      }, 2000);
    }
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
      <Typography variant="h6" gutterBottom>
        {t('backup.title')}
      </Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 3 }}>
        {t('backup.description')}
      </Typography>

      {message && (
        <Alert 
          severity={message.type === 'error' ? 'error' : message.type === 'info' ? 'info' : 'success'} 
          sx={{ mb: 2 }} 
          onClose={() => setMessage(null)}
        >
          {message.text}
        </Alert>
      )}

      {(exporting || importing) && (
        <Box sx={{ mb: 2 }}>
          <LinearProgress 
            variant={progress > 0 ? "determinate" : "indeterminate"} 
            value={progress}
            sx={{ mb: 1 }}
          />
          {message && (
            <Typography variant="body2" color={message.type === 'error' ? 'error' : message.type === 'success' ? 'success.main' : 'text.secondary'}>
              {message.text}
            </Typography>
          )}
        </Box>
      )}

      {/* Database List */}
      <Paper
        sx={{
          p: 3,
          mb: 3,
          bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
          border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}`,
        }}
      >
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
          <Typography variant="h6">
            {t('backup.databases')}
          </Typography>
          <Button
            size="small"
            onClick={handleSelectAll}
            startIcon={selectedDatabases.size === databases.length ? <CheckBox /> : <CheckBoxOutlineBlank />}
          >
            {selectedDatabases.size === databases.length ? t('backup.deselectAll') : t('backup.selectAll')}
          </Button>
        </Box>
        
        <List>
          {databases.map((db) => (
            <ListItem key={db.name} sx={{ px: 0 }}>
              <FormControlLabel
                control={
                  <Checkbox
                    checked={selectedDatabases.has(db.name)}
                    onChange={() => handleSelectDatabase(db.name)}
                  />
                }
                label={
                  <Box>
                    <Typography variant="body1">{getBackupDbDisplayName(db.name)}</Typography>
                    <Typography variant="body2" color="text.secondary">
                      {db.description}
                    </Typography>
                  </Box>
                }
              />
              <Button
                size="small"
                variant="outlined"
                startIcon={<CloudDownload />}
                onClick={() => handleExportSingle(db.name)}
                disabled={exporting}
                sx={{ ml: 'auto' }}
              >
                {t('backup.export')}
              </Button>
            </ListItem>
          ))}
        </List>
      </Paper>

      {/* Export Section */}
      <Paper
        sx={{
          p: 3,
          mb: 3,
          bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
          border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}`,
        }}
      >
        <Typography variant="h6" gutterBottom>
          {t('backup.exportSection')}
        </Typography>
        <Stack direction="row" spacing={2} sx={{ mt: 2 }}>
          <Button
            variant="contained"
            startIcon={<CloudDownload />}
            onClick={handleExportSelected}
            disabled={exporting || selectedDatabases.size === 0}
          >
            {t('backup.exportSelected')} ({selectedDatabases.size})
          </Button>
          <Button
            variant="contained"
            startIcon={<CloudDownload />}
            onClick={handleExportAll}
            disabled={exporting}
          >
            {t('backup.exportAll')}
          </Button>
        </Stack>
      </Paper>

      <Divider sx={{ my: 3 }} />

      {/* Import Section - Single */}
      <Paper
        sx={{
          p: 3,
          mb: 3,
          bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
          border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}`,
        }}
      >
        <Typography variant="h6" gutterBottom>
          {t('backup.importSection')}
        </Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          {t('backup.importSingleDescription')}
        </Typography>

        <List>
          {databases.map((db) => (
            <ListItem key={db.name} sx={{ px: 0, flexDirection: 'column', alignItems: 'stretch', mb: 2 }}>
              <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1 }}>
                <Box sx={{ flex: 1 }}>
                  <Typography variant="body1">{getBackupDbDisplayName(db.name)}</Typography>
                  <Typography variant="body2" color="text.secondary">
                    {db.description}
                  </Typography>
                </Box>
              </Box>
              <Box sx={{ display: 'flex', gap: 2, alignItems: 'center' }}>
                <input
                  id={`import-file-input-${db.name}`}
                  type="file"
                  accept=".sql.gz,.gz,.dump"
                  onChange={(e) => handleImportFileChange(db.name, e)}
                  style={{ display: 'none' }}
                />
                <label htmlFor={`import-file-input-${db.name}`}>
                  <Button 
                    variant="outlined" 
                    component="span" 
                    disabled={importing}
                    size="small"
                  >
                    {t('backup.selectFile')}
                  </Button>
                </label>
                {importFiles[db.name] && (
                  <Typography variant="body2" sx={{ flex: 1 }}>
                    {importFiles[db.name].name}
                  </Typography>
                )}
                <Button
                  variant="contained"
                  startIcon={<CloudUpload />}
                  onClick={() => handleImportSingle(db.name)}
                  disabled={importing || !importFiles[db.name]}
                  size="small"
                >
                  {t('backup.import')}
                </Button>
              </Box>
            </ListItem>
          ))}
        </List>
      </Paper>

      {/* Import Section - Bulk */}
      <Paper
        sx={{
          p: 3,
          bgcolor: theme.palette.mode === 'dark' ? theme.palette.grey[800] : theme.palette.background.paper,
          border: `1px solid ${theme.palette.mode === 'dark' ? theme.palette.grey[700] : theme.palette.grey[300]}`,
        }}
      >
        <Typography variant="h6" gutterBottom>
          {t('backup.importBulkSection')}
        </Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          {t('backup.importBulkDescription')}
        </Typography>
        
        <Box sx={{ display: 'flex', gap: 2, alignItems: 'center', mb: 2 }}>
          <input
            id="bulk-import-file-input"
            type="file"
            accept=".zip,.sql.gz,.gz,.dump"
            multiple
            onChange={handleBulkImportFilesChange}
            style={{ display: 'none' }}
          />
          <label htmlFor="bulk-import-file-input">
            <Button variant="outlined" component="span" disabled={importing}>
              {t('backup.selectFiles')}
            </Button>
          </label>
          {bulkImportFiles.length > 0 && (
            <Typography variant="body2">
              {t('backup.filesSelected', { count: bulkImportFiles.length })}
            </Typography>
          )}
        </Box>

        {bulkImportFiles.length > 0 && (
          <Box sx={{ mb: 2 }}>
            <Typography variant="body2" sx={{ mb: 1 }}>
              {t('backup.selectedFiles')}:
            </Typography>
            <List dense>
              {bulkImportFiles.map((file, index) => (
                <ListItem key={index}>
                  <Typography variant="body2">{file.name}</Typography>
                </ListItem>
              ))}
            </List>
          </Box>
        )}

        <Button
          variant="contained"
          startIcon={<CloudUpload />}
          onClick={handleImportBulk}
          disabled={importing || bulkImportFiles.length === 0}
        >
          {t('backup.importBulk')}
        </Button>
      </Paper>
    </Box>
  );
};

export default BackupSection;

