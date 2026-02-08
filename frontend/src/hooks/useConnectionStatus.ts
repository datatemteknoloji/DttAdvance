import { useState, useEffect, useCallback, useRef } from 'react';
import { connectionStatusService, ConnectionStatus } from '../services/connectionStatusService';

interface UseConnectionStatusReturn {
  statuses: ConnectionStatus[];
  disconnectedCount: number;
  disconnectedVcenters: ConnectionStatus[];
  isLoading: boolean;
  refresh: () => Promise<void>;
}

/**
 * vCenter bağlantı durumu için hook
 * Health check: 1 dakikada bir
 * Full refresh: 5 dakikada bir (callback ile)
 */
export const useConnectionStatus = (
  onFullRefresh?: () => void
): UseConnectionStatusReturn => {
  const [statuses, setStatuses] = useState<ConnectionStatus[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const onFullRefreshRef = useRef(onFullRefresh);

  // Callback ref'ini güncelle
  useEffect(() => {
    onFullRefreshRef.current = onFullRefresh;
  }, [onFullRefresh]);

  // Status güncellemelerini dinle
  useEffect(() => {
    const unsubscribe = connectionStatusService.addStatusListener((newStatuses) => {
      setStatuses(newStatuses);
      setIsLoading(false);
    });

    // İlk yükleme
    connectionStatusService.refresh().then((initialStatuses) => {
      setStatuses(initialStatuses);
      setIsLoading(false);
    });

    return unsubscribe;
  }, []);

  // Health check'i başlat
  useEffect(() => {
    connectionStatusService.startHealthCheck();

    return () => {
      connectionStatusService.stopHealthCheck();
    };
  }, []);

  // Full refresh'i başlat (eğer callback verilmişse)
  useEffect(() => {
    if (onFullRefreshRef.current) {
      connectionStatusService.startFullRefresh(() => {
        onFullRefreshRef.current?.();
      });
    }

    return () => {
      connectionStatusService.stopFullRefresh();
    };
  }, []);

  // Manuel yenileme
  const refresh = useCallback(async () => {
    setIsLoading(true);
    try {
      await connectionStatusService.refresh();
    } finally {
      setIsLoading(false);
    }
  }, []);

  const disconnectedCount = statuses.filter(s => !s.connected).length;
  const disconnectedVcenters = statuses.filter(s => !s.connected);

  return {
    statuses,
    disconnectedCount,
    disconnectedVcenters,
    isLoading,
    refresh,
  };
};


