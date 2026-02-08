import React, { createContext, useContext, useState, useCallback } from 'react';

interface ImportInfo {
  dbName: string;
  filename: string;
  importId: string;
  startTime: number; // Timestamp olarak sakla (Date objesi serialize edilemez)
}

interface ImportProgress {
  status: 'importing' | 'completed' | 'error';
  progress: number;
  message: string;
  errorCount?: number;
  warningsCount?: number;
}

interface BackupImportContextType {
  activeImports: Map<string, ImportInfo>;
  importProgresses: Map<string, ImportProgress>;
  addImport: (importId: string, info: ImportInfo) => void;
  updateProgress: (importId: string, progress: ImportProgress) => void;
  removeImport: (importId: string) => void;
}

const BackupImportContext = createContext<BackupImportContextType | undefined>(undefined);

export const BackupImportProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [activeImports, setActiveImports] = useState<Map<string, ImportInfo>>(new Map());
  const [importProgresses, setImportProgresses] = useState<Map<string, ImportProgress>>(new Map());

  const addImport = useCallback((importId: string, info: ImportInfo) => {
    setActiveImports(prev => {
      const newMap = new Map(prev);
      newMap.set(importId, info);
      return newMap;
    });
    // Initial progress
    setImportProgresses(prev => {
      const newMap = new Map(prev);
      newMap.set(importId, {
        status: 'importing',
        progress: 10,
        message: `Importing ${info.dbName}...`,
      });
      return newMap;
    });
  }, []);

  const updateProgress = useCallback((importId: string, progress: ImportProgress) => {
    setImportProgresses(prev => {
      const newMap = new Map(prev);
      newMap.set(importId, progress);
      return newMap;
    });
  }, []);

  const removeImport = useCallback((importId: string) => {
    setActiveImports(prev => {
      const newMap = new Map(prev);
      newMap.delete(importId);
      return newMap;
    });
    setImportProgresses(prev => {
      const newMap = new Map(prev);
      newMap.delete(importId);
      return newMap;
    });
  }, []);

  return (
    <BackupImportContext.Provider
      value={{
        activeImports,
        importProgresses,
        addImport,
        updateProgress,
        removeImport,
      }}
    >
      {children}
    </BackupImportContext.Provider>
  );
};

export const useBackupImport = () => {
  const context = useContext(BackupImportContext);
  if (!context) {
    throw new Error('useBackupImport must be used within BackupImportProvider');
  }
  return context;
};

