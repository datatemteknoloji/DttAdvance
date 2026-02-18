import React, { useState, useEffect } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  Container,
  Paper,
  Typography,
  Box,
  Stepper,
  Step,
  StepLabel,
  Button,
  TextField,
  Alert,
  CircularProgress,
  Divider,
  IconButton,
  Tooltip,
  List,
  ListItem,
  ListItemIcon,
  ListItemText,
  Card,
  CardContent,
  Snackbar,
} from '@mui/material';
import {
  ContentCopy as CopyIcon,
  Visibility as VisibilityIcon,
  VisibilityOff as VisibilityOffIcon,
  Check as CheckIcon,
  Download as DownloadIcon,
  Security as SecurityIcon,
  PhoneAndroid as PhoneIcon,
  QrCode as QrCodeIcon,
} from '@mui/icons-material';
import { useLanguage } from '../../contexts/LanguageContext';
import { useTheme } from '@mui/material/styles';
import api from '../../services/api';

interface MFASetupData {
  qr_code: string;
  secret: string;
  provisioning_uri: string;
}

const MFASetup: React.FC = () => {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { t, language } = useLanguage();
  const theme = useTheme();
  const isDarkMode = theme.palette.mode === 'dark';
  
  const [activeStep, setActiveStep] = useState(0);
  const [loading, setLoading] = useState(true);
  const [showSuccessMessage, setShowSuccessMessage] = useState(false);
  const [error, setError] = useState('');
  const [setupData, setSetupData] = useState<MFASetupData | null>(null);
  const [showSecret, setShowSecret] = useState(false);
  const [verificationCode, setVerificationCode] = useState('');
  const [verifying, setVerifying] = useState(false);
  const [backupCodes, setBackupCodes] = useState<string[]>([]);
  const [copiedCodes, setCopiedCodes] = useState(false);
  const [acknowledgedBackup, setAcknowledgedBackup] = useState(false);
  const [redirectTimer, setRedirectTimer] = useState<NodeJS.Timeout | null>(null);
  
  const mfaToken = searchParams.get('token');

  const steps = [
    language === 'tr' ? 'Authenticator Kurulumu' : 'Authenticator Setup',
    language === 'tr' ? 'Kod Doğrulama' : 'Code Verification',
    language === 'tr' ? 'Yedek Kodlar' : 'Backup Codes',
  ];

  useEffect(() => {
    const initializeToken = async () => {
      // Don't check token if we're showing success message (user is completing setup)
      if (showSuccessMessage) {
        return;
      }
      
      if (mfaToken) {
        localStorage.setItem('token', mfaToken);
        // Verify token is set before making API call
        const verifyToken = localStorage.getItem('token');
        if (verifyToken === mfaToken) {
          await fetchSetupData();
        } else {
          setError(language === 'tr' ? 'Token kaydedilemedi. Lütfen tekrar giriş yapın.' : 'Token could not be saved. Please login again.');
          setLoading(false);
        }
      } else {
        // If no token in URL, check localStorage
        const storedToken = localStorage.getItem('token');
        if (storedToken) {
          await fetchSetupData();
        } else {
          setError(language === 'tr' ? 'Oturum bulunamadı. Lütfen tekrar giriş yapın.' : 'Session not found. Please login again.');
          setLoading(false);
        }
      }
    };
    
    initializeToken();
  }, [mfaToken, showSuccessMessage]);

  const fetchSetupData = async () => {
    try {
      setLoading(true);
      const response = await api.get('/mfa/setup');
      setSetupData(response.data);
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to load MFA setup');
    } finally {
      setLoading(false);
    }
  };

  const handleVerifyCode = async () => {
    if (verificationCode.length !== 6) {
      setError(language === 'tr' ? 'Lütfen 6 haneli kodu girin' : 'Please enter 6-digit code');
      return;
    }

    try {
      setVerifying(true);
      setError('');
      
      await api.post('/mfa/setup/verify', {
        code: verificationCode,
        remember_device: false,
      });

      // Generate backup codes
      const backupResponse = await api.post('/mfa/backup-codes');
      setBackupCodes(backupResponse.data.codes);
      
      setActiveStep(2);
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Verification failed');
    } finally {
      setVerifying(false);
    }
  };

  const handleCopySecret = () => {
    if (setupData?.secret) {
      navigator.clipboard.writeText(setupData.secret);
    }
  };

  const handleCopyBackupCodes = () => {
    const codesText = backupCodes.join('\n');
    navigator.clipboard.writeText(codesText);
    setCopiedCodes(true);
    setTimeout(() => setCopiedCodes(false), 2000);
  };

  const handleDownloadBackupCodes = () => {
    const codesText = `DataCop MFA Backup Codes\n${'='.repeat(30)}\n\n${backupCodes.map((code, i) => `${i + 1}. ${code}`).join('\n')}\n\n${language === 'tr' ? 'Her kod sadece bir kez kullanılabilir.\nBu kodları güvenli bir yerde saklayın!' : 'Each code can only be used once.\nKeep these codes in a safe place!'}`;
    
    const blob = new Blob([codesText], { type: 'text/plain' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'datacop-backup-codes.txt';
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleDownloadGuide = () => {
    const lang = language === 'tr' ? 'tr' : 'en';
    // Determine the correct API base URL
    const hostname = window.location.hostname;
    const isNetworkAccess = hostname !== 'localhost' && hostname !== '127.0.0.1';
    let baseUrl = '/api/v1';
    if (isNetworkAccess) {
      const protocol = window.location.protocol;
      const port = window.location.port ? `:${window.location.port}` : '';
      baseUrl = `${protocol}//${hostname}${port}/api/v1`;
    }
    window.open(`${baseUrl}/docs/mfa-setup?lang=${lang}`, '_blank');
  };

  const handleComplete = () => {
    if (!acknowledgedBackup) {
      setError(language === 'tr' ? 'Lütfen yedek kodları kaydettiğinizi onaylayın' : 'Please confirm you have saved the backup codes');
      return;
    }
    
    // Show success message first - this will trigger the useEffect below
    setShowSuccessMessage(true);
  };
  
  // Handle redirect after success message is shown
  useEffect(() => {
    if (!showSuccessMessage) {
      return;
    }
    
    // Clear any existing timer
    if (redirectTimer) {
      clearTimeout(redirectTimer);
    }
    
    // Wait 2 seconds to show success message, then clear token and redirect
    const timer = setTimeout(() => {
      setShowSuccessMessage(false);
    // Clear MFA setup token from localStorage
    localStorage.removeItem('token');
      // Small delay before navigation to ensure state updates are complete
      setTimeout(() => {
    navigate('/login');
      }, 100);
    }, 2000); // Wait 2 seconds for user to read the success message
    
    setRedirectTimer(timer);
    
    // Cleanup timer on unmount or when showSuccessMessage changes
    return () => {
      if (timer) {
        clearTimeout(timer);
      }
    };
  }, [showSuccessMessage, navigate]);

  const handleCodeChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const value = e.target.value.replace(/\D/g, '').slice(0, 6);
    setVerificationCode(value);
    
    // Auto-submit when 6 digits entered
    if (value.length === 6) {
      setVerificationCode(value);
    }
  };

  if (loading) {
    return (
      <Container maxWidth="sm">
        <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '100vh' }}>
          <CircularProgress />
        </Box>
      </Container>
    );
  }

  return (
    <Container maxWidth="md">
      <Box sx={{ py: 4 }}>
        <Paper 
          elevation={3} 
          sx={{ 
            p: 4,
            ...(isDarkMode && {
              bgcolor: 'grey.800',
              border: '1px solid',
              borderColor: 'grey.700',
            }),
          }}
        >
          <Box sx={{ display: 'flex', alignItems: 'center', mb: 3 }}>
            <SecurityIcon sx={{ fontSize: 40, mr: 2, color: 'primary.main' }} />
            <Box>
              <Typography variant="h4" component="h1">
                {language === 'tr' ? 'Çok Faktörlü Kimlik Doğrulama' : 'Multi-Factor Authentication'}
              </Typography>
              <Typography variant="body2" color="text.secondary">
                {language === 'tr' ? 'Hesabınızı korumak için MFA kurulumunu tamamlayın' : 'Complete MFA setup to protect your account'}
              </Typography>
            </Box>
          </Box>

          <Stepper activeStep={activeStep} sx={{ mb: 4 }}>
            {steps.map((label) => (
              <Step key={label}>
                <StepLabel>{label}</StepLabel>
              </Step>
            ))}
          </Stepper>

          {error && (
            <Alert severity="error" sx={{ mb: 3 }} onClose={() => setError('')}>
              {error}
            </Alert>
          )}

          {/* Step 1: QR Code Setup */}
          {activeStep === 0 && setupData && (
            <Box>
              <Box sx={{ display: 'flex', flexDirection: { xs: 'column', md: 'row' }, gap: 4 }}>
                {/* QR Code */}
                <Box sx={{ flex: 1, textAlign: 'center' }}>
                  <Typography variant="h6" gutterBottom>
                    <QrCodeIcon sx={{ mr: 1, verticalAlign: 'middle' }} />
                    {language === 'tr' ? 'QR Kodu Okutun' : 'Scan QR Code'}
                  </Typography>
                  <Box
                    sx={{
                      p: 2,
                      bgcolor: 'white',
                      borderRadius: 2,
                      display: 'inline-block',
                      boxShadow: 1,
                    }}
                  >
                    <img
                      src={setupData.qr_code}
                      alt="MFA QR Code"
                      style={{ maxWidth: '200px', height: 'auto' }}
                    />
                  </Box>
                </Box>

                {/* Instructions */}
                <Box sx={{ flex: 1 }}>
                  <Typography variant="h6" gutterBottom>
                    <PhoneIcon sx={{ mr: 1, verticalAlign: 'middle' }} />
                    {language === 'tr' ? 'Kurulum Adımları' : 'Setup Steps'}
                  </Typography>
                  <List dense>
                    <ListItem>
                      <ListItemIcon><CheckIcon color="primary" /></ListItemIcon>
                      <ListItemText 
                        primary={language === 'tr' ? '1. Authenticator uygulamasını indirin' : '1. Download an authenticator app'}
                        secondary="Google Authenticator, Microsoft Authenticator, Authy"
                      />
                    </ListItem>
                    <ListItem>
                      <ListItemIcon><CheckIcon color="primary" /></ListItemIcon>
                      <ListItemText 
                        primary={language === 'tr' ? '2. "+" veya "Hesap Ekle" butonuna tıklayın' : '2. Tap "+" or "Add Account"'}
                      />
                    </ListItem>
                    <ListItem>
                      <ListItemIcon><CheckIcon color="primary" /></ListItemIcon>
                      <ListItemText 
                        primary={language === 'tr' ? '3. QR kodu okutun' : '3. Scan the QR code'}
                      />
                    </ListItem>
                  </List>

                  <Divider sx={{ my: 2 }} />

                  {/* Manual Entry */}
                  <Typography variant="subtitle2" color="text.secondary" gutterBottom>
                    {language === 'tr' ? 'QR kodu okutamıyorsanız, kodu manuel girin:' : "Can't scan? Enter code manually:"}
                  </Typography>
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                    <TextField
                      fullWidth
                      size="small"
                      value={showSecret ? setupData.secret : '••••••••••••••••'}
                      InputProps={{
                        readOnly: true,
                        sx: { fontFamily: 'monospace' },
                        endAdornment: (
                          <Box>
                            <IconButton size="small" onClick={() => setShowSecret(!showSecret)}>
                              {showSecret ? <VisibilityOffIcon /> : <VisibilityIcon />}
                            </IconButton>
                            <Tooltip title={language === 'tr' ? 'Kopyala' : 'Copy'}>
                              <IconButton size="small" onClick={handleCopySecret}>
                                <CopyIcon />
                              </IconButton>
                            </Tooltip>
                          </Box>
                        ),
                      }}
                    />
                  </Box>

                  <Button
                    variant="text"
                    startIcon={<DownloadIcon />}
                    onClick={handleDownloadGuide}
                    sx={{ mt: 2 }}
                  >
                    {language === 'tr' ? 'Detaylı Kurulum Rehberi (PDF)' : 'Detailed Setup Guide (PDF)'}
                  </Button>
                </Box>
              </Box>

              <Box sx={{ mt: 4, display: 'flex', justifyContent: 'flex-end' }}>
                <Button
                  variant="contained"
                  onClick={() => setActiveStep(1)}
                >
                  {language === 'tr' ? 'Devam' : 'Continue'}
                </Button>
              </Box>
            </Box>
          )}

          {/* Step 2: Verification */}
          {activeStep === 1 && (
            <Box sx={{ maxWidth: 400, mx: 'auto', textAlign: 'center' }}>
              <Typography variant="h6" gutterBottom>
                {language === 'tr' ? 'Doğrulama Kodunu Girin' : 'Enter Verification Code'}
              </Typography>
              <Typography variant="body2" color="text.secondary" sx={{ mb: 3 }}>
                {language === 'tr' 
                  ? 'Authenticator uygulamanızda görünen 6 haneli kodu girin'
                  : 'Enter the 6-digit code shown in your authenticator app'}
              </Typography>

              <TextField
                fullWidth
                value={verificationCode}
                onChange={handleCodeChange}
                placeholder="000000"
                inputProps={{
                  maxLength: 6,
                  style: { textAlign: 'center', fontSize: '2rem', letterSpacing: '0.5rem', fontFamily: 'monospace' },
                }}
                sx={{ mb: 3 }}
                autoFocus
              />

              <Box sx={{ display: 'flex', gap: 2, justifyContent: 'center' }}>
                <Button
                  variant="outlined"
                  onClick={() => setActiveStep(0)}
                >
                  {language === 'tr' ? 'Geri' : 'Back'}
                </Button>
                <Button
                  variant="contained"
                  onClick={handleVerifyCode}
                  disabled={verificationCode.length !== 6 || verifying}
                >
                  {verifying ? <CircularProgress size={24} /> : (language === 'tr' ? 'Doğrula' : 'Verify')}
                </Button>
              </Box>
            </Box>
          )}

          {/* Step 3: Backup Codes */}
          {activeStep === 2 && (
            <Box>
              <Alert severity="warning" sx={{ mb: 3 }}>
                {language === 'tr' 
                  ? 'Bu kodları güvenli bir yerde saklayın! Her kod sadece bir kez kullanılabilir.'
                  : 'Save these codes in a secure place! Each code can only be used once.'}
              </Alert>

              <Typography variant="h6" gutterBottom>
                {language === 'tr' ? 'Yedek Kodlarınız' : 'Your Backup Codes'}
              </Typography>

              <Card 
                variant="outlined" 
                sx={{ 
                  mb: 3,
                  ...(isDarkMode && {
                    bgcolor: 'grey.800',
                    borderColor: 'grey.700',
                  }),
                }}
              >
                <CardContent>
                  <Box sx={{ 
                    display: 'grid', 
                    gridTemplateColumns: 'repeat(2, 1fr)', 
                    gap: 1,
                    fontFamily: 'monospace',
                    fontSize: '1.1rem',
                  }}>
                    {backupCodes.map((code, index) => (
                      <Box 
                        key={index} 
                        sx={{ 
                          p: 1, 
                          bgcolor: isDarkMode ? 'grey.700' : 'grey.100',
                          color: isDarkMode ? '#ffffff' : 'text.primary',
                          borderRadius: 1, 
                          textAlign: 'center',
                          border: isDarkMode ? '1px solid' : 'none',
                          borderColor: isDarkMode ? 'grey.600' : 'transparent',
                        }}
                      >
                        {code}
                      </Box>
                    ))}
                  </Box>
                </CardContent>
              </Card>

              <Box sx={{ display: 'flex', gap: 2, mb: 3 }}>
                <Button
                  variant="outlined"
                  startIcon={copiedCodes ? <CheckIcon /> : <CopyIcon />}
                  onClick={handleCopyBackupCodes}
                >
                  {copiedCodes 
                    ? (language === 'tr' ? 'Kopyalandı!' : 'Copied!')
                    : (language === 'tr' ? 'Kopyala' : 'Copy')}
                </Button>
                <Button
                  variant="outlined"
                  startIcon={<DownloadIcon />}
                  onClick={handleDownloadBackupCodes}
                >
                  {language === 'tr' ? 'İndir' : 'Download'}
                </Button>
              </Box>

              <Box 
                sx={{ 
                  display: 'flex', 
                  alignItems: 'center', 
                  mb: 3,
                  cursor: 'pointer',
                }}
                onClick={() => setAcknowledgedBackup(!acknowledgedBackup)}
              >
                <input
                  type="checkbox"
                  checked={acknowledgedBackup}
                  onChange={(e) => setAcknowledgedBackup(e.target.checked)}
                  style={{ marginRight: 8, width: 20, height: 20 }}
                />
                <Typography>
                  {language === 'tr' 
                    ? 'Yedek kodları güvenli bir yerde sakladım'
                    : 'I have saved my backup codes in a secure place'}
                </Typography>
              </Box>

              <Box sx={{ display: 'flex', justifyContent: 'flex-end' }}>
                <Button
                  variant="contained"
                  onClick={handleComplete}
                  disabled={!acknowledgedBackup}
                >
                  {language === 'tr' ? 'Kurulumu Tamamla' : 'Complete Setup'}
                </Button>
              </Box>
            </Box>
          )}
        </Paper>
        
        {/* Success Message Snackbar */}
        <Snackbar
          open={showSuccessMessage}
          autoHideDuration={null}
          onClose={() => {}}
          anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
        >
          <Alert 
            onClose={() => {}} 
            severity="success" 
            sx={{ width: '100%' }}
          >
            {language === 'tr' 
              ? 'MFA kurulumu başarıyla tamamlandı! Giriş sayfasına yönlendiriliyorsunuz...'
              : 'MFA setup completed successfully! Redirecting to login page...'}
          </Alert>
        </Snackbar>
      </Box>
    </Container>
  );
};

export default MFASetup;

