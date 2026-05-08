import { getWebSocketUrl, BACKEND_PORT, isNetworkAccess } from '../config/env';
import { devLog } from '../utils/devLog';

type WebSocketMessage = {
  type: string;
  data: any;
};

type WebSocketCallback = (message: WebSocketMessage) => void;

const RECONNECT_BASE_MS = 1000;
const RECONNECT_MAX_MS = 60000;
const MAX_RECONNECT_ATTEMPTS = 20;
/** Bağlantı beklerken 100ms yerine daha seyrek kontrol */
const CONNECT_WAIT_MS = 250;
const CONNECT_WAIT_MAX_STEPS = 80;

function reconnectDelayWithJitter(attemptIndex: number): number {
  const exp = Math.min(RECONNECT_MAX_MS, RECONNECT_BASE_MS * 2 ** Math.min(attemptIndex, 16));
  const jitter = 0.75 + Math.random() * 0.25;
  return Math.round(exp * jitter);
}

class WebSocketService {
  private ws: WebSocket | null = null;
  private reconnectAttempts = 0;
  private listeners: Set<WebSocketCallback> = new Set();
  private isConnecting = false;
  /** Kullanıcı logout veya disconnect(); yeniden bağlanma yapma */
  private manualDisconnect = false;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;

  connect(token: string): Promise<void> {
    return new Promise((resolve, reject) => {
      if (this.ws?.readyState === WebSocket.OPEN) {
        resolve();
        return;
      }

      if (this.isConnecting) {
        let steps = 0;
        const checkConnection = setInterval(() => {
          if (this.ws?.readyState === WebSocket.OPEN) {
            clearInterval(checkConnection);
            resolve();
          } else if (!this.isConnecting) {
            clearInterval(checkConnection);
            reject(new Error('Connection failed'));
          } else if (++steps >= CONNECT_WAIT_MAX_STEPS) {
            clearInterval(checkConnection);
            reject(new Error('Connection timeout'));
          }
        }, CONNECT_WAIT_MS);
        return;
      }

      this.manualDisconnect = false;
      this.isConnecting = true;

      const hostname = window.location.hostname;
      const currentPort = window.location.port;
      const networkAccess = isNetworkAccess();

      let wsUrl: string;
      if (networkAccess) {
        const wsProtocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        wsUrl = `${wsProtocol}//${hostname}/ws?token=${encodeURIComponent(token)}`;
        devLog('[WebSocket] Network access, Nginx proxy (no port in URL)');
      } else {
        wsUrl = getWebSocketUrl('/ws', token);
        devLog(`[WebSocket] Localhost → backend:${BACKEND_PORT}`);
      }

      devLog('[WebSocket] URL:', wsUrl.replace(token, 'TOKEN_HIDDEN'));

      try {
        this.ws = new WebSocket(wsUrl);

        this.ws.onopen = () => {
          devLog('[WebSocket] open');
          this.isConnecting = false;
          this.reconnectAttempts = 0;
          resolve();
        };

        this.ws.onmessage = (event) => {
          try {
            const message: WebSocketMessage = JSON.parse(event.data);
            devLog('[WebSocket] message', message.type);
            this.notifyListeners(message);
          } catch (error) {
            console.error('[WebSocket] parse error:', error);
          }
        };

        this.ws.onerror = () => {
          this.isConnecting = false;
          reject(new Error('WebSocket connection error'));
        };

        this.ws.onclose = (event) => {
          devLog('[WebSocket] close', event.code, event.reason || '');
          this.isConnecting = false;
          this.ws = null;

          if (this.manualDisconnect) {
            this.manualDisconnect = false;
            this.clearReconnectTimer();
            return;
          }

          // NOT: Daha önce burada `if (!connectOpened) return;` vardı; bu yüzden
          // backend kısa süreliğine yeniden başlatıldığında veya geçici bir
          // network kesintisi olduğunda **hiç reconnect denenmiyordu** ve client
          // sayfa manuel refresh edilene kadar real-time mesaj alamıyordu.
          // Artık reconnectAttempts + exponential backoff (max 20 deneme,
          // ~5 dk) reconnect kontrolünü tek başına yapıyor.

          if (this.reconnectAttempts >= MAX_RECONNECT_ATTEMPTS) {
            console.warn('[WebSocket] max reconnect attempts reached');
            return;
          }

          const newToken = localStorage.getItem('token');
          if (!newToken) {
            return;
          }

          this.reconnectAttempts += 1;
          const delay = reconnectDelayWithJitter(this.reconnectAttempts - 1);
          devLog(`[WebSocket] reconnect in ${delay}ms (${this.reconnectAttempts}/${MAX_RECONNECT_ATTEMPTS})`);

          this.clearReconnectTimer();
          this.reconnectTimer = setTimeout(() => {
            this.reconnectTimer = null;
            this.connect(newToken).catch(() => {
              /* onclose tekrar dener (artık connectOpened kısıtı yok) */
            });
          }, delay);
        };
      } catch (error) {
        this.isConnecting = false;
        reject(error);
      }
    });
  }

  private clearReconnectTimer(): void {
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }

  disconnect(): void {
    this.manualDisconnect = true;
    this.clearReconnectTimer();
    this.reconnectAttempts = 0;
    if (this.ws) {
      try {
        this.ws.close(1000, 'client disconnect');
      } catch {
        /* ignore */
      }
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
    for (const callback of this.listeners) {
      try {
        callback(message);
      } catch (error) {
        console.error('[WebSocket] listener error:', error);
      }
    }
  }

  isConnected(): boolean {
    return this.ws?.readyState === WebSocket.OPEN;
  }
}

export const websocketService = new WebSocketService();
