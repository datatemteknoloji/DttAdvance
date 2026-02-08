import { getWebSocketUrl, BACKEND_PORT, isNetworkAccess } from '../config/env';

type WebSocketMessage = {
  type: string;
  data: any;
};

type WebSocketCallback = (message: WebSocketMessage) => void;

class WebSocketService {
  private ws: WebSocket | null = null;
  private reconnectAttempts = 0;
  private maxReconnectAttempts = 5;
  private reconnectDelay = 3000; // 3 saniye
  private listeners: Set<WebSocketCallback> = new Set();
  private isConnecting = false;

  connect(token: string): Promise<void> {
    return new Promise((resolve, reject) => {
      if (this.ws?.readyState === WebSocket.OPEN) {
        resolve();
        return;
      }

      if (this.isConnecting) {
        // Zaten bağlanma işlemi devam ediyor
        const checkConnection = setInterval(() => {
          if (this.ws?.readyState === WebSocket.OPEN) {
            clearInterval(checkConnection);
            resolve();
          } else if (!this.isConnecting) {
            clearInterval(checkConnection);
            reject(new Error('Connection failed'));
          }
        }, 100);
        return;
      }

      this.isConnecting = true;

      // WebSocket URL'ini oluştur - API servisi ile aynı mantık
      const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      const hostname = window.location.hostname;
      const currentPort = window.location.port;
      const networkAccess = isNetworkAccess();
      
      let wsUrl: string;
      if (networkAccess) {
        // Network access: use WSS through Nginx (port 443)
        // Nginx /ws path'ini backend'e proxy ediyor, port KULLANMIYORUZ
        const wsProtocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        // ÖNEMLİ: Port kullanmıyoruz - Nginx üzerinden proxy edilecek
        // window.location.port 3000 olsa bile, WebSocket URL'ine port eklemiyoruz
        wsUrl = `${wsProtocol}//${hostname}/ws?token=${encodeURIComponent(token)}`;
        console.log('[WebSocket] Network access detected, using Nginx proxy (no port)');
        console.log('[WebSocket] Current location port:', currentPort, '(ignored for WebSocket)');
      } else {
        // Localhost: webpack proxy kullan (relative path)
        // Webpack proxy WebSocket'i desteklemiyor, doğrudan backend'e bağlan
        wsUrl = getWebSocketUrl('/ws', token);
        console.log(`[WebSocket] Localhost detected, connecting directly to backend:${BACKEND_PORT}`);
      }
      
      console.log('[WebSocket] Final URL:', wsUrl.replace(token, 'TOKEN_HIDDEN'));
      console.log('[WebSocket] Hostname:', hostname, 'Current Port:', currentPort, 'Protocol:', window.location.protocol);

      try {
        this.ws = new WebSocket(wsUrl);
        console.log('[WebSocket] WebSocket object created, readyState:', this.ws.readyState);

        this.ws.onopen = () => {
          console.log('[WebSocket] ✅ Connection opened successfully!');
          this.isConnecting = false;
          this.reconnectAttempts = 0;
          resolve();
        };

        this.ws.onmessage = (event) => {
          console.log('[WebSocket] 📥 Raw message received, data:', event.data, 'type:', typeof event.data);
          try {
            const message: WebSocketMessage = JSON.parse(event.data);
            console.log('[WebSocket] 📨 Parsed message:', message);
            console.log('[WebSocket] 📢 Notifying', this.listeners.size, 'listeners');
            this.notifyListeners(message);
          } catch (error) {
            console.error('[WebSocket] ❌ Failed to parse message:', error, 'Raw data:', event.data);
          }
        };

        this.ws.onerror = (error) => {
          console.error('[WebSocket] ❌ Connection error:', error);
          this.isConnecting = false;
          reject(error);
        };

        this.ws.onclose = (event) => {
          console.log('[WebSocket] 🔌 Connection closed. Code:', event.code, 'Reason:', event.reason);
          this.isConnecting = false;
          this.ws = null;

          // Otomatik yeniden bağlanma
          if (this.reconnectAttempts < this.maxReconnectAttempts) {
            this.reconnectAttempts++;
            console.log(`Attempting to reconnect (${this.reconnectAttempts}/${this.maxReconnectAttempts})...`);
            setTimeout(() => {
              const newToken = localStorage.getItem('token');
              if (newToken) {
                this.connect(newToken).catch(console.error);
              }
            }, this.reconnectDelay);
          }
        };
      } catch (error) {
        this.isConnecting = false;
        reject(error);
      }
    });
  }

  disconnect(): void {
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
    this.listeners.clear();
  }

  addListener(callback: WebSocketCallback): void {
    this.listeners.add(callback);
  }

  removeListener(callback: WebSocketCallback): void {
    this.listeners.delete(callback);
  }

  private notifyListeners(message: WebSocketMessage): void {
    console.log('[WebSocket] 🔔 Notifying listeners, count:', this.listeners.size);
    const listenersArray = Array.from(this.listeners);
    listenersArray.forEach((callback, index) => {
      try {
        console.log(`[WebSocket] 🔔 Calling listener ${index + 1}/${listenersArray.length}`);
        callback(message);
      } catch (error) {
        console.error(`[WebSocket] ❌ Error in listener ${index + 1}:`, error);
      }
    });
  }

  isConnected(): boolean {
    return this.ws?.readyState === WebSocket.OPEN;
  }
}

// Singleton instance
export const websocketService = new WebSocketService();

