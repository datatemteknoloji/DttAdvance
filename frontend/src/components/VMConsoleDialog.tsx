import React, { useEffect, useRef, useState } from 'react';
import {
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Button,
  Box,
  Typography,
  CircularProgress,
  Alert,
  IconButton,
  Snackbar,
  Tooltip,
} from '@mui/material';
import { Terminal as TerminalIcon, InsertDriveFile as ISOMountIcon, Fullscreen as FullscreenIcon, FullscreenExit as FullscreenExitIcon } from '@mui/icons-material';
import api from '../services/api';
import ExistingISOMountDialog from './ExistingISOMountDialog';
import { setSanitizedHTML, clearHTML } from '../utils/sanitize';
import { getWebSocketUrl, BACKEND_PORT } from '../config/env';
import { useLanguage } from '../contexts/LanguageContext';

interface ConsoleInfo {
  webmks_url?: string;
  vmrc_url?: string;
  vmrc_error?: string;
  vm_ip?: string;
  vm_power_state?: string;
}

interface VMConsoleDialogProps {
  open: boolean;
  onClose: () => void;
  vmId: number;
  vmName: string;
  vmIp?: string | null;
  consoleType: 'text' | 'vmrc' | 'html5';
}

const VMConsoleDialog: React.FC<VMConsoleDialogProps> = ({
  open,
  onClose,
  vmId,
  vmName,
  vmIp,
  consoleType,
}) => {
  const { t } = useLanguage();
  const [consoleInfo, setConsoleInfo] = useState<ConsoleInfo | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [existingIsoDialogOpen, setExistingIsoDialogOpen] = useState(false);
  const [fullScreen, setFullScreen] = useState(false);
  const [mountedIso, setMountedIso] = useState<{ mounted: boolean; datastore_path?: string | null; iso_name?: string | null } | null>(null);
  const [snackbar, setSnackbar] = useState({ open: false, message: '', severity: 'success' as 'success' | 'error' });
  const terminalRef = useRef<HTMLDivElement>(null);
  const terminalInstanceRef = useRef<any>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const resizeObserverRef = useRef<ResizeObserver | null>(null);
  const resizeTimeoutRef = useRef<NodeJS.Timeout | null>(null);

  useEffect(() => {
    if (open && vmId > 0) {
      if (consoleType === 'text') {
        // Text console için direkt WebSocket bağlantısı kur
        initTextConsole();
        // Mevcut ISO mount durumunu yükle
        loadMountedIso();
      } else if (consoleType === 'vmrc' || consoleType === 'html5') {
        // VMRC ve HTML5 için console ticket al
        fetchConsoleInfo();
      }
    } else if (open && vmId === 0) {
      setError('VM ID geçersiz. Lütfen bir VM seçin.');
      setLoading(false);
    }
    // Dialog kapandığında state'i resetle ve WebSocket'i kapat
    if (!open) {
      setConsoleInfo(null);
      setError(null);
      setLoading(false);
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
      if (resizeTimeoutRef.current) {
        clearTimeout(resizeTimeoutRef.current);
        resizeTimeoutRef.current = null;
      }
      if (resizeObserverRef.current) {
        resizeObserverRef.current.disconnect();
        resizeObserverRef.current = null;
      }
      if (terminalInstanceRef.current) {
        try {
          terminalInstanceRef.current.dispose();
        } catch (e) {
          // Ignore dispose errors
        }
        terminalInstanceRef.current = null;
      }
      if (terminalRef.current) {
        clearHTML(terminalRef.current);
      }
      setMountedIso(null);
    }
  }, [open, vmId, consoleType, vmIp]);

  const fetchConsoleInfo = async () => {
    if (vmId === 0) {
      setError('VM ID geçersiz');
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    setConsoleInfo(null);
    try {
      // Console type'ı parametre olarak gönder (html5 veya vmrc)
      const consoleTypeParam = consoleType === 'html5' ? 'html5' : 'vmrc';
      const response = await api.get(`/vms/${vmId}/console-ticket`, {
        params: { console_type: consoleTypeParam }
      });
      setConsoleInfo(response.data);
      
      // HTML5 ve VMRC console'ları otomatik açma - kullanıcı butona basarak açsın
    } catch (err: any) {
      const errorMsg = err.response?.data?.detail || 'Console bilgileri alınamadı';
      setError(errorMsg);
      console.error('Console ticket fetch error:', err);
    } finally {
      setLoading(false);
    }
  };

  const loadMountedIso = async () => {
    try {
      const response = await api.get(`/vms/${vmId}/mounted-iso`);
      setMountedIso(response.data || null);
    } catch (err) {
      console.error('Mounted ISO bilgisi alınamadı:', err);
      setMountedIso(null);
    }
  };


  const initTextConsole = async () => {
    if (!vmIp) {
      setError('VM IP adresi bulunamadı. Text console için VM IP adresi gereklidir.');
      setLoading(false);
      return;
    }

    setLoading(true);
    setError(null);

    try {
      // WebSocket bağlantısı kur
      // Backend WebSocket endpoint'i /api/v1/vms/{vm_id}/ssh-console
      const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      const hostname = window.location.hostname;
      const isNetworkAccess = hostname !== 'localhost' && hostname !== '127.0.0.1';
      
      let wsUrl: string;
      if (isNetworkAccess) {
        // Network access: Nginx üzerinden proxy (port kullanmıyoruz)
        wsUrl = `${protocol}//${hostname}/api/v1/vms/${vmId}/ssh-console`;
        console.log('[Text Console] Network access detected, using Nginx proxy (no port)');
      } else {
        // Localhost: doğrudan backend'e bağlan
        wsUrl = getWebSocketUrl(`/api/v1/vms/${vmId}/ssh-console`, token || undefined);
        console.log(`[Text Console] Localhost detected, connecting directly to backend:${BACKEND_PORT}`);
      }
      
      // Token'ı query parameter olarak ekle
      const token = localStorage.getItem('token');
      if (!token) {
        setError('Authentication token bulunamadı. Lütfen tekrar giriş yapın.');
        setLoading(false);
        return;
      }
      const wsUrlWithToken = `${wsUrl}?token=${encodeURIComponent(token)}`;
      
      console.log('WebSocket bağlantısı kuruluyor:', wsUrlWithToken);
      
      // Timeout ekle - 10 saniye içinde bağlantı kurulamazsa hata göster
      let connectionTimeout: NodeJS.Timeout;
      
      const ws = new WebSocket(wsUrlWithToken);
      wsRef.current = ws;

      connectionTimeout = setTimeout(() => {
        if (ws.readyState !== WebSocket.OPEN) {
          console.error('WebSocket bağlantı timeout');
          setError('WebSocket bağlantısı zaman aşımına uğradı. Backend\'in çalıştığından ve WebSocket endpoint\'inin erişilebilir olduğundan emin olun.');
          setLoading(false);
          ws.close();
        }
      }, 10000);

      ws.onopen = () => {
        clearTimeout(connectionTimeout);
        console.log('WebSocket bağlantısı açıldı');
        setLoading(false);
        
        // Terminal container'ın render olmasını bekle
        let retryCount = 0;
        const maxRetries = 50; // 5 saniye (50 * 100ms)
        
        const initTerminal = () => {
          retryCount++;
          console.log(`Terminal init denemesi ${retryCount}/${maxRetries}, terminalRef.current:`, terminalRef.current);
          
          if (!terminalRef.current) {
            if (retryCount < maxRetries) {
              console.log('Terminal container henüz hazır değil, 100ms sonra tekrar denenecek...');
              setTimeout(initTerminal, 100);
              return;
            } else {
              console.error('Terminal container 5 saniye içinde render edilmedi!');
              setError('Terminal container render edilemedi. Lütfen sayfayı yenileyin.');
              return;
            }
          }
          
          console.log('Terminal container hazır!');
          console.log('xterm.js yüklü mü?', typeof window !== 'undefined' && (window as any).Terminal);
          
          // xterm.js terminal oluştur (eğer yüklüyse)
          if (typeof window !== 'undefined' && (window as any).Terminal) {
            try {
              const Terminal = (window as any).Terminal;
              console.log('Terminal class bulundu, instance oluşturuluyor...');
              
              const terminal = new Terminal({
                cursorBlink: true,
                fontSize: 14,
                fontFamily: 'Consolas, "Courier New", monospace',
                theme: {
                  background: '#000000',
                  foreground: '#ffffff',
                  cursor: '#ffffff',
                },
                convertEol: false,
                disableStdin: false,
                allowTransparency: false,
                scrollback: 1000,
              });
              
              console.log('Terminal instance oluşturuldu, terminal.open() çağrılıyor...');
              terminal.open(terminalRef.current);
              terminalInstanceRef.current = terminal;
              console.log('Terminal açıldı ve terminalInstanceRef set edildi');
              
              // Terminal input'u WebSocket'e gönder
              terminal.onData((data: string) => {
                console.log('xterm.js onData tetiklendi:', data, 'WebSocket durumu:', wsRef.current?.readyState);
                if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
                  console.log('WebSocket\'e input gönderiliyor:', data);
                  wsRef.current.send(JSON.stringify({ type: 'input', data }));
                } else {
                  console.warn('WebSocket bağlantısı açık değil, input gönderilemedi. ReadyState:', wsRef.current?.readyState);
                }
              });
              
              console.log('xterm.js terminal oluşturuldu ve input handler bağlandı');
              
              // Terminal container'a tıklandığında focus ver
              if (terminalRef.current) {
                terminalRef.current.addEventListener('click', () => {
                  console.log('Terminal container\'a tıklandı, focus veriliyor...');
                  if (terminalInstanceRef.current) {
                    terminalInstanceRef.current.focus();
                    console.log('Terminal\'e focus verildi');
                  }
                });
              }
              
              // Dialog açıldığında kısa bir gecikme ile focus ver
              setTimeout(() => {
                if (terminalInstanceRef.current) {
                  console.log('Dialog açıldı, terminal\'e otomatik focus veriliyor...');
                  terminalInstanceRef.current.focus();
                  console.log('Terminal\'e otomatik focus verildi');
                }
              }, 500);
              
              // Terminal resize event'i
              // ResizeObserver hatalarını sessizce yakala (development overlay uyarıları için)
              // Debounce ekle - çok sık resize event'lerini önlemek için
              const resizeObserver = new ResizeObserver((entries) => {
                // Önceki timeout'u iptal et
                if (resizeTimeoutRef.current) {
                  clearTimeout(resizeTimeoutRef.current);
                }
                // Yeni timeout başlat (100ms debounce)
                resizeTimeoutRef.current = setTimeout(() => {
                  try {
                    if (terminalRef.current && terminalInstanceRef.current) {
                      const cols = Math.floor((terminalRef.current.clientWidth - 20) / 8.4);
                      const rows = Math.floor((terminalRef.current.clientHeight - 20) / 17);
                      if (cols > 0 && rows > 0) {
                        terminalInstanceRef.current.resize(cols, rows);
                      }
                    }
                  } catch (error) {
                    // ResizeObserver hatalarını sessizce yakala
                    // Bu hatalar genellikle development overlay'den kaynaklanır ve işlevselliği etkilemez
                    // Hata mesajını loglamıyoruz çünkü bu development overlay'i tetikler
                  }
                }, 100);
              });
              
              resizeObserverRef.current = resizeObserver;
              if (terminalRef.current) {
                resizeObserver.observe(terminalRef.current);
              }
            } catch (error) {
              console.error('Terminal oluşturulurken hata:', error);
              setError(`Terminal oluşturulurken hata: ${error}`);
            }
          } else {
            // xterm.js yüklü değilse basit terminal göster
            console.log('xterm.js yüklü değil, basit terminal modu kullanılacak');
            if (terminalRef.current) {
              const messageHTML = '<div style="color: white; padding: 10px; font-family: monospace;">Terminal bağlantısı kuruldu. xterm.js yüklü değil, basit mod aktif.<br/>WebSocket bağlantısı hazır. Komutlarınızı gönderebilirsiniz.</div>';
              setSanitizedHTML(terminalRef.current, messageHTML, {
                ALLOWED_TAGS: ['div', 'br'],
                ALLOWED_ATTR: ['style'],
              });
              // Basit mod için keyboard event listener ekle
              terminalRef.current.setAttribute('contentEditable', 'true');
              terminalRef.current.setAttribute('tabIndex', '0');
              terminalRef.current.style.outline = 'none';
              terminalRef.current.style.cursor = 'text';
              terminalRef.current.addEventListener('keydown', (e: KeyboardEvent) => {
                e.stopPropagation();
                if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
                  if (e.key === 'Enter') {
                    e.preventDefault();
                    console.log('Enter tuşu basıldı, WebSocket\'e gönderiliyor');
                    wsRef.current.send(JSON.stringify({ type: 'input', data: '\r\n' }));
                  } else if (e.key.length === 1) {
                    // Tek karakter tuşlar
                    console.log('Karakter tuşu basıldı:', e.key);
                    wsRef.current.send(JSON.stringify({ type: 'input', data: e.key }));
                  } else if (e.key === 'Backspace') {
                    console.log('Backspace tuşu basıldı');
                    wsRef.current.send(JSON.stringify({ type: 'input', data: '\b' }));
                  } else if (e.key === 'Tab') {
                    e.preventDefault();
                    console.log('Tab tuşu basıldı');
                    wsRef.current.send(JSON.stringify({ type: 'input', data: '\t' }));
                  }
                } else {
                  console.warn('WebSocket bağlantısı açık değil, input gönderilemedi');
                }
              });
            }
          }
        };
        
        // Terminal'i başlat
        initTerminal();
      };

      ws.onmessage = (event) => {
        try {
          const message = JSON.parse(event.data);
          if (message.type === 'output') {
            // Sadece bir kez işle - xterm.js varsa onu kullan, yoksa basit mod
            if (terminalInstanceRef.current) {
              // xterm.js kullanılıyorsa - ANSI escape sequence'ları otomatik işlenir
              terminalInstanceRef.current.write(message.data);
            } else if (terminalRef.current && !terminalInstanceRef.current) {
              // Basit mod - sadece xterm.js yoksa kullan
              // Basit mod - ANSI escape sequence'larını temizle ve text ekle
              // ANSI escape sequence'larını kaldır (basit regex)
              let cleanData = message.data.replace(/\x1B\[[0-9;]*[a-zA-Z]/g, '');
              cleanData = cleanData.replace(/\x1B\]0;[^\x07]*\x07/g, ''); // Window title escape sequences
              cleanData = cleanData.replace(/\x1B\[[?0-9;]*[hl]/g, ''); // Mode escape sequences
              
              // Eğer içerik boşsa veya sadece escape sequence ise ekleme
              if (cleanData.trim() || cleanData.includes('\n') || cleanData.includes('\r')) {
                // Mevcut son satırı bul ve üzerine yaz (eğer \r varsa)
                if (cleanData.includes('\r') && !cleanData.includes('\n')) {
                  // Carriage return - satır başına dön
                  const lastChild = terminalRef.current.lastElementChild;
                  if (lastChild && lastChild.tagName === 'DIV') {
                    // Son satırı güncelle
                    const textAfterCr = cleanData.split('\r').pop() || '';
                    lastChild.textContent = textAfterCr;
                  } else {
                    // Yeni satır ekle
                    const div = document.createElement('div');
                    div.textContent = cleanData.replace(/\r/g, '');
                    div.style.color = 'white';
                    div.style.fontFamily = 'monospace';
                    div.style.whiteSpace = 'pre';
                    terminalRef.current.appendChild(div);
                  }
                } else {
                  // Normal text - yeni satır ekle
                  const lines = cleanData.split(/\r?\n/);
                  lines.forEach((line: string, index: number) => {
                    if (line || index < lines.length - 1) {
                      const div = document.createElement('div');
                      div.textContent = line;
                      div.style.color = 'white';
                      div.style.fontFamily = 'monospace';
                      div.style.whiteSpace = 'pre';
                      if (terminalRef.current) {
                        terminalRef.current.appendChild(div);
                      }
                    }
                  });
                }
                // Scroll to bottom
                if (terminalRef.current) {
                  terminalRef.current.scrollTop = terminalRef.current.scrollHeight;
                }
              }
            }
          } else if (message.type === 'error' || message.error) {
            const errorMsg = message.error || message.data || 'Bilinmeyen hata';
            console.error('SSH Console hatası:', errorMsg);
            setError(`SSH Console hatası: ${errorMsg}`);
            setLoading(false);
            // Hata mesajını terminal'e de yaz
            if (terminalInstanceRef.current) {
              terminalInstanceRef.current.write(`\r\n[ERROR] ${errorMsg}\r\n`);
            } else if (terminalRef.current) {
              const div = document.createElement('div');
              div.textContent = `[ERROR] ${errorMsg}`;
              div.style.color = 'red';
              div.style.fontFamily = 'monospace';
              terminalRef.current.appendChild(div);
            }
          }
        } catch (e) {
          // Plain text mesaj - sadece bir kez işle
          if (terminalInstanceRef.current) {
            terminalInstanceRef.current.write(event.data);
          } else if (terminalRef.current && !terminalInstanceRef.current) {
            // ANSI escape sequence'larını temizle
            let cleanData = event.data.replace(/\x1B\[[0-9;]*[a-zA-Z]/g, '');
            cleanData = cleanData.replace(/\x1B\]0;[^\x07]*\x07/g, '');
            if (cleanData.trim()) {
              const div = document.createElement('div');
              div.textContent = cleanData;
              div.style.color = 'white';
              div.style.fontFamily = 'monospace';
              div.style.whiteSpace = 'pre';
              terminalRef.current.appendChild(div);
              terminalRef.current.scrollTop = terminalRef.current.scrollHeight;
            }
          }
        }
      };

      ws.onerror = (error) => {
        console.error('WebSocket error:', error);
        setError('WebSocket bağlantı hatası. Backend WebSocket endpoint\'inin çalıştığından emin olun.');
        setLoading(false);
      };

      ws.onclose = (event) => {
        clearTimeout(connectionTimeout);
        console.log('WebSocket bağlantısı kapatıldı:', event.code, event.reason);
        const closeMessage = `\r\n[Bağlantı kapatıldı] (Kod: ${event.code}${event.reason ? `, Sebep: ${event.reason}` : ''})\r\n`;
        if (terminalInstanceRef.current) {
          terminalInstanceRef.current.write(closeMessage);
        } else if (terminalRef.current) {
          // Basit mod için mesaj ekle
          const div = document.createElement('div');
          div.textContent = closeMessage;
          div.style.color = 'yellow';
          div.style.fontFamily = 'monospace';
          terminalRef.current.appendChild(div);
          terminalRef.current.scrollTop = terminalRef.current.scrollHeight;
        }
        setLoading(false);
        if (event.code !== 1000) {
          // Normal kapanma değilse hata göster
          const errorMsg = event.reason || `WebSocket bağlantısı kapatıldı (kod: ${event.code})`;
          setError(errorMsg);
        } else if (event.reason) {
          // Normal kapanma ama sebep varsa göster
          setError(event.reason);
        } else {
          // Normal kapanma ama hiçbir output gelmediyse muhtemelen SSH bağlantısı kurulamadı
          // Bu durumu kontrol etmek için terminal'in içeriğini kontrol edebiliriz
          if (terminalRef.current && terminalRef.current.textContent === '') {
            setError('SSH bağlantısı kurulamadı. VM IP adresinin doğru olduğundan, SSH servisinin çalıştığından ve passwordless SSH erişiminin yapılandırıldığından emin olun.');
          }
        }
      };
    } catch (err: any) {
      setError(`Text console başlatılamadı: ${err.message}`);
      setLoading(false);
    }
  };

  const renderContent = () => {
    if (loading) {
      return (
        <Box sx={{ display: 'flex', justifyContent: 'center', p: 4 }}>
          <CircularProgress />
        </Box>
      );
    }

    if (error) {
      return (
        <Alert severity="error" sx={{ mb: 2 }}>
          {error}
        </Alert>
      );
    }

    if (consoleType === 'text') {
      // xterm.js kullanılıyorsa contentEditable ve onKeyDown gereksiz
      // xterm.js kendi input handling'ini yapıyor
      const isXtermLoaded = typeof window !== 'undefined' && (window as any).Terminal;
      const isTerminalInitialized = terminalInstanceRef.current !== null;
      
      return (
        <Box>
          <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
            <Typography variant="body1">
              Text Console - {vmName} ({vmIp || 'IP bulunamadı'})
            </Typography>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
              {mountedIso?.mounted && (
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                  <Box
                    sx={{
                      width: 10,
                      height: 10,
                      borderRadius: '50%',
                      bgcolor: 'success.main',
                      boxShadow: '0 0 8px rgba(76, 175, 80, 0.8)',
                    }}
                  />
                  <Typography variant="body2" color="success.main">
                    {t('vmList.isoMountedStatus', { isoName: mountedIso.iso_name || mountedIso.datastore_path })}
                  </Typography>
                </Box>
              )}
              <Tooltip
                title={
                  mountedIso?.mounted
                    ? t('vmList.isoMountedTooltip')
                    : ''
                }
                placement="left"
                arrow
                disableInteractive
              >
                <span>
                  <Button
                    variant="outlined"
                    size="small"
                    startIcon={<ISOMountIcon />}
                    onClick={() => setExistingIsoDialogOpen(true)}
                    disabled={mountedIso?.mounted}
                  >
                    {t('vmList.connectISO')}
                  </Button>
                </span>
              </Tooltip>
              {mountedIso?.mounted && (
                <Button
                  variant="outlined"
                  size="small"
                  color="error"
                  startIcon={<ISOMountIcon />}
                  onClick={async () => {
                    try {
                      const response = await api.post('/vms/disconnect-iso', {
                        vm_id: vmId,
                      });
                      if (response.data.status === 'success') {
                        setSnackbar({ open: true, message: t('vmList.isoDisconnected'), severity: 'success' });
                        // ISO mount durumunu yeniden yükle
                        loadMountedIso();
                      } else {
                        setSnackbar({ open: true, message: t('vmList.isoDisconnectError'), severity: 'error' });
                      }
                    } catch (error: any) {
                      const errorMessage = error.response?.data?.detail || error.message || t('vmList.isoDisconnectError');
                      setSnackbar({ open: true, message: errorMessage, severity: 'error' });
                    }
                  }}
                >
                  {t('vmList.disconnectISO')}
                </Button>
              )}
            </Box>
          </Box>
          <Box
            ref={terminalRef}
            tabIndex={0}
            {...(!isXtermLoaded && {
              contentEditable: true,
              suppressContentEditableWarning: true,
              onKeyDown: (e: React.KeyboardEvent<HTMLDivElement>) => {
                // Enter tuşu
                if (e.key === 'Enter') {
                  e.preventDefault();
                  if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
                    wsRef.current.send(JSON.stringify({ type: 'input', data: '\r\n' }));
                  }
                }
                // Diğer tuşlar için input'u WebSocket'e gönder
                else if (e.key.length === 1) {
                  // Tek karakter tuşlar (harf, rakam, sembol)
                  if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
                    wsRef.current.send(JSON.stringify({ type: 'input', data: e.key }));
                  }
                }
                // Özel tuşlar
                else if (e.key === 'Backspace') {
                  if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
                    wsRef.current.send(JSON.stringify({ type: 'input', data: '\b' }));
                  }
                } else if (e.key === 'Tab') {
                  e.preventDefault();
                  if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
                    wsRef.current.send(JSON.stringify({ type: 'input', data: '\t' }));
                  }
                }
              },
            })}
            onClick={() => {
              // Terminal container'a tıklandığında xterm.js terminal'ine focus ver
              if (terminalInstanceRef.current) {
                console.log('Terminal container\'a tıklandı, xterm.js terminal\'ine focus veriliyor...');
                terminalInstanceRef.current.focus();
              }
            }}
            sx={{
              width: '100%',
              height: fullScreen ? '100%' : '500px',
              border: '1px solid #ccc',
              borderRadius: 1,
              bgcolor: '#000',
              p: isXtermLoaded ? 0 : 1,  // xterm.js kullanılıyorsa padding 0
              fontFamily: 'monospace',
              overflow: isXtermLoaded ? 'hidden' : 'auto',  // xterm.js kendi scroll'unu yönetir
              color: '#fff',
              outline: 'none',
              cursor: 'text',
            }}
          />
        </Box>
      );
    }

    if (consoleType === 'vmrc') {
      const handleVMRCOpen = () => {
        if (!consoleInfo?.vmrc_url) return;
        try {
          window.location.href = consoleInfo.vmrc_url;
        } catch (e) {
          const link = document.createElement('a');
          link.href = consoleInfo.vmrc_url!;
          link.click();
        }
      };

      return (
        <Box>
          {consoleInfo?.vmrc_url ? (
            <>
              <Alert severity="info" sx={{ mb: 2 }}>
                VMRC Console açılacak. VMware Remote Console uygulamasının yüklü olduğundan emin olun.
              </Alert>
              <Button
                variant="contained"
                onClick={handleVMRCOpen}
                fullWidth
              >
                VMRC Console Aç
              </Button>
            </>
          ) : (
            <Alert severity="error" sx={{ mb: 2 }}>
              {consoleInfo?.vmrc_error || "VMRC ticket alınamadı. VM'nin powered on durumda olduğundan ve VMRC servisinin çalıştığından emin olun."}
            </Alert>
          )}
        </Box>
      );
    }

    if (consoleType === 'html5') {
      const handleCopyUrl = () => {
        if (!consoleInfo?.webmks_url) {
          return;
        }
        
        const url = consoleInfo.webmks_url;
        
        // Clipboard kopyalama - önce modern API'yi dene, sonra fallback
        const copyToClipboard = (text: string) => {
          // Modern clipboard API (HTTPS veya localhost için)
          if (typeof navigator !== 'undefined' && navigator.clipboard && navigator.clipboard.writeText) {
            return navigator.clipboard.writeText(text).then(() => {
              alert('URL kopyalandı! Artık RDP üzerinden Windows makinede bu URL\'i açabilirsiniz.');
            }).catch((err) => {
              console.warn('Clipboard API failed, using fallback:', err);
              // Fallback: Eski yöntem
              return copyToClipboardFallback(text);
            });
          } else {
            // Fallback: Eski tarayıcılar veya HTTP için
            return copyToClipboardFallback(text);
          }
        };
        
        const copyToClipboardFallback = (text: string) => {
          try {
            const textArea = document.createElement('textarea');
            textArea.value = text;
            textArea.style.position = 'fixed';
            textArea.style.left = '-999999px';
            textArea.style.top = '-999999px';
            document.body.appendChild(textArea);
            textArea.focus();
            textArea.select();
            const successful = document.execCommand('copy');
            document.body.removeChild(textArea);
            
            if (successful) {
              alert('URL kopyalandı! Artık RDP üzerinden Windows makinede bu URL\'i açabilirsiniz.');
            } else {
              // Son çare: URL'yi prompt ile göster
              prompt('URL\'yi kopyalamak için aşağıdaki metni seçip Ctrl+C yapın:', text);
            }
          } catch (err) {
            console.error('Fallback copy failed:', err);
            // Son çare: URL'yi prompt ile göster
            prompt('URL\'yi kopyalamak için aşağıdaki metni seçip Ctrl+C yapın:', text);
          }
        };
        
        copyToClipboard(url);
      };

      return (
        <Box>
          {consoleInfo?.webmks_url ? (
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
              <Alert severity="info">
                HTML5 Console yeni sekmede açılacak. Lütfen aşağıdaki butona tıklayın.
              </Alert>
              <Button
                variant="contained"
                onClick={() => {
                  // Ticket ile authenticated URL - direkt açabiliriz
                  if (consoleInfo.webmks_url) {
                    window.open(consoleInfo.webmks_url, '_blank');
                  }
                }}
                sx={{ alignSelf: 'flex-start' }}
              >
                HTML5 Console'u Yeni Sekmede Aç
              </Button>
            </Box>
          ) : (
            <Alert severity="warning">
              HTML5 Console ticket alınamadı. VM'nin powered on durumda olduğundan emin olun.
            </Alert>
          )}
        </Box>
      );
    }

    return null;
  };

  return (
    <Dialog open={open} onClose={onClose} maxWidth="lg" fullWidth fullScreen={fullScreen}>
      <DialogTitle>
        <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <TerminalIcon />
            <Typography variant="h6">
              {consoleType === 'text' ? 'Text Console' : consoleType === 'vmrc' ? 'VMRC Console' : 'HTML5 Console'} - {vmName}
            </Typography>
          </Box>
          <IconButton
            size="small"
            onClick={() => setFullScreen((prev) => !prev)}
            title={fullScreen ? 'Tam ekrandan çık' : 'Tam ekran'}
          >
            {fullScreen ? <FullscreenExitIcon /> : <FullscreenIcon />}
          </IconButton>
        </Box>
      </DialogTitle>
      <DialogContent
        sx={
          fullScreen && consoleType === 'text'
            ? {
                display: 'flex',
                flexDirection: 'column',
                height: 'calc(100vh - 120px)',
              }
            : undefined
        }
      >
        {renderContent()}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Kapat</Button>
      </DialogActions>

      <ExistingISOMountDialog
        open={existingIsoDialogOpen}
        onClose={() => {
          setExistingIsoDialogOpen(false);
          // ISO mount durumunu yeniden yükle
          loadMountedIso();
        }}
        vmId={vmId}
        vmName={vmName}
        vmPowerState={consoleInfo?.vm_power_state}
        onMountSuccess={() => {
          setSnackbar({ open: true, message: t('vmList.isoMounted'), severity: 'success' });
          // ISO mount durumunu yeniden yükle
          loadMountedIso();
        }}
        onMountError={(error: string) => {
          setSnackbar({ open: true, message: `${t('vmList.isoMountError')}: ${error}`, severity: 'error' });
        }}
      />

      <Snackbar
        open={snackbar.open}
        autoHideDuration={6000}
        onClose={() => setSnackbar({ ...snackbar, open: false })}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
      >
        <Alert onClose={() => setSnackbar({ ...snackbar, open: false })} severity={snackbar.severity} sx={{ width: '100%' }}>
          {snackbar.message}
        </Alert>
      </Snackbar>
    </Dialog>
  );
};

export default VMConsoleDialog;
