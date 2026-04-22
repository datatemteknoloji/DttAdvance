import { useState, useEffect, useCallback } from 'react';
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
 * Bu hook sadece connection-status polling owner'ıdır.
 */
export const useConnectionStatus = (): UseConnectionStatusReturn => {
  const [statuses, setStatuses] = useState<ConnectionStatus[]>([]);
  const [isLoading, setIsLoading] = useState(true);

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


