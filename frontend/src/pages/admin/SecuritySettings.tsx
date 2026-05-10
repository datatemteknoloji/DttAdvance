import React, { useState, useEffect } from 'react';
import {
  Box,
  Paper,
  Typography,
  Tabs,
  Tab,
  TextField,
  Button,
  Switch,
  FormControlLabel,
  Alert,
  Snackbar,
  CircularProgress,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  IconButton,
  Tooltip,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Chip,
  Divider,
  Card,
  CardContent,
  Accordion,
  AccordionSummary,
  AccordionDetails,
  Checkbox,
  InputAdornment,
} from '@mui/material';
import {
  Security as SecurityIcon,
  Refresh as RefreshIcon,
  Delete as DeleteIcon,
  Upload as UploadIcon,
  Check as CheckIcon,
  Close as CloseIcon,
  Download as DownloadIcon,
  VpnKey as KeyIcon,
  Visibility as ViewIcon,
  ExpandMore as ExpandMoreIcon,
  Add as AddIcon,
  Search as SearchIcon,
  ArrowUpward as ArrowUpIcon,
  ArrowDownward as ArrowDownIcon,
} from '@mui/icons-material';
import { useLanguage } from '../../contexts/LanguageContext';
import { useAuth } from '../../services/auth';
import { isAdmin, isDeveloper } from '../../utils/userUtils';
import api from '../../services/api';
import { useTheme } from '@mui/material/styles';

interface SSOConfig {
  sso_enabled: boolean;
  kerberos_realm: string | null;
  keytab_path: string;
  service_principal: string | null;
  keytab_exists: boolean;
  gssapi_available: boolean;
}

interface MFAConfig {
  mfa_enabled: boolean;
  remember_days: number;
  issuer_name: string;
}


interface TabPanelProps {
  children?: React.ReactNode;
  index: number;
  value: number;
}

function TabPanel(props: TabPanelProps) {
  const { children, value, index, ...other } = props;
  return (
    <div
      role="tabpanel"
      hidden={value !== index}
      id={`security-tabpanel-${index}`}
      aria-labelledby={`security-tab-${index}`}
      {...other}
    >
      {value === index && <Box sx={{ py: 3 }}>{children}</Box>}
    </div>
  );
}

const SecuritySettings: React.FC = () => {
  const { language, t } = useLanguage();
  const theme = useTheme();
  const isDarkMode = theme.palette.mode === 'dark';
  const { user } = useAuth();
  const adminReadOnly = isAdmin(user);
  const isRoot = isDeveloper(user);

  // Helper function to format error messages from backend
  const formatErrorMessage = (err: any, defaultMessage: string): string => {
    if (err.response?.data?.detail) {
      const detail = err.response.data.detail;
      if (Array.isArray(detail)) {
        // Pydantic validation errors - format them
        return detail.map((error: any) => {
          const field = error.loc?.slice(1).join('.') || 'field'; // Remove 'body' from loc
          return `${field}: ${error.msg}`;
        }).join(', ');
      } else if (typeof detail === 'string') {
        return detail;
      } else {
        return JSON.stringify(detail);
      }
    }
    return defaultMessage;
  };
  
  const [tabValue, setTabValue] = useState(0);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [snackbar, setSnackbar] = useState({ open: false, message: '', severity: 'success' as 'success' | 'error' | 'info' | 'warning' });
  
  // SSO Config
  const [ssoConfig, setSsoConfig] = useState<SSOConfig | null>(null);
  const [ssoForm, setSsoForm] = useState({
    sso_enabled: false,
    kerberos_realm: '',
    service_principal: '',
  });
  
  // MFA Config
  const [mfaConfig, setMfaConfig] = useState<MFAConfig | null>(null);
  const [mfaForm, setMfaForm] = useState({
    mfa_enabled: false,
    remember_days: 7,
    issuer_name: 'DttAdvance Enterprise Platform',
  });
  

  // Certificate Management
  const [certificates, setCertificates] = useState<any>(null);
  const [certLoading, setCertLoading] = useState(false);
  const [certUploadDialogOpen, setCertUploadDialogOpen] = useState(false);
  const [certUploadType, setCertUploadType] = useState<'ad' | 'vcenter'>('ad');
  const [certUploadVcenterId, setCertUploadVcenterId] = useState<number | null>(null);
  const [certFile, setCertFile] = useState<File | null>(null);
  const [certUploading, setCertUploading] = useState(false);
  const [certViewDialogOpen, setCertViewDialogOpen] = useState(false);
  const [certViewDetails, setCertViewDetails] = useState<any>(null);

  // Nginx SSL Certificate Management
  const [nginxCertStatus, setNginxCertStatus] = useState<any>(null);
  const [nginxCertLoading, setNginxCertLoading] = useState(false);
  const [nginxConfig, setNginxConfig] = useState<string>('');
  const [nginxConfigDialogOpen, setNginxConfigDialogOpen] = useState(false);
  const [nginxGenerateDialogOpen, setNginxGenerateDialogOpen] = useState(false);
  const [nginxUploadDialogOpen, setNginxUploadDialogOpen] = useState(false);
  const [nginxGenerateDomain, setNginxGenerateDomain] = useState('');
  const [nginxGenerateDays, setNginxGenerateDays] = useState(365);
  const [nginxGenerateRestart, setNginxGenerateRestart] = useState(false);
  const [nginxGenerateLoading, setNginxGenerateLoading] = useState(false);
  const [nginxCertFile, setNginxCertFile] = useState<File | null>(null);
  const [nginxKeyFile, setNginxKeyFile] = useState<File | null>(null);
  const [nginxUploadRestart, setNginxUploadRestart] = useState(false);
  const [nginxUploadLoading, setNginxUploadLoading] = useState(false);
  
  // AD CA ile CSR oluşturma
  const [nginxGenerateCSRDialogOpen, setNginxGenerateCSRDialogOpen] = useState(false);
  const [nginxGenerateCSRDomain, setNginxGenerateCSRDomain] = useState('');
  const [nginxGenerateCSRIP, setNginxGenerateCSRIP] = useState('');
  const [nginxGenerateCSRSAN, setNginxGenerateCSRSAN] = useState('');
  const [nginxGenerateCSRCountry, setNginxGenerateCSRCountry] = useState('');
  const [nginxGenerateCSRState, setNginxGenerateCSRState] = useState('');
  const [nginxGenerateCSRLocality, setNginxGenerateCSRLocality] = useState('');
  const [nginxGenerateCSROrganization, setNginxGenerateCSROrganization] = useState('');
  const [nginxGenerateCSRLoading, setNginxGenerateCSRLoading] = useState(false);
  const [nginxCSRGenerated, setNginxCSRGenerated] = useState(false);
  const [nginxCSRWarning, setNginxCSRWarning] = useState<string | null>(null);
  const [nginxGenerateCSRManualOverride, setNginxGenerateCSRManualOverride] = useState(false);
  
  // Accordion states for certificate sections (default: closed)
  const [nginxAccordionExpanded, setNginxAccordionExpanded] = useState(false);
  const [vcenterAccordionExpanded, setVcenterAccordionExpanded] = useState(false);
  const [adAccordionExpanded, setAdAccordionExpanded] = useState(false);

  // SSO Test
  const [testResult, setTestResult] = useState<any>(null);
  const [testing, setTesting] = useState(false);

  // Token Management
  const [tokenSettings, setTokenSettings] = useState({
    access_token_expire_minutes: 1440,
    refresh_token_expire_days: 30,
    session_timeout_minutes: 30,
    max_concurrent_sessions: 5,
  });
  const [tokenSettingsLoading, setTokenSettingsLoading] = useState(false);
  const [activeSessions, setActiveSessions] = useState<any[]>([]);
  const [sessionsLoading, setSessionsLoading] = useState(false);
  const [invalidateDialogOpen, setInvalidateDialogOpen] = useState(false);
  const [sessionToInvalidate, setSessionToInvalidate] = useState<string | null>(null);
  const [invalidating, setInvalidating] = useState(false);
  const [sessionSearchTerm, setSessionSearchTerm] = useState('');
  const [sessionSortBy, setSessionSortBy] = useState<string>('');
  const [sessionSortOrder, setSessionSortOrder] = useState<'asc' | 'desc'>('asc');

  // Email Settings
  const [smtpEnabled, setSmtpEnabled] = useState(false);
  const [smtpConfig, setSmtpConfig] = useState<any>(null);
  const [smtpForm, setSmtpForm] = useState({
    smtp_server: '',
    smtp_port: 587,
    use_tls: true,
    use_ssl: false,
    username: '',
    password: '',
    from_email: '',
    from_name: 'DataCop Platform',
    to_email: '',  // Tek e-posta adresi (tüm bildirimler buraya gönderilir)
  });
  const [smtpTesting, setSmtpTesting] = useState(false);
  const [notificationPrefs, setNotificationPrefs] = useState({
    vm_power_state: false,
    problem_alerts: false,
    backup_completion: false,
    security_events: false,
    vcenter_sync_failures: false,
    announcement_created: false,
  });

  useEffect(() => {
    fetchConfigs();
    if (tabValue === 0) {
      fetchTokenSettings();
      fetchActiveSessions();
    } else if (tabValue === 3) {
      loadCertificates();
      loadNginxCertStatus();
      loadNginxConfig();
    } else if (tabValue === 4) {
      loadEmailSettings();
    }
  }, [tabValue, language]);

  // CSR Dialog açıldığında certificates yüklendiğinden emin ol
  useEffect(() => {
    if (nginxGenerateCSRDialogOpen && !certificates) {
      loadCertificates();
    }
  }, [nginxGenerateCSRDialogOpen, certificates]);

  const fetchConfigs = async () => {
    try {
      setLoading(true);
      const [ssoResponse, mfaResponse] = await Promise.all([
        api.get('/sso/config'),
        api.get('/sso/mfa-config'),
      ]);
      
      setSsoConfig(ssoResponse.data);
      setSsoForm({
        sso_enabled: ssoResponse.data.sso_enabled,
        kerberos_realm: ssoResponse.data.kerberos_realm || '',
        service_principal: ssoResponse.data.service_principal || '',
      });
      
      setMfaConfig(mfaResponse.data);
      setMfaForm({
        mfa_enabled: mfaResponse.data.mfa_enabled,
        remember_days: mfaResponse.data.remember_days,
        issuer_name: mfaResponse.data.issuer_name,
      });
    } catch (err: any) {
      setSnackbar({
        open: true,
        message: err.response?.data?.detail || 'Failed to load configuration',
        severity: 'error',
      });
    } finally {
      setLoading(false);
    }
  };

  const fetchTokenSettings = async () => {
    try {
      setTokenSettingsLoading(true);
      const response = await api.get('/settings/token-settings');
      setTokenSettings(response.data);
    } catch (err: any) {
      setSnackbar({
        open: true,
        message: formatErrorMessage(err, language === 'tr' ? 'Token ayarları yüklenemedi' : 'Failed to load token settings'),
        severity: 'error',
      });
    } finally {
      setTokenSettingsLoading(false);
    }
  };

  const fetchActiveSessions = async () => {
    try {
      setSessionsLoading(true);
      const response = await api.get('/settings/active-sessions');
      setActiveSessions(response.data.sessions || []);
    } catch (err: any) {
      setSnackbar({
        open: true,
        message: formatErrorMessage(err, language === 'tr' ? 'Aktif session\'lar yüklenemedi' : 'Failed to load active sessions'),
        severity: 'error',
      });
    } finally {
      setSessionsLoading(false);
    }
  };

  const handleSaveTokenSettings = async () => {
    try {
      setSaving(true);
      await api.post('/settings/token-settings', tokenSettings);
      await fetchTokenSettings();
      setSnackbar({
        open: true,
        message: language === 'tr' ? 'Token ayarları kaydedildi' : 'Token settings saved',
        severity: 'success',
      });
    } catch (err: any) {
      setSnackbar({
        open: true,
        message: formatErrorMessage(err, language === 'tr' ? 'Token ayarları kaydedilemedi' : 'Failed to save token settings'),
        severity: 'error',
      });
    } finally {
      setSaving(false);
    }
  };

  const handleInvalidateSession = async () => {
    if (!sessionToInvalidate) return;
    
    try {
      setInvalidating(true);
      await api.post(`/settings/active-sessions/${sessionToInvalidate}/invalidate`);
      setSnackbar({
        open: true,
        message: language === 'tr' ? 'Session iptal edildi' : 'Session invalidated',
        severity: 'success',
      });
      setInvalidateDialogOpen(false);
      setSessionToInvalidate(null);
      await fetchActiveSessions();
    } catch (err: any) {
      setSnackbar({
        open: true,
        message: formatErrorMessage(err, language === 'tr' ? 'Session iptal edilemedi' : 'Failed to invalidate session'),
        severity: 'error',
      });
    } finally {
      setInvalidating(false);
    }
  };

  const handleSessionSort = (column: string) => {
    if (sessionSortBy === column) {
      setSessionSortOrder(sessionSortOrder === 'asc' ? 'desc' : 'asc');
    } else {
      setSessionSortBy(column);
      setSessionSortOrder('asc');
    }
  };

  const getSortedAndFilteredSessions = () => {
    let filtered = [...activeSessions];

    // Filter by search term (username or IP address)
    if (sessionSearchTerm) {
      const searchLower = sessionSearchTerm.toLowerCase();
      filtered = filtered.filter(session => 
        (session.username?.toLowerCase().includes(searchLower) || false) ||
        (session.ip_address?.toLowerCase().includes(searchLower) || false)
      );
    }

    // Sort
    if (sessionSortBy) {
      filtered.sort((a, b) => {
        let aVal = a[sessionSortBy];
        let bVal = b[sessionSortBy];

        // Handle null/undefined values
        if (aVal == null) aVal = '';
        if (bVal == null) bVal = '';

        // Convert to string for comparison
        const aStr = String(aVal).toLowerCase();
        const bStr = String(bVal).toLowerCase();

        if (sessionSortOrder === 'asc') {
          return aStr.localeCompare(bStr);
        } else {
          return bStr.localeCompare(aStr);
        }
      });
    }

    return filtered;
  };



  const handleSaveSSOConfig = async () => {
    try {
      setSaving(true);
      await api.put('/sso/config', {
        sso_enabled: ssoForm.sso_enabled,
        kerberos_realm: ssoForm.kerberos_realm || null,
        service_principal: ssoForm.service_principal || null,
      });
      
      await fetchConfigs();
      setSnackbar({
        open: true,
        message: language === 'tr' ? 'SSO ayarları kaydedildi' : 'SSO settings saved',
        severity: 'success',
      });
    } catch (err: any) {
      setSnackbar({
        open: true,
        message: err.response?.data?.detail || 'Failed to save',
        severity: 'error',
      });
    } finally {
      setSaving(false);
    }
  };

  const handleSaveMFAConfig = async () => {
    try {
      setSaving(true);
      await api.put('/sso/mfa-config', mfaForm);
      
      await fetchConfigs();
      setSnackbar({
        open: true,
        message: language === 'tr' ? 'MFA ayarları kaydedildi' : 'MFA settings saved',
        severity: 'success',
      });
    } catch (err: any) {
      setSnackbar({
        open: true,
        message: err.response?.data?.detail || 'Failed to save',
        severity: 'error',
      });
    } finally {
      setSaving(false);
    }
  };

  const handleTestSSO = async () => {
    try {
      setTesting(true);
      const response = await api.post('/sso/test');
      setTestResult(response.data);
    } catch (err: any) {
      setSnackbar({
        open: true,
        message: err.response?.data?.detail || 'Test failed',
        severity: 'error',
      });
    } finally {
      setTesting(false);
    }
  };

  const handleUploadKeytab = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;

    const formData = new FormData();
    formData.append('file', file);

    try {
      setSaving(true);
      await api.post('/sso/keytab', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      
      await fetchConfigs();
      setSnackbar({
        open: true,
        message: language === 'tr' ? 'Keytab dosyası yüklendi' : 'Keytab file uploaded',
        severity: 'success',
      });
    } catch (err: any) {
      setSnackbar({
        open: true,
        message: err.response?.data?.detail || 'Upload failed',
        severity: 'error',
      });
    } finally {
      setSaving(false);
    }
  };


  // Certificate Management Functions
  const loadCertificates = async () => {
    setCertLoading(true);
    try {
      const response = await api.get('/iam/certificates/list');
      setCertificates(response.data);
      
      // vCenter listesini de al (sertifika yoksa bile gösterilmeli)
      try {
        const vcentersRes = await api.get('/vcenters');
        const vcenters = vcentersRes.data;
        
        // Mevcut vCenter sertifikalarına, sertifikası olmayan vCenter'ları da ekle
        const allVCenters = vcenters.map((vc: any) => {
          const existingCert = response.data.vcenters?.find((cert: any) => cert.vcenter_id === vc.id);
          if (existingCert) {
            return existingCert;
          }
          return {
            vcenter_id: vc.id,
            vcenter_name: vc.environment_name,
            vcenter_hostname: vc.hostname,
            exists: false,
            filename: `vcenter-${vc.id}-ca.pem`,
            path: null,
            details: null
          };
        });
        
        setCertificates({
          ...response.data,
          vcenters: allVCenters
        });
      } catch (error) {
        console.error('Failed to load vCenters:', error);
      }
    } catch (error) {
      console.error('Failed to load certificates:', error);
    } finally {
      setCertLoading(false);
    }
  };

  const handleCertUpload = async () => {
    if (!certFile) return;
    
    setCertUploading(true);
    try {
      const formData = new FormData();
      formData.append('file', certFile);
      
      let url = `/iam/certificates/upload/${certUploadType}`;
      if (certUploadType === 'vcenter' && certUploadVcenterId) {
        url += `?vcenter_id=${certUploadVcenterId}`;
      }
      
      await api.post(url, formData, {
        headers: {
          'Content-Type': 'multipart/form-data',
        },
      });
      
      setCertUploadDialogOpen(false);
      setCertFile(null);
      await loadCertificates();
      setSnackbar({
        open: true,
        message: language === 'tr' ? 'Sertifika yüklendi' : 'Certificate uploaded',
        severity: 'success',
      });
    } catch (error: any) {
      setSnackbar({
        open: true,
        message: error.response?.data?.detail || (language === 'tr' ? 'Sertifika yüklenemedi' : 'Certificate upload failed'),
        severity: 'error',
      });
    } finally {
      setCertUploading(false);
    }
  };

  const handleCertDelete = async (type: 'ad' | 'vcenter', vcenterId?: number) => {
    if (!window.confirm(language === 'tr' ? 'Sertifikayı silmek istediğinize emin misiniz?' : 'Are you sure you want to delete the certificate?')) {
      return;
    }
    
    try {
      let url = `/iam/certificates/${type}`;
      if (type === 'vcenter' && vcenterId) {
        url += `?vcenter_id=${vcenterId}`;
      }
      
      await api.delete(url);
      await loadCertificates();
      setSnackbar({
        open: true,
        message: language === 'tr' ? 'Sertifika silindi' : 'Certificate deleted',
        severity: 'success',
      });
    } catch (error: any) {
      setSnackbar({
        open: true,
        message: error.response?.data?.detail || (language === 'tr' ? 'Sertifika silinemedi' : 'Certificate delete failed'),
        severity: 'error',
      });
    }
  };

  const handleCertView = async (type: 'ad' | 'vcenter', vcenterId?: number) => {
    try {
      let url = `/iam/certificates/${type}/status`;
      if (type === 'vcenter' && vcenterId) {
        url += `?vcenter_id=${vcenterId}`;
      }
      
      const response = await api.get(url);
      setCertViewDetails(response.data);
      setCertViewDialogOpen(true);
    } catch (error) {
      console.error('Failed to load certificate details:', error);
    }
  };

  // Nginx SSL Certificate Functions
  const loadNginxCertStatus = async () => {
    setNginxCertLoading(true);
    try {
      const response = await api.get('/settings/nginx/certificates/status');
      setNginxCertStatus(response.data);
    } catch (error: any) {
      console.error('Failed to load Nginx certificate status:', error);
    } finally {
      setNginxCertLoading(false);
    }
  };

  const loadNginxConfig = async () => {
    try {
      const response = await api.get('/settings/nginx/config');
      setNginxConfig(response.data.content);
    } catch (error: any) {
      // Nginx config dosyası bulunamadığında (404) bu normal olabilir
      // Backend container'ında nginx config mount edilmemiş olabilir
      if (error.response?.status === 404) {
        console.warn('Nginx config file not found (this is OK if nginx is not mounted in backend container)');
        setNginxConfig(language === 'tr' 
          ? '# Nginx konfigürasyon dosyası bulunamadı.\n# Nginx config dosyası backend container\'ına mount edilmemiş olabilir.\n# Sertifika yönetimi çalışmaya devam edebilir.'
          : '# Nginx configuration file not found.\n# Nginx config file may not be mounted in backend container.\n# Certificate management can still work.');
      } else {
        console.error('Failed to load Nginx config:', error);
        setNginxConfig(language === 'tr'
          ? '# Nginx konfigürasyonu yüklenemedi.'
          : '# Failed to load Nginx configuration.');
      }
    }
  };

  const handleNginxGenerateSelfSigned = async () => {
    if (!nginxGenerateDomain) {
      setSnackbar({
        open: true,
        message: language === 'tr' ? 'FQDN gereklidir' : 'FQDN is required',
        severity: 'error',
      });
      return;
    }
    
    setNginxGenerateLoading(true);
    try {
      const response = await api.post('/settings/nginx/certificates/generate-self-signed', {
        domain: nginxGenerateDomain,
        days: nginxGenerateDays,
        restart_nginx: nginxGenerateRestart,
      });
      
      setNginxGenerateDialogOpen(false);
      setNginxGenerateDomain('');
      setNginxGenerateDays(365);
      setNginxGenerateRestart(false);
      await loadNginxCertStatus();
      
      const message = response.data.warning 
        ? `${language === 'tr' ? 'Sertifika oluşturuldu' : 'Certificate generated'}\n${response.data.warning}`
        : (language === 'tr' ? 'Sertifika oluşturuldu' : 'Certificate generated');
      
      setSnackbar({
        open: true,
        message: message,
        severity: 'success',
      });
    } catch (error: any) {
      setSnackbar({
        open: true,
        message: error.response?.data?.detail || (language === 'tr' ? 'Sertifika oluşturulamadı' : 'Certificate generation failed'),
        severity: 'error',
      });
    } finally {
      setNginxGenerateLoading(false);
    }
  };

  const handleNginxUpload = async () => {
    if (!nginxCertFile || !nginxKeyFile) {
      setSnackbar({
        open: true,
        message: language === 'tr' ? 'Sertifika ve private key dosyaları gereklidir' : 'Certificate and private key files are required',
        severity: 'error',
      });
      return;
    }
    
    setNginxUploadLoading(true);
    try {
      const formData = new FormData();
      formData.append('certificate', nginxCertFile);
      formData.append('private_key', nginxKeyFile);
      formData.append('restart_nginx', nginxUploadRestart.toString());
      
      const response = await api.post('/settings/nginx/certificates/upload', formData, {
        headers: {
          'Content-Type': 'multipart/form-data',
        },
      });
      
      setNginxUploadDialogOpen(false);
      setNginxCertFile(null);
      setNginxKeyFile(null);
      setNginxUploadRestart(false);
      await loadNginxCertStatus();
      
      const message = response.data.warning 
        ? `${language === 'tr' ? 'Sertifika yüklendi' : 'Certificate uploaded'}\n${response.data.warning}`
        : (language === 'tr' ? 'Sertifika yüklendi' : 'Certificate uploaded');
      
      setSnackbar({
        open: true,
        message: message,
        severity: 'success',
      });
    } catch (error: any) {
      setSnackbar({
        open: true,
        message: error.response?.data?.detail || (language === 'tr' ? 'Sertifika yüklenemedi' : 'Certificate upload failed'),
        severity: 'error',
      });
    } finally {
      setNginxUploadLoading(false);
    }
  };

  const handleNginxCertView = () => {
    if (!nginxCertStatus?.certificate?.exists) {
      setSnackbar({
        open: true,
        message: language === 'tr' ? 'Sertifika bulunamadı' : 'Certificate not found',
        severity: 'error',
      });
      return;
    }
    
    const certDetails = nginxCertStatus.certificate.details;
    const details = {
      subject: certDetails.subject || '-',
      issuer: certDetails.issuer || '-',
      validFrom: certDetails.valid_from ? new Date(certDetails.valid_from).toLocaleString() : '-',
      validUntil: certDetails.valid_until ? new Date(certDetails.valid_until).toLocaleString() : '-',
      daysUntilExpiry: certDetails.days_until_expiry !== null && certDetails.days_until_expiry !== undefined
        ? `${certDetails.days_until_expiry} gün`
        : '-',
      subjectAlternativeNames: certDetails.subject_alternative_names && certDetails.subject_alternative_names.length > 0
        ? certDetails.subject_alternative_names.join(', ')
        : '-',
      isExpired: certDetails.is_expired ? 'Evet' : 'Hayır',
    };
    
    setCertViewDetails(details);
    setCertViewDialogOpen(true);
  };

  const handleNginxCertDelete = async () => {
    if (!window.confirm(language === 'tr' ? 'Nginx SSL sertifikası ve private key silinecek. Devam etmek istiyor musunuz?' : 'Nginx SSL certificate and private key will be deleted. Do you want to continue?')) {
      return;
    }
    
    try {
      await api.delete('/settings/nginx/certificates');
      await loadNginxCertStatus();
      setSnackbar({
        open: true,
        message: language === 'tr' ? 'Nginx SSL sertifikası başarıyla silindi' : 'Nginx SSL certificate deleted successfully',
        severity: 'success',
      });
    } catch (error: any) {
      setSnackbar({
        open: true,
        message: error.response?.data?.detail || (language === 'tr' ? 'Sertifika silinirken hata oluştu' : 'Error deleting certificate'),
        severity: 'error',
      });
    }
  };

  const handleNginxGenerateCSR = async () => {
    if (!nginxGenerateCSRDomain) {
      setSnackbar({
        open: true,
        message: language === 'tr' ? 'FQDN gereklidir' : 'FQDN is required',
        severity: 'error',
      });
      return;
    }
    
    setNginxGenerateCSRLoading(true);
    try {
      const sanList: string[] = [];
      if (nginxGenerateCSRSAN) {
        // SAN'ları virgülle ayır
        const sans = nginxGenerateCSRSAN.split(',').map(s => s.trim()).filter(s => s);
        sanList.push(...sans);
      }
      
      const response = await api.post('/settings/nginx/certificates/generate-csr', {
        domain: nginxGenerateCSRDomain,
        ip_address: nginxGenerateCSRIP || null,
        subject_alternative_names: sanList.length > 0 ? sanList : null,
        country: nginxGenerateCSRCountry || null,
        state: nginxGenerateCSRState || null,
        locality: nginxGenerateCSRLocality || null,
        organization: nginxGenerateCSROrganization || null,
      });
      
      setNginxCSRGenerated(true);
      
      // Warning varsa state'e kaydet ve warning snackbar göster, yoksa success
      if (response.data.warning) {
        setNginxCSRWarning(response.data.warning);
        setSnackbar({
          open: true,
          message: response.data.warning,
          severity: 'warning',
        });
      } else {
        setNginxCSRWarning(null);
      setSnackbar({
        open: true,
        message: language === 'tr' ? 'CSR başarıyla oluşturuldu. Şimdi CSR dosyasını indirip AD yöneticisine gönderebilirsiniz.' : 'CSR generated successfully. You can now download the CSR file and send it to the AD administrator.',
        severity: 'success',
      });
      }
    } catch (error: any) {
      setSnackbar({
        open: true,
        message: error.response?.data?.detail || (language === 'tr' ? 'CSR oluşturulurken hata oluştu' : 'Error generating CSR'),
        severity: 'error',
      });
    } finally {
      setNginxGenerateCSRLoading(false);
    }
  };

  const handleNginxDownloadCSR = async () => {
    try {
      const response = await api.get('/settings/nginx/certificates/download-csr', {
        responseType: 'blob',
      });
      
      // Blob'u dosya olarak indir
      const url = window.URL.createObjectURL(new Blob([response.data]));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', 'nginx-cert.csr');
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch (error: any) {
      setSnackbar({
        open: true,
        message: error.response?.data?.detail || (language === 'tr' ? 'CSR indirilemedi' : 'CSR download failed'),
        severity: 'error',
      });
    }
  };

  const handleDownloadGuide = (type: 'sso' | 'sso-admin' | 'mfa') => {
    const lang = language === 'tr' ? 'tr' : 'en';
    // Use the same base URL logic as api.ts
    const hostname = window.location.hostname;
    const isNetworkAccess = hostname !== 'localhost' && hostname !== '127.0.0.1';
    let baseUrl = '/api/v1';
    if (isNetworkAccess) {
      // Always use HTTPS for network access (through Nginx)
      const protocol = 'https:';
      const port = window.location.port ? `:${window.location.port}` : '';
      baseUrl = `${protocol}//${hostname}${port}/api/v1`;
    }
    const endpoint = type === 'sso-admin' ? 'sso-admin-setup' : `${type}-setup`;
    window.open(`${baseUrl}/docs/${endpoint}?lang=${lang}`, '_blank');
  };

  // Email Settings Functions
  const loadEmailSettings = async () => {
    try {
      const [statusResponse, configResponse] = await Promise.all([
        api.get('/email/smtp/status'),
        api.get('/email/smtp/config'),
      ]);
      
      setSmtpEnabled(statusResponse.data.enabled);
      setSmtpConfig(configResponse.data);
      
      if (configResponse.data) {
        setSmtpForm({
          smtp_server: configResponse.data.smtp_server || '',
          smtp_port: configResponse.data.smtp_port || 587,
          use_tls: configResponse.data.use_tls ?? true,
          use_ssl: configResponse.data.use_ssl ?? false,
          username: '', // Don't load password/username for security
          password: '',
          from_email: configResponse.data.from_email || '',
          from_name: configResponse.data.from_name || 'DataCop Platform',
          to_email: configResponse.data.to_email || '',
        });
      }
      
      // Load notification preferences (admin can view, root can edit)
      try {
        const prefsResponse = await api.get('/email/notifications/preferences');
        setNotificationPrefs(prefsResponse.data);
      } catch (err: any) {
        // If 403 (forbidden), user is not admin - that's ok, just don't load prefs
        if (err.response?.status !== 403) {
          console.error('Failed to load notification preferences:', err);
        }
      }
    } catch (err: any) {
      setSnackbar({
        open: true,
        message: formatErrorMessage(err, language === 'tr' ? 'E-posta ayarları yüklenemedi' : 'Failed to load email settings'),
        severity: 'error',
      });
    }
  };

  const handleSaveSMTPConfig = async () => {
    // Validation: TLS ve SSL aynı anda seçilemez
    if (smtpForm.use_tls && smtpForm.use_ssl) {
      setSnackbar({
        open: true,
        message: language === 'tr' 
          ? 'TLS ve SSL aynı anda seçilemez. Sadece birini seçin: TLS (port 587) veya SSL (port 465)'
          : 'TLS and SSL cannot be selected at the same time. Please select only one: TLS (port 587) or SSL (port 465)',
        severity: 'error',
      });
      return;
    }
    
    try {
      setSaving(true);
      await api.put('/email/smtp/config', smtpForm);
      
      await loadEmailSettings();
      setSnackbar({
        open: true,
        message: t('email.smtp.configSaved'),
        severity: 'success',
      });
    } catch (err: any) {
      setSnackbar({
        open: true,
        message: formatErrorMessage(err, t('email.smtp.configSaveFailed')),
        severity: 'error',
      });
    } finally {
      setSaving(false);
    }
  };

  const handleTestSMTP = async () => {
    try {
      setSmtpTesting(true);
      const response = await api.post('/email/smtp/test', smtpForm);
      
      setSnackbar({
        open: true,
        message: response.data.success 
          ? t('email.smtp.testSuccess')
          : (response.data.error || t('email.smtp.testFailed')),
        severity: response.data.success ? 'success' : 'error',
      });
    } catch (err: any) {
      setSnackbar({
        open: true,
        message: formatErrorMessage(err, t('email.smtp.testFailed')),
        severity: 'error',
      });
    } finally {
      setSmtpTesting(false);
    }
  };

  const handleToggleSMTPEnabled = async () => {
    try {
      setSaving(true);
      await api.put(`/email/smtp/enabled?enabled=${!smtpEnabled}`);
      
      setSmtpEnabled(!smtpEnabled);
      setSnackbar({
        open: true,
        message: language === 'tr' 
          ? `SMTP ${!smtpEnabled ? 'aktif edildi' : 'kapatıldı'}`
          : `SMTP ${!smtpEnabled ? 'enabled' : 'disabled'}`,
        severity: 'success',
      });
    } catch (err: any) {
      setSnackbar({
        open: true,
        message: err.response?.data?.detail || 'Failed to update SMTP status',
        severity: 'error',
      });
    } finally {
      setSaving(false);
    }
  };

  const handleSaveNotificationPrefs = async () => {
    try {
      setSaving(true);
      await api.put('/email/notifications/preferences', notificationPrefs);
      
      setSnackbar({
        open: true,
        message: t('email.notifications.saved'),
        severity: 'success',
      });
    } catch (err: any) {
      setSnackbar({
        open: true,
        message: err.response?.data?.detail || t('email.notifications.saveFailed'),
        severity: 'error',
      });
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <Box sx={{ display: 'flex', justifyContent: 'center', p: 4 }}>
        <CircularProgress />
      </Box>
    );
  }

  return (
    <Box>
      <Box sx={{ display: 'flex', alignItems: 'center', mb: 3 }}>
        <SecurityIcon sx={{ fontSize: 32, mr: 2, color: 'primary.main' }} />
        <Typography variant="h5" component="h1">
          {language === 'tr' ? 'Güvenlik Ayarları' : 'Security Settings'}
        </Typography>
      </Box>

      <Paper sx={{ width: '100%' }}>
        <Tabs
          value={tabValue}
          onChange={(_, newValue) => setTabValue(newValue)}
          indicatorColor="primary"
          textColor="primary"
          sx={{ borderBottom: 1, borderColor: 'divider', px: 2 }}
        >
          <Tab label={language === 'tr' ? 'Token Yönetimi' : 'Token Management'} />
          <Tab label={language === 'tr' ? 'SSO Ayarları' : 'SSO Settings'} />
          <Tab label={language === 'tr' ? 'MFA Ayarları' : 'MFA Settings'} />
          <Tab label={language === 'tr' ? 'Sertifika Yönetimi' : 'Certificate Management'} />
          <Tab label={t('email.title')} />
        </Tabs>

        <Box sx={{ p: 3 }}>
          {/* Token Management Tab */}
          <TabPanel value={tabValue} index={0}>
            <Box sx={{ maxWidth: 1200 }}>
              <Typography variant="h6" sx={{ mb: 3 }}>
                {language === 'tr' ? 'Token ve Session Ayarları' : 'Token and Session Settings'}
              </Typography>

              {tokenSettingsLoading ? (
                <CircularProgress />
              ) : (
                <>
                  <Card sx={{ mb: 3 }}>
                    <CardContent>
                      <Typography variant="h6" sx={{ mb: 2 }}>
                        {language === 'tr' ? 'Token Süreleri' : 'Token Expiration'}
                      </Typography>
                      
                      <Box sx={{ mb: 2 }}>
                        <Tooltip
                          title={language === 'tr' 
                            ? 'Access token\'ın geçerlilik süresi. Bu süre sonunda kullanıcı refresh token ile yeni access token alabilir. Daha kısa süreler güvenliği artırır ancak daha sık yenileme gerektirir.'
                            : 'The validity period of the access token. After this time, the user can get a new access token using the refresh token. Shorter periods increase security but require more frequent refreshes.'}
                          arrow
                        >
                          <TextField
                            fullWidth
                            type="number"
                            label={language === 'tr' ? 'Access Token Süresi (dakika)' : 'Access Token Expiration (minutes)'}
                            value={tokenSettings.access_token_expire_minutes}
                            onChange={(e) => setTokenSettings({ ...tokenSettings, access_token_expire_minutes: parseInt(e.target.value) || 1440 })}
                            helperText={language === 'tr' ? '1-10080 dakika arası (varsayılan: 1440 = 24 saat)' : '1-10080 minutes (default: 1440 = 24 hours)'}
                            disabled={!isRoot}
                          />
                        </Tooltip>
                      </Box>
                      
                      <Box sx={{ mb: 2 }}>
                        <Tooltip
                          title={language === 'tr' 
                            ? 'Refresh token\'ın geçerlilik süresi. Access token süresi dolduğunda yeni access token almak için kullanılır. Daha uzun süreler kullanıcı deneyimini iyileştirir ancak güvenlik riski oluşturabilir.'
                            : 'The validity period of the refresh token. Used to get a new access token when the access token expires. Longer periods improve user experience but may create security risks.'}
                          arrow
                        >
                          <TextField
                            fullWidth
                            type="number"
                            label={language === 'tr' ? 'Refresh Token Süresi (gün)' : 'Refresh Token Expiration (days)'}
                            value={tokenSettings.refresh_token_expire_days}
                            onChange={(e) => setTokenSettings({ ...tokenSettings, refresh_token_expire_days: parseInt(e.target.value) || 30 })}
                            helperText={language === 'tr' ? '1-365 gün arası (varsayılan: 30 gün)' : '1-365 days (default: 30 days)'}
                            disabled={!isRoot}
                          />
                        </Tooltip>
                      </Box>
                    </CardContent>
                  </Card>

                  <Card sx={{ mb: 3 }}>
                    <CardContent>
                      <Typography variant="h6" sx={{ mb: 2 }}>
                        {language === 'tr' ? 'Session Ayarları' : 'Session Settings'}
                      </Typography>
                      
                      <Box sx={{ mb: 2 }}>
                        <Tooltip
                          title={language === 'tr' 
                            ? 'Kullanıcının aktif olmadığı süre sonunda session\'ın otomatik olarak sonlandırılacağı süre. Bu süre içinde kullanıcı herhangi bir işlem yapmazsa oturum kapatılır.'
                            : 'The time after which a session will be automatically terminated if the user is inactive. If the user does not perform any action within this time, the session will be closed.'}
                          arrow
                        >
                          <TextField
                            fullWidth
                            type="number"
                            label={language === 'tr' ? 'Session Timeout (dakika)' : 'Session Timeout (minutes)'}
                            value={tokenSettings.session_timeout_minutes}
                            onChange={(e) => setTokenSettings({ ...tokenSettings, session_timeout_minutes: parseInt(e.target.value) || 30 })}
                            helperText={language === 'tr' ? '1-1440 dakika arası (varsayılan: 30 dakika)' : '1-1440 minutes (default: 30 minutes)'}
                            disabled={!isRoot}
                          />
                        </Tooltip>
                      </Box>
                      
                      <Box sx={{ mb: 2 }}>
                        <Tooltip
                          title={language === 'tr' 
                            ? 'Bir kullanıcının aynı anda açık tutabileceği maksimum session sayısı. Bu limit aşıldığında en eski session otomatik olarak kapatılır.'
                            : 'The maximum number of sessions a user can have open at the same time. When this limit is exceeded, the oldest session is automatically closed.'}
                          arrow
                        >
                          <TextField
                            fullWidth
                            type="number"
                            label={language === 'tr' ? 'Maksimum Eşzamanlı Session' : 'Max Concurrent Sessions'}
                            value={tokenSettings.max_concurrent_sessions}
                            onChange={(e) => setTokenSettings({ ...tokenSettings, max_concurrent_sessions: parseInt(e.target.value) || 5 })}
                            helperText={language === 'tr' ? '1-20 arası (varsayılan: 5)' : '1-20 (default: 5)'}
                            disabled={!isRoot}
                          />
                        </Tooltip>
                      </Box>
                    </CardContent>
                  </Card>

                  {isRoot && (
                    <Button
                      variant="contained"
                      onClick={handleSaveTokenSettings}
                      disabled={saving}
                      sx={{ mb: 3 }}
                    >
                      {saving ? <CircularProgress size={24} /> : (language === 'tr' ? 'Kaydet' : 'Save')}
                    </Button>
                  )}
                  
                  {!isRoot && (
                    <Alert severity="info" sx={{ mb: 3 }}>
                      {language === 'tr' 
                        ? 'Token ve session ayarları sadece root/developer kullanıcılar tarafından değiştirilebilir.'
                        : 'Token and session settings can only be changed by root/developer users.'}
                    </Alert>
                  )}

                  <Divider sx={{ my: 3 }} />

                  <Typography variant="h6" sx={{ mb: 2 }}>
                    {language === 'tr' ? 'Aktif Session\'lar' : 'Active Sessions'}
                  </Typography>

                  {/* Search Field */}
                  <Box sx={{ mb: 2 }}>
                    <TextField
                      fullWidth
                      placeholder={language === 'tr' ? 'Kullanıcı veya IP Adresi ile ara...' : 'Search by user or IP address...'}
                      value={sessionSearchTerm}
                      onChange={(e) => setSessionSearchTerm(e.target.value)}
                      InputProps={{
                        startAdornment: (
                          <InputAdornment position="start">
                            <SearchIcon />
                          </InputAdornment>
                        ),
                      }}
                    />
                  </Box>

                  {sessionsLoading ? (
                    <CircularProgress />
                  ) : (
                    <TableContainer component={Paper}>
                      <Table>
                        <TableHead>
                          <TableRow sx={{ backgroundColor: 'primary.main' }}>
                            <TableCell 
                              sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}
                              onClick={() => handleSessionSort('username')}
                            >
                              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, color: 'primary.contrastText' }}>
                                {language === 'tr' ? 'Kullanıcı' : 'User'}
                                {sessionSortBy === 'username' && (
                                  sessionSortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                                )}
                              </Box>
                            </TableCell>
                            <TableCell 
                              sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}
                              onClick={() => handleSessionSort('user_type')}
                            >
                              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, color: 'primary.contrastText' }}>
                                {language === 'tr' ? 'Kullanıcı Tipi' : 'User Type'}
                                {sessionSortBy === 'user_type' && (
                                  sessionSortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                                )}
                              </Box>
                            </TableCell>
                            <TableCell 
                              sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}
                              onClick={() => handleSessionSort('user_role')}
                            >
                              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, color: 'primary.contrastText' }}>
                                {language === 'tr' ? 'Kullanıcı Rolü' : 'User Role'}
                                {sessionSortBy === 'user_role' && (
                                  sessionSortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                                )}
                              </Box>
                            </TableCell>
                            <TableCell 
                              sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}
                              onClick={() => handleSessionSort('ip_address')}
                            >
                              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, color: 'primary.contrastText' }}>
                                {language === 'tr' ? 'IP Adresi' : 'IP Address'}
                                {sessionSortBy === 'ip_address' && (
                                  sessionSortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                                )}
                              </Box>
                            </TableCell>
                            <TableCell 
                              sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}
                              onClick={() => handleSessionSort('user_agent')}
                            >
                              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, color: 'primary.contrastText' }}>
                                {language === 'tr' ? 'User Agent' : 'User Agent'}
                                {sessionSortBy === 'user_agent' && (
                                  sessionSortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                                )}
                              </Box>
                            </TableCell>
                            <TableCell 
                              sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}
                              onClick={() => handleSessionSort('last_activity')}
                            >
                              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, color: 'primary.contrastText' }}>
                                {language === 'tr' ? 'Son Aktivite' : 'Last Activity'}
                                {sessionSortBy === 'last_activity' && (
                                  sessionSortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                                )}
                              </Box>
                            </TableCell>
                            <TableCell 
                              sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}
                              onClick={() => handleSessionSort('expires_at')}
                            >
                              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, color: 'primary.contrastText' }}>
                                {language === 'tr' ? 'Bitiş Tarihi' : 'Expires At'}
                                {sessionSortBy === 'expires_at' && (
                                  sessionSortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                                )}
                              </Box>
                            </TableCell>
                            <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>
                              {language === 'tr' ? 'İşlemler' : 'Actions'}
                            </TableCell>
                          </TableRow>
                        </TableHead>
                        <TableBody>
                          {(() => {
                            const filteredSessions = getSortedAndFilteredSessions();
                            if (filteredSessions.length === 0) {
                              return (
                                <TableRow>
                                  <TableCell colSpan={8} align="center">
                                    {sessionSearchTerm
                                      ? (language === 'tr' ? 'Arama sonucu bulunamadı' : 'No search results')
                                      : (language === 'tr' ? 'Aktif session bulunamadı' : 'No active sessions')}
                                  </TableCell>
                                </TableRow>
                              );
                            }
                            return filteredSessions.map((session) => (
                              <TableRow key={session.id}>
                                <TableCell>{session.username}</TableCell>
                                <TableCell>
                                  <Chip
                                    label={session.user_type === 'local' ? (language === 'tr' ? 'Yerel' : 'Local') : session.user_type === 'ad' ? 'AD' : 'Unknown'}
                                    size="small"
                                    color={session.user_type === 'ad' ? 'primary' : 'default'}
                                    sx={{
                                      ...(isDarkMode && {
                                        backgroundColor: session.user_type === 'ad' ? '#1976d2' : session.user_type === 'local' ? '#616161' : '#616161',
                                        color: '#ffffff',
                                        fontWeight: 600,
                                      }),
                                    }}
                                  />
                                </TableCell>
                                <TableCell>
                                  <Chip
                                    label={(() => {
                                      const roleLower = (session.user_role || 'unknown').toLowerCase();
                                      if (roleLower === 'admin') return language === 'tr' ? 'Admin' : 'Admin';
                                      if (roleLower === 'customer') return language === 'tr' ? 'Müşteri' : 'Customer';
                                      if (roleLower === 'none') return language === 'tr' ? 'Yok' : 'None';
                                      return language === 'tr' ? 'Bilinmiyor' : 'Unknown';
                                    })()}
                                    size="small"
                                    color={(() => {
                                      const roleLower = (session.user_role || 'unknown').toLowerCase();
                                      if (roleLower === 'admin') return 'error';
                                      if (roleLower === 'customer') return 'primary';
                                      return 'default';
                                    })()}
                                    sx={{
                                      ...(isDarkMode && {
                                        backgroundColor: (() => {
                                          const roleLower = (session.user_role || 'unknown').toLowerCase();
                                          if (roleLower === 'admin') return '#d32f2f';
                                          if (roleLower === 'customer') return '#1976d2';
                                          return '#616161';
                                        })(),
                                        color: '#ffffff',
                                        fontWeight: 600,
                                      }),
                                    }}
                                  />
                                </TableCell>
                                <TableCell>{session.ip_address || '-'}</TableCell>
                                <TableCell>
                                  <Tooltip title={session.user_agent || ''}>
                                    <Typography variant="body2" sx={{ maxWidth: 200, overflow: 'hidden', textOverflow: 'ellipsis' }}>
                                      {session.user_agent || '-'}
                                    </Typography>
                                  </Tooltip>
                                </TableCell>
                                <TableCell>
                                  {session.last_activity ? new Date(session.last_activity).toLocaleString(language === 'tr' ? 'tr-TR' : 'en-US') : '-'}
                                </TableCell>
                                <TableCell>
                                  {session.expires_at ? new Date(session.expires_at).toLocaleString(language === 'tr' ? 'tr-TR' : 'en-US') : '-'}
                                </TableCell>
                                <TableCell>
                                  <Tooltip title={language === 'tr' ? 'Session\'ı iptal et' : 'Invalidate session'}>
                                    <IconButton
                                      size="small"
                                      color="error"
                                      onClick={() => {
                                        setSessionToInvalidate(session.session_id);
                                        setInvalidateDialogOpen(true);
                                      }}
                                    >
                                      <DeleteIcon />
                                    </IconButton>
                                  </Tooltip>
                                </TableCell>
                              </TableRow>
                            ));
                          })()}
                        </TableBody>
                      </Table>
                    </TableContainer>
                  )}

                  <Button
                    variant="outlined"
                    startIcon={<RefreshIcon />}
                    onClick={fetchActiveSessions}
                    disabled={sessionsLoading}
                    sx={{ mt: 2 }}
                  >
                    {language === 'tr' ? 'Yenile' : 'Refresh'}
                  </Button>
                </>
              )}
            </Box>
          </TabPanel>

          {/* SSO Settings Tab */}
          <TabPanel value={tabValue} index={1}>
            <Box sx={{ maxWidth: 600 }}>
              {!ssoConfig?.gssapi_available && (
                <Alert severity="warning" sx={{ mb: 3 }}>
                  {language === 'tr' 
                    ? 'GSSAPI kütüphanesi yüklü değil. SSO kullanmak için sunucuya gssapi paketini yükleyin.'
                    : 'GSSAPI library is not installed. Install gssapi package on the server to use SSO.'}
                </Alert>
              )}

              <FormControlLabel
                control={
                  <Switch
                    checked={ssoForm.sso_enabled}
                    onChange={(e) => setSsoForm({ ...ssoForm, sso_enabled: e.target.checked })}
                    disabled={!ssoConfig?.gssapi_available || adminReadOnly}
                  />
                }
                label={language === 'tr' ? 'SSO Aktif' : 'SSO Enabled'}
                sx={{ mb: 3, display: 'block' }}
              />

              <TextField
                fullWidth
                label={language === 'tr' ? 'Kerberos Realm' : 'Kerberos Realm'}
                value={ssoForm.kerberos_realm}
                onChange={(e) => setSsoForm({ ...ssoForm, kerberos_realm: e.target.value.toUpperCase() })}
                placeholder="DOMAIN.COM"
                sx={{ mb: 2 }}
                helperText={language === 'tr' ? 'Örn: SIRKET.LOCAL' : 'e.g., COMPANY.LOCAL'}
                disabled={adminReadOnly}
              />

              <TextField
                fullWidth
                label={language === 'tr' ? 'Service Principal Name (SPN)' : 'Service Principal Name (SPN)'}
                value={ssoForm.service_principal}
                onChange={(e) => setSsoForm({ ...ssoForm, service_principal: e.target.value })}
                placeholder="HTTP/datacop.domain.com"
                sx={{ mb: 3 }}
                helperText={language === 'tr' ? 'Örn: HTTP/sunucu.sirket.local' : 'e.g., HTTP/server.company.local'}
                disabled={adminReadOnly}
              />

              <Card variant="outlined" sx={{ mb: 3 }}>
                <CardContent>
                  <Typography variant="subtitle2" gutterBottom>
                    {language === 'tr' ? 'Keytab Dosyası' : 'Keytab File'}
                  </Typography>
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 2 }}>
                    <Chip
                      icon={ssoConfig?.keytab_exists ? <CheckIcon /> : <CloseIcon />}
                      label={ssoConfig?.keytab_exists 
                        ? (language === 'tr' ? 'Yüklü' : 'Uploaded')
                        : (language === 'tr' ? 'Yüklenmedi' : 'Not uploaded')}
                      color={ssoConfig?.keytab_exists ? 'success' : 'default'}
                      size="small"
                      sx={{
                        ...(isDarkMode && {
                          backgroundColor: ssoConfig?.keytab_exists ? '#2e7d32' : '#616161',
                          color: '#ffffff',
                          fontWeight: 600,
                        }),
                      }}
                    />
                    <Button
                      variant="outlined"
                      component="label"
                      startIcon={<UploadIcon />}
                      size="small"
                      disabled={adminReadOnly}
                    >
                      {language === 'tr' ? 'Keytab Yükle' : 'Upload Keytab'}
                      <input
                        type="file"
                        hidden
                        accept=".keytab"
                        onChange={handleUploadKeytab}
                        disabled={adminReadOnly}
                      />
                    </Button>
                  </Box>
                  <Typography variant="caption" color="text.secondary" sx={{ mt: 1, display: 'block' }}>
                    {ssoConfig?.keytab_path}
                  </Typography>
                </CardContent>
              </Card>

              <Box sx={{ display: 'flex', gap: 2, mb: 3 }}>
                <Button
                  variant="contained"
                  onClick={handleSaveSSOConfig}
                  disabled={saving || adminReadOnly}
                >
                  {saving ? <CircularProgress size={24} /> : (language === 'tr' ? 'Kaydet' : 'Save')}
                </Button>
                <Button
                  variant="outlined"
                  onClick={handleTestSSO}
                  disabled={testing || adminReadOnly}
                  startIcon={testing ? <CircularProgress size={20} /> : <RefreshIcon />}
                >
                  {language === 'tr' ? 'Test Et' : 'Test'}
                </Button>
                <Button
                  variant="text"
                  onClick={() => handleDownloadGuide('sso')}
                  startIcon={<DownloadIcon />}
                >
                  {language === 'tr' ? 'Kullanıcı Kurulum Rehberi' : 'User Setup Guide'}
                </Button>
                <Button
                  variant="text"
                  onClick={() => handleDownloadGuide('sso-admin')}
                  startIcon={<DownloadIcon />}
                  color="secondary"
                >
                  {language === 'tr' ? 'Yönetici Kurulum Rehberi' : 'Admin Setup Guide'}
                </Button>
              </Box>

              {testResult && (
                <Alert 
                  severity={testResult.overall_status === 'ok' ? 'success' : testResult.overall_status === 'partial' ? 'warning' : 'error'}
                  sx={{ mt: 2 }}
                  onClose={() => setTestResult(null)}
                >
                  <Typography variant="subtitle2">
                    {language === 'tr' ? 'Test Sonucu' : 'Test Result'}
                  </Typography>
                  <Typography variant="body2">
                    GSSAPI: {testResult.gssapi_available ? '✓' : '✗'} | 
                    Keytab: {testResult.keytab_valid ? '✓' : '✗'} | 
                    Realm: {testResult.realm_configured ? testResult.realm : '✗'}
                  </Typography>
                  {testResult.keytab_message && (
                    <Typography variant="caption">{testResult.keytab_message}</Typography>
                  )}
                </Alert>
              )}
            </Box>
          </TabPanel>

          {/* MFA Settings Tab */}
          <TabPanel value={tabValue} index={2}>
            <Box sx={{ maxWidth: 600 }}>
              <FormControlLabel
                control={
                  <Switch
                    checked={mfaForm.mfa_enabled}
                    onChange={(e) => setMfaForm({ ...mfaForm, mfa_enabled: e.target.checked })}
                    disabled={adminReadOnly}
                  />
                }
                label={language === 'tr' ? 'MFA Aktif (Customer için zorunlu)' : 'MFA Enabled (Required for customers)'}
                sx={{ mb: 3, display: 'block' }}
              />

              <TextField
                fullWidth
                type="number"
                label={language === 'tr' ? 'Cihaz Hatırlama Süresi (Gün)' : 'Remember Device Days'}
                value={mfaForm.remember_days}
                onChange={(e) => setMfaForm({ ...mfaForm, remember_days: parseInt(e.target.value) || 7 })}
                inputProps={{ min: 1, max: 365 }}
                sx={{ mb: 2 }}
                helperText={language === 'tr' 
                  ? 'Kullanıcı "Bu cihazı hatırla" seçeneğini kullandığında kaç gün MFA sormayacağı'
                  : 'How many days to skip MFA when user selects "Remember this device"'}
                disabled={adminReadOnly}
              />

              <TextField
                fullWidth
                label={language === 'tr' ? 'Authenticator İsmi' : 'Authenticator Issuer Name'}
                value={mfaForm.issuer_name}
                onChange={(e) => setMfaForm({ ...mfaForm, issuer_name: e.target.value })}
                sx={{ mb: 3 }}
                helperText={language === 'tr' 
                  ? 'Authenticator uygulamasında görünecek hesap ismi'
                  : 'Account name shown in authenticator app'}
                disabled={adminReadOnly}
              />

              <Box sx={{ display: 'flex', gap: 2 }}>
                <Button
                  variant="contained"
                  onClick={handleSaveMFAConfig}
                  disabled={saving || adminReadOnly}
                >
                  {saving ? <CircularProgress size={24} /> : (language === 'tr' ? 'Kaydet' : 'Save')}
                </Button>
                <Button
                  variant="text"
                  onClick={() => handleDownloadGuide('mfa')}
                  startIcon={<DownloadIcon />}
                >
                  {language === 'tr' ? 'Kurulum Rehberi' : 'Setup Guide'}
                </Button>
              </Box>
            </Box>
          </TabPanel>

          {/* Certificate Management Tab */}
          <TabPanel value={tabValue} index={3}>
            <Paper sx={{ p: 3, mb: 3 }}>
              <Typography variant="h6" gutterBottom>
                {language === 'tr' ? 'Sertifika Yönetimi' : 'Certificate Management'}
              </Typography>
              
              {/* vCenter Certificates - 1. Sıra */}
              <Accordion 
                expanded={vcenterAccordionExpanded} 
                onChange={(e, expanded) => setVcenterAccordionExpanded(expanded)}
                sx={{ mb: 2 }}
              >
                <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                  <Typography variant="subtitle1" sx={{ fontWeight: 'bold' }}>
                    {language === 'tr' ? 'vCenter Sertifikaları' : 'vCenter Certificates'}
                  </Typography>
                </AccordionSummary>
                <AccordionDetails>
                  {certLoading ? (
                    <Box sx={{ display: 'flex', justifyContent: 'center', p: 2 }}>
                      <CircularProgress size={24} />
                    </Box>
                  ) : (
                    <TableContainer>
                      <Table size="small">
                        <TableHead>
                          <TableRow>
                            <TableCell>{language === 'tr' ? 'Ortam' : 'Environment'}</TableCell>
                            <TableCell>{language === 'tr' ? 'Hostname' : 'Hostname'}</TableCell>
                            <TableCell>{language === 'tr' ? 'Durum' : 'Status'}</TableCell>
                            <TableCell>{language === 'tr' ? 'Subject' : 'Subject'}</TableCell>
                            <TableCell>{language === 'tr' ? 'Geçerlilik' : 'Valid Until'}</TableCell>
                            <TableCell>{language === 'tr' ? 'İşlemler' : 'Actions'}</TableCell>
                          </TableRow>
                        </TableHead>
                        <TableBody>
                          {certificates?.vcenters?.map((vc: any) => (
                            <TableRow key={vc.vcenter_id}>
                              <TableCell>{vc.vcenter_name}</TableCell>
                              <TableCell>{vc.vcenter_hostname}</TableCell>
                              <TableCell>
                                {vc.exists ? (
                                  <Chip
                                    label={language === 'tr' ? 'Yüklü' : 'Uploaded'}
                                    color="success"
                                    size="small"
                                    sx={{
                                      ...(isDarkMode && {
                                        backgroundColor: '#2e7d32',
                                        color: '#ffffff',
                                        fontWeight: 600,
                                      }),
                                    }}
                                  />
                                ) : (
                                  <Chip
                                    label={language === 'tr' ? 'Yüklenmedi' : 'Not Uploaded'}
                                    color="warning"
                                    size="small"
                                    sx={{
                                      ...(isDarkMode && {
                                        backgroundColor: '#ed6c02',
                                        color: '#ffffff',
                                        fontWeight: 600,
                                      }),
                                    }}
                                  />
                                )}
                              </TableCell>
                              <TableCell>{vc.details?.subject || '-'}</TableCell>
                              <TableCell>
                                {vc.details?.valid_until 
                                  ? new Date(vc.details.valid_until).toLocaleDateString()
                                  : '-'
                                }
                              </TableCell>
                              <TableCell>
                                {vc.exists ? (
                                  <>
                                    <IconButton
                                      size="small"
                                      onClick={() => handleCertView('vcenter', vc.vcenter_id)}
                                      title={language === 'tr' ? 'Sertifikayı Görüntüle' : 'View Certificate'}
                                      disabled={adminReadOnly}
                                    >
                                      <ViewIcon />
                                    </IconButton>
                                    <IconButton
                                      size="small"
                                      onClick={() => handleCertDelete('vcenter', vc.vcenter_id)}
                                      title={language === 'tr' ? 'Sertifikayı Sil' : 'Delete Certificate'}
                                      color="error"
                                      disabled={adminReadOnly}
                                    >
                                      <DeleteIcon />
                                    </IconButton>
                                  </>
                                ) : (
                                  <IconButton
                                    size="small"
                                    onClick={() => {
                                      setCertUploadType('vcenter');
                                      setCertUploadVcenterId(vc.vcenter_id);
                                      setCertUploadDialogOpen(true);
                                    }}
                                    title={language === 'tr' ? 'Sertifika Yükle' : 'Upload Certificate'}
                                    color="primary"
                                    disabled={adminReadOnly}
                                  >
                                    <UploadIcon />
                                  </IconButton>
                                )}
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </TableContainer>
                  )}
                </AccordionDetails>
              </Accordion>

              {/* AD Certificate - 2. Sıra */}
              <Accordion 
                expanded={adAccordionExpanded} 
                onChange={(e, expanded) => setAdAccordionExpanded(expanded)}
                sx={{ mb: 2 }}
              >
                <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                  <Typography variant="subtitle1" sx={{ fontWeight: 'bold' }}>
                    {language === 'tr' ? 'AD Sertifikası' : 'AD Certificate'}
                  </Typography>
                </AccordionSummary>
                <AccordionDetails>
                  {certLoading ? (
                    <Box sx={{ display: 'flex', justifyContent: 'center', p: 2 }}>
                      <CircularProgress size={24} />
                    </Box>
                  ) : (
                    <TableContainer>
                      <Table size="small">
                        <TableHead>
                          <TableRow>
                            <TableCell>{language === 'tr' ? 'Durum' : 'Status'}</TableCell>
                            <TableCell>{language === 'tr' ? 'Subject' : 'Subject'}</TableCell>
                            <TableCell>{language === 'tr' ? 'Geçerlilik' : 'Valid Until'}</TableCell>
                            <TableCell>{language === 'tr' ? 'İşlemler' : 'Actions'}</TableCell>
                          </TableRow>
                        </TableHead>
                        <TableBody>
                          <TableRow>
                            <TableCell>
                              {certificates?.ad?.exists ? (
                                <Chip
                                  label={language === 'tr' ? 'Yüklü' : 'Uploaded'}
                                  color="success"
                                  size="small"
                                  sx={{
                                    ...(isDarkMode && {
                                      backgroundColor: '#2e7d32',
                                      color: '#ffffff',
                                      fontWeight: 600,
                                    }),
                                  }}
                                />
                              ) : (
                                <Chip
                                  label={language === 'tr' ? 'Yüklenmedi' : 'Not Uploaded'}
                                  color="warning"
                                  size="small"
                                  sx={{
                                    ...(isDarkMode && {
                                      backgroundColor: '#ed6c02',
                                      color: '#ffffff',
                                      fontWeight: 600,
                                    }),
                                  }}
                                />
                              )}
                            </TableCell>
                            <TableCell>{certificates?.ad?.details?.subject || '-'}</TableCell>
                            <TableCell>
                              {certificates?.ad?.details?.valid_until 
                                ? new Date(certificates.ad.details.valid_until).toLocaleDateString()
                                : '-'
                              }
                            </TableCell>
                            <TableCell>
                              {certificates?.ad?.exists ? (
                                <>
                                  <IconButton
                                    size="small"
                                    onClick={() => handleCertView('ad')}
                                    title={language === 'tr' ? 'Sertifikayı Görüntüle' : 'View Certificate'}
                                    disabled={adminReadOnly}
                                  >
                                    <ViewIcon />
                                  </IconButton>
                                  <IconButton
                                    size="small"
                                    onClick={() => {
                                      setCertUploadType('ad');
                                      setCertUploadVcenterId(null);
                                      setCertFile(null);
                                      setCertUploadDialogOpen(true);
                                    }}
                                    title={language === 'tr' ? 'Sertifikayı Güncelle' : 'Update Certificate'}
                                    color="primary"
                                    disabled={adminReadOnly}
                                  >
                                    <UploadIcon />
                                  </IconButton>
                                  <IconButton
                                    size="small"
                                    onClick={() => handleCertDelete('ad')}
                                    title={language === 'tr' ? 'Sertifikayı Sil' : 'Delete Certificate'}
                                    color="error"
                                    disabled={adminReadOnly}
                                  >
                                    <DeleteIcon />
                                  </IconButton>
                                </>
                              ) : (
                                <Button
                                  variant="outlined"
                                  size="small"
                                  startIcon={<UploadIcon />}
                                  onClick={() => {
                                    setCertUploadType('ad');
                                    setCertUploadVcenterId(null);
                                    setCertFile(null);
                                    setCertUploadDialogOpen(true);
                                  }}
                                  disabled={adminReadOnly}
                                >
                                  {language === 'tr' ? 'Sertifika Yükle' : 'Upload Certificate'}
                                </Button>
                              )}
                            </TableCell>
                          </TableRow>
                        </TableBody>
                      </Table>
                    </TableContainer>
                  )}
                </AccordionDetails>
              </Accordion>

              {/* Nginx SSL Certificates Section - 3. Sıra */}
              <Accordion 
                expanded={nginxAccordionExpanded} 
                onChange={(e, expanded) => setNginxAccordionExpanded(expanded)}
                sx={{ mb: 2 }}
              >
                <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                  <Typography variant="subtitle1" sx={{ fontWeight: 'bold' }}>
                    {language === 'tr' ? 'Nginx SSL Sertifikaları' : 'Nginx SSL Certificates'}
                  </Typography>
                </AccordionSummary>
                <AccordionDetails>
                  {nginxCertLoading ? (
                    <Box sx={{ display: 'flex', justifyContent: 'center', p: 2 }}>
                      <CircularProgress size={24} />
                    </Box>
                  ) : (
                    <>
                      <Typography variant="subtitle2" sx={{ mb: 1 }}>
                        {language === 'tr' ? 'Sertifika Durumu' : 'Certificate Status'}
                      </Typography>
                      <TableContainer>
                        <Table size="small">
                          <TableHead>
                            <TableRow>
                              <TableCell>{language === 'tr' ? 'Durum' : 'Status'}</TableCell>
                              <TableCell>{language === 'tr' ? 'Subject' : 'Subject'}</TableCell>
                              <TableCell>{language === 'tr' ? 'Geçerlilik Başlangıcı' : 'Valid From'}</TableCell>
                              <TableCell>{language === 'tr' ? 'Geçerlilik Bitişi' : 'Valid Until'}</TableCell>
                              <TableCell>{language === 'tr' ? 'Kalan Gün' : 'Days Until Expiry'}</TableCell>
                              <TableCell>{language === 'tr' ? 'İşlemler' : 'Actions'}</TableCell>
                            </TableRow>
                          </TableHead>
                          <TableBody>
                            <TableRow>
                              <TableCell>
                                {nginxCertStatus?.certificate?.exists ? (
                                  <Chip 
                                    label={nginxCertStatus?.certificate?.details?.is_expired 
                                      ? (language === 'tr' ? 'Süresi Dolmuş' : 'Expired')
                                      : (language === 'tr' ? 'Yüklü' : 'Uploaded')
                                    } 
                                    color={nginxCertStatus?.certificate?.details?.is_expired ? "error" : "success"} 
                                    size="small"
                                    sx={{
                                      ...(isDarkMode && !nginxCertStatus?.certificate?.details?.is_expired && {
                                        backgroundColor: '#2e7d32',
                                        color: '#ffffff',
                                        fontWeight: 600,
                                      }),
                                    }}
                                  />
                                ) : (
                                  <Chip label={language === 'tr' ? 'Yüklenmedi' : 'Not Uploaded'} color="warning" size="small" />
                                )}
                              </TableCell>
                              <TableCell>{nginxCertStatus?.certificate?.details?.subject || '-'}</TableCell>
                              <TableCell>
                                {nginxCertStatus?.certificate?.details?.valid_from 
                                  ? new Date(nginxCertStatus.certificate.details.valid_from).toLocaleDateString()
                                  : '-'
                                }
                              </TableCell>
                              <TableCell>
                                {nginxCertStatus?.certificate?.details?.valid_until 
                                  ? new Date(nginxCertStatus.certificate.details.valid_until).toLocaleDateString()
                                  : '-'
                                }
                              </TableCell>
                              <TableCell>
                                {nginxCertStatus?.certificate?.details?.days_until_expiry !== null && nginxCertStatus?.certificate?.details?.days_until_expiry !== undefined
                                  ? `${nginxCertStatus.certificate.details.days_until_expiry} ${language === 'tr' ? 'gün' : 'days'}`
                                  : '-'
                                }
                              </TableCell>
                              <TableCell>
                                {nginxCertStatus?.certificate?.exists && (
                                  <IconButton
                                    size="small"
                                    onClick={handleNginxCertView}
                                    title={language === 'tr' ? 'Sertifikayı Görüntüle' : 'View Certificate'}
                                    disabled={adminReadOnly}
                                  >
                                    <ViewIcon />
                                  </IconButton>
                                )}
                                <IconButton
                                  size="small"
                                  onClick={() => {
                                    setNginxGenerateDomain('');
                                    setNginxGenerateDays(365);
                                    setNginxGenerateRestart(false);
                                    setNginxGenerateDialogOpen(true);
                                  }}
                                  title={language === 'tr' ? 'Self-Signed Oluştur' : 'Generate Self-Signed'}
                                  color="primary"
                                  disabled={adminReadOnly}
                                >
                                  <AddIcon />
                                </IconButton>
                                <IconButton
                                  size="small"
                                  onClick={() => {
                                    setNginxGenerateCSRDomain('');
                                    setNginxGenerateCSRIP('');
                                    setNginxGenerateCSRSAN('');
                                    setNginxGenerateCSRCountry('');
                                    setNginxGenerateCSRState('');
                                    setNginxGenerateCSRLocality('');
                                    setNginxGenerateCSROrganization('');
                                    setNginxCSRGenerated(false);
                                    setNginxCSRWarning(null);
                                    setNginxGenerateCSRManualOverride(false);
                                    setNginxGenerateCSRDialogOpen(true);
                                  }}
                                  title={language === 'tr' ? 'CSR Oluştur' : 'Generate CSR'}
                                  color="primary"
                                  disabled={adminReadOnly}
                                >
                                  <KeyIcon />
                                </IconButton>
                                {nginxCSRGenerated && (
                                  <IconButton
                                    size="small"
                                    onClick={handleNginxDownloadCSR}
                                    title={language === 'tr' ? 'CSR İndir' : 'Download CSR'}
                                    color="success"
                                    disabled={adminReadOnly}
                                  >
                                    <UploadIcon />
                                  </IconButton>
                                )}
                                <IconButton
                                  size="small"
                                  onClick={() => {
                                    setNginxCertFile(null);
                                    setNginxKeyFile(null);
                                    setNginxUploadRestart(false);
                                    setNginxUploadDialogOpen(true);
                                  }}
                                  title={language === 'tr' ? 'Sertifika Yükle' : 'Upload Certificate'}
                                  color="primary"
                                  disabled={adminReadOnly}
                                >
                                  <UploadIcon />
                                </IconButton>
                                {(nginxCertStatus?.certificate?.exists || nginxCertStatus?.private_key?.exists) && (
                                  <IconButton
                                    size="small"
                                    onClick={handleNginxCertDelete}
                                    title={language === 'tr' ? 'Sertifikayı Sil' : 'Delete Certificate'}
                                    color="error"
                                    disabled={adminReadOnly}
                                  >
                                    <DeleteIcon />
                                  </IconButton>
                                )}
                              </TableCell>
                            </TableRow>
                          </TableBody>
                        </Table>
                      </TableContainer>

                      <Typography variant="subtitle2" sx={{ mt: 2, mb: 1 }}>
                        {language === 'tr' ? 'Private Key Durumu' : 'Private Key Status'}
                      </Typography>
                      <TableContainer>
                        <Table size="small">
                          <TableHead>
                            <TableRow>
                              <TableCell>{language === 'tr' ? 'Durum' : 'Status'}</TableCell>
                              <TableCell>{language === 'tr' ? 'Dosya Boyutu' : 'File Size'}</TableCell>
                              <TableCell>{language === 'tr' ? 'İzinler' : 'Permissions'}</TableCell>
                            </TableRow>
                          </TableHead>
                          <TableBody>
                            <TableRow>
                              <TableCell>
                                {nginxCertStatus?.private_key?.exists ? (
                                  <Chip
                                    label={language === 'tr' ? 'Yüklü' : 'Uploaded'}
                                    color="success"
                                    size="small"
                                    sx={{
                                      ...(isDarkMode && {
                                        backgroundColor: '#2e7d32',
                                        color: '#ffffff',
                                        fontWeight: 600,
                                      }),
                                    }}
                                  />
                                ) : (
                                  <Chip
                                    label={language === 'tr' ? 'Yüklenmedi' : 'Not Uploaded'}
                                    color="warning"
                                    size="small"
                                    sx={{
                                      ...(isDarkMode && {
                                        backgroundColor: '#ed6c02',
                                        color: '#ffffff',
                                        fontWeight: 600,
                                      }),
                                    }}
                                  />
                                )}
                              </TableCell>
                              <TableCell>
                                {nginxCertStatus?.private_key?.details?.size 
                                  ? `${(nginxCertStatus.private_key.details.size / 1024).toFixed(2)} KB`
                                  : '-'
                                }
                              </TableCell>
                              <TableCell>
                                {nginxCertStatus?.private_key?.details?.permissions || '-'}
                              </TableCell>
                            </TableRow>
                          </TableBody>
                        </Table>
                      </TableContainer>
                    </>
                  )}
                </AccordionDetails>
              </Accordion>
            </Paper>
          </TabPanel>

          {/* Email Settings Tab */}
          <TabPanel value={tabValue} index={4}>
            <Box sx={{ maxWidth: 800 }}>
              {/* SMTP Status */}
              <Card variant="outlined" sx={{ mb: 3 }}>
                <CardContent>
                  <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 2 }}>
                    <Typography variant="h6">{t('email.smtp.status')}</Typography>
                    <FormControlLabel
                      control={
                        <Switch
                          checked={smtpEnabled}
                          onChange={handleToggleSMTPEnabled}
                          disabled={adminReadOnly || saving}
                        />
                      }
                      label={smtpEnabled ? t('email.smtp.enabled') : t('email.smtp.disabled')}
                    />
                  </Box>
                  <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                    <Chip
                      label={smtpEnabled ? t('email.smtp.enabled') : t('email.smtp.disabled')}
                      color={smtpEnabled ? 'success' : 'default'}
                      size="small"
                      sx={{
                        backgroundColor: smtpEnabled 
                          ? (isDarkMode ? theme.palette.success.dark : theme.palette.success.main)
                          : (isDarkMode ? theme.palette.grey[700] : theme.palette.grey[300]),
                        color: smtpEnabled
                          ? (isDarkMode ? theme.palette.success.contrastText : theme.palette.success.contrastText)
                          : (isDarkMode ? theme.palette.text.primary : theme.palette.text.primary),
                        fontWeight: 'bold',
                      }}
                    />
                    <Chip
                      label={smtpConfig ? t('email.smtp.configured') : t('email.smtp.notConfigured')}
                      color={smtpConfig ? 'info' : 'default'}
                      size="small"
                      sx={{
                        backgroundColor: smtpConfig 
                          ? (isDarkMode ? theme.palette.info.dark : theme.palette.info.main)
                          : (isDarkMode ? theme.palette.grey[700] : theme.palette.grey[300]),
                        color: smtpConfig
                          ? (isDarkMode ? theme.palette.info.contrastText : theme.palette.info.contrastText)
                          : (isDarkMode ? theme.palette.text.primary : theme.palette.text.primary),
                        fontWeight: 'bold',
                      }}
                    />
                  </Box>
                </CardContent>
              </Card>

              {/* SMTP Configuration */}
              <Card variant="outlined" sx={{ mb: 3 }}>
                <CardContent>
                  <Typography variant="h6" gutterBottom>{t('email.smtp.config')}</Typography>
                  
                  <TextField
                    fullWidth
                    label={t('email.smtp.server')}
                    value={smtpForm.smtp_server}
                    onChange={(e) => setSmtpForm({ ...smtpForm, smtp_server: e.target.value })}
                    sx={{ mb: 2 }}
                    disabled={adminReadOnly}
                    placeholder="smtp.office365.com"
                  />
                  
                  <TextField
                    fullWidth
                    type="number"
                    label={t('email.smtp.port')}
                    value={smtpForm.smtp_port}
                    onChange={(e) => setSmtpForm({ ...smtpForm, smtp_port: parseInt(e.target.value) || 587 })}
                    sx={{ mb: 2 }}
                    disabled={adminReadOnly}
                    inputProps={{ min: 1, max: 65535 }}
                  />
                  
                  <Box sx={{ mb: 2 }}>
                    <FormControlLabel
                      control={
                        <Switch
                          checked={smtpForm.use_tls}
                          onChange={(e) => setSmtpForm({ ...smtpForm, use_tls: e.target.checked, use_ssl: e.target.checked ? false : smtpForm.use_ssl })}
                          disabled={adminReadOnly}
                        />
                      }
                      label={t('email.smtp.useTls')}
                    />
                    <FormControlLabel
                      control={
                        <Switch
                          checked={smtpForm.use_ssl}
                          onChange={(e) => setSmtpForm({ ...smtpForm, use_ssl: e.target.checked, use_tls: e.target.checked ? false : smtpForm.use_tls })}
                          disabled={adminReadOnly}
                        />
                      }
                      label={t('email.smtp.useSsl')}
                      sx={{ ml: 2 }}
                    />
                  </Box>
                  
                  <TextField
                    fullWidth
                    label={t('email.smtp.username')}
                    value={smtpForm.username}
                    onChange={(e) => {
                      // Normalize username: trim and replace non-breaking spaces
                      let username = e.target.value;
                      username = username.replace(/\u00A0/g, ' ').trim();
                      setSmtpForm({ ...smtpForm, username });
                    }}
                    sx={{ mb: 2 }}
                    disabled={adminReadOnly}
                  />
                  
                  <TextField
                    fullWidth
                    type="password"
                    label={t('email.smtp.password')}
                    value={smtpForm.password}
                    onChange={(e) => {
                      // Normalize password: remove all whitespace including non-breaking spaces
                      // Gmail App Passwords are 16 characters without spaces
                      let password = e.target.value;
                      // Replace non-breaking space (U+00A0) and other whitespace characters
                      password = password.replace(/\u00A0/g, '').replace(/\s/g, '');
                      setSmtpForm({ ...smtpForm, password });
                    }}
                    sx={{ mb: 2 }}
                    disabled={adminReadOnly}
                    helperText={language === 'tr' 
                      ? 'Gmail App Password kullanıyorsanız, boşluklar otomatik olarak kaldırılacaktır' 
                      : 'If using Gmail App Password, spaces will be automatically removed'}
                  />
                  
                  <TextField
                    fullWidth
                    type="email"
                    label={t('email.smtp.fromEmail')}
                    value={smtpForm.from_email}
                    onChange={(e) => setSmtpForm({ ...smtpForm, from_email: e.target.value })}
                    sx={{ mb: 2 }}
                    disabled={adminReadOnly}
                    placeholder={language === 'tr' ? 'Boş bırakılırsa otomatik noreply@ oluşturulur' : 'Leave empty to auto-generate noreply@'}
                    helperText={language === 'tr' ? 'Opsiyonel: Girilmezse username\'den otomatik noreply@ oluşturulur' : 'Optional: Auto-generates noreply@ from username if empty'}
                  />
                  
                  <TextField
                    fullWidth
                    label={t('email.smtp.fromName')}
                    value={smtpForm.from_name}
                    onChange={(e) => setSmtpForm({ ...smtpForm, from_name: e.target.value })}
                    sx={{ mb: 2 }}
                    disabled={adminReadOnly}
                  />
                  
                  <TextField
                    fullWidth
                    type="email"
                    label={t('email.smtp.toEmail')}
                    value={smtpForm.to_email}
                    onChange={(e) => setSmtpForm({ ...smtpForm, to_email: e.target.value })}
                    sx={{ mb: 3 }}
                    disabled={adminReadOnly}
                    required
                    helperText={language === 'tr' ? 'Tüm bildirim e-postaları bu adrese gönderilecek' : 'All notification emails will be sent to this address'}
                  />
                  
                  <Box sx={{ display: 'flex', gap: 2 }}>
                    <Button
                      variant="contained"
                      onClick={handleSaveSMTPConfig}
                      disabled={saving || adminReadOnly}
                    >
                      {saving ? <CircularProgress size={24} /> : t('email.smtp.save')}
                    </Button>
                    <Button
                      variant="outlined"
                      onClick={handleTestSMTP}
                      disabled={smtpTesting || adminReadOnly}
                      startIcon={smtpTesting ? <CircularProgress size={20} /> : null}
                    >
                      {t('email.smtp.test')}
                    </Button>
                  </Box>
                </CardContent>
              </Card>

              {/* Notification Preferences - Root Only */}
              {isRoot ? (
                <Card variant="outlined">
                  <CardContent>
                    <Typography variant="h6" gutterBottom>{t('email.notifications.title')}</Typography>
                    
                    <FormControlLabel
                      control={
                        <Checkbox
                          checked={notificationPrefs.vm_power_state}
                          onChange={(e) => setNotificationPrefs({ ...notificationPrefs, vm_power_state: e.target.checked })}
                        />
                      }
                      label={t('email.notifications.vmPowerState')}
                      sx={{ display: 'block', mb: 1 }}
                    />
                    
                    <FormControlLabel
                      control={
                        <Checkbox
                          checked={notificationPrefs.problem_alerts}
                          onChange={(e) => setNotificationPrefs({ ...notificationPrefs, problem_alerts: e.target.checked })}
                        />
                      }
                      label={t('email.notifications.problemAlerts')}
                      sx={{ display: 'block', mb: 1 }}
                    />
                    
                    <FormControlLabel
                      control={
                        <Checkbox
                          checked={notificationPrefs.backup_completion}
                          onChange={(e) => setNotificationPrefs({ ...notificationPrefs, backup_completion: e.target.checked })}
                        />
                      }
                      label={t('email.notifications.backupCompletion')}
                      sx={{ display: 'block', mb: 1 }}
                    />
                    
                    <FormControlLabel
                      control={
                        <Checkbox
                          checked={notificationPrefs.security_events}
                          onChange={(e) => setNotificationPrefs({ ...notificationPrefs, security_events: e.target.checked })}
                        />
                      }
                      label={t('email.notifications.securityEvents')}
                      sx={{ display: 'block', mb: 1 }}
                    />
                    
                    <FormControlLabel
                      control={
                        <Checkbox
                          checked={notificationPrefs.vcenter_sync_failures}
                          onChange={(e) => setNotificationPrefs({ ...notificationPrefs, vcenter_sync_failures: e.target.checked })}
                        />
                      }
                      label={t('email.notifications.vcenterSyncFailures')}
                      sx={{ display: 'block', mb: 1 }}
                    />
                    
                    <FormControlLabel
                      control={
                        <Checkbox
                          checked={notificationPrefs.announcement_created}
                          onChange={(e) => setNotificationPrefs({ ...notificationPrefs, announcement_created: e.target.checked })}
                        />
                      }
                      label={t('email.notifications.announcementCreated')}
                      sx={{ display: 'block', mb: 3 }}
                    />
                    
                    <Button
                      variant="contained"
                      onClick={handleSaveNotificationPrefs}
                      disabled={saving}
                    >
                      {saving ? <CircularProgress size={24} /> : t('email.notifications.save')}
                    </Button>
                  </CardContent>
                </Card>
              ) : (
                <Card variant="outlined">
                  <CardContent>
                    <Typography variant="h6" gutterBottom>{t('email.notifications.title')}</Typography>
                    <Alert severity="info">
                      {language === 'tr' 
                        ? 'Bildirim tercihleri sadece root/developer kullanıcı tarafından yönetilebilir.'
                        : 'Notification preferences can only be managed by root/developer user.'}
                    </Alert>
                  </CardContent>
                </Card>
              )}
            </Box>
          </TabPanel>

        </Box>
      </Paper>

      {/* Certificate Upload Dialog */}
      <Dialog
        open={certUploadDialogOpen}
        onClose={() => !certUploading && setCertUploadDialogOpen(false)}
        maxWidth="sm"
        fullWidth
      >
        <DialogTitle>
          {certUploadType === 'ad' 
            ? (language === 'tr' ? 'AD Sertifikası' : 'AD Certificate')
            : `${language === 'tr' ? 'vCenter Sertifikası' : 'vCenter Certificate'} - ${certificates?.vcenters?.find((vc: any) => vc.vcenter_id === certUploadVcenterId)?.vcenter_name || ''}`
          }
        </DialogTitle>
        <DialogContent>
          <Box sx={{ mt: 2 }}>
            <input
              accept=".pem,.crt,.cer"
              style={{ display: 'none' }}
              id="cert-file-upload-security"
              type="file"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) {
                  setCertFile(file);
                }
              }}
            />
            <label htmlFor="cert-file-upload-security">
              <Button
                variant="outlined"
                component="span"
                startIcon={<UploadIcon />}
                fullWidth
                sx={{ mb: 2 }}
              >
                {certFile ? certFile.name : (language === 'tr' ? 'Sertifika Dosyası Seç' : 'Select Certificate File')}
              </Button>
            </label>
            {certFile && (
              <Alert severity="info" sx={{ mb: 2 }}>
                {certFile.name} ({(certFile.size / 1024).toFixed(2)} KB)
              </Alert>
            )}
          </Box>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setCertUploadDialogOpen(false)} disabled={certUploading}>
            {language === 'tr' ? 'İptal' : 'Cancel'}
          </Button>
          <Button
            onClick={handleCertUpload}
            variant="contained"
            disabled={!certFile || certUploading}
            startIcon={certUploading ? <CircularProgress size={20} /> : <UploadIcon />}
          >
            {certUploading ? (language === 'tr' ? 'Yükleniyor...' : 'Uploading...') : (language === 'tr' ? 'Sertifika Yükle' : 'Upload Certificate')}
          </Button>
        </DialogActions>
      </Dialog>

      {/* Certificate View Dialog */}
      <Dialog
        open={certViewDialogOpen}
        onClose={() => setCertViewDialogOpen(false)}
        maxWidth="md"
        fullWidth
      >
        <DialogTitle>{language === 'tr' ? 'Sertifika Detayları' : 'Certificate Details'}</DialogTitle>
        <DialogContent>
          {certViewDetails && (
            <Box sx={{ mt: 2 }}>
              <Typography variant="body2" sx={{ mb: 1 }}>
                <strong>{language === 'tr' ? 'Subject' : 'Subject'}:</strong> {certViewDetails.details?.subject || certViewDetails.subject || '-'}
              </Typography>
              <Typography variant="body2" sx={{ mb: 1 }}>
                <strong>{language === 'tr' ? 'Issuer' : 'Issuer'}:</strong> {certViewDetails.details?.issuer || certViewDetails.issuer || '-'}
              </Typography>
              {certViewDetails.validFrom && certViewDetails.validFrom !== '-' && (
                <Typography variant="body2" sx={{ mb: 1 }}>
                  <strong>{language === 'tr' ? 'Geçerlilik Başlangıcı' : 'Valid From'}:</strong> {certViewDetails.validFrom}
                </Typography>
              )}
              <Typography variant="body2" sx={{ mb: 1 }}>
                <strong>{language === 'tr' ? 'Geçerlilik Bitişi' : 'Valid Until'}:</strong> {
                  certViewDetails.validUntil && certViewDetails.validUntil !== '-'
                    ? certViewDetails.validUntil  // Zaten formatlanmış string
                    : certViewDetails.details?.valid_until
                      ? new Date(certViewDetails.details.valid_until).toLocaleString()
                    : '-'
                }
              </Typography>
              {(certViewDetails.details?.is_expired || certViewDetails.isExpired === 'Evet' || certViewDetails.isExpired === 'Yes') && (
                <Alert severity="error" sx={{ mt: 2 }}>
                  {language === 'tr' ? 'Süresi Dolmuş' : 'Expired'}
                </Alert>
              )}
              {certViewDetails.details?.days_until_expiry !== null && certViewDetails.details?.days_until_expiry !== undefined && certViewDetails.details?.days_until_expiry > 0 && (
                <Alert severity={certViewDetails.details.days_until_expiry < 30 ? 'warning' : 'info'} sx={{ mt: 2 }}>
                  {language === 'tr' ? 'Kalan Gün' : 'Days Until Expiry'}: {certViewDetails.details.days_until_expiry}
                </Alert>
              )}
              {certViewDetails.daysUntilExpiry && certViewDetails.daysUntilExpiry !== '-' && (
                <Alert severity={parseInt(certViewDetails.daysUntilExpiry) < 30 ? 'warning' : 'info'} sx={{ mt: 2 }}>
                  {language === 'tr' ? 'Kalan Gün' : 'Days Until Expiry'}: {certViewDetails.daysUntilExpiry}
                </Alert>
              )}
              {((certViewDetails.details?.subject_alternative_names && certViewDetails.details.subject_alternative_names.length > 0) || (certViewDetails.subjectAlternativeNames && certViewDetails.subjectAlternativeNames !== '-' && certViewDetails.subjectAlternativeNames.trim() !== '')) && (
                <Typography variant="body2" sx={{ mt: 2 }}>
                  <strong>{language === 'tr' ? 'Alternatif İsimler' : 'Subject Alternative Names'}:</strong>{' '}
                  {certViewDetails.details?.subject_alternative_names?.join(', ') || certViewDetails.subjectAlternativeNames}
                </Typography>
              )}
            </Box>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setCertViewDialogOpen(false)}>{language === 'tr' ? 'Kapat' : 'Close'}</Button>
        </DialogActions>
      </Dialog>

      {/* Nginx Config Dialog */}
      <Dialog
        open={nginxConfigDialogOpen}
        onClose={() => setNginxConfigDialogOpen(false)}
        maxWidth="lg"
        fullWidth
      >
        <DialogTitle>{language === 'tr' ? 'Nginx Yapılandırması' : 'Nginx Configuration'}</DialogTitle>
        <DialogContent>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            {language === 'tr' ? 'Nginx yapılandırma dosyası içeriği' : 'Nginx configuration file content'}
          </Typography>
          <Box
            component="pre"
            sx={{
              p: 2,
              bgcolor: 'grey.100',
              borderRadius: 1,
              overflow: 'auto',
              maxHeight: '60vh',
              fontFamily: 'monospace',
              fontSize: '0.875rem',
            }}
          >
            {nginxConfig}
          </Box>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setNginxConfigDialogOpen(false)}>{language === 'tr' ? 'Kapat' : 'Close'}</Button>
        </DialogActions>
      </Dialog>

      {/* Nginx Generate Self-Signed Dialog */}
      <Dialog
        open={nginxGenerateDialogOpen}
        onClose={() => !nginxGenerateLoading && setNginxGenerateDialogOpen(false)}
        maxWidth="sm"
        fullWidth
      >
        <DialogTitle>{language === 'tr' ? 'Self-Signed Sertifika Oluştur' : 'Generate Self-Signed Certificate'}</DialogTitle>
        <DialogContent>
          <TextField
            fullWidth
            label={language === 'tr' ? 'FQDN' : 'FQDN'}
            value={nginxGenerateDomain}
            onChange={(e) => setNginxGenerateDomain(e.target.value)}
            helperText={language === 'tr' ? 'Örn: datacop.example.com' : 'e.g., datacop.example.com'}
            sx={{ mb: 2, mt: 2 }}
            required
          />
          <TextField
            fullWidth
            type="number"
            label={language === 'tr' ? 'Geçerlilik Süresi (Gün)' : 'Validity Days'}
            value={nginxGenerateDays}
            onChange={(e) => setNginxGenerateDays(parseInt(e.target.value) || 365)}
            helperText={language === 'tr' ? 'Sertifikanın geçerli kalacağı gün sayısı' : 'Number of days the certificate will be valid'}
            inputProps={{ min: 1, max: 3650 }}
            sx={{ mb: 2 }}
            required
          />
          <FormControlLabel
            control={
              <Checkbox
                checked={nginxGenerateRestart}
                onChange={(e) => setNginxGenerateRestart(e.target.checked)}
              />
            }
            label={language === 'tr' ? 'Nginx\'i Yeniden Başlat' : 'Restart Nginx'}
          />
          <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
            {language === 'tr' ? 'Sertifika oluşturulduktan sonra Nginx\'i otomatik olarak yeniden başlat' : 'Automatically restart Nginx after certificate generation'}
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setNginxGenerateDialogOpen(false)} disabled={nginxGenerateLoading}>
            {language === 'tr' ? 'İptal' : 'Cancel'}
          </Button>
          <Button
            onClick={handleNginxGenerateSelfSigned}
            variant="contained"
            disabled={nginxGenerateLoading || !nginxGenerateDomain}
          >
            {nginxGenerateLoading ? <CircularProgress size={24} /> : (language === 'tr' ? 'Oluştur' : 'Generate')}
          </Button>
        </DialogActions>
      </Dialog>

      {/* Nginx Generate CSR Dialog */}
      <Dialog
        open={nginxGenerateCSRDialogOpen}
        onClose={() => {
          if (!nginxGenerateCSRLoading) {
            setNginxGenerateCSRDialogOpen(false);
            setNginxGenerateCSRManualOverride(false);
          }
        }}
        maxWidth="sm"
        fullWidth
      >
        <DialogTitle>{language === 'tr' ? 'CSR Oluştur (AD CA ile İmzala)' : 'Generate CSR (Sign with AD CA)'}</DialogTitle>
        <DialogContent>
          {!certificates?.ad?.exists && (
            <Alert severity="warning" sx={{ mb: 2, mt: 2 }}>
              {language === 'tr' ? 'AD CA sertifikası bulunamadı veya parse edilemedi. Lütfen CSR Subject bilgilerini manuel olarak girin.' : 'AD CA certificate not found or cannot be parsed. Please enter CSR Subject information manually.'}
            </Alert>
          )}
          <TextField
            fullWidth
            label={language === 'tr' ? 'FQDN' : 'FQDN'}
            value={nginxGenerateCSRDomain}
            onChange={(e) => setNginxGenerateCSRDomain(e.target.value)}
            helperText={language === 'tr' ? 'Örn: datacop.example.com' : 'e.g., datacop.example.com'}
            sx={{ mb: 2, mt: 2 }}
            required
            disabled={nginxGenerateCSRLoading}
          />
          <TextField
            fullWidth
            label={language === 'tr' ? 'IP Adresi' : 'IP Address'}
            value={nginxGenerateCSRIP}
            onChange={(e) => setNginxGenerateCSRIP(e.target.value)}
            helperText={language === 'tr' ? 'Opsiyonel' : 'Optional'}
            sx={{ mb: 2 }}
            disabled={nginxGenerateCSRLoading}
          />
          <TextField
            fullWidth
            label={language === 'tr' ? 'Alternatif İsimler (SAN)' : 'Subject Alternative Names (SAN)'}
            value={nginxGenerateCSRSAN}
            onChange={(e) => setNginxGenerateCSRSAN(e.target.value)}
            helperText={language === 'tr' 
              ? 'Wildcard (DNS:*.datatem.local) veya çoklu domain (DNS:*.abc.local, DNS:*.xyz.local) ekleyin. Ana domain otomatik eklenir.' 
              : 'Add wildcard (DNS:*.datatem.local) or multiple domains (DNS:*.abc.local, DNS:*.xyz.local). Main domain is automatically added.'}
            sx={{ mb: 2 }}
            placeholder={language === 'tr' 
              ? 'DNS:*.datatem.local, DNS:*.abc.local' 
              : 'DNS:*.datatem.local, DNS:*.abc.local'}
            disabled={nginxGenerateCSRLoading}
            multiline
            rows={2}
          />
          {/* CSR Subject Bilgileri - Conditional Visibility */}
          {(certificates?.ad?.csr_parseable !== true || nginxGenerateCSRManualOverride) && (
            <>
              <Typography variant="subtitle2" sx={{ mt: 2, mb: 1, fontWeight: 'bold' }}>
                {language === 'tr' ? 'CSR Subject Bilgileri' : 'CSR Subject Information'}
              </Typography>
              {!certificates?.ad?.exists && (
                <Alert severity="warning" sx={{ mb: 2 }}>
                  {language === 'tr' ? 'AD CA sertifikası bulunamadı. Lütfen aşağıdaki bilgileri manuel olarak girin.' : 'AD CA certificate not found. Please enter the following information manually.'}
                </Alert>
              )}
              {certificates?.ad?.exists && certificates?.ad?.csr_parseable !== true && (
                <Alert severity="warning" sx={{ mb: 2 }}>
                  {language === 'tr' ? 'AD CA sertifikasından bilgi alınamadı. Lütfen aşağıdaki bilgileri manuel olarak girin.' : 'Could not retrieve information from AD CA certificate. Please enter the following information manually.'}
                </Alert>
              )}
              {certificates?.ad?.csr_parseable === true && nginxGenerateCSRManualOverride && (
                <Alert severity="info" sx={{ mb: 2 }}>
                  {language === 'tr' ? 'Manuel giriş modunda. AD CA bilgileri yerine girilen değerler kullanılacak.' : 'Manual input mode. Entered values will be used instead of AD CA information.'}
                </Alert>
              )}
              <TextField
                fullWidth
                label={language === 'tr' ? 'Ülke (Country)' : 'Country (C)'}
                value={nginxGenerateCSRCountry}
                onChange={(e) => setNginxGenerateCSRCountry(e.target.value)}
                helperText={language === 'tr' ? 'Örn: TR, US' : 'e.g., TR, US'}
                sx={{ mb: 2 }}
                placeholder={certificates?.ad?.csr_parse_info?.country || (language === 'tr' ? 'TR' : 'TR')}
                disabled={nginxGenerateCSRLoading}
              />
              <TextField
                fullWidth
                label={language === 'tr' ? 'Eyalet/İl (State)' : 'State/Province (ST)'}
                value={nginxGenerateCSRState}
                onChange={(e) => setNginxGenerateCSRState(e.target.value)}
                helperText={language === 'tr' ? 'Örn: Istanbul, California' : 'e.g., Istanbul, California'}
                sx={{ mb: 2 }}
                placeholder={certificates?.ad?.csr_parse_info?.state || (language === 'tr' ? 'Istanbul' : 'Istanbul')}
                disabled={nginxGenerateCSRLoading}
              />
              <TextField
                fullWidth
                label={language === 'tr' ? 'Şehir (Locality)' : 'Locality (L)'}
                value={nginxGenerateCSRLocality}
                onChange={(e) => setNginxGenerateCSRLocality(e.target.value)}
                helperText={language === 'tr' ? 'Örn: Istanbul, San Francisco' : 'e.g., Istanbul, San Francisco'}
                sx={{ mb: 2 }}
                placeholder={certificates?.ad?.csr_parse_info?.locality || (language === 'tr' ? 'Istanbul' : 'Istanbul')}
                disabled={nginxGenerateCSRLoading}
              />
              <TextField
                fullWidth
                label={language === 'tr' ? 'Organizasyon (Organization)' : 'Organization (O)'}
                value={nginxGenerateCSROrganization}
                onChange={(e) => setNginxGenerateCSROrganization(e.target.value)}
                helperText={language === 'tr' ? 'Opsiyonel - Boş bırakılırsa uygulama adı kullanılır' : 'Optional - Application name will be used if empty'}
                sx={{ mb: 2 }}
                disabled={nginxGenerateCSRLoading}
              />
            </>
          )}
          {/* AD CA Parse Edilebiliyorsa - Preview ve Override Toggle */}
          {certificates?.ad?.csr_parseable === true && !nginxGenerateCSRManualOverride && (
            <>
              <Typography variant="subtitle2" sx={{ mt: 2, mb: 1, fontWeight: 'bold' }}>
                {language === 'tr' ? 'CSR Subject Bilgileri (AD CA\'dan Otomatik)' : 'CSR Subject Information (Auto from AD CA)'}
              </Typography>
              <Alert severity="success" sx={{ mb: 2 }}>
                {language === 'tr' 
                  ? `AD CA sertifikasından bilgiler alındı: Ülke=${certificates?.ad?.csr_parse_info?.country || '-'}, Eyalet=${certificates?.ad?.csr_parse_info?.state || '-'}, Şehir=${certificates?.ad?.csr_parse_info?.locality || '-'}` 
                  : `Information retrieved from AD CA certificate: Country=${certificates?.ad?.csr_parse_info?.country || '-'}, State=${certificates?.ad?.csr_parse_info?.state || '-'}, Locality=${certificates?.ad?.csr_parse_info?.locality || '-'}`}
              </Alert>
              <FormControlLabel
                control={
                  <Checkbox
                    checked={nginxGenerateCSRManualOverride}
                    onChange={(e) => setNginxGenerateCSRManualOverride(e.target.checked)}
                  />
                }
                label={language === 'tr' ? 'Manuel olarak girmek istiyorum' : 'I want to enter manually'}
                sx={{ mb: 2 }}
              />
            </>
          )}
          {nginxCSRGenerated && (
            <>
            <Alert severity="success" sx={{ mb: 2 }}>
              {language === 'tr' ? 'CSR başarıyla oluşturuldu. Şimdi CSR dosyasını indirip AD yöneticisine gönderebilirsiniz.' : 'CSR generated successfully. You can now download the CSR file and send it to the AD administrator.'}
              </Alert>
              {nginxCSRWarning && (
                <Alert severity="warning" sx={{ mb: 2 }}>
                  {nginxCSRWarning}
            </Alert>
              )}
            </>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => {
            setNginxGenerateCSRDialogOpen(false);
            setNginxGenerateCSRManualOverride(false);
          }} disabled={nginxGenerateCSRLoading}>
            {language === 'tr' ? 'İptal' : 'Cancel'}
          </Button>
          {nginxCSRGenerated ? (
            <Button
              onClick={handleNginxDownloadCSR}
              variant="contained"
              color="success"
              startIcon={<UploadIcon />}
            >
              {language === 'tr' ? 'CSR İndir' : 'Download CSR'}
            </Button>
          ) : (
            <Button
              onClick={handleNginxGenerateCSR}
              variant="contained"
              disabled={nginxGenerateCSRLoading || !nginxGenerateCSRDomain}
            >
              {nginxGenerateCSRLoading ? <CircularProgress size={24} /> : (language === 'tr' ? 'Oluştur' : 'Generate')}
            </Button>
          )}
        </DialogActions>
      </Dialog>

      {/* Nginx Upload Certificate Dialog */}
      <Dialog
        open={nginxUploadDialogOpen}
        onClose={() => !nginxUploadLoading && setNginxUploadDialogOpen(false)}
        maxWidth="sm"
        fullWidth
      >
        <DialogTitle>{language === 'tr' ? 'Nginx Sertifika Yükle' : 'Upload Nginx Certificate'}</DialogTitle>
        <DialogContent>
          <input
            accept=".pem,.crt,.cer"
            style={{ display: 'none' }}
            id="nginx-cert-file-input"
            type="file"
            onChange={(e) => setNginxCertFile(e.target.files?.[0] || null)}
          />
          <label htmlFor="nginx-cert-file-input">
            <Button variant="outlined" component="span" fullWidth sx={{ mb: 2, mt: 2 }}>
              {nginxCertFile ? nginxCertFile.name : (language === 'tr' ? 'Sertifika Dosyası Seç' : 'Select Certificate File')}
            </Button>
          </label>
          
          <input
            accept=".key,.pem"
            style={{ display: 'none' }}
            id="nginx-key-file-input"
            type="file"
            onChange={(e) => setNginxKeyFile(e.target.files?.[0] || null)}
          />
          <label htmlFor="nginx-key-file-input">
            <Button variant="outlined" component="span" fullWidth sx={{ mb: 2 }}>
              {nginxKeyFile ? nginxKeyFile.name : (language === 'tr' ? 'Private Key Dosyası Seç' : 'Select Private Key File')}
            </Button>
          </label>
          
          <Alert severity="info" sx={{ mb: 2 }}>
            {language === 'tr' ? 'Sertifika ve private key dosyalarını seçin. Nginx\'i yeniden başlatmak isteyip istemediğinizi seçebilirsiniz.' : 'Select certificate and private key files. You can choose whether to restart Nginx.'}
          </Alert>
          
          <FormControlLabel
            control={
              <Checkbox
                checked={nginxUploadRestart}
                onChange={(e) => setNginxUploadRestart(e.target.checked)}
              />
            }
            label={language === 'tr' ? 'Nginx\'i Yeniden Başlat' : 'Restart Nginx'}
          />
          <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
            {language === 'tr' ? 'Sertifika yüklendikten sonra Nginx\'i otomatik olarak yeniden başlat' : 'Automatically restart Nginx after certificate upload'}
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setNginxUploadDialogOpen(false)} disabled={nginxUploadLoading}>
            {language === 'tr' ? 'İptal' : 'Cancel'}
          </Button>
          <Button
            onClick={handleNginxUpload}
            variant="contained"
            disabled={nginxUploadLoading || !nginxCertFile || !nginxKeyFile}
          >
            {nginxUploadLoading ? <CircularProgress size={24} /> : (language === 'tr' ? 'Kaydet' : 'Save')}
          </Button>
        </DialogActions>
      </Dialog>


      {/* Snackbar */}
      <Snackbar
        open={snackbar.open}
        autoHideDuration={6000}
        onClose={() => setSnackbar({ ...snackbar, open: false })}
      >
        <Alert 
          onClose={() => setSnackbar({ ...snackbar, open: false })} 
          severity={snackbar.severity}
        >
          {snackbar.message}
        </Alert>
      </Snackbar>

      {/* Invalidate Session Dialog */}
      <Dialog
        open={invalidateDialogOpen}
        onClose={() => !invalidating && setInvalidateDialogOpen(false)}
        maxWidth="sm"
        fullWidth
      >
        <DialogTitle>
          {language === 'tr' ? 'Session\'ı İptal Et' : 'Invalidate Session'}
        </DialogTitle>
        <DialogContent>
          <Typography>
            {language === 'tr' 
              ? 'Bu session\'ı iptal etmek istediğinizden emin misiniz? Kullanıcı oturum kapatılacak ve tekrar giriş yapması gerekecek.'
              : 'Are you sure you want to invalidate this session? The user will be logged out and will need to log in again.'}
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button
            onClick={() => {
              setInvalidateDialogOpen(false);
              setSessionToInvalidate(null);
            }}
            disabled={invalidating}
          >
            {language === 'tr' ? 'İptal' : 'Cancel'}
          </Button>
          <Button
            onClick={handleInvalidateSession}
            color="error"
            variant="contained"
            disabled={invalidating}
          >
            {invalidating ? <CircularProgress size={24} /> : (language === 'tr' ? 'İptal Et' : 'Invalidate')}
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
};

export default SecuritySettings;

