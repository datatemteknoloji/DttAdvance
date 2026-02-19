import api from './api';

export interface ConnectionStatus {
  vcenter_id: number;
  vcenter_name: string;
  hostname: string;
  connected: boolean;
  status: string;
  version?: string;
  error?: string;
}

type ConnectionStatusCallback = (statuses: ConnectionStatus[]) => void;
type ConnectionChangeCallback = (disconnectedCount: number, previousCount: number) => void;

class ConnectionStatusService {
  private healthCheckInterval: NodeJS.Timeout | null = null;
  private fullRefreshInterval: NodeJS.Timeout | null = null;
  private statusListeners: Set<ConnectionStatusCallback> = new Set();
  private changeListeners: Set<ConnectionChangeCallback> = new Set();
  private currentStatuses: ConnectionStatus[] = [];
  private previousDisconnectedCount: number = 0;
  private isPolling = false;

  /**
   * Health check - sadece connection status kontrolü (hafif)
   * Her 1 dakikada bir çalışır
   */
  startHealthCheck(): void {
    if (this.healthCheckInterval) {
      return; // Zaten çalışıyor
    }

    // İlk kontrolü hemen yap
    this.performHealthCheck();

    // Sonra her 1 dakikada bir kontrol et
    this.healthCheckInterval = setInterval(() => {
      this.performHealthCheck();
    }, 60000); // 1 dakika = 60000 ms
  }

  /**
   * Tam yenileme - tüm dashboard verilerini yenile
   * Her 5 dakikada bir çalışır
   */
  startFullRefresh(onRefresh: () => void): void {
    if (this.fullRefreshInterval) {
      return; // Zaten çalışıyor
    }

    // Her 5 dakikada bir tam yenileme
    this.fullRefreshInterval = setInterval(() => {
      onRefresh();
    }, 300000); // 5 dakika = 300000 ms
  }

  /**
   * Health check'i durdur
   */
  stopHealthCheck(): void {
    if (this.healthCheckInterval) {
      clearInterval(this.healthCheckInterval);
      this.healthCheckInterval = null;
    }
  }

  /**
   * Tam yenilemeyi durdur
   */
  stopFullRefresh(): void {
    if (this.fullRefreshInterval) {
      clearInterval(this.fullRefreshInterval);
      this.fullRefreshInterval = null;
    }
  }

  /**
   * Tüm polling'i durdur
   */
  stop(): void {
    this.stopHealthCheck();
    this.stopFullRefresh();
    this.isPolling = false;
  }

  /**
   * Health check performansı - sadece connection status
   */
  private async performHealthCheck(): Promise<void> {
    if (this.isPolling) {
      return; // Zaten bir kontrol devam ediyor
    }

    this.isPolling = true;
    try {
      // Timeout ekle - 10 saniye içinde cevap gelmezse mevcut state'i koru
      const response = await Promise.race([
        api.get<ConnectionStatus[]>('/vcenters/connection-statuses'),
        new Promise<{ data: ConnectionStatus[] }>((_, reject) => 
          setTimeout(() => reject(new Error('Connection status check timeout')), 10000)
        )
      ]) as { data: ConnectionStatus[] };
      
      const statuses = response.data || [];
      
      // Önceki durumla karşılaştır
      const disconnectedCount = statuses.filter(s => !s.connected).length;
      const previousCount = this.previousDisconnectedCount;
      
      // Durum değiştiyse event yayınla
      if (disconnectedCount !== previousCount) {
        this.previousDisconnectedCount = disconnectedCount;
        this.notifyChangeListeners(disconnectedCount, previousCount);
      }

      // Durumları güncelle ve dinleyicilere bildir
      this.currentStatuses = statuses;
      this.notifyStatusListeners(statuses);
    } catch (error: any) {
      console.error('Connection status health check failed:', error);
      // 401 Session timeout hatası için hata fırlat (API interceptor handle edecek)
      if (error.response?.status === 401 && error.response?.data?.error_code === 'SESSION_TIMEOUT') {
        throw error; // Hata fırlat, API interceptor logout yapacak
      }
      // CRITICAL: Diğer hatalar için mevcut durumu koru - uygulama çalışmaya devam etmeli
      // Timeout veya vCenter hatası durumunda mevcut state korunur, uygulama etkilenmez
    } finally {
      this.isPolling = false;
    }
  }

  /**
   * Manuel yenileme - hem health check hem de callback'i tetikle
   */
  async refresh(): Promise<ConnectionStatus[]> {
    try {
      // Timeout ekle - 10 saniye içinde cevap gelmezse mevcut state'i koru
      const response = await Promise.race([
        api.get<ConnectionStatus[]>('/vcenters/connection-statuses'),
        new Promise<{ data: ConnectionStatus[] }>((_, reject) => 
          setTimeout(() => reject(new Error('Connection status refresh timeout')), 10000)
        )
      ]) as { data: ConnectionStatus[] };
      
      const statuses = response.data || [];
      
      const disconnectedCount = statuses.filter(s => !s.connected).length;
      const previousCount = this.previousDisconnectedCount;
      
      if (disconnectedCount !== previousCount) {
        this.previousDisconnectedCount = disconnectedCount;
        this.notifyChangeListeners(disconnectedCount, previousCount);
      }

      this.currentStatuses = statuses;
      this.notifyStatusListeners(statuses);
      
      return statuses;
    } catch (error: any) {
      console.error('Connection status refresh failed:', error);
      // 401 Session timeout hatası için hata fırlat (API interceptor handle edecek)
      if (error.response?.status === 401 && error.response?.data?.error_code === 'SESSION_TIMEOUT') {
        throw error; // Hata fırlat, API interceptor logout yapacak
      }
      // CRITICAL: Diğer hatalar için mevcut durumu döndür - uygulama çalışmaya devam etmeli
      // Timeout veya vCenter hatası durumunda mevcut state korunur, uygulama etkilenmez
      return this.currentStatuses;
    }
  }

  /**
   * Mevcut durumları al (cache'den)
   */
  getCurrentStatuses(): ConnectionStatus[] {
    return this.currentStatuses;
  }

  /**
   * Bağlantısız vCenter sayısını al
   */
  getDisconnectedCount(): number {
    return this.currentStatuses.filter(s => !s.connected).length;
  }

  /**
   * Bağlantısız vCenter'ları al
   */
  getDisconnectedVcenters(): ConnectionStatus[] {
    return this.currentStatuses.filter(s => !s.connected);
  }

  /**
   * Status dinleyicisi ekle
   */
  addStatusListener(callback: ConnectionStatusCallback): () => void {
    this.statusListeners.add(callback);
    
    // İlk durumu hemen gönder
    if (this.currentStatuses.length > 0) {
      callback(this.currentStatuses);
    }
    
    // Cleanup fonksiyonu döndür
    return () => {
      this.statusListeners.delete(callback);
    };
  }

  /**
   * Değişiklik dinleyicisi ekle
   */
  addChangeListener(callback: ConnectionChangeCallback): () => void {
    this.changeListeners.add(callback);
    
    // Cleanup fonksiyonu döndür
    return () => {
      this.changeListeners.delete(callback);
    };
  }

  /**
   * Status dinleyicilerine bildir
   */
  private notifyStatusListeners(statuses: ConnectionStatus[]): void {
    this.statusListeners.forEach(callback => {
      try {
        callback(statuses);
      } catch (error) {
        console.error('Error in status listener:', error);
      }
    });
  }

  /**
   * Değişiklik dinleyicilerine bildir
   */
  private notifyChangeListeners(disconnectedCount: number, previousCount: number): void {
    this.changeListeners.forEach(callback => {
      try {
        callback(disconnectedCount, previousCount);
      } catch (error) {
        console.error('Error in change listener:', error);
      }
    });
  }
}

// Singleton instance
export const connectionStatusService = new ConnectionStatusService();


