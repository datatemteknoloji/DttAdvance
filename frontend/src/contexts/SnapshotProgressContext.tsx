import React, { createContext, useContext, useState, useCallback } from 'react';

export interface SnapshotInfo {
  vmId: number;
  vmName: string;
  snapshotName: string;
  taskId: string;
}

// Backend pyvmomi_adapter snapshot task progress'i 'running' / 'creating' /
// 'queued' state'lerinde Redis'e yazıyor; FE'de hepsini "in-progress"
// olarak ele alıyoruz. Final status'lar: completed / error / cancelled.
export type SnapshotStatus =
  | 'starting'
  | 'connecting'
  | 'creating'
  | 'running'
  | 'completed'
  | 'error'
  | 'cancelled';

export interface SnapshotProgress {
  status: SnapshotStatus;
  progress: number;
  message: string;
  snapshot_name?: string;
  vm_id?: number;
}

interface SnapshotProgressContextType {
  activeSnapshots: Map<string, SnapshotInfo>;
  snapshotProgresses: Map<string, SnapshotProgress>;
  addSnapshot: (taskId: string, info: SnapshotInfo) => void;
  updateProgress: (taskId: string, progress: SnapshotProgress) => void;
  removeSnapshot: (taskId: string) => void;
}

const SnapshotProgressContext = createContext<SnapshotProgressContextType | undefined>(undefined);

export const SnapshotProgressProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [activeSnapshots, setActiveSnapshots] = useState<Map<string, SnapshotInfo>>(new Map());
  const [snapshotProgresses, setSnapshotProgresses] = useState<Map<string, SnapshotProgress>>(new Map());

  const addSnapshot = useCallback((taskId: string, info: SnapshotInfo) => {
    setActiveSnapshots(prev => {
      const newMap = new Map(prev);
      newMap.set(taskId, info);
      return newMap;
    });
  }, []);

  const updateProgress = useCallback((taskId: string, progress: SnapshotProgress) => {
    setSnapshotProgresses(prev => {
      const newMap = new Map(prev);
      newMap.set(taskId, progress);
      return newMap;
    });
  }, []);

  const removeSnapshot = useCallback((taskId: string) => {
    setActiveSnapshots(prev => {
      const newMap = new Map(prev);
      newMap.delete(taskId);
      return newMap;
    });
    setSnapshotProgresses(prev => {
      const newMap = new Map(prev);
      newMap.delete(taskId);
      return newMap;
    });
  }, []);

  return (
    <SnapshotProgressContext.Provider
      value={{
        activeSnapshots,
        snapshotProgresses,
        addSnapshot,
        updateProgress,
        removeSnapshot,
      }}
    >
      {children}
    </SnapshotProgressContext.Provider>
  );
};

export const useSnapshotProgress = () => {
  const context = useContext(SnapshotProgressContext);
  if (!context) {
    throw new Error('useSnapshotProgress must be used within a SnapshotProgressProvider');
  }
  return context;
};


