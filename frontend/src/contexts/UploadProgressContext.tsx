import React, { createContext, useContext, useState, useCallback, useEffect, useRef } from 'react';
import api from '../services/api';

interface UploadInfo {
  vmId: number;
  vmName: string;
  uploadId: string;
}

export interface UploadProgress {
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

// Polling sıklığı: küçük değer = daha responsive UI ama daha çok request.
// 3 saniye, dakikada 20 request/upload (rate-limit whitelist'te olsa bile mantıklı bir sınır).
const POLL_INTERVAL_MS = 3000;
// Final status (completed/error/cancelled) sonrası kullanıcının görmesi için bekleme süresi.
const REMOVE_AFTER_FINAL_MS = 3000;

const FINAL_STATUSES: ReadonlyArray<UploadProgress['status']> = ['completed', 'error', 'cancelled'];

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

  // Final status sonrası "in-flight" auto-remove timer'larını izlemek için ref;
  // aynı uploadId için birden fazla timer açılmasını engeller.
  const removalTimersRef = useRef<Map<string, ReturnType<typeof setTimeout>>>(new Map());
  // Polling sırasında progress endpoint'inin döndürdüğü en son status'ü izlemek için ref —
  // Map state'inin asenkron güncellenmesinden bağımsız tutuyoruz ki "FINAL'a ulaştı, polling
  // skip edilsin" kararını her zaman doğru verebilelim.
  const knownStatusRef = useRef<Map<string, UploadProgress['status']>>(new Map());

  useEffect(() => {
    if (activeUploads.size === 0) {
      return;
    }

    let cancelled = false;

    const tick = async () => {
      // Aktif upload listesinin anlık snapshot'unu kullan; pollerken ekleme/çıkarma olabilir.
      const entries = Array.from(activeUploads.entries());
      for (const [uploadId] of entries) {
        if (cancelled) return;

        const known = knownStatusRef.current.get(uploadId);
        if (known && FINAL_STATUSES.includes(known)) {
          // Final status'e ulaşmış upload için artık polling yapma; auto-remove timer'ı kendisi temizler.
          continue;
        }

        try {
          const response = await api.get(`/vms/upload-iso/${uploadId}/progress`);
          const progress = response.data as UploadProgress;
          if (cancelled) return;

          knownStatusRef.current.set(uploadId, progress.status);
          updateProgress(uploadId, progress);

          if (FINAL_STATUSES.includes(progress.status) && !removalTimersRef.current.has(uploadId)) {
            const timer = setTimeout(() => {
              removalTimersRef.current.delete(uploadId);
              knownStatusRef.current.delete(uploadId);
              removeUpload(uploadId);
            }, REMOVE_AFTER_FINAL_MS);
            removalTimersRef.current.set(uploadId, timer);
          }
        } catch (err) {
          // 404'ler in-memory state'in worker'lar arası paylaşılmamasından kaynaklanabiliyor;
          // kullanıcıya bağırmadan sessizce geç (Dalga 2'de Redis'e taşınınca düzelir).
          // eslint-disable-next-line no-console
          console.debug(`[UploadProgress] poll error for ${uploadId}:`, err);
        }
      }
    };

    // İlk tick'i interval'dan önce hemen çalıştır ki kullanıcı 3 sn beklemesin.
    tick();
    const interval = setInterval(tick, POLL_INTERVAL_MS);

    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, [activeUploads, updateProgress, removeUpload]);

  // Provider unmount olursa pending timer'ları sızdırma.
  useEffect(() => {
    const timers = removalTimersRef.current;
    return () => {
      timers.forEach((timer) => clearTimeout(timer));
      timers.clear();
    };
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
