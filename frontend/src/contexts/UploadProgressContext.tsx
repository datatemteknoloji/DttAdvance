import React, { createContext, useContext, useState, useCallback } from 'react';

interface UploadInfo {
  vmId: number;
  vmName: string;
  uploadId: string;
}

interface UploadProgress {
  status: 'uploading' | 'completed' | 'error' | 'cancelled';
  progress: number;
  message: string;
}

interface UploadProgressContextType {
  activeUploads: Map<string, UploadInfo>;
  uploadProgresses: Map<string, UploadProgress>;
  addUpload: (uploadId: string, info: UploadInfo) => void;
  updateProgress: (uploadId: string, progress: UploadProgress) => void;
  removeUpload: (uploadId: string) => void;
}

const UploadProgressContext = createContext<UploadProgressContextType | undefined>(undefined);

export const UploadProgressProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [activeUploads, setActiveUploads] = useState<Map<string, UploadInfo>>(new Map());
  const [uploadProgresses, setUploadProgresses] = useState<Map<string, UploadProgress>>(new Map());

  const addUpload = useCallback((uploadId: string, info: UploadInfo) => {
    setActiveUploads(prev => {
      const newMap = new Map(prev);
      newMap.set(uploadId, info);
      return newMap;
    });
  }, []);

  const updateProgress = useCallback((uploadId: string, progress: UploadProgress) => {
    setUploadProgresses(prev => {
      const newMap = new Map(prev);
      newMap.set(uploadId, progress);
      return newMap;
    });
  }, []);

  const removeUpload = useCallback((uploadId: string) => {
    setActiveUploads(prev => {
      const newMap = new Map(prev);
      newMap.delete(uploadId);
      return newMap;
    });
    setUploadProgresses(prev => {
      const newMap = new Map(prev);
      newMap.delete(uploadId);
      return newMap;
    });
  }, []);

  return (
    <UploadProgressContext.Provider
      value={{
        activeUploads,
        uploadProgresses,
        addUpload,
        updateProgress,
        removeUpload,
      }}
    >
      {children}
    </UploadProgressContext.Provider>
  );
};

export const useUploadProgress = () => {
  const context = useContext(UploadProgressContext);
  if (!context) {
    throw new Error('useUploadProgress must be used within UploadProgressProvider');
  }
  return context;
};

