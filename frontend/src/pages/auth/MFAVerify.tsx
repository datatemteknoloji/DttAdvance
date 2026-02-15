import React, { useState, useEffect, useRef } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  Container,
  Paper,
  Typography,
  Box,
  Button,
  TextField,
  Alert,
  CircularProgress,
  Divider,
  FormControlLabel,
  Checkbox,
  Link,
} from '@mui/material';
import {
  Security as SecurityIcon,
  VpnKey as KeyIcon,
} from '@mui/icons-material';
import { useLanguage } from '../../contexts/LanguageContext';
import { useAuth } from '../../services/auth';
import api from '../../services/api';
import { generateDeviceFingerprint } from '../../utils/deviceFingerprint';

const MFAVerify: React.FC = () => {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { language } = useLanguage();
  const { setToken } = useAuth();
  
  const [code, setCode] = useState('');
  const [rememberDevice, setRememberDevice] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [useBackupCode, setUseBackupCode] = useState(false);
  const [backupCode, setBackupCode] = useState('');
  const [remainingSeconds, setRemainingSeconds] = useState<number | null>(null); // For countdown timer (in seconds)
  
  const inputRef = useRef<HTMLInputElement>(null);
  const mfaToken = searchParams.get('token');
  const role = searchParams.get('role') || 'customer';

  useEffect(() => {
    if (mfaToken) {
      // Store the MFA token temporarily
      localStorage.setItem('mfa_token', mfaToken);
    }
    
    // Focus on the input
    if (inputRef.current) {
      inputRef.current.focus();
    }
  }, [mfaToken]);

  // Countdown timer for rate limiting (updates every second)
  useEffect(() => {
    if (remainingSeconds !== null && remainingSeconds > 0) {
      const timer = setInterval(() => {
        setRemainingSeconds((prev) => {
          if (prev === null || prev <= 1) {
            clearInterval(timer);
            return null;
          }
          return prev - 1;
        });
      }, 1000); // Update every second

      return () => clearInterval(timer);
    }
  }, [remainingSeconds]);

  // Update error message when remainingSeconds changes
  useEffect(() => {
    if (remainingSeconds !== null && remainingSeconds > 0) {
      const minutes = Math.floor(remainingSeconds / 60);
      const seconds = remainingSeconds % 60;
      
      let timeMessage = '';
      if (language === 'tr') {
        if (minutes > 0 && seconds > 0) {
          timeMessage = `${minutes} dakika ${seconds} saniye`;
        } else if (minutes > 0) {
          timeMessage = `${minutes} dakika`;
        } else {
          timeMessage = `${seconds} saniye`;
        }
      } else {
        if (minutes > 0 && seconds > 0) {
          timeMessage = `${minutes} minute${minutes > 1 ? 's' : ''} ${seconds} second${seconds > 1 ? 's' : ''}`;
        } else if (minutes > 0) {
          timeMessage = `${minutes} minute${minutes > 1 ? 's' : ''}`;
        } else {
          timeMessage = `${seconds} second${seconds > 1 ? 's' : ''}`;
        }
      }
      
      const baseMessage = language === 'tr' 
        ? 'Çok fazla başarısız deneme. Lütfen'
        : 'Too many failed attempts. Please try again in';
      const suffix = language === 'tr' ? 'sonra tekrar deneyin.' : '.';
      setError(`${baseMessage} ${timeMessage} ${suffix}`);
    } else if (remainingSeconds === 0) {
      setError('');
      setRemainingSeconds(null);
    }
  }, [remainingSeconds, language]);

  const handleVerify = async () => {
    const verifyCode = useBackupCode ? backupCode : code;
    
    if (!useBackupCode && code.length !== 6) {
      setError(language === 'tr' ? 'Lütfen 6 haneli kodu girin' : 'Please enter 6-digit code');
      return;
    }

    if (useBackupCode && !backupCode.trim()) {
      setError(language === 'tr' ? 'Lütfen yedek kodu girin' : 'Please enter backup code');
      return;
    }

    try {
      setLoading(true);
      setError('');
      
      const storedToken = mfaToken || localStorage.getItem('mfa_token');
      
      // Generate device fingerprint if remember device is enabled
      const deviceFingerprint = rememberDevice ? generateDeviceFingerprint() : undefined;
      
      const response = await api.post('/auth/login/mfa', {
        mfa_token: storedToken,
        code: verifyCode,
        remember_device: rememberDevice,
        device_fingerprint: deviceFingerprint,
      });

      // Clear the temporary MFA token
      localStorage.removeItem('mfa_token');
      
      // Store the actual access token
      const accessToken = response.data.access_token;
      localStorage.setItem('token', accessToken);
      setToken(accessToken);
      
      // Redirect based on role
      // Root user always goes to admin panel, regardless of role
      // Role check is case-insensitive (ADMIN vs admin)
      if (response.data.role?.toLowerCase() === 'admin' || response.data.username?.toLowerCase() === 'root') {
        navigate('/admin');
      } else {
        navigate('/customer');
      }
    } catch (err: any) {
      // Handle rate limiting (429 Too Many Requests)
      const status = err.response?.status || err.status;
      const errorDetail = err.response?.data?.detail || err.response?.data?.message || err.message;
      
      if (status === 429) {
        // Extract minutes from error message (e.g., "Lütfen 15 dakika sonra tekrar deneyin." or "try again in 15 minutes")
        const minutesMatch = errorDetail?.match(/(\d+)\s*(?:dakika|minute)/i);
        const extractedMinutes = minutesMatch ? parseInt(minutesMatch[1], 10) : null;
        
        if (extractedMinutes !== null && extractedMinutes > 0) {
          // Convert minutes to seconds for countdown
          setRemainingSeconds(extractedMinutes * 60);
          // Error message will be updated by useEffect based on remainingSeconds
        } else {
          setRemainingSeconds(null);
          setError(errorDetail || (language === 'tr' 
            ? 'Çok fazla başarısız deneme. Lütfen daha sonra tekrar deneyin.'
            : 'Too many failed attempts. Please try again later.'));
        }
      } else {
        setRemainingSeconds(null); // Clear countdown on other errors
        setError(errorDetail || 'Verification failed');
      }
      // Clear the code on failure
      if (!useBackupCode) {
        setCode('');
      }
    } finally {
      setLoading(false);
    }
  };

  const handleCodeChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const value = e.target.value.replace(/\D/g, '').slice(0, 6);
    setCode(value);
    setError('');
  };

  const handleBackupCodeChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    // Allow alphanumeric and hyphen
    const value = e.target.value.toUpperCase().replace(/[^A-Z0-9-]/g, '').slice(0, 9);
    setBackupCode(value);
    setError('');
  };

  const handleKeyPress = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter') {
      handleVerify();
    }
  };

  return (
    <Container maxWidth="sm">
      <Box
        sx={{
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          minHeight: '100vh',
        }}
      >
        <Paper elevation={3} sx={{ p: 4, width: '100%' }}>
          <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'center', mb: 3 }}>
            <SecurityIcon sx={{ fontSize: 40, mr: 2, color: 'primary.main' }} />
            <Typography variant="h5" component="h1">
              {language === 'tr' ? 'Kimlik Doğrulama' : 'Authentication'}
            </Typography>
          </Box>

          {error && (
            <Alert severity="error" sx={{ mb: 3 }} onClose={() => setError('')}>
              {error}
            </Alert>
          )}

          {!useBackupCode ? (
            <>
              <Typography variant="body1" align="center" sx={{ mb: 3 }}>
                {language === 'tr' 
                  ? 'Authenticator uygulamanızdaki 6 haneli kodu girin'
                  : 'Enter the 6-digit code from your authenticator app'}
              </Typography>

              <TextField
                fullWidth
                value={code}
                onChange={handleCodeChange}
                onKeyPress={handleKeyPress}
                placeholder="000000"
                inputRef={inputRef}
                inputProps={{
                  maxLength: 6,
                  style: { 
                    textAlign: 'center', 
                    fontSize: '2rem', 
                    letterSpacing: '0.5rem', 
                    fontFamily: 'monospace' 
                  },
                }}
                sx={{ mb: 3 }}
                autoFocus
              />

              <FormControlLabel
                control={
                  <Checkbox
                    checked={rememberDevice}
                    onChange={(e) => setRememberDevice(e.target.checked)}
                  />
                }
                label={language === 'tr' ? 'Bu cihazı hatırla' : 'Remember this device'}
                sx={{ mb: 3, display: 'block' }}
              />

              <Button
                fullWidth
                variant="contained"
                onClick={handleVerify}
                disabled={code.length !== 6 || loading}
                sx={{ mb: 2 }}
              >
                {loading ? <CircularProgress size={24} /> : (language === 'tr' ? 'Doğrula' : 'Verify')}
              </Button>

              <Divider sx={{ my: 2 }}>
                <Typography variant="body2" color="text.secondary">
                  {language === 'tr' ? 'veya' : 'or'}
                </Typography>
              </Divider>

              <Box sx={{ textAlign: 'center' }}>
                <Link
                  component="button"
                  variant="body2"
                  onClick={() => {
                    setUseBackupCode(true);
                    setError('');
                  }}
                  sx={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 1 }}
                >
                  <KeyIcon fontSize="small" />
                  {language === 'tr' ? 'Yedek kod kullan' : 'Use backup code'}
                </Link>
              </Box>
            </>
          ) : (
            <>
              <Typography variant="body1" align="center" sx={{ mb: 3 }}>
                {language === 'tr' 
                  ? 'Kaydettiğiniz yedek kodlardan birini girin'
                  : 'Enter one of your saved backup codes'}
              </Typography>

              <TextField
                fullWidth
                value={backupCode}
                onChange={handleBackupCodeChange}
                onKeyPress={handleKeyPress}
                placeholder="XXXX-XXXX"
                inputProps={{
                  maxLength: 9,
                  style: { 
                    textAlign: 'center', 
                    fontSize: '1.5rem', 
                    letterSpacing: '0.2rem', 
                    fontFamily: 'monospace' 
                  },
                }}
                sx={{ mb: 3 }}
                autoFocus
              />

              <Alert severity="info" sx={{ mb: 3 }}>
                {language === 'tr' 
                  ? 'Her yedek kod sadece bir kez kullanılabilir.'
                  : 'Each backup code can only be used once.'}
              </Alert>

              <Button
                fullWidth
                variant="contained"
                onClick={handleVerify}
                disabled={!backupCode.trim() || loading}
                sx={{ mb: 2 }}
              >
                {loading ? <CircularProgress size={24} /> : (language === 'tr' ? 'Doğrula' : 'Verify')}
              </Button>

              <Box sx={{ textAlign: 'center' }}>
                <Link
                  component="button"
                  variant="body2"
                  onClick={() => {
                    setUseBackupCode(false);
                    setBackupCode('');
                    setError('');
                  }}
                >
                  {language === 'tr' ? 'Authenticator kodu kullan' : 'Use authenticator code'}
                </Link>
              </Box>
            </>
          )}

          <Divider sx={{ my: 3 }} />

          <Typography variant="body2" color="text.secondary" align="center">
            {language === 'tr' 
              ? 'Telefonunuza erişemiyorsanız ve yedek kodlarınız yoksa, IT yöneticinizle iletişime geçin.'
              : "If you can't access your phone and don't have backup codes, contact your IT administrator."}
          </Typography>
        </Paper>
      </Box>
    </Container>
  );
};

export default MFAVerify;

