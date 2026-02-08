/**
 * Backup API Service
 * Veritabanı backup/restore işlemleri için API çağrıları
 */
import api from './api';

export interface DatabaseInfo {
  name: string;
  host: string;
  port: number;
  dbname: string;
  description: string;
}

export interface BulkExportRequest {
  database_names: string[];
  format_type?: string;
  compress?: boolean;
}

export interface ImportResult {
  success: boolean;
  message: string;
  error_count?: number;
  errors?: string[];
  non_critical_errors?: string[];
  async?: boolean;
  task_id?: string;
  status_url?: string;
}

export interface ImportStatusResult {
  task_id: string;
  db_name?: string;
  status: 'queued' | 'importing' | 'completed' | 'error' | 'pending';
  progress: number;
  message: string;
  error_count?: number;
  non_critical_errors?: string[];
  result?: {
    success: boolean;
    message?: string;
    error_count?: number;
    non_critical_errors?: string[];
    errors?: string[];
    warnings?: string[];
  };
  updated_at?: string;
}

export interface BulkImportResult {
  success: boolean;
  message: string;
  total: number;
  success_count: number;
  failed_count: number;
  results: Array<{
    filename: string;
    database_name?: string;
    success: boolean;
    message: string;
    error_count?: number;
    errors?: string[];
  }>;
}

/**
 * Veritabanı listesini getir
 */
export const getDatabases = async (): Promise<DatabaseInfo[]> => {
  const response = await api.get<DatabaseInfo[]>('/backup/databases');
  return response.data;
};

/**
 * Tek veritabanını export et
 */
export const exportDatabase = async (dbName: string, formatType: string = 'plain'): Promise<{ blob: Blob; filename: string }> => {
  const response = await api.post(`/backup/export/${dbName}?format_type=${formatType}`, {}, {
    responseType: 'blob',
  });
  
  // Content-Disposition header'ından dosya adını al (case-insensitive)
  const contentDisposition = response.headers['content-disposition'] || response.headers['Content-Disposition'];
  let filename = `${dbName}_backup.sql.gz`; // Default fallback
  if (contentDisposition) {
    const filenameMatch = contentDisposition.match(/filename[^;=\n]*=((['"]).*?\2|[^;\n]*)/);
    if (filenameMatch) {
      filename = filenameMatch[1].replace(/['"]/g, '');
    }
  }
  
  return { blob: response.data, filename };
};

/**
 * Birden fazla veritabanını export et (ZIP arşivi)
 */
export const exportBulkDatabases = async (dbNames: string[], formatType: string = 'plain'): Promise<{ blob: Blob; filename: string }> => {
  const response = await api.post('/backup/export/bulk', {
    database_names: dbNames,
    format_type: formatType,
    compress: formatType === 'plain', // Plain format için compress
  }, {
    responseType: 'blob',
  });
  
  // Content-Disposition header'ından dosya adını al (case-insensitive)
  const contentDisposition = response.headers['content-disposition'] || response.headers['Content-Disposition'];
  let filename = `datacop_bulk_backup.zip`; // Default fallback
  if (contentDisposition) {
    const filenameMatch = contentDisposition.match(/filename[^;=\n]*=((['"]).*?\2|[^;\n]*)/);
    if (filenameMatch) {
      filename = filenameMatch[1].replace(/['"]/g, '');
    }
  }
  
  return { blob: response.data, filename };
};

/**
 * Tek veritabanına backup'ı import et (asenkron mod varsayılan)
 */
export const importDatabase = async (
  dbName: string, 
  file: File, 
  asyncMode: boolean = true,
  language: string = 'tr'
): Promise<ImportResult> => {
  const formData = new FormData();
  formData.append('file', file);
  
  const response = await api.post<ImportResult>(
    `/backup/import/${dbName}?async_mode=${asyncMode}&language=${language}`, 
    formData, 
    {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
      timeout: asyncMode ? 30000 : 600000, // Async: 30 saniye (sadece task başlatma), Sync: 10 dakika
    }
  );
  return response.data;
};

/**
 * Asenkron import işleminin durumunu getir
 */
export const getImportStatus = async (taskId: string): Promise<ImportStatusResult> => {
  const response = await api.get<ImportStatusResult>(`/backup/import/status/${taskId}`);
  return response.data;
};

/**
 * Birden fazla veritabanına backup'ı import et
 */
export const importBulkDatabases = async (files: File[]): Promise<BulkImportResult> => {
  const formData = new FormData();
  files.forEach((file) => {
    formData.append('files', file);
  });
  
  const response = await api.post<BulkImportResult>('/backup/import/bulk', formData, {
    headers: {
      'Content-Type': 'multipart/form-data',
    },
    timeout: 1800000, // 30 dakika timeout (bulk import işlemi çok uzun sürebilir)
  });
  return response.data;
};

/**
 * Blob'u dosya olarak indir
 */
export const downloadBlob = (blob: Blob, filename: string): void => {
  const url = window.URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  window.URL.revokeObjectURL(url);
};

