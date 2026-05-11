import React, { useEffect, useState, useRef, useCallback, useMemo } from 'react';
import {
  Box,
  Typography,
  Button,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Paper,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  TextField,
  Alert,
  IconButton,
  Snackbar,
  FormControl,
  InputLabel,
  Select,
  MenuItem,
  Chip,
  CircularProgress,
  Pagination,
  InputAdornment,
  TextField as PageNumberField,
  Tabs,
  Tab,
  Checkbox,
  FormControlLabel,
  Divider,
  Radio,
  RadioGroup,
  FormLabel,
  useMediaQuery,
  Tooltip,
} from '@mui/material';
import * as ContextMenu from '@radix-ui/react-context-menu';
import { alpha, styled, Theme, useTheme } from '@mui/material/styles';
import {
  Add as AddIcon,
  Edit as EditIcon,
  Delete as DeleteIcon,
  Sync as SyncIcon,
  CheckCircle as TestIcon,
  Search as SearchIcon,
  LinkOff as DisconnectIcon,
  ArrowUpward as ArrowUpIcon,
  ArrowDownward as ArrowDownIcon,
  Visibility as VisibilityIcon,
  Storage as ServerIcon,
  Security as SecurityIcon,
  Assignment as AssignmentIcon,
  Settings as SettingsIcon,
  Computer as ComputerIcon,
  PowerSettingsNew as PowerIcon,
  InsertDriveFile as IsoIcon,
  CloudUpload as UploadIcon,
  Check as CheckIcon,
  Close as CloseIcon,
  VpnKey as KeyIcon,
  Refresh as RefreshIcon,
  CameraAlt as SnapshotIcon,
} from '@mui/icons-material';

import api from '../../services/api';
import { useLanguage } from '../../contexts/LanguageContext';
import { useAuth } from '../../services/auth';
import { isDeveloper, isAdmin } from '../../utils/userUtils';
import { websocketService } from '../../services/websocket';

interface ADConfig {
  id: number;
  domain: string;
  server: string;
  port: number;
  base_dn: string;
  bind_username: string;
  use_ssl: boolean;
  is_active: boolean;
}

interface ADUser {
  id: number;
  username: string;
  email: string | null;
  display_name: string | null;
  user_role: 'none' | 'admin' | 'customer';
  user_type?: 'ad' | 'local' | 'root';  // User type
  is_active: boolean;
  last_sync_at: string | null;
  groups?: ADGroup[];  // User's groups
  host_targets?: string[];
  /** Local kullanıcı: gruptan gelen hedefler dahil RBAC kümesi (admin liste kolonu). AD satırlarında genelde yok/boş. */
  effective_host_targets?: string[];
  /** Local: doğrudan hedef yokken gruptan gelenlerden kullanıcı bazında çıkarılanlar (API). */
  excluded_inherited_host_targets?: string[];
  is_unlimited_access?: boolean;
  access_expires_at?: string | null;
}

function userHostTargetsForAdminDisplay(user: ADUser): string[] {
  if (
    user.user_type === 'local' &&
    user.effective_host_targets &&
    user.effective_host_targets.length > 0
  ) {
    return user.effective_host_targets;
  }
  return user.host_targets || [];
}

function userHasHostTargetsForIamContext(user: ADUser): boolean {
  return userHostTargetsForAdminDisplay(user).length > 0;
}

/** Host target diyaloğu: doğrudan atama varsa onu; yoksa (yerel) gruptan gelen efektif hedefleri ön seç. */
function initialSelectedHostTargetsForUserDialog(user: ADUser): string[] {
  const direct = user.host_targets || [];
  if (direct.length > 0) {
    return [...direct];
  }
  if (user.user_type === 'local' && (user.effective_host_targets?.length ?? 0) > 0) {
    return [...(user.effective_host_targets || [])];
  }
  return [];
}

function localUserHostTargetDialogInheritedOnly(user: ADUser): boolean {
  return (
    user.user_type === 'local' &&
    !(user.host_targets?.length) &&
    (user.effective_host_targets?.length ?? 0) > 0
  );
}

function userHostTargetChipOnDeleteForRow(
  user: ADUser,
  ht: string,
  onRemove: (u: ADUser, target: string) => void,
): (() => void) | undefined {
  if (user.user_role === 'admin') return undefined;
  if (user.user_type === 'local') {
    const direct = user.host_targets || [];
    const eff = user.effective_host_targets || [];
    if (direct.includes(ht) || eff.includes(ht)) {
      return () => onRemove(user, ht);
    }
    return undefined;
  }
  return (user.host_targets || []).includes(ht) ? () => onRemove(user, ht) : undefined;
}

interface ADGroup {
  id: number;
  group_name: string;
  distinguished_name: string | null;
  sam_account_name: string | null;
  group_role: 'none' | 'admin' | 'customer';
  is_active: boolean;
  member_count: number;
  last_sync_at: string | null;
  host_targets?: string[];
  source?: 'ad' | 'local';
}

interface MFAUserStatus {
  ad_user_id?: number | null;  // For AD users
  user_id?: number | null;  // For local users
  username: string;
  display_name: string | null;
  role: string;
  mfa_enabled: boolean;
  mfa_setup_complete: boolean;
  last_verified: string | null;
}

// Radix UI Styled Components for Context Menu
const ContextMenuRootAny = ContextMenu.Root as any;
const StyledContextMenuContent = styled(ContextMenu.Content)(({ theme }: { theme: Theme }) => ({
  minWidth: 220,
  backgroundColor: theme.palette.background.paper,
  borderRadius: theme.shape.borderRadius,
  padding: '4px',
  boxShadow: theme.shadows[8],
  border: `1px solid ${theme.palette.divider}`,
  zIndex: theme.zIndex.modal - 10, // Dialog'un altında
}));

const StyledContextMenuItem = styled(ContextMenu.Item)(({ theme }: { theme: Theme }) => ({
  fontSize: theme.typography.body2.fontSize,
  lineHeight: '1.5',
  borderRadius: theme.shape.borderRadius,
  display: 'flex',
  alignItems: 'center',
  padding: '10px 14px',
  position: 'relative',
  userSelect: 'none',
  outline: 'none',
  cursor: 'pointer',
  color: theme.palette.text.primary,
  gap: theme.spacing(1.5),
  transition: 'all 0.2s ease',
  '&[data-disabled]': {
    color: theme.palette.action.disabled,
    pointerEvents: 'none',
    opacity: 0.5,
  },
  '&[data-highlighted]': {
    backgroundColor: theme.palette.primary.main,
    color: theme.palette.primary.contrastText,
    '& svg': {
      color: theme.palette.primary.contrastText,
    },
  },
  '& svg': {
    fontSize: '1.25rem',
    transition: 'transform 0.2s ease',
  },
  '&:hover:not([data-disabled])': {
    backgroundColor: theme.palette.action.hover,
  },
}));

const IAMModule: React.FC = () => {
  const { t, language } = useLanguage();
  const { user } = useAuth();
  const adminReadOnly = isAdmin(user);
  const theme = useTheme();
  const isDarkMode = theme.palette.mode === 'dark';
  const isMobile = useMediaQuery(theme.breakpoints.down('sm'));

  /** İşlemler: tek satırda Select + ikonlar; dar ekranda yatay kaydırma ile genişleyebilir (min genişlik sabit). */
  const usersTableActionsColMinPx = 328;
  const usersTableStickyActionsHeaderSx = {
    position: 'sticky' as const,
    right: 0,
    zIndex: 4,
    minWidth: usersTableActionsColMinPx,
    width: 'auto',
    boxSizing: 'border-box' as const,
    backgroundColor: 'primary.main',
    boxShadow: (th: Theme) => `-8px 0 14px -6px ${alpha(th.palette.common.black, 0.35)}`,
  };
  const usersTableStickyActionsBodySx = {
    position: 'sticky' as const,
    right: 0,
    zIndex: 2,
    minWidth: usersTableActionsColMinPx,
    width: 'auto',
    boxSizing: 'border-box' as const,
    backgroundColor: theme.palette.background.paper,
    boxShadow: (th: Theme) => `-8px 0 14px -6px ${alpha(th.palette.common.black, isDarkMode ? 0.45 : 0.12)}`,
    verticalAlign: 'middle' as const,
  };
  /** İlk 7 kolon genişlikleri (%); İşlemler ayrı min-width ile büyür (sıra: username, groups, email, …) */
  const usersTableColPct = {
    username: '12%',
    groups: '15%',
    email: '12%',
    user_role: '8%',
    user_type: '8%',
    account_status: '11%',
    host_target: '12%',
  } as const;
  /** Smaller chips for Role / User type columns in Users table */
  const usersTableRoleTypeChipSx = {
    height: 20,
    maxHeight: 20,
    '& .MuiChip-label': {
      px: 0.65,
      py: 0,
      fontSize: '0.6875rem',
      lineHeight: 1.15,
    },
  } as const;
  const [config, setConfig] = useState<ADConfig | null>(null);
  const [allConfigs, setAllConfigs] = useState<ADConfig[]>([]);  // Tüm config'ler (aktif ve inactive)
  const [users, setUsers] = useState<ADUser[]>([]);
  const [allUsers, setAllUsers] = useState<ADUser[]>([]);
  const [groups, setGroups] = useState<ADGroup[]>([]);
  const [totalGroups, setTotalGroups] = useState(0);
  const [groupPage, setGroupPage] = useState(1);
  const [groupSearchTerm, setGroupSearchTerm] = useState('');
  const [currentTab, setCurrentTab] = useState(0);  // 0: Users, 1: Groups, 2: User MFA Management
  const [openConfigDialog, setOpenConfigDialog] = useState(false);
  const [openReconnectDialog, setOpenReconnectDialog] = useState(false);
  const [openRoleDialog, setOpenRoleDialog] = useState(false);
  const [selectedUser, setSelectedUser] = useState<ADUser | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [syncingGroups, setSyncingGroups] = useState(false);
  const [testing, setTesting] = useState(false);
  const [formData, setFormData] = useState({
    domain: '',
    server: '',
    port: 389,
    base_dn: '',
    bind_username: '',
    bind_password: '',
    use_ssl: false,
  });
  const [error, setError] = useState('');
  const [snackbar, setSnackbar] = useState({ open: false, message: '', severity: 'success' as 'success' | 'error' | 'info' | 'warning' });
  const [page, setPage] = useState(1);
  const [pageInput, setPageInput] = useState('');
  const [searchTerm, setSearchTerm] = useState('');
  const [totalUsers, setTotalUsers] = useState(0);
  const [sortBy, setSortBy] = useState<string>('user_type');
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('asc');
  const [groupSortBy, setGroupSortBy] = useState<string>('');
  const [groupSortOrder, setGroupSortOrder] = useState<'asc' | 'desc'>('asc');
  
  // User MFA Management
  const [mfaUsers, setMfaUsers] = useState<MFAUserStatus[]>([]);
  const [loadingUsers, setLoadingUsers] = useState(false);
  const [resetDialog, setResetDialog] = useState<{ open: boolean; user: MFAUserStatus | null }>({
    open: false,
    user: null,
  });
  const [mfaSearchTerm, setMfaSearchTerm] = useState('');
  const [mfaSortBy, setMfaSortBy] = useState<string>('');
  const [mfaSortOrder, setMfaSortOrder] = useState<'asc' | 'desc'>('asc');
  const [openMemberDialog, setOpenMemberDialog] = useState(false);
  const [selectedGroupMembers, setSelectedGroupMembers] = useState<ADUser[]>([]);
  const [selectedGroupName, setSelectedGroupName] = useState<string>('');
  const [loadingMembers, setLoadingMembers] = useState(false);
  const [availableHostTargets, setAvailableHostTargets] = useState<string[]>([]);
  const [hostTargetDialogOpen, setHostTargetDialogOpen] = useState(false);
  const [hostTargetDialogType, setHostTargetDialogType] = useState<'user' | 'group' | null>(null);
  const [hostTargetDialogTargetId, setHostTargetDialogTargetId] = useState<number | null>(null);
  const [hostTargetDialogUserType, setHostTargetDialogUserType] = useState<'ad' | 'local' | 'root' | null>(null);
  const [hostTargetDialogGroupSource, setHostTargetDialogGroupSource] = useState<'ad' | 'local' | null>(null);
  const [selectedHostTargets, setSelectedHostTargets] = useState<string[]>([]);
  const [contextMenu, setContextMenu] = useState<{
    mouseX: number;
    mouseY: number;
    target: { type: 'user' | 'group'; id: number } | null;
  } | null>(null);
  const [contextMenuOpen, setContextMenuOpen] = useState(false);
  const [contextMenuTarget, setContextMenuTarget] = useState<{
    type: 'user' | 'group';
    id: number;
    user_type?: 'ad' | 'local' | 'root';
    groupSource?: 'ad' | 'local';
  } | null>(null);
  const longPressTimerRef = useRef<NodeJS.Timeout | null>(null);
  const touchStartPosRef = useRef<{ x: number; y: number } | null>(null);
  const LONG_PRESS_DURATION = 500;
  const TOUCH_MOVE_THRESHOLD = 10;
  const [vmSearchTerm, setVmSearchTerm] = useState('');
  const [hostTargetSearchTerm, setHostTargetSearchTerm] = useState('');
  const [hostPermissionsDialogOpen, setHostPermissionsDialogOpen] = useState(false);
  const [hostPermissionsDialogType, setHostPermissionsDialogType] = useState<'user' | 'group' | null>(null);
  const [hostPermissionsDialogTargetId, setHostPermissionsDialogTargetId] = useState<number | null>(null);
  const [hostPermissionsDialogUserType, setHostPermissionsDialogUserType] = useState<'ad' | 'local' | 'root' | null>(null);
  const [hostPermissionsDialogGroupSource, setHostPermissionsDialogGroupSource] = useState<'ad' | 'local' | null>(null);
  const [hostPermissions, setHostPermissions] = useState({
    console: true,
    power: false,
    iso: false,
    snapshot: false,
  });
  const [userPermissionsViewDialogOpen, setUserPermissionsViewDialogOpen] = useState(false);
  const [selectedUserForView, setSelectedUserForView] = useState<ADUser | null>(null);
  const [userPermissionsData, setUserPermissionsData] = useState<{
    user_role: string;
    message?: string | null;
    vms?: Array<{
      vm_id: number;
      vm_name: string;
      vcenter_name: string | null;
      host_targets: string[];
      console_permission: boolean;
      power_permission: boolean;
      iso_permission: boolean;
      snapshot_permission: boolean;
    }>;
  } | null>(null);
  const [loadingUserPermissions, setLoadingUserPermissions] = useState(false);
  const itemsPerPage = 5;

  /** Latest AD user sync time across the directory (single summary; table column removed). */
  const adUsersLatestLastSync = useMemo(() => {
    const times = allUsers
      .filter((u) => u.user_type === 'ad')
      .map((u) => u.last_sync_at)
      .filter((t): t is string => Boolean(t))
      .map((t) => new Date(t).getTime());
    if (times.length === 0) return null;
    return new Date(Math.max(...times));
  }, [allUsers]);
  
  // Local User Management
  const [openAddUserDialog, setOpenAddUserDialog] = useState(false);
  const [addUserFormData, setAddUserFormData] = useState({
    username: '',
    password: '',
    password_again: '',
    role: 'none' as 'none' | 'admin' | 'customer',  // Default is 'none'
    email: '',
    is_unlimited_access: false,
    access_expires_at: '',
    group_names: '',
  });
  const [addUserError, setAddUserError] = useState('');
  const [creatingUser, setCreatingUser] = useState(false);
  /** When false, local group field mirrors username until the user edits the group field. */
  const addUserGroupFieldTouchedRef = useRef(false);
  const [openEditUserDialog, setOpenEditUserDialog] = useState(false);
  const [editingUser, setEditingUser] = useState<ADUser | null>(null);
  const [editUserFormData, setEditUserFormData] = useState({
    username: '',
    email: '',
    role: 'none' as 'none' | 'admin' | 'customer',
    is_active: true,  // Not used for local users, but kept for compatibility
    is_unlimited_access: false,
    access_expires_at: '',
    group_names: '',
  });
  const [openDeleteUserDialog, setOpenDeleteUserDialog] = useState(false);
  const [deletingUser, setDeletingUser] = useState<ADUser | null>(null);
  const [openResetPasswordDialog, setOpenResetPasswordDialog] = useState(false);
  const [resettingPasswordUser, setResettingPasswordUser] = useState<ADUser | null>(null);
  const [resetPasswordData, setResetPasswordData] = useState({
    new_password: '',
    new_password_again: '',
  });
  
  // Sertifika yükleme state'leri
  // Sertifika durumu kontrolü (sadece AD Config dialog'unda gösterilmek için)
  const [certStatus, setCertStatus] = useState<{ad: boolean}>({ad: false});

  useEffect(() => {
    fetchConfig();
    checkCertStatus();
  }, []);

  // Sertifika durumunu kontrol et (sadece AD için)
  const checkCertStatus = async () => {
    try {
      const adStatus = await api.get('/iam/certificates/ad/status');
      setCertStatus({
        ad: adStatus.data.exists
      });
    } catch (error) {
      console.error('Sertifika durumu kontrol edilemedi:', error);
    }
  };


  useEffect(() => {
    // Host target'lar AD'den bağımsız bir tabloda tutuluyor, config olmasa bile çekilebilir
    fetchHostTargets();
  }, []); // Component mount olduğunda bir kez çek

  useEffect(() => {
    setPageInput(page.toString());
  }, [page]);

  // Update selectedHostTargets when hostTargetDialogTargetId changes and we have a user
  // This ensures we always have fresh user data from allUsers, even if state updates are async
  useEffect(() => {
    if (hostTargetDialogType === 'user' && hostTargetDialogTargetId != null && hostTargetDialogOpen) {
      // Use user_type to ensure we get the correct user (AD vs local can have same ID)
      const user = allUsers.find(u => 
        u.id === hostTargetDialogTargetId && 
        (hostTargetDialogUserType ? u.user_type === hostTargetDialogUserType : true)
      );
      if (user) {
        console.log(
          `[useEffect] Updating selectedHostTargets for user: ${user.username} (id: ${user.id}, type: ${user.user_type}), initial:`,
          initialSelectedHostTargetsForUserDialog(user),
        );
        setSelectedHostTargets(initialSelectedHostTargetsForUserDialog(user));
      } else {
        console.warn(`[useEffect] User with id ${hostTargetDialogTargetId} (type: ${hostTargetDialogUserType}) not found in allUsers when dialog opened. Available users:`, allUsers.map(u => `${u.username} (id: ${u.id}, type: ${u.user_type})`));
      }
    }
  }, [hostTargetDialogTargetId, hostTargetDialogType, hostTargetDialogOpen, hostTargetDialogUserType, allUsers]);

  const fetchConfig = async () => {
    try {
      const response = await api.get('/iam/config');
      if (response.data) {
        setConfig(response.data);
        setFormData({
          domain: response.data.domain,
          server: response.data.server,
          port: response.data.port,
          base_dn: response.data.base_dn,
          bind_username: response.data.bind_username,
          bind_password: '',
          use_ssl: response.data.use_ssl,
        });
      } else {
        // Config yoksa null yap
        setConfig(null);
      }
      // Tüm config'leri de çek (inactive olanlar için)
      await fetchAllConfigs();
    } catch (error) {
      console.error('Config fetch failed:', error);
      setConfig(null);
      // Hata olsa bile tüm config'leri çekmeyi dene
      await fetchAllConfigs();
    }
  };

  const fetchAllConfigs = async () => {
    try {
      const response = await api.get('/iam/config/all');
      if (response.data) {
        setAllConfigs(response.data);
        return response.data;
      }
      return [];
    } catch (error) {
      console.error('All configs fetch failed:', error);
      setAllConfigs([]);
      return [];
    }
  };


  const fetchHostTargets = async () => {
    try {
      const response = await api.get('/iam/host-targets');
      setAvailableHostTargets(response.data || []);
    } catch (error) {
      console.error('Host targets fetch failed:', error);
    }
  };

  const showSnackbar = useCallback((message: string, severity: 'success' | 'error' | 'info' | 'warning') => {
    setSnackbar({ open: true, message, severity });
  }, []);

  const formatLocalAccountStatus = useCallback(
    (row: ADUser): string => {
      if (row.user_type === 'ad') return t('iam.accountStatusNoneExpire');
      if (row.user_type === 'root') return '—';
      if (row.user_type !== 'local') return '—';
      if (row.is_unlimited_access) return t('iam.accountStatusNoneExpire');
      const exp = row.access_expires_at;
      if (!exp) return '—';
      const expDate = new Date(exp);
      const locale = language === 'tr' ? 'tr-TR' : 'en-GB';
      const datePart = expDate.toLocaleDateString(locale, {
        day: '2-digit',
        month: '2-digit',
        year: 'numeric',
      });
      const timePart = expDate.toLocaleTimeString(locale, {
        hour: '2-digit',
        minute: '2-digit',
      });
      const expired = Date.now() >= expDate.getTime();
      return `${datePart} ${timePart} · ${expired ? t('iam.accountStatusExpired') : t('iam.accountStatusActive')}`;
    },
    [t, language],
  );

  const fetchUsers = useCallback(async () => {
    try {
      // Fetch both AD and local users
      // Note: We don't send sort params to backend because we combine AD and local users
      // and need to sort them client-side. Backend sorting would only work for one type.
      const params: any = {
        skip: 0,  // Always fetch all users, we'll paginate client-side
        limit: 100,  // Backend max limit is 100, fetch enough users for client-side pagination
      };
      
      if (searchTerm) {
        params.search = searchTerm;
      }
      
      // Fetch AD users (if config exists)
      let adUsers: ADUser[] = [];
      let adTotal = 0;
      if (config) {
        try {
          const adResponse = await api.get('/iam/users', { params: { ...params, user_type: 'ad' } });
          if (adResponse.data.users) {
            adUsers = adResponse.data.users;
            adTotal = adResponse.data.total || 0;
          }
        } catch (error) {
          // AD config might not be available, continue with local users
          console.error('Error fetching AD users:', error);
      }
      }
      
      // Fetch local users
      let localUsers: ADUser[] = [];
      let localTotal = 0;
      try {
        const localResponse = await api.get('/iam/local-users', { params });
        if (localResponse.data.users) {
          localUsers = localResponse.data.users.map((u: any) => ({
            ...u,
            user_type: 'local' as const,
            // Map 'role' to 'user_role' for consistency, convert to lowercase for listbox compatibility
            user_role: (u.role || 'none').toLowerCase() as 'none' | 'admin' | 'customer',
            display_name: null,  // Local users don't have display_name
            groups: u.groups || [],
            last_sync_at: null,  // Local users don't have last_sync_at
          }));
          localTotal = localResponse.data.total || 0;
        }
      } catch (error) {
        console.error('Error fetching local users:', error);
      }
      
      // Combine and filter users by search term (client-side since we're combining from two sources)
      let allUsers = [...adUsers, ...localUsers];
      
      // Remove duplicates based on user_type + id combination (same ID can exist in AD and local users)
      // Use Map to ensure uniqueness: key = `${user_type}_${id}`
      const uniqueUsersMap = new Map<string, ADUser>();
      allUsers.forEach(user => {
        const uniqueKey = `${user.user_type || 'ad'}_${user.id}`;
        if (!uniqueUsersMap.has(uniqueKey)) {
          uniqueUsersMap.set(uniqueKey, user);
        } else {
          console.warn(`Duplicate user found: ${uniqueKey} (${user.username})`);
        }
      });
      allUsers = Array.from(uniqueUsersMap.values());
      
      // Apply client-side search filtering
      if (searchTerm) {
        const searchLower = searchTerm.toLowerCase();
        allUsers = allUsers.filter(user => {
          // Search in username
          if (user.username?.toLowerCase().includes(searchLower)) return true;
          // Search in email
          if (user.email?.toLowerCase().includes(searchLower)) return true;
          // Search in display_name
          if (user.display_name?.toLowerCase().includes(searchLower)) return true;
          // Search in groups
          if (user.groups && user.groups.some(g => g.group_name?.toLowerCase().includes(searchLower))) return true;
          if (
            user.user_type === 'local' &&
            (user.effective_host_targets || []).some((ht) => ht.toLowerCase().includes(searchLower))
          ) {
            return true;
          }
          // Search in user_type (Local, AD, Root)
          const userTypeLabel = user.user_type === 'local' ? 'local' : user.user_type === 'root' ? 'root' : 'ad';
          if (userTypeLabel.includes(searchLower)) return true;
          return false;
        });
      }
      
      // Apply client-side sorting (AD + local combined list)
      const userTypeRank = (u: ADUser): number => {
        const t = (u.user_type || 'ad').toLowerCase();
        if (t === 'local') return 0;
        if (t === 'root') return 1;
        return 2; // ad and unknown
      };
      const usernameCmp = (a: ADUser, b: ADUser) => {
        const au = (a.username || '').toLowerCase();
        const bu = (b.username || '').toLowerCase();
        return au.localeCompare(bu, undefined, { sensitivity: 'base' });
      };

      if (sortBy) {
        allUsers.sort((a, b) => {
          let cmp = 0;

          if (sortBy === 'username') {
            cmp = usernameCmp(a, b);
          } else if (sortBy === 'user_role') {
            cmp = (a.user_role || '').localeCompare(b.user_role || '', undefined, { sensitivity: 'base' });
          } else if (sortBy === 'email') {
            const ae = a.email ? a.email.toLowerCase() : '';
            const be = b.email ? b.email.toLowerCase() : '';
            if (!ae && !be) cmp = 0;
            else if (!ae) cmp = 1;
            else if (!be) cmp = -1;
            else cmp = ae.localeCompare(be, undefined, { sensitivity: 'base' });
          } else if (sortBy === 'user_type') {
            cmp = userTypeRank(a) - userTypeRank(b);
          } else if (sortBy === 'groups') {
            const groupsSortKey = (u: ADUser) => {
              const parts = (u.groups || [])
                .map((g) => (g.group_name || '').toLowerCase())
                .sort((x, y) => x.localeCompare(y, undefined, { sensitivity: 'base' }));
              if (parts.length === 0) return '\uffff\uffff\uffff';
              return parts.join('\u0001');
            };
            cmp = groupsSortKey(a).localeCompare(groupsSortKey(b), undefined, { sensitivity: 'base' });
            if (cmp === 0) cmp = usernameCmp(a, b);
          } else {
            cmp = 0;
          }

          if (cmp !== 0) {
            return sortOrder === 'desc' ? -cmp : cmp;
          }
          return usernameCmp(a, b);
        });
      }
      
      // Store all users (before pagination) for use in authorization operations
      setAllUsers(allUsers);
      
      // Update total based on filtered/sorted users, not backend totals
      const totalAfterFilter = allUsers.length;
      setTotalUsers(totalAfterFilter); // Use filtered total, not backend totals
      
      // Pagination will be handled by separate useEffect when allUsers changes
      // This ensures allUsers state is stable for authorization operations
    } catch (error) {
      console.error('Users fetch failed:', error);
      showSnackbar(t('iam.usersLoadFailed'), 'error');
    }
  }, [config, searchTerm, sortBy, sortOrder, itemsPerPage, t, showSnackbar]); // 'page' removed - pagination is client-side only

  const handleViewUserPermissions = useCallback(async (user: ADUser) => {
    setSelectedUserForView(user);
    setLoadingUserPermissions(true);
    setUserPermissionsViewDialogOpen(true);
    try {
      // Check if it's a local user
      const endpoint = user.user_type === 'local' 
        ? `/iam/local-users/${user.id}/vm-permissions`
        : `/iam/users/${user.id}/vm-permissions`;
      const response = await api.get(endpoint);
      setUserPermissionsData({
        user_role: response.data?.user_role || 'none',
        message: response.data?.message || null,
        vms: response.data?.vms || [],
      });
    } catch (error) {
      console.error('Failed to fetch user VM permissions:', error);
      showSnackbar(t('iam.userPermissionsLoadFailed'), 'error');
    } finally {
      setLoadingUserPermissions(false);
    }
  }, [t, showSnackbar]);

  // WebSocket listener for real-time updates
  useEffect(() => {
    console.log('[IAMModule] Setting up WebSocket message listener...');

    const handleWebSocketMessage = (message: { type: string; data: any }) => {
      console.log('[IAMModule] 📨 WebSocket message received:', message);

      // Host target değişikliklerini dinle
      if (message.type === 'host_targets_updated') {
        console.log('[IAMModule] 🔄 Host targets updated, refreshing users...', message.data);
        // Eğer View User Permissions dialog açıksa ve güncellenen user ise, veriyi yenile
        if (selectedUserForView && selectedUserForView.id === message.data?.user_id) {
          handleViewUserPermissions(selectedUserForView);
        }
        // Users listesini yenile
        if (currentTab === 0) {
          fetchUsers();
        }
        return;
      }

      // Host permissions değişikliği
      if (message.type === 'host_permissions_updated') {
        console.log('[IAMModule] 🔄 Host permissions updated, refreshing...', message.data);
        // Eğer View User Permissions dialog açıksa ve güncellenen user ise, veriyi yenile
        if (selectedUserForView && selectedUserForView.id === message.data?.user_id) {
          handleViewUserPermissions(selectedUserForView);
        }
        // Users listesini yenile
        if (currentTab === 0) {
          fetchUsers();
        }
        return;
      }
    };

    websocketService.addListener(handleWebSocketMessage);

    // Cleanup
    return () => {
      console.log('[IAMModule] 🧹 Cleaning up WebSocket listener');
      websocketService.removeListener(handleWebSocketMessage);
    };
  }, [selectedUserForView, currentTab, handleViewUserPermissions, fetchUsers]);

  const handleSubmitConfig = async () => {
    try {
      setError('');
      const response = await api.post('/iam/config', formData);
        showSnackbar(t('iam.configSaved'), 'success');
      setOpenConfigDialog(false);
      // Config'i response'dan al ve state'i güncelle - alert hemen görünsün
      if (response.data) {
        setConfig(response.data);
        setFormData({
          domain: response.data.domain,
          server: response.data.server,
          port: response.data.port,
          base_dn: response.data.base_dn,
          bind_username: response.data.bind_username,
          bind_password: '',
          use_ssl: response.data.use_ssl,
        });
      } else {
        // Fallback: fetchConfig çağır
        await fetchConfig();
      }
    } catch (err: any) {
      const errorMsg = err.response?.data?.detail || t('iam.configSaveFailed');
      setError(errorMsg);
      showSnackbar(errorMsg, 'error');
    }
  };

  const handleTestConnection = async () => {
    try {
      setTesting(true);
      setError('');
      const response = await api.post('/iam/config/test-connection');
        showSnackbar(response.data.message || t('iam.connectionSuccess'), 'success');
    } catch (err: any) {
      console.error('Test connection error:', err);
      const errorMsg = err.response?.data?.detail || err.response?.data?.message || t('iam.connectionFailed');
      setError(errorMsg);
      showSnackbar(errorMsg, 'error');
    } finally {
      setTesting(false);
    }
  };


  const handleCloseContextMenu = () => {
    setContextMenuOpen(false);
    setContextMenuTarget(null);
    setContextMenu(null);
  };

  // Touch event handlers for long-press support
  const handleTouchStart = (
    e: React.TouchEvent,
    target: { type: 'user' | 'group'; id: number; user_type?: 'ad' | 'local' | 'root'; groupSource?: 'ad' | 'local' },
  ) => {
    const touch = e.touches[0];
    touchStartPosRef.current = { x: touch.clientX, y: touch.clientY };

    longPressTimerRef.current = setTimeout(() => {
      e.preventDefault();
      setContextMenuTarget(target);
      setContextMenuOpen(true);
    }, LONG_PRESS_DURATION);
  };

  const handleTouchMove = (e: React.TouchEvent) => {
    if (!touchStartPosRef.current || !longPressTimerRef.current) return;

    const touch = e.touches[0];
    const deltaX = Math.abs(touch.clientX - touchStartPosRef.current.x);
    const deltaY = Math.abs(touch.clientY - touchStartPosRef.current.y);

    if (deltaX > TOUCH_MOVE_THRESHOLD || deltaY > TOUCH_MOVE_THRESHOLD) {
      if (longPressTimerRef.current) {
        clearTimeout(longPressTimerRef.current);
        longPressTimerRef.current = null;
      }
      touchStartPosRef.current = null;
    }
  };

  const handleTouchEnd = () => {
    if (longPressTimerRef.current) {
      clearTimeout(longPressTimerRef.current);
      longPressTimerRef.current = null;
    }
    touchStartPosRef.current = null;
  };

  const handleTouchCancel = () => {
    if (longPressTimerRef.current) {
      clearTimeout(longPressTimerRef.current);
      longPressTimerRef.current = null;
    }
    touchStartPosRef.current = null;
  };

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      if (longPressTimerRef.current) {
        clearTimeout(longPressTimerRef.current);
      }
    };
  }, []);

  const handleContextHostAuthorize = () => {
    if (!contextMenuTarget) return;
    const target = contextMenuTarget;
    handleCloseContextMenu();
    
    // Diğer dialog'ları kapat
    setHostPermissionsDialogOpen(false);
    setUserPermissionsViewDialogOpen(false);
    
    // Dialog'u aç
    // Always use allUsers (not users) to ensure we get the user regardless of current page
    if (target.type === 'user') {
      console.log(`[handleContextHostAuthorize] Looking for user with id: ${target.id}, user_type: ${target.user_type}, allUsers length: ${allUsers.length}`);
      // Pass user ID directly - handleOpenHostTargetDialogForUser will fetch fresh user from allUsers
      // Use user_type to ensure we get the correct user (AD vs local can have same ID)
      const user = allUsers.find((u) => 
        u.id === target.id && 
        (target.user_type ? u.user_type === target.user_type : true)
      );
      if (user) {
        console.log(`[handleContextHostAuthorize] Found user: ${user.username} (id: ${user.id}, type: ${user.user_type})`);
        handleOpenHostTargetDialogForUser(user);
      } else {
        console.error(`[handleContextHostAuthorize] User with id ${target.id} (type: ${target.user_type}) not found in allUsers. Available users:`, allUsers.map(u => `${u.username} (id: ${u.id}, type: ${u.user_type})`));
        // Still try to open dialog with ID as fallback
        handleOpenHostTargetDialogForUser(target.id);
      }
    } else {
      const group = groups.find(
        (g) => g.id === target.id && (target.groupSource ? g.source === target.groupSource : true),
      );
      if (group) {
        handleOpenHostTargetDialogForGroup(group);
      }
    }
  };

  const handleCloseHostPermissionsDialog = () => {
    handleCloseContextMenu();
    setHostPermissionsDialogOpen(false);
    setHostPermissionsDialogType(null);
    setHostPermissionsDialogTargetId(null);
    setHostPermissionsDialogUserType(null);
    setHostPermissionsDialogGroupSource(null);
  };

  const handleSaveHostPermissions = async () => {
    if (!hostPermissionsDialogType || hostPermissionsDialogTargetId == null) return;
    try {
      // Always use allUsers (not users) to ensure we get the user regardless of current page
      // Use user_type to ensure we get the correct user (AD vs local can have same ID)
      // Check if it's a local user
      const user = hostPermissionsDialogType === 'user' 
        ? allUsers.find(u => 
            u.id === hostPermissionsDialogTargetId && 
            (hostPermissionsDialogUserType ? u.user_type === hostPermissionsDialogUserType : true)
          )
        : null;
      const endpoint =
        hostPermissionsDialogType === 'user'
          ? user?.user_type === 'local'
            ? `/iam/local-users/${hostPermissionsDialogTargetId}/host-permissions`
            : `/iam/users/${hostPermissionsDialogTargetId}/host-permissions`
          : hostPermissionsDialogGroupSource === 'local'
            ? `/iam/local-groups/${hostPermissionsDialogTargetId}/host-permissions`
            : `/iam/groups/${hostPermissionsDialogTargetId}/host-permissions`;
      await api.put(endpoint, {
        console_permission: hostPermissions.console,
        power_permission: hostPermissions.power,
        iso_permission: hostPermissions.iso,
        snapshot_permission: hostPermissions.snapshot,
      });
      showSnackbar(
        hostPermissionsDialogType === 'user'
          ? t('iam.hostPermissionsUserUpdated')
          : t('iam.hostPermissionsGroupUpdated'),
        'success'
      );
      setHostPermissionsDialogOpen(false);
      setHostPermissionsDialogType(null);
      setHostPermissionsDialogTargetId(null);
      setHostPermissionsDialogUserType(null);
      setHostPermissionsDialogGroupSource(null);
    } catch (err: any) {
      const msg = err.response?.data?.detail || t('iam.hostPermissionsUpdateFailed');
      showSnackbar(msg, 'error');
    }
  };

  const handleSyncUsers = async () => {
    try {
      setSyncing(true);
      setError('');
      // sync-all endpoint'ini kullan (önce gruplar, sonra kullanıcılar)
      const response = await api.post('/iam/sync-all');
      showSnackbar(response.data.message || 'Senkronizasyon tamamlandı', 'success');
      setPage(1);
      fetchUsers();
      // Gruplar sekmesindeyse grupları da yenile
      if (currentTab === 1) {
        fetchGroups();
      }
    } catch (err: any) {
      console.error('Sync error:', err);
      const errorMsg = err.response?.data?.detail || err.response?.data?.message || t('iam.syncFailed');
      setError(errorMsg);
      showSnackbar(errorMsg, 'error');
    } finally {
      setSyncing(false);
    }
  };

  const fetchGroups = async () => {
    try {
      const params: any = {
        skip: 0,
        limit: 500,
      };

      if (groupSearchTerm) {
        params.search = groupSearchTerm;
      }

      if (groupSortBy && groupSortBy !== 'group_source') {
        params.sort_by = groupSortBy;
        params.sort_order = groupSortOrder;
      }

      const localReq = api.get('/iam/local-groups', { params });
      let adGroups: any[] = [];
      let localGroups: any[] = [];

      if (config) {
        const settled = await Promise.allSettled([api.get('/iam/groups', { params }), localReq]);
        if (settled[0].status === 'fulfilled') {
          adGroups = settled[0].value?.data?.groups || [];
        } else {
          console.error('AD groups fetch failed:', settled[0].reason);
          showSnackbar(t('iam.adGroupsLoadFailed'), 'warning');
        }
        if (settled[1].status === 'fulfilled') {
          localGroups = settled[1].value?.data?.groups || [];
        } else {
          console.error('Local groups fetch failed:', settled[1].reason);
          throw settled[1].reason;
        }
      } else {
        const res = await localReq;
        localGroups = res?.data?.groups || [];
      }

      const mergedGroups: ADGroup[] = [
        ...adGroups.map((g: any) => ({ ...g, source: 'ad' as const })),
        ...localGroups.map((g: any) => ({
          ...g,
          source: 'local' as const,
          group_role: (g.group_role || 'none') as 'none' | 'admin' | 'customer',
        })),
      ];

      if (groupSortBy) {
        const sortFactor = groupSortOrder === 'desc' ? -1 : 1;
        mergedGroups.sort((a: any, b: any) => {
          let aVal: any = '';
          let bVal: any = '';
          if (groupSortBy === 'group_name') {
            aVal = (a.group_name || '').toLowerCase();
            bVal = (b.group_name || '').toLowerCase();
          } else if (groupSortBy === 'group_role') {
            aVal = (a.group_role || '').toLowerCase();
            bVal = (b.group_role || '').toLowerCase();
          } else if (groupSortBy === 'member_count') {
            aVal = a.member_count || 0;
            bVal = b.member_count || 0;
          } else if (groupSortBy === 'last_sync_at') {
            aVal = a.last_sync_at ? new Date(a.last_sync_at).getTime() : 0;
            bVal = b.last_sync_at ? new Date(b.last_sync_at).getTime() : 0;
          } else if (groupSortBy === 'group_source') {
            aVal = a.source === 'local' ? 1 : 0;
            bVal = b.source === 'local' ? 1 : 0;
          }
          if (aVal < bVal) return -1 * sortFactor;
          if (aVal > bVal) return 1 * sortFactor;
          return 0;
        });
      }

      const startIdx = (groupPage - 1) * itemsPerPage;
      const pagedGroups = mergedGroups.slice(startIdx, startIdx + itemsPerPage);
      setGroups(pagedGroups);
      setTotalGroups(mergedGroups.length);
    } catch (error) {
      console.error('Groups fetch failed:', error);
      showSnackbar(t('iam.groupsLoadFailed'), 'error');
    }
  };

  const handleSyncGroups = async () => {
    try {
      setSyncingGroups(true);
      setError('');
      // sync-all endpoint'ini kullan (önce gruplar, sonra kullanıcılar)
      const response = await api.post('/iam/sync-all');
      showSnackbar(response.data.message || 'Senkronizasyon tamamlandı', 'success');
      setGroupPage(1);
      fetchGroups();
      // Kullanıcılar sekmesindeyse kullanıcıları da yenile
      if (currentTab === 0) {
        fetchUsers();
      }
    } catch (err: any) {
      const errorMsg = err.response?.data?.detail || t('iam.syncFailed');
      setError(errorMsg);
      showSnackbar(errorMsg, 'error');
    } finally {
      setSyncingGroups(false);
    }
  };

  const handleUpdateGroupRole = async (group: ADGroup, newRole: string) => {
    if (group.source === 'local') {
      try {
        await api.put(`/iam/local-groups/${group.id}/role`, { role: newRole });
        showSnackbar(t('iam.groupRoleUpdated', { name: group.group_name }), 'success');
        fetchGroups();
        fetchUsers();
      } catch (err: any) {
        showSnackbar(err.response?.data?.detail || t('iam.groupRoleUpdateFailed'), 'error');
      }
      return;
    }
    try {
      await api.put(`/iam/groups/${group.id}/role`, { role: newRole });
      showSnackbar(t('iam.groupRoleUpdated', { name: group.group_name }), 'success');
      fetchGroups();
      // User listesini de her zaman yenile (grup rolü değişince kullanıcı rolleri de değişmiş olabilir)
      fetchUsers();
    } catch (err: any) {
      showSnackbar(err.response?.data?.detail || t('iam.groupRoleUpdateFailed'), 'error');
    }
  };

  const handleDisconnect = async () => {
    if (!window.confirm(t('iam.disconnectConfirm'))) {
      return;
    }
    try {
      setError('');
      await api.delete('/iam/config');
      showSnackbar(t('iam.disconnected'), 'success');
      setConfig(null);
      // Kullanıcı listesini temizle
      setUsers([]);
      setTotalUsers(0);
      setPage(1);
      // Tüm config'leri çek (inactive olanlar için reconnect seçeneği)
      const configs = await fetchAllConfigs();
      await fetchConfig();
      // Eğer inactive config varsa reconnect dialog'unu göster
      const inactiveConfigs = configs.filter((c: ADConfig) => !c.is_active);
      if (inactiveConfigs.length > 0) {
        setOpenReconnectDialog(true);
      }
    } catch (err: any) {
      const errorMsg = err.response?.data?.detail || t('iam.disconnectFailed');
      setError(errorMsg);
      showSnackbar(errorMsg, 'error');
    }
  };

  const handleDeleteConnection = async () => {
    try {
      // Önce silme önizlemesini al
      const previewResponse = await api.get('/iam/config/delete-all/preview');
      const { users_count, groups_count, config: configInfo } = previewResponse.data;
      
      // Detaylı confirmation dialog
      const confirmMessage = t('iam.deleteConnectionConfirmDetails', {
        domain: configInfo.domain,
        server: configInfo.server,
        port: configInfo.port,
        usersCount: users_count,
        groupsCount: groups_count,
      });
      
      if (!window.confirm(confirmMessage)) {
        return;
      }
      
      setError('');
      const response = await api.delete('/iam/config/delete-all');
      showSnackbar(
        response.data.message || t('iam.connectionDeleted'),
        'success'
      );
      setConfig(null);
      // Kullanıcı listesini temizle
      setUsers([]);
      setTotalUsers(0);
      setPage(1);
      // Groups listesini temizle
      setGroups([]);
      setTotalGroups(0);
      // Tüm config'leri çek
      await fetchAllConfigs();
      await fetchConfig();
    } catch (err: any) {
      const errorMsg = err.response?.data?.detail || t('iam.connectionDeleteFailed');
      setError(errorMsg);
      showSnackbar(errorMsg, 'error');
    }
  };

  const handleReconnect = async (configId: number) => {
    try {
      setError('');
      const response = await api.put(`/iam/config/${configId}/activate`);
      showSnackbar(response.data.message || t('iam.reconnected') || 'AD bağlantısı yeniden kuruldu', 'success');
      setOpenReconnectDialog(false);
      await fetchConfig();
      // Kullanıcı listesini yenile
      fetchUsers();
    } catch (err: any) {
      const errorMsg = err.response?.data?.detail || t('iam.reconnectFailed') || 'Bağlantı kurulamadı';
      setError(errorMsg);
      showSnackbar(errorMsg, 'error');
    }
  };

  const handleDeleteConfig = async (configId: number) => {
    if (!window.confirm(t('iam.deleteConfigConfirm') || 'Bu AD yapılandırmasını silmek istediğinize emin misiniz?')) {
      return;
    }
    try {
      setError('');
      await api.delete(`/iam/config/${configId}`);
      showSnackbar(t('iam.configDeleted') || 'AD yapılandırması silindi', 'success');
      // Config listesini yenile
      const updatedConfigs = await fetchAllConfigs();
      // Eğer dialog açıksa ve silinen config son inactive config ise dialog'u kapat
      const remainingInactiveConfigs = updatedConfigs.filter((c: ADConfig) => !c.is_active);
      if (remainingInactiveConfigs.length === 0) {
        setOpenReconnectDialog(false);
      }
      // Aktif config'i de yenile (eğer varsa)
      await fetchConfig();
    } catch (err: any) {
      const errorMsg = err.response?.data?.detail || t('iam.configDeleteFailed') || 'Yapılandırma silinemedi';
      setError(errorMsg);
      showSnackbar(errorMsg, 'error');
    }
  };

  const handleSort = (column: string) => {
    if (sortBy === column) {
      setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc');
    } else {
      setSortBy(column);
      setSortOrder('asc');
    }
    // Sıralama değiştiğinde ilk sayfaya dön
    setPage(1);
  };

  const handleGroupSort = (column: string) => {
    if (groupSortBy === column) {
      setGroupSortOrder(groupSortOrder === 'asc' ? 'desc' : 'asc');
    } else {
      setGroupSortBy(column);
      setGroupSortOrder('asc');
    }
  };

  const renderUserGroupsCell = useCallback(
    (user: ADUser) => (
      <TableCell align="center">
        {user.groups && user.groups.length > 0 ? (
          <Tooltip
            title={user.groups.length > 3 ? user.groups.map((g) => g.group_name).join(', ') : ''}
            arrow
            placement="top"
          >
            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5, alignItems: 'center', justifyContent: 'center' }}>
              {user.groups.slice(0, 3).map((group) => (
                <Chip
                  key={group.id}
                  label={group.group_name}
                  size="small"
                  variant="outlined"
                  sx={{
                    maxWidth: '100px',
                    '& .MuiChip-label': {
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                    },
                  }}
                />
              ))}
              {user.groups.length > 3 && (
                <Chip
                  label={`+${user.groups.length - 3} ${t('iam.more')}`}
                  size="small"
                  variant="outlined"
                  color="primary"
                  sx={{
                    fontWeight: 500,
                  }}
                />
              )}
            </Box>
          </Tooltip>
        ) : (
          '-'
        )}
      </TableCell>
    ),
    [t],
  );

  // User MFA Management Functions
  const fetchMFAUsers = useCallback(async () => {
    try {
      setLoadingUsers(true);
      const params: any = {};
      
      if (mfaSearchTerm) {
        params.search = mfaSearchTerm;
      }
      
      // Don't send sort params to backend - we'll sort client-side to avoid duplicates
      // Backend sorting would only work for one user type, and we combine AD and local users
      
      const response = await api.get('/mfa/users', { params });
      // Convert role to lowercase for consistency
      let usersWithLowercaseRole = response.data.map((user: any) => ({
        ...user,
        role: (user.role || 'none').toLowerCase(),
        user_type: user.ad_user_id ? 'ad' : 'local', // Add user_type for sorting
      }));
      
      // Apply client-side search filtering (if not already done by backend)
      // Backend does search, but we'll also filter client-side to ensure consistency
      let filteredUsers = usersWithLowercaseRole;
      if (mfaSearchTerm) {
        const searchLower = mfaSearchTerm.toLowerCase();
        filteredUsers = usersWithLowercaseRole.filter((user: any) => {
          return (
            (user.username || '').toLowerCase().includes(searchLower) ||
            (user.display_name || '').toLowerCase().includes(searchLower)
          );
        });
      }
      
      // Apply client-side sorting
      if (mfaSortBy) {
        filteredUsers.sort((a: any, b: any) => {
          let aVal: any = '';
          let bVal: any = '';
          
          if (mfaSortBy === 'username') {
            aVal = (a.username || '').toLowerCase();
            bVal = (b.username || '').toLowerCase();
          } else if (mfaSortBy === 'display_name') {
            aVal = (a.display_name || '').toLowerCase();
            bVal = (b.display_name || '').toLowerCase();
          } else if (mfaSortBy === 'role') {
            aVal = (a.role || 'none').toLowerCase();
            bVal = (b.role || 'none').toLowerCase();
          } else if (mfaSortBy === 'user_type') {
            // Sort by user type: local < ad
            const typeOrder: { [key: string]: number } = { 'local': 0, 'ad': 1 };
            const aType = (a.user_type || 'ad').toLowerCase();
            const bType = (b.user_type || 'ad').toLowerCase();
            aVal = typeOrder[aType] ?? 1;
            bVal = typeOrder[bType] ?? 1;
          } else if (mfaSortBy === 'mfa_setup_complete') {
            aVal = a.mfa_setup_complete ? 1 : 0;
            bVal = b.mfa_setup_complete ? 1 : 0;
          } else if (mfaSortBy === 'last_verified') {
            aVal = a.last_verified || '';
            bVal = b.last_verified || '';
          }
          
          if (mfaSortOrder === 'asc') {
            return aVal > bVal ? 1 : aVal < bVal ? -1 : 0;
          } else {
            return aVal < bVal ? 1 : aVal > bVal ? -1 : 0;
          }
        });
      } else {
        // Default sort by username if no sort specified
        filteredUsers.sort((a: any, b: any) => {
          const aVal = (a.username || '').toLowerCase();
          const bVal = (b.username || '').toLowerCase();
          return aVal > bVal ? 1 : aVal < bVal ? -1 : 0;
        });
      }
      
      // Remove duplicates based on unique identifier (ad_user_id or user_id)
      // Use a Map to ensure uniqueness and preserve order
      const uniqueUsersMap = new Map<string, any>();
      filteredUsers.forEach((user: any) => {
        const userKey = user.ad_user_id ? `ad_${user.ad_user_id}` : `local_${user.user_id}`;
        if (!uniqueUsersMap.has(userKey)) {
          uniqueUsersMap.set(userKey, user);
        }
      });
      const uniqueUsers = Array.from(uniqueUsersMap.values());
      
      setMfaUsers(uniqueUsers);
    } catch (err: any) {
      showSnackbar(err.response?.data?.detail || t('iam.usersLoadFailed'), 'error');
    } finally {
      setLoadingUsers(false);
    }
  }, [mfaSearchTerm, mfaSortBy, mfaSortOrder, t, showSnackbar]);

  const handleResetMFA = async () => {
    if (!resetDialog.user) return;

    try {
      // Determine user type and identifier
      const userIdentifier = resetDialog.user.ad_user_id || resetDialog.user.user_id;
      const userType = resetDialog.user.ad_user_id ? 'ad' : 'local';
      
      await api.delete(`/mfa/reset/${userIdentifier}`, {
        params: { user_type: userType }
      });
      
      setResetDialog({ open: false, user: null });
      await fetchMFAUsers();
      
      showSnackbar(t('iam.mfaResetSuccess') || 'MFA reset successful', 'success');
    } catch (err: any) {
      let errorMessage = 'Reset failed';
      
      if (err.response?.data) {
        const errorData = err.response.data;
        
        // Handle FastAPI validation errors (array format)
        if (Array.isArray(errorData.detail)) {
          errorMessage = errorData.detail.map((e: any) => e.msg || e.message || JSON.stringify(e)).join(', ');
        } 
        // Handle single error message
        else if (typeof errorData.detail === 'string') {
          errorMessage = errorData.detail;
        }
        // Handle error object
        else if (errorData.message) {
          errorMessage = errorData.message;
        }
      } else if (err.message) {
        errorMessage = err.message;
      }
      
      showSnackbar(errorMessage, 'error');
    }
  };

  const handleMfaSort = (column: string) => {
    if (mfaSortBy === column) {
      setMfaSortOrder(mfaSortOrder === 'asc' ? 'desc' : 'asc');
    } else {
      setMfaSortBy(column);
      setMfaSortOrder('asc');
    }
    // Don't call fetchMFAUsers here - it will be called automatically by useEffect
    // when mfaSortBy or mfaSortOrder changes
  };

  // useEffect must be after all function definitions (fetchUsers, fetchGroups, fetchMFAUsers)
  // Separate effect for data fetching (search/sort/config changes)
  // Note: fetchUsers, fetchGroups, fetchMFAUsers are not in dependency array to avoid infinite loops
  // They are useCallback hooks that depend on the actual dependencies (config, searchTerm, etc.)
  useEffect(() => {
    if (currentTab === 0) {
      fetchUsers();
    } else if (currentTab === 1) {
      fetchGroups();
    } else if (currentTab === 2) {
      fetchMFAUsers();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchTerm, config, currentTab, groupPage, groupSearchTerm, sortBy, sortOrder, groupSortBy, groupSortOrder, mfaSearchTerm, mfaSortBy, mfaSortOrder]);

  // Separate effect for pagination (page changes or allUsers updates)
  // This ensures allUsers state remains stable for authorization operations
  useEffect(() => {
    if (currentTab === 0 && allUsers.length > 0) {
      const startIndex = (page - 1) * itemsPerPage;
      const endIndex = startIndex + itemsPerPage;
      const paginatedUsers = allUsers.slice(startIndex, endIndex);
      setUsers(paginatedUsers);
    } else if (currentTab === 0 && allUsers.length === 0) {
      // Clear users if allUsers is empty
      setUsers([]);
    }
  }, [page, currentTab, allUsers, itemsPerPage]);

  const handleViewMembers = async (groupId: number, groupName: string, source: 'ad' | 'local' = 'ad') => {
    try {
      setLoadingMembers(true);
      setSelectedGroupName(groupName);
      const path =
        source === 'local'
          ? `/iam/local-groups/${groupId}/members`
          : `/iam/groups/${groupId}/members`;
      const response = await api.get(path);
      setSelectedGroupMembers(response.data);
      setOpenMemberDialog(true);
    } catch (err: any) {
      showSnackbar(err.response?.data?.detail || t('iam.memberListLoadFailed'), 'error');
    } finally {
      setLoadingMembers(false);
    }
  };

  const handleUpdateRole = async (user: ADUser, newRole: string) => {
    try {
      // Check if it's a local user
      if (user.user_type === 'local') {
        await api.put(`/iam/local-users/${user.id}`, { role: newRole });
      } else {
      await api.put(`/iam/users/${user.id}/role`, { role: newRole });
      }
      showSnackbar(t('iam.userRoleUpdated', { name: user.username }), 'success');
      fetchUsers();
    } catch (err: any) {
      showSnackbar(err.response?.data?.detail || t('iam.roleUpdateFailed'), 'error');
    }
  };

  const handleOpenHostTargetDialogForUser = (user: ADUser | number) => {
    handleCloseContextMenu();
    // Diğer dialog'ları kapat
    setHostPermissionsDialogOpen(false);
    setUserPermissionsViewDialogOpen(false);
    setHostTargetDialogType('user');
    setHostTargetDialogGroupSource(null);

    // Accept either user object or user ID - always resolve to ID for consistency
    const userId = typeof user === 'number' ? user : user.id;
    const userType = typeof user === 'object' ? user.user_type : null;
    const userInfo = typeof user === 'object' ? `${user.username} (id: ${user.id}, type: ${user.user_type})` : `id: ${userId}`;
    console.log(`[handleOpenHostTargetDialogForUser] Opening dialog for user: ${userInfo}, allUsers length: ${allUsers.length}`);
    
    setHostTargetDialogTargetId(userId);
    setHostTargetDialogUserType(userType || null);
    
    // Always get fresh user data from allUsers to ensure we have the latest host_targets
    // This is critical when pagination changes - we need the user from allUsers, not from the current page
    // Use user_type to ensure we get the correct user (AD vs local can have same ID)
    const freshUser = allUsers.find(u => 
      u.id === userId && 
      (userType ? u.user_type === userType : true)
    );
    if (freshUser) {
      console.log(
        `[handleOpenHostTargetDialogForUser] Found user in allUsers: ${freshUser.username} (id: ${freshUser.id}, type: ${freshUser.user_type}), initial:`,
        initialSelectedHostTargetsForUserDialog(freshUser),
      );
      setSelectedHostTargets(initialSelectedHostTargetsForUserDialog(freshUser));
    } else {
      console.warn(`[handleOpenHostTargetDialogForUser] User with id ${userId} (type: ${userType}) not found in allUsers. allUsers:`, allUsers.map(u => `${u.username} (id: ${u.id}, type: ${u.user_type})`));
      // Fallback to passed user if not found in allUsers (shouldn't happen, but safety check)
      if (typeof user === 'object') {
        setSelectedHostTargets(initialSelectedHostTargetsForUserDialog(user));
      } else {
        setSelectedHostTargets([]);
      }
    }
    
    // Host target'ları her zaman çek (AD config olsun ya da olmasın)
    if (availableHostTargets.length === 0) {
      fetchHostTargets();
    }
    
    setHostTargetDialogOpen(true);
  };

  const handleOpenHostTargetDialogForGroup = (group: ADGroup) => {
    handleCloseContextMenu();
    setHostPermissionsDialogOpen(false);
    setUserPermissionsViewDialogOpen(false);
    setHostTargetDialogType('group');
    setHostTargetDialogTargetId(group.id);
    setHostTargetDialogGroupSource(group.source === 'local' ? 'local' : 'ad');
    setSelectedHostTargets(group.host_targets || []);
    if (availableHostTargets.length === 0) {
      fetchHostTargets();
    }
    setHostTargetDialogOpen(true);
  };

  const openGroupHostPermissionsFromRow = async (group: ADGroup) => {
    handleCloseContextMenu();
    setHostTargetDialogOpen(false);
    setUserPermissionsViewDialogOpen(false);
    const endpoint =
      group.source === 'local'
        ? `/iam/local-groups/${group.id}/host-permissions`
        : `/iam/groups/${group.id}/host-permissions`;
    try {
      const response = await api.get(endpoint);
      if (response.data) {
        setHostPermissions({
          console: response.data.console_permission ?? true,
          power: response.data.power_permission ?? false,
          iso: response.data.iso_permission ?? false,
          snapshot: response.data.snapshot_permission ?? false,
        });
      } else {
        setHostPermissions({
          console: true,
          power: false,
          iso: false,
          snapshot: false,
        });
      }
    } catch {
      setHostPermissions({
        console: true,
        power: false,
        iso: false,
        snapshot: false,
      });
    }
    setHostPermissionsDialogType('group');
    setHostPermissionsDialogTargetId(group.id);
    setHostPermissionsDialogUserType(null);
    setHostPermissionsDialogGroupSource(group.source === 'local' ? 'local' : 'ad');
    setHostPermissionsDialogOpen(true);
  };

  const handleContextHostAuthorizeFunction = async () => {
    if (!contextMenuTarget) return;

    const target = contextMenuTarget;
    if (target.type === 'group') {
      const g = groups.find(
        (gr) => gr.id === target.id && (target.groupSource ? gr.source === target.groupSource : true),
      );
      if (g && (g.host_targets?.length ?? 0) > 0) {
        await openGroupHostPermissionsFromRow(g);
      }
      return;
    }

    handleCloseContextMenu();
    setHostTargetDialogOpen(false);
    setUserPermissionsViewDialogOpen(false);

    try {
      const user = allUsers.find(
        (u) => u.id === target.id && (target.user_type ? u.user_type === target.user_type : true),
      );
      if (!user) {
        console.error(
          `[handleContextHostAuthorizeFunction] User with id ${target.id} (type: ${target.user_type}) not found in allUsers.`,
        );
      }
      const endpoint =
        user?.user_type === 'local'
          ? `/iam/local-users/${target.id}/host-permissions`
          : `/iam/users/${target.id}/host-permissions`;
      const response = await api.get(endpoint);
      if (response.data) {
        setHostPermissions({
          console: response.data.console_permission ?? true,
          power: response.data.power_permission ?? false,
          iso: response.data.iso_permission ?? false,
          snapshot: response.data.snapshot_permission ?? false,
        });
      } else {
        setHostPermissions({
          console: true,
          power: false,
          iso: false,
          snapshot: false,
        });
      }
    } catch {
      setHostPermissions({
        console: true,
        power: false,
        iso: false,
        snapshot: false,
      });
    }

    setHostPermissionsDialogType('user');
    setHostPermissionsDialogTargetId(target.id);
    setHostPermissionsDialogUserType(target.user_type || null);
    setHostPermissionsDialogGroupSource(null);
    setHostPermissionsDialogOpen(true);
  };

  /** Sağ tık menüsünde host function: kullanıcıda veya grupta en az bir host target yoksa kapalı */
  const isContextAuthorizeHostFunctionDisabled = (): boolean => {
    if (!contextMenuTarget) return true;
    if (contextMenuTarget.type === 'user') {
      const u = allUsers.find(
        (x) =>
          x.id === contextMenuTarget.id &&
          (contextMenuTarget.user_type ? x.user_type === contextMenuTarget.user_type : true),
      );
      return !u || !userHasHostTargetsForIamContext(u);
    }
    if (contextMenuTarget.type === 'group') {
      const g = groups.find(
        (gr) =>
          gr.id === contextMenuTarget.id &&
          (contextMenuTarget.groupSource ? gr.source === contextMenuTarget.groupSource : true),
      );
      return !((g?.host_targets?.length ?? 0) > 0);
    }
    return true;
  };

  const handleSaveHostTargets = async () => {
    if (!hostTargetDialogType || hostTargetDialogTargetId == null) return;
    try {
      if (hostTargetDialogType === 'user') {
        // Always get fresh user data from allUsers to ensure we have the correct user
        // This is critical when pagination changes - we need the user from allUsers, not from the current page
        // Use user_type to ensure we get the correct user (AD vs local can have same ID)
        const user = allUsers.find(u => 
          u.id === hostTargetDialogTargetId && 
          (hostTargetDialogUserType ? u.user_type === hostTargetDialogUserType : true)
        );
        if (!user) {
          console.error(`[handleSaveHostTargets] User with id ${hostTargetDialogTargetId} (type: ${hostTargetDialogUserType}) not found in allUsers. allUsers length: ${allUsers.length}, available users:`, allUsers.map(u => `${u.username} (id: ${u.id}, type: ${u.user_type})`));
          showSnackbar(t('iam.userNotFound') || 'User not found', 'error');
          return;
        }
        console.log(`[handleSaveHostTargets] Saving host targets for user: ${user.username} (id: ${user.id}, type: ${user.user_type}), targets:`, selectedHostTargets);
        const endpoint = user.user_type === 'local'
          ? `/iam/local-users/${hostTargetDialogTargetId}/host-targets`
          : `/iam/users/${hostTargetDialogTargetId}/host-targets`;
        await api.put(endpoint, {
          targets: selectedHostTargets,
        });
        showSnackbar(t('iam.hostTargetUserUpdated'), 'success');
        fetchUsers();
      } else {
        const gEndpoint =
          hostTargetDialogGroupSource === 'local'
            ? `/iam/local-groups/${hostTargetDialogTargetId}/host-targets`
            : `/iam/groups/${hostTargetDialogTargetId}/host-targets`;
        await api.put(gEndpoint, {
          targets: selectedHostTargets,
        });
        showSnackbar(t('iam.hostTargetGroupUpdated'), 'success');
        fetchGroups();
      }
      setHostTargetDialogOpen(false);
      setHostTargetDialogType(null);
      setHostTargetDialogTargetId(null);
      setHostTargetDialogUserType(null);
      setHostTargetDialogGroupSource(null);
      setSelectedHostTargets([]);
    } catch (err: any) {
      const msg = err.response?.data?.detail || t('iam.hostTargetUpdateFailed');
      showSnackbar(msg, 'error');
    }
  };

  const handleRemoveUserHostTarget = async (user: ADUser, targetName: string) => {
    const direct = user.host_targets || [];
    const effective = user.effective_host_targets || [];
    const isInheritedOnlyLocal =
      user.user_type === 'local' &&
      !direct.includes(targetName) &&
      effective.includes(targetName);

    if (
      user.user_type !== 'local' &&
      !direct.includes(targetName)
    ) {
      showSnackbar(
        'Bu hedef doğrudan kullanıcıya atanmıyor (yalnızca gruptan). Kaldırmak için grup host atamasını düzenleyin.',
        'warning',
      );
      return;
    }

    if (!window.confirm(t('iam.removeUserHostTargetConfirm', { user: user.username, target: targetName }))) {
      return;
    }
    try {
      if (user.user_type === 'local') {
        if (direct.includes(targetName)) {
          const updatedTargets = direct.filter((t) => t !== targetName);
          await api.put(`/iam/local-users/${user.id}/host-targets`, { targets: updatedTargets });
        } else if (isInheritedOnlyLocal) {
          await api.post(`/iam/local-users/${user.id}/host-target-exclusions`, {
            target_name: targetName,
          });
        } else {
          showSnackbar(
            'Bu hedef kullanıcı için geçerli değil; kaldırılamaz.',
            'warning',
          );
          return;
        }
      } else {
        await api.delete(`/iam/users/${user.id}/host-targets/${encodeURIComponent(targetName)}`);
      }
      showSnackbar(t('iam.hostTargetRemovedFromUser'), 'success');
      fetchUsers();
    } catch (err: any) {
      const msg = err.response?.data?.detail || t('iam.hostTargetRemoveFromUserFailed');
      showSnackbar(msg, 'error');
    }
  };

  const handleRemoveGroupHostTarget = async (group: ADGroup, targetName: string) => {
    if (!window.confirm(t('iam.removeGroupHostTargetConfirm', { group: group.group_name, target: targetName }))) {
      return;
    }
    try {
      const delUrl =
        group.source === 'local'
          ? `/iam/local-groups/${group.id}/host-targets/${encodeURIComponent(targetName)}`
          : `/iam/groups/${group.id}/host-targets/${encodeURIComponent(targetName)}`;
      await api.delete(delUrl);
      showSnackbar(t('iam.hostTargetRemovedFromGroup'), 'success');
      fetchGroups();
    } catch (err: any) {
      const msg = err.response?.data?.detail || t('iam.hostTargetRemoveFromGroupFailed');
      showSnackbar(msg, 'error');
    }
  };


  const getRoleColor = (role: string) => {
    // Handle both lowercase and uppercase role values
    const roleLower = role?.toLowerCase() || 'none';
    switch (roleLower) {
      case 'admin':
        return 'error';
      case 'customer':
        return 'primary';
      default:
        return 'default';
    }
  };

  const getRoleLabel = (role: string) => {
    // Handle both lowercase and uppercase role values
    const roleLower = role?.toLowerCase() || 'none';
    switch (roleLower) {
      case 'admin':
        return 'Admin';
      case 'customer':
        return 'Customer';
      default:
        return 'None';
    }
  };

  const totalPages = Math.ceil(totalUsers / itemsPerPage);

  const handlePageInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setPageInput(e.target.value);
  };

  const handlePageInputKeyPress = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') {
      const pageNum = parseInt(pageInput);
      if (pageNum >= 1 && pageNum <= totalPages) {
        setPage(pageNum);
      } else {
        setPageInput(page.toString());
      }
    }
  };

  const handlePageInputBlur = () => {
    const pageNum = parseInt(pageInput);
    if (pageNum >= 1 && pageNum <= totalPages) {
      setPage(pageNum);
    } else {
      setPageInput(page.toString());
    }
  };

  return (
    <Box>
      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 3 }}>
        <Typography variant="h4">{t('iam.title')}</Typography>
        <Box sx={{ display: 'flex', gap: 2 }}>
      {config && (
        <>
              <Button
                variant="outlined"
                startIcon={testing ? <CircularProgress size={20} /> : <TestIcon />}
                onClick={handleTestConnection}
                disabled={testing}
              >
                {t('iam.testConnection')}
              </Button>
              <Button
                variant="contained"
                startIcon={(syncing || syncingGroups) ? <CircularProgress size={20} /> : <SyncIcon />}
                onClick={currentTab === 0 ? handleSyncUsers : handleSyncGroups}
                disabled={syncing || syncingGroups}
              >
                {currentTab === 0 ? t('iam.syncUsersAndGroups') : t('iam.syncGroupsAndUsers')}
              </Button>
            </>
          )}
          <Button
            variant="contained"
            startIcon={<AddIcon />}
            onClick={() => {
              setOpenConfigDialog(true);
              setError('');
            }}
          >
            {config ? t('iam.editConfig') : t('iam.addConfig')}
          </Button>
        </Box>
      </Box>

      {config && (
        <Box sx={{ mb: 3, display: 'flex', alignItems: 'center', gap: 2 }}>
          <Alert 
            severity="info" 
            sx={{
              flex: 1,
              display: 'flex',
              alignItems: 'center',
              '& .MuiAlert-message': { width: '100%' },
            }}
          >
            <Box
              sx={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 2,
                flexWrap: 'wrap',
                width: '100%',
              }}
            >
              <Box sx={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', minWidth: 0 }}>
                {t('iam.activeConfig', { domain: config.domain, server: config.server, port: config.port })}
                {certStatus?.ad && config.use_ssl && (
                  <Typography component="span" sx={{ ml: 1, fontWeight: 600, color: 'success.main' }}>
                    - {t('iam.usedSSL')}
                  </Typography>
                )}
              </Box>
              <Typography
                component="span"
                variant="body2"
                color="text.secondary"
                sx={{ whiteSpace: 'nowrap', flexShrink: 0, fontWeight: 500 }}
              >
                {t('iam.lastSync')}:{' '}
                {adUsersLatestLastSync
                  ? adUsersLatestLastSync.toLocaleString(language === 'en' ? 'en-US' : 'tr-TR')
                  : '—'}
              </Typography>
            </Box>
          </Alert>
          {isDeveloper(user) && (
            <>
              <Button
                color="warning"
                variant="outlined"
                size="small"
                startIcon={<DisconnectIcon />}
                onClick={handleDisconnect}
              >
                {t('iam.disconnect')}
              </Button>
              <Button
                color="error"
                variant="contained"
                size="small"
                startIcon={<DeleteIcon />}
                onClick={handleDeleteConnection}
              >
                {t('iam.deleteConnection')}
              </Button>
            </>
          )}
        </Box>
      )}

      {error && (
        <Alert severity="error" sx={{ mb: 3 }} onClose={() => setError('')}>
          {error}
        </Alert>
      )}

      {!config && allConfigs.some(c => !c.is_active) && (
        <Alert 
          severity="warning" 
          sx={{ mb: 3, display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}
          action={
            <Button
              color="primary"
              size="small"
              startIcon={<SyncIcon />}
              onClick={() => setOpenReconnectDialog(true)}
              sx={{ ml: 2 }}
            >
              {t('iam.reconnect') || 'Reconnect'}
            </Button>
          }
        >
          {t('iam.inactiveConfigAvailable') || 'Inactive AD configuration available. You can reconnect to an existing configuration.'}
        </Alert>
      )}

      <Box sx={{ borderBottom: 1, borderColor: 'divider', mb: 3 }}>
        <Tabs value={currentTab} onChange={(e, newValue) => setCurrentTab(newValue)}>
          <Tab label="Users" />
          <Tab label="Groups" />
          <Tab label="User MFA Management" />
        </Tabs>
      </Box>

      {currentTab === 0 && (
        <>
          <Box sx={{ mb: 2, display: 'flex', gap: 2, alignItems: 'center' }}>
            <TextField
              fullWidth
              placeholder={t('iam.searchUsers')}
              value={searchTerm}
              onChange={(e) => { setSearchTerm(e.target.value); setPage(1); }}
              InputProps={{
                startAdornment: (
                  <InputAdornment position="start">
                    <SearchIcon />
                  </InputAdornment>
                ),
              }}
              sx={{ flex: 1 }}
            />
            <Button
              variant="contained"
              startIcon={<AddIcon />}
              onClick={() => {
                addUserGroupFieldTouchedRef.current = false;
                setOpenAddUserDialog(true);
                setAddUserError('');
                setAddUserFormData({
                  username: '',
                  password: '',
                  password_again: '',
                  role: 'none',  // Default is 'none'
                  email: '',
                  is_unlimited_access: false,
                  access_expires_at: '',
                  group_names: '',
                });
              }}
              size="small"
            >
              {t('iam.addUser') || 'Add User'}
            </Button>
          </Box>

      <TableContainer
        component={Paper}
        sx={{
          width: '100%',
          maxWidth: '100%',
          overflowX: 'auto',
          display: 'block',
          WebkitOverflowScrolling: 'touch',
          '& .MuiTable-root': {
            width: '100%',
            minWidth: 'min-content',
            tableLayout: 'auto',
          },
        }}
      >
        <Table
          size="small"
          sx={{
            width: '100%',
            tableLayout: 'auto',
            '& .MuiTableCell-root': {
              py: 0.5,
              px: 0.75,
              verticalAlign: 'middle',
            },
          }}
        >
          <colgroup>
            <col style={{ width: usersTableColPct.username }} />
            <col style={{ width: usersTableColPct.groups }} />
            <col style={{ width: usersTableColPct.email }} />
            <col style={{ width: usersTableColPct.user_role }} />
            <col style={{ width: usersTableColPct.user_type }} />
            <col style={{ width: usersTableColPct.account_status }} />
            <col style={{ width: usersTableColPct.host_target }} />
            <col style={{ minWidth: usersTableActionsColMinPx, width: 'auto' }} />
          </colgroup>
          <TableHead>
            <TableRow sx={{ backgroundColor: 'primary.main' }}>
              <TableCell
                sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}
                onClick={() => handleSort('username')}
              >
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, color: 'primary.contrastText' }}>
                  {t('iam.username')}
                  {sortBy === 'username' && (
                    sortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                  )}
                </Box>
              </TableCell>
              <TableCell
                align="center"
                sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}
                onClick={() => handleSort('groups')}
              >
                <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 1, color: 'primary.contrastText' }}>
                  {t('iam.groupsColumn')}
                  {sortBy === 'groups' && (
                    sortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                  )}
                </Box>
              </TableCell>
              <TableCell 
                sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}
                onClick={() => handleSort('email')}
              >
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, color: 'primary.contrastText' }}>
                  {t('iam.email')}
                  {sortBy === 'email' && (
                    sortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                  )}
                </Box>
              </TableCell>
              <TableCell
                align="left"
                sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600, width: 76 }}
                onClick={() => handleSort('user_role')}
              >
                <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'flex-start', gap: 1, color: 'primary.contrastText' }}>
                  {t('iam.role')}
                  {sortBy === 'user_role' && (
                    sortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                  )}
                </Box>
              </TableCell>
              <TableCell 
                align="center"
                sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}
                onClick={() => handleSort('user_type')}
              >
                <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 1, color: 'primary.contrastText' }}>
                  {t('iam.userType') || 'User Type'}
                  {sortBy === 'user_type' && (
                    sortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                  )}
                </Box>
              </TableCell>
              <TableCell align="center" sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>
                {t('iam.accountStatus')}
              </TableCell>
              <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>{t('iam.hostTarget')}</TableCell>
              <TableCell align="left" sx={{ ...usersTableStickyActionsHeaderSx, color: 'primary.contrastText', fontWeight: 600 }}>
                {t('iam.actions')}
              </TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {users.length === 0 ? (
              <TableRow>
                <TableCell colSpan={8} align="center">
                  {config
                    ? searchTerm
                      ? t('iam.noSearchResults')
                      : t('iam.noUsersSynced')
                    : t('iam.noConfig')}
                </TableCell>
              </TableRow>
                ) : (
              users.map((user) => {
                const isCustomer = (user.user_role || 'none').toLowerCase() === 'customer';
                const isLocalUser = user.user_type === 'local';
                
                // Show context menu for customer users (both AD and local)
                // Show direct edit/delete buttons for local non-customer users
                if (isCustomer || (isLocalUser && !isCustomer)) {
                  return (
                    <ContextMenuRootAny
                      key={`${user.user_type || 'ad'}_${user.id}`}
                      open={
                        contextMenuOpen &&
                        contextMenuTarget?.type === 'user' &&
                        contextMenuTarget?.id === user.id &&
                        contextMenuTarget?.user_type === user.user_type
                      }
                      onOpenChange={(open: boolean) => {
                        if (open) {
                          setContextMenuTarget({ type: 'user', id: user.id, user_type: user.user_type });
                          setContextMenuOpen(true);
                        } else {
                          handleCloseContextMenu();
                        }
                      }}
                    >
                      <ContextMenu.Trigger asChild>
                        <TableRow
                          hover
                          onTouchStart={(e) => handleTouchStart(e, { type: 'user', id: user.id, user_type: user.user_type })}
                          onTouchMove={handleTouchMove}
                          onTouchEnd={handleTouchEnd}
                          onTouchCancel={handleTouchCancel}
                          sx={{ cursor: 'context-menu' }}
                    >
                              <TableCell sx={{ maxWidth: 130, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                                <Typography variant="body2" noWrap component="span" title={user.username}>
                                  {user.username}
                                </Typography>
                              </TableCell>
                              {renderUserGroupsCell(user)}
                              <TableCell sx={{ maxWidth: 140, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                                {user.email || '-'}
                              </TableCell>
                              <TableCell align="left" sx={{ width: 76 }}>
                                <Chip
                                  label={getRoleLabel(user.user_role)}
                                  color={getRoleColor(user.user_role) as any}
                                  size="small"
                                  sx={{
                                    ...usersTableRoleTypeChipSx,
                                    width: 'fit-content',
                                    ...(isDarkMode && {
                                      backgroundColor: (user.user_role || 'none').toLowerCase() === 'admin' ? '#d32f2f' : (user.user_role || 'none').toLowerCase() === 'customer' ? '#1976d2' : '#616161',
                                      color: '#ffffff',
                                      fontWeight: 600,
                                    }),
                                  }}
                                />
                              </TableCell>
                              <TableCell align="center">
                                <Chip
                                  label={user.user_type === 'local' ? 'Local' : user.user_type === 'root' ? 'Root' : 'AD'}
                                  size="small"
                                  color={user.user_type === 'local' ? 'success' : user.user_type === 'root' ? 'error' : 'primary'}
                                  sx={{
                                    ...usersTableRoleTypeChipSx,
                                    justifyContent: 'center',
                                    ...(isDarkMode && {
                                      backgroundColor: user.user_type === 'local' ? '#2e7d32' : user.user_type === 'root' ? '#d32f2f' : '#1976d2',
                                      color: '#ffffff',
                                      fontWeight: 600,
                                    }),
                                  }}
                                />
                              </TableCell>
                              <TableCell align="left" sx={{ whiteSpace: 'normal', maxWidth: 200, fontSize: '0.8125rem', lineHeight: 1.35 }}>
                                {formatLocalAccountStatus(user)}
                              </TableCell>
                              <TableCell align="center">
                                {user.user_role === 'admin' ? (
                                  <Typography variant="body2" sx={{ fontWeight: 600 }}>ALL</Typography>
                                ) : (
                                  <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5, justifyContent: 'center' }}>
                                    {userHostTargetsForAdminDisplay(user).length > 0 ? (
                                      userHostTargetsForAdminDisplay(user).map((ht) => (
                                        <Chip
                                          key={ht}
                                          label={ht}
                                          size="small"
                                          onDelete={userHostTargetChipOnDeleteForRow(
                                            user,
                                            ht,
                                            handleRemoveUserHostTarget,
                                          )}
                                          sx={{
                                            mr: 0.5,
                                            mb: 0.5,
                                            ...(isDarkMode && {
                                              backgroundColor: '#424242',
                                              color: '#ffffff',
                                              borderColor: '#757575',
                                              '& .MuiChip-deleteIcon': {
                                                color: '#ffffff',
                                                '&:hover': {
                                                  color: '#ff5252',
                                                },
                                              },
                                            }),
                                          }}
                                        />
                                      ))
                                    ) : (
                                      <Typography variant="body2" color="text.secondary">-</Typography>
                                    )}
                                  </Box>
                                )}
                              </TableCell>
                              <TableCell
                                align="left"
                                sx={{
                                  ...usersTableStickyActionsBodySx,
                                  py: 0.75,
                                }}
                              >
                                <Box
                                  sx={{
                                    display: 'flex',
                                    alignItems: 'center',
                                    justifyContent: 'flex-start',
                                    gap: 0.5,
                                    flexWrap: 'nowrap',
                                    whiteSpace: 'nowrap',
                                    width: 'max-content',
                                    minWidth: usersTableActionsColMinPx - 24,
                                  }}
                                >
                                  <FormControl
                                    size="small"
                                    sx={{
                                      flex: '0 0 auto',
                                      minWidth: 122,
                                      '& .MuiSelect-select': { py: 0.65 },
                                    }}
                                  >
                                    <Select
                                      value={
                                        user.user_type === 'local'
                                          ? (user.user_role || 'none').toLowerCase()
                                          : user.user_role
                                      }
                                      onChange={(e) => handleUpdateRole(user, e.target.value)}
                                    >
                                      <MenuItem value="none">{t('iam.roleNone')}</MenuItem>
                                      <MenuItem value="admin">{t('iam.roleAdmin')}</MenuItem>
                                      <MenuItem value="customer">{t('iam.roleCustomer')}</MenuItem>
                                    </Select>
                                  </FormControl>
                                  <IconButton
                                    size="small"
                                    sx={{ flexShrink: 0 }}
                                    onClick={() => handleViewUserPermissions(user)}
                                    color="primary"
                                    title={t('iam.viewUserPermissions')}
                                  >
                                    <VisibilityIcon />
                                  </IconButton>
                                  {user.user_type === 'local' && (
                                    <>
                                      <IconButton
                                        size="small"
                                        sx={{ flexShrink: 0 }}
                                        onClick={() => {
                                          setEditingUser(user);
                                          setEditUserFormData({
                                            username: user.username,
                                            email: user.email || '',
                                            role: user.user_role || 'none',
                                            is_active: user.is_active,
                                            is_unlimited_access: user.is_unlimited_access ?? false,
                                            access_expires_at: user.access_expires_at
                                              ? new Date(user.access_expires_at).toISOString().slice(0, 16)
                                              : '',
                                            group_names: (user.groups || []).map((g) => g.group_name).join(', '),
                                          });
                                          setOpenEditUserDialog(true);
                                        }}
                                        color="info"
                                        title={t('common.edit') || 'Edit'}
                                      >
                                        <EditIcon />
                                      </IconButton>
                                      <IconButton
                                        size="small"
                                        sx={{ flexShrink: 0 }}
                                        onClick={() => {
                                          setDeletingUser(user);
                                          setOpenDeleteUserDialog(true);
                                        }}
                                        color="error"
                                        title={t('common.delete') || 'Delete'}
                                      >
                                        <DeleteIcon />
                                      </IconButton>
                                    </>
                                  )}
                                </Box>
                              </TableCell>
                            </TableRow>
                      </ContextMenu.Trigger>
                      <ContextMenu.Portal>
                        <StyledContextMenuContent>
                          <StyledContextMenuItem onClick={handleContextHostAuthorize}>
                            <ServerIcon />
                            <Box>
                              <Typography variant="body2" fontWeight={500}>
                                {t('iam.hostAuthorize')}
                              </Typography>
                              <Typography variant="caption" sx={{ opacity: 0.7, display: 'block', mt: 0.25 }}>
                                {t('iam.hostAuthorizeSubtitle')}
                              </Typography>
                            </Box>
                          </StyledContextMenuItem>
                          <StyledContextMenuItem
                            onClick={handleContextHostAuthorizeFunction}
                            disabled={isContextAuthorizeHostFunctionDisabled()}
                          >
                            <SecurityIcon />
                            <Box>
                              <Typography variant="body2" fontWeight={500}>
                                {t('iam.authorizeHostFunction')}
                              </Typography>
                              <Typography variant="caption" sx={{ opacity: 0.7, display: 'block', mt: 0.25 }}>
                                {t('iam.authorizeHostFunctionSubtitle')}
                              </Typography>
                            </Box>
                          </StyledContextMenuItem>
                        </StyledContextMenuContent>
                      </ContextMenu.Portal>
                    </ContextMenuRootAny>
                  );
                } else {
                  return (
                    <TableRow key={`${user.user_type || 'ad'}_${user.id}`} hover sx={{ cursor: 'default' }}>
                      <TableCell sx={{ maxWidth: 130, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        <Typography variant="body2" noWrap component="span" title={user.username}>
                          {user.username}
                        </Typography>
                      </TableCell>
                      {renderUserGroupsCell(user)}
                      <TableCell sx={{ maxWidth: 140, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {user.email || '-'}
                      </TableCell>
                      <TableCell align="left" sx={{ width: 76 }}>
                        <Chip
                          label={getRoleLabel(user.user_role)}
                          color={getRoleColor(user.user_role) as any}
                          size="small"
                          sx={{
                            ...usersTableRoleTypeChipSx,
                            width: 'fit-content',
                            ...(isDarkMode && {
                              backgroundColor: (user.user_role || 'none').toLowerCase() === 'admin' ? '#d32f2f' : (user.user_role || 'none').toLowerCase() === 'customer' ? '#1976d2' : '#616161',
                              color: '#ffffff',
                              fontWeight: 600,
                            }),
                          }}
                        />
                      </TableCell>
                      <TableCell align="center">
                        <Chip
                          label={user.user_type === 'local' ? 'Local' : user.user_type === 'root' ? 'Root' : 'AD'}
                          size="small"
                          color={user.user_type === 'local' ? 'success' : user.user_type === 'root' ? 'error' : 'primary'}
                          sx={{
                            ...usersTableRoleTypeChipSx,
                            justifyContent: 'center',
                            ...(isDarkMode && {
                              backgroundColor: user.user_type === 'local' ? '#2e7d32' : user.user_type === 'root' ? '#d32f2f' : '#1976d2',
                              color: '#ffffff',
                              fontWeight: 600,
                            }),
                          }}
                        />
                      </TableCell>
                      <TableCell align="left" sx={{ whiteSpace: 'normal', maxWidth: 200, fontSize: '0.8125rem', lineHeight: 1.35 }}>
                        {formatLocalAccountStatus(user)}
                      </TableCell>
                      <TableCell align="center">
                        {user.user_role === 'admin' ? (
                          <Typography variant="body2" sx={{ fontWeight: 600 }}>ALL</Typography>
                        ) : (
                          <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5, justifyContent: 'center' }}>
                            {userHostTargetsForAdminDisplay(user).length > 0 ? (
                              userHostTargetsForAdminDisplay(user).map((ht) => (
                                <Chip
                                  key={ht}
                                  label={ht}
                                  size="small"
                                  onDelete={userHostTargetChipOnDeleteForRow(
                                    user,
                                    ht,
                                    handleRemoveUserHostTarget,
                                  )}
                                  sx={{
                                    mr: 0.5,
                                    mb: 0.5,
                                    ...(isDarkMode && {
                                      backgroundColor: '#424242',
                                      color: '#ffffff',
                                      borderColor: '#757575',
                                      '& .MuiChip-deleteIcon': {
                                        color: '#ffffff',
                                        '&:hover': {
                                          color: '#ff5252',
                                        },
                                      },
                                    }),
                                  }}
                                />
                              ))
                            ) : (
                              <Typography variant="body2" color="text.secondary">-</Typography>
                            )}
                          </Box>
                        )}
                      </TableCell>
                      <TableCell
                        align="left"
                        sx={{
                          ...usersTableStickyActionsBodySx,
                          py: 0.75,
                        }}
                      >
                        <Box
                          sx={{
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'flex-start',
                            gap: 0.5,
                            flexWrap: 'nowrap',
                            whiteSpace: 'nowrap',
                            width: 'max-content',
                            minWidth: usersTableActionsColMinPx - 24,
                          }}
                        >
                          <FormControl
                            size="small"
                            sx={{
                              flex: '0 0 auto',
                              minWidth: 122,
                              '& .MuiSelect-select': { py: 0.65 },
                            }}
                          >
                            <Select
                              value={
                                user.user_type === 'local'
                                  ? user.user_role || 'customer'
                                  : user.user_role
                              }
                              onChange={(e) => handleUpdateRole(user, e.target.value)}
                            >
                              {user.user_type === 'local' ? (
                                <>
                                  <MenuItem value="customer">{t('iam.roleCustomer')}</MenuItem>
                                  <MenuItem value="none">{t('iam.roleNone')}</MenuItem>
                                  <MenuItem value="admin">{t('iam.roleAdmin')}</MenuItem>
                                </>
                              ) : (
                                <>
                                  <MenuItem value="none">{t('iam.roleNone')}</MenuItem>
                                  <MenuItem value="admin">{t('iam.roleAdmin')}</MenuItem>
                                  <MenuItem value="customer">{t('iam.roleCustomer')}</MenuItem>
                                </>
                              )}
                            </Select>
                          </FormControl>
                          <IconButton
                            size="small"
                            sx={{ flexShrink: 0 }}
                            onClick={() => handleViewUserPermissions(user)}
                            color="primary"
                            title={t('iam.viewUserPermissions')}
                          >
                            <VisibilityIcon />
                          </IconButton>
                          {user.user_type === 'local' && (
                            <>
                              <IconButton
                                size="small"
                                sx={{ flexShrink: 0 }}
                                onClick={() => {
                                  setEditingUser(user);
                                  setEditUserFormData({
                                    username: user.username,
                                    email: user.email || '',
                                    role: user.user_role || 'none',
                                    is_active: user.is_active,
                                    is_unlimited_access: user.is_unlimited_access ?? false,
                                    access_expires_at: user.access_expires_at
                                      ? new Date(user.access_expires_at).toISOString().slice(0, 16)
                                      : '',
                                    group_names: (user.groups || []).map((g) => g.group_name).join(', '),
                                  });
                                  setOpenEditUserDialog(true);
                                }}
                                color="info"
                                title={t('common.edit') || 'Edit'}
                              >
                                <EditIcon />
                              </IconButton>
                              <IconButton
                                size="small"
                                sx={{ flexShrink: 0 }}
                                onClick={() => {
                                  setDeletingUser(user);
                                  setOpenDeleteUserDialog(true);
                                }}
                                color="error"
                                title={t('common.delete') || 'Delete'}
                              >
                                <DeleteIcon />
                              </IconButton>
                            </>
                          )}
                        </Box>
                      </TableCell>
                    </TableRow>
                  );
                }
              })
            )}
          </TableBody>
        </Table>
      </TableContainer>


      {totalPages > 1 && (
        <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 2, mt: 2 }}>
          <Pagination
            count={totalPages}
            page={page}
            onChange={(_, value) => setPage(value)}
            color="primary"
          />
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <Typography variant="body2">{t('iam.goToPage')}</Typography>
            <PageNumberField
              size="small"
              type="number"
              value={pageInput}
              onChange={handlePageInputChange}
              onKeyPress={handlePageInputKeyPress}
              onBlur={handlePageInputBlur}
              inputProps={{ min: 1, max: totalPages, style: { width: '60px', textAlign: 'center' } }}
            />
            <Typography variant="body2">/ {totalPages}</Typography>
          </Box>
        </Box>
      )}

      <Box sx={{ mt: 2, textAlign: 'center', color: 'text.secondary' }}>
        {t('iam.totalUsers', { total: totalUsers })}
        {searchTerm && t('iam.searchResult')}
      </Box>
        </>
      )}

      {currentTab === 1 && (
        <>
          <Box sx={{ mb: 2 }}>
            <TextField
              fullWidth
              placeholder={t('iam.searchGroups')}
              value={groupSearchTerm}
              onChange={(e) => { setGroupSearchTerm(e.target.value); setGroupPage(1); }}
              InputProps={{
                startAdornment: (
                  <InputAdornment position="start">
                    <SearchIcon />
                  </InputAdornment>
                ),
              }}
            />
          </Box>

          <TableContainer 
            component={Paper}
            sx={{
              overflowX: 'auto',
              '& .MuiTable-root': {
                minWidth: 720,
              }
            }}
          >
            <Table
              size="small"
              sx={{
                tableLayout: 'fixed',
                width: '100%',
                '& .MuiTableCell-root': { verticalAlign: 'middle' },
              }}
            >
              <colgroup>
                <col style={{ width: '18%' }} />
                <col style={{ width: '11%' }} />
                <col style={{ width: '11%' }} />
                <col style={{ width: '9%' }} />
                <col style={{ width: '17%' }} />
                <col style={{ width: '14%' }} />
                <col style={{ width: '12%' }} />
                <col style={{ width: '8%' }} />
              </colgroup>
              <TableHead>
                <TableRow sx={{ backgroundColor: 'primary.main' }}>
                  <TableCell 
                    align="left"
                    sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}
                    onClick={() => handleGroupSort('group_name')}
                  >
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, color: 'primary.contrastText' }}>
                      {t('iam.groupName')}
                      {groupSortBy === 'group_name' && (
                        groupSortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                      )}
                    </Box>
                  </TableCell>
                  <TableCell
                    align="center"
                    sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}
                    onClick={() => handleGroupSort('group_source')}
                  >
                    <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 1, color: 'primary.contrastText' }}>
                      {t('iam.groupType')}
                      {groupSortBy === 'group_source' && (
                        groupSortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                      )}
                    </Box>
                  </TableCell>
                  <TableCell 
                    align="center"
                    sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}
                    onClick={() => handleGroupSort('group_role')}
                  >
                    <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 1, color: 'primary.contrastText' }}>
                      {t('iam.role')}
                      {groupSortBy === 'group_role' && (
                        groupSortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                      )}
                    </Box>
                  </TableCell>
                  <TableCell 
                    align="center"
                    sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}
                    onClick={() => handleGroupSort('member_count')}
                  >
                    <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 1, color: 'primary.contrastText' }}>
                      {t('iam.memberCount')}
                      {groupSortBy === 'member_count' && (
                        groupSortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                      )}
                    </Box>
                  </TableCell>
                  <TableCell 
                    align="center"
                    sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}
                    onClick={() => handleGroupSort('last_sync_at')}
                  >
                    <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 1, color: 'primary.contrastText' }}>
                      {t('iam.lastSync')}
                      {groupSortBy === 'last_sync_at' && (
                        groupSortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                      )}
                    </Box>
                  </TableCell>
                  <TableCell align="center" sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>{t('iam.hostTarget')}</TableCell>
                  <TableCell align="center" sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>{t('iam.actions')}</TableCell>
                  <TableCell align="center" sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>{t('iam.detail')}</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {groups.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={8} align="center">
                      {config
                        ? groupSearchTerm
                          ? t('iam.noSearchResults')
                          : t('iam.noGroupsSynced')
                        : t('iam.noConfig')}
                    </TableCell>
                  </TableRow>
                ) : (
                  groups.map((group) => {
                    const isCustomer = group.group_role === 'customer';
                    const isLocalGroup = group.source === 'local';
                    const memberSource: 'ad' | 'local' = isLocalGroup ? 'local' : 'ad';
                    /** AD: yalnızca customer rolündeki gruplar; Local: grup rolü ayrı olsa da IAM (host) işlemleri için context menü */
                    const showGroupIamContextMenu = isCustomer || isLocalGroup;

                    if (showGroupIamContextMenu) {
                      return (
                        <ContextMenuRootAny
                      key={`${group.source || 'ad'}-${group.id}`}
                          open={
                            contextMenuOpen &&
                            contextMenuTarget?.type === 'group' &&
                            contextMenuTarget?.id === group.id &&
                            (contextMenuTarget?.groupSource ?? 'ad') === (group.source ?? 'ad')
                          }
                          onOpenChange={(open: boolean) => {
                            if (open) {
                              setContextMenuTarget({ type: 'group', id: group.id, groupSource: group.source });
                              setContextMenuOpen(true);
                            } else {
                              handleCloseContextMenu();
                            }
                          }}
                        >
                          <ContextMenu.Trigger asChild>
                            <TableRow
                              hover
                              onTouchStart={(e) =>
                                handleTouchStart(e, { type: 'group', id: group.id, groupSource: group.source })
                              }
                              onTouchMove={handleTouchMove}
                              onTouchEnd={handleTouchEnd}
                              onTouchCancel={handleTouchCancel}
                              sx={{ cursor: 'context-menu' }}
                    >
                        <TableCell align="left" sx={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>
                          {group.group_name}
                        </TableCell>
                        <TableCell align="center">
                          <Chip
                            size="small"
                            label={isLocalGroup ? t('iam.groupTypeLocal') : t('iam.groupTypeAd')}
                            sx={{ justifyContent: 'center' }}
                          />
                        </TableCell>
                        <TableCell align="center">
                          <Chip
                            label={getRoleLabel(group.group_role)}
                            color={getRoleColor(group.group_role) as any}
                            size="small"
                            sx={{
                              justifyContent: 'center',
                              ...(isDarkMode && {
                                backgroundColor: group.group_role === 'admin' ? '#d32f2f' : group.group_role === 'customer' ? '#1976d2' : '#616161',
                                color: '#ffffff',
                                fontWeight: 600,
                              }),
                            }}
                          />
                        </TableCell>
                        <TableCell align="center">{group.member_count}</TableCell>
                        <TableCell align="center">
                          {group.last_sync_at
                            ? new Date(group.last_sync_at).toLocaleString('tr-TR')
                            : '-'}
                        </TableCell>
                        <TableCell align="center">
                          <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5, justifyContent: 'center' }}>
                            {group.host_targets && group.host_targets.length > 0 ? (
                              group.host_targets.map((ht) => (
                                <Chip
                                  key={ht}
                                  label={ht}
                                  size="small"
                                  onDelete={() => handleRemoveGroupHostTarget(group, ht)}
                                  sx={{
                                    mr: 0.5,
                                    mb: 0.5,
                                    ...(isDarkMode && {
                                      backgroundColor: '#424242',
                                      color: '#ffffff',
                                      borderColor: '#757575',
                                      '& .MuiChip-deleteIcon': {
                                        color: '#ffffff',
                                        '&:hover': {
                                          color: '#ff5252',
                                        },
                                      },
                                    }),
                                  }}
                                />
                              ))
                            ) : (
                              <Typography variant="body2" color="text.secondary">-</Typography>
                            )}
                          </Box>
                        </TableCell>
                        <TableCell align="center" onClick={(e) => e.stopPropagation()}>
                          <FormControl size="small" sx={{ minWidth: 100, maxWidth: '100%' }}>
                            <Select
                              value={group.group_role}
                              onChange={(e) => handleUpdateGroupRole(group, e.target.value)}
                            >
                              <MenuItem value="none">{t('iam.roleNone')}</MenuItem>
                              <MenuItem value="admin">{t('iam.roleAdmin')}</MenuItem>
                              <MenuItem value="customer">{t('iam.roleCustomer')}</MenuItem>
                            </Select>
                          </FormControl>
                        </TableCell>
                        <TableCell align="center">
                          <IconButton
                            size="small"
                            onClick={() => handleViewMembers(group.id, group.group_name, memberSource)}
                            color="primary"
                          >
                            <VisibilityIcon />
                          </IconButton>
                        </TableCell>
                      </TableRow>
                          </ContextMenu.Trigger>
                          <ContextMenu.Portal>
                            <StyledContextMenuContent>
                              <StyledContextMenuItem onClick={handleContextHostAuthorize}>
                                <ServerIcon />
                                <Box>
                                  <Typography variant="body2" fontWeight={500}>
                                    {t('iam.hostAuthorize')}
                                  </Typography>
                                  <Typography variant="caption" sx={{ opacity: 0.7, display: 'block', mt: 0.25 }}>
                                    {t('iam.hostAuthorizeSubtitle')}
                                  </Typography>
                                </Box>
                              </StyledContextMenuItem>
                              <StyledContextMenuItem
                                onClick={handleContextHostAuthorizeFunction}
                                disabled={isContextAuthorizeHostFunctionDisabled()}
                              >
                                <SecurityIcon />
                                <Box>
                                  <Typography variant="body2" fontWeight={500}>
                                    {t('iam.authorizeHostFunction')}
                                  </Typography>
                                  <Typography variant="caption" sx={{ opacity: 0.7, display: 'block', mt: 0.25 }}>
                                    {t('iam.authorizeHostFunctionSubtitle')}
                                  </Typography>
                                </Box>
                              </StyledContextMenuItem>
                            </StyledContextMenuContent>
                          </ContextMenu.Portal>
                        </ContextMenuRootAny>
                      );
                    } else {
                      return (
                        <TableRow key={`${group.source || 'ad'}-${group.id}`} hover sx={{ cursor: 'default' }}>
                          <TableCell align="left" sx={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>
                            {group.group_name}
                          </TableCell>
                          <TableCell align="center">
                            <Chip
                              size="small"
                              label={isLocalGroup ? t('iam.groupTypeLocal') : t('iam.groupTypeAd')}
                            />
                          </TableCell>
                          <TableCell align="center">
                            <Chip
                              label={getRoleLabel(group.group_role)}
                              color={getRoleColor(group.group_role) as any}
                              size="small"
                              sx={{
                                justifyContent: 'center',
                                ...(isDarkMode && {
                                  backgroundColor: group.group_role === 'admin' ? '#d32f2f' : group.group_role === 'customer' ? '#1976d2' : '#616161',
                                  color: '#ffffff',
                                  fontWeight: 600,
                                }),
                              }}
                            />
                          </TableCell>
                          <TableCell align="center">{group.member_count}</TableCell>
                          <TableCell align="center">
                            {group.last_sync_at
                              ? new Date(group.last_sync_at).toLocaleString('tr-TR')
                              : '-'}
                          </TableCell>
                          <TableCell align="center">
                          <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5, justifyContent: 'center' }}>
                            {group.host_targets && group.host_targets.length > 0 ? (
                              group.host_targets.map((ht) => (
                                <Chip
                                  key={ht}
                                  label={ht}
                                  size="small"
                                  onDelete={() => handleRemoveGroupHostTarget(group, ht)}
                                  sx={{
                                    mr: 0.5,
                                    mb: 0.5,
                                    ...(isDarkMode && {
                                      backgroundColor: '#424242',
                                      color: '#ffffff',
                                      borderColor: '#757575',
                                      '& .MuiChip-deleteIcon': {
                                        color: '#ffffff',
                                        '&:hover': {
                                          color: '#ff5252',
                                        },
                                      },
                                    }),
                                  }}
                                />
                              ))
                              ) : (
                                <Typography variant="body2" color="text.secondary">-</Typography>
                              )}
                            </Box>
                          </TableCell>
                          <TableCell align="center">
                            <FormControl size="small" sx={{ minWidth: 100, maxWidth: '100%' }}>
                              <Select
                                value={group.group_role}
                                onChange={(e) => handleUpdateGroupRole(group, e.target.value)}
                                disabled={isLocalGroup}
                              >
                                <MenuItem value="none">{t('iam.roleNone')}</MenuItem>
                                <MenuItem value="admin">{t('iam.roleAdmin')}</MenuItem>
                                <MenuItem value="customer">{t('iam.roleCustomer')}</MenuItem>
                              </Select>
                            </FormControl>
                          </TableCell>
                          <TableCell align="center">
                            <IconButton
                              size="small"
                              onClick={() => handleViewMembers(group.id, group.group_name, memberSource)}
                              color="primary"
                            >
                              <VisibilityIcon />
                            </IconButton>
                          </TableCell>
                        </TableRow>
                      );
                    }
                  })
                )}
              </TableBody>
            </Table>
          </TableContainer>

          {Math.ceil(totalGroups / itemsPerPage) > 1 && (
            <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 2, mt: 2 }}>
              <Pagination
                count={Math.ceil(totalGroups / itemsPerPage)}
                page={groupPage}
                onChange={(_, value) => setGroupPage(value)}
                color="primary"
              />
            </Box>
          )}

          <Box sx={{ mt: 2, textAlign: 'center', color: 'text.secondary' }}>
            {t('iam.totalGroups', { total: totalGroups })}
            {groupSearchTerm && t('iam.searchResult')}
          </Box>
        </>
      )}

      {currentTab === 2 && (
        <>
          <Box sx={{ mb: 2 }}>
            <TextField
              fullWidth
              placeholder={t('iam.searchMfaUsers') || 'Username or Display Name...'}
              value={mfaSearchTerm}
              onChange={(e) => { setMfaSearchTerm(e.target.value); }}
              InputProps={{
                startAdornment: (
                  <InputAdornment position="start">
                    <SearchIcon />
                  </InputAdornment>
                ),
              }}
            />
          </Box>

          <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
            <Typography variant="h6">
              {t('iam.userMfaStatus') || 'User MFA Status'}
            </Typography>
            <Button
              startIcon={loadingUsers ? <CircularProgress size={20} /> : <RefreshIcon />}
              onClick={fetchMFAUsers}
              disabled={loadingUsers}
            >
              Refresh
            </Button>
          </Box>

          <TableContainer component={Paper}>
            <Table>
              <TableHead>
                <TableRow sx={{ backgroundColor: 'primary.main' }}>
                  <TableCell 
                    sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}
                    onClick={() => handleMfaSort('username')}
                  >
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, color: 'primary.contrastText' }}>
                      {t('iam.username') || 'Username'}
                      {mfaSortBy === 'username' && (
                        mfaSortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                      )}
                    </Box>
                  </TableCell>
                  <TableCell 
                    sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}
                    onClick={() => handleMfaSort('display_name')}
                  >
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, color: 'primary.contrastText' }}>
                      {t('iam.displayName') || 'Display Name'}
                      {mfaSortBy === 'display_name' && (
                        mfaSortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                      )}
                    </Box>
                  </TableCell>
                  <TableCell 
                    sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}
                    onClick={() => handleMfaSort('role')}
                  >
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, color: 'primary.contrastText' }}>
                      {t('iam.role') || 'Role'}
                      {mfaSortBy === 'role' && (
                        mfaSortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                      )}
                    </Box>
                  </TableCell>
                  <TableCell 
                    sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}
                    onClick={() => handleMfaSort('user_type')}
                  >
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, color: 'primary.contrastText' }}>
                      {t('iam.userType') || 'User Type'}
                      {mfaSortBy === 'user_type' && (
                        mfaSortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                      )}
                    </Box>
                  </TableCell>
                  <TableCell 
                    sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}
                    onClick={() => handleMfaSort('mfa_setup_complete')}
                  >
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, color: 'primary.contrastText' }}>
                      {t('iam.mfaStatus') || 'MFA Status'}
                      {mfaSortBy === 'mfa_setup_complete' && (
                        mfaSortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                      )}
                    </Box>
                  </TableCell>
                  <TableCell 
                    sx={{ cursor: 'pointer', userSelect: 'none', backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}
                    onClick={() => handleMfaSort('last_verified')}
                  >
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, color: 'primary.contrastText' }}>
                      {t('iam.lastVerified') || 'Last Verified'}
                      {mfaSortBy === 'last_verified' && (
                        mfaSortOrder === 'asc' ? <ArrowUpIcon fontSize="small" sx={{ color: 'primary.contrastText' }} /> : <ArrowDownIcon fontSize="small" sx={{ color: 'primary.contrastText' }} />
                      )}
                    </Box>
                  </TableCell>
                  <TableCell sx={{ backgroundColor: 'primary.main', color: 'primary.contrastText', fontWeight: 600 }}>{t('iam.actions') || 'Actions'}</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {mfaUsers.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={7} align="center">
                      {loadingUsers ? (
                        <CircularProgress />
                      ) : (
                        mfaSearchTerm
                          ? (t('iam.noSearchResults') || 'No search results')
                          : (t('iam.noUsers') || 'No users found')
                      )}
                    </TableCell>
                  </TableRow>
                ) : (
                  mfaUsers.map((user) => {
                    const userKey = user.ad_user_id || user.user_id || 0;
                    const userType = user.ad_user_id ? 'ad' : 'local';
                    // Use unique key format: userType_userKey (same as Users tab)
                    return (
                      <TableRow key={`${userType}_${userKey}`} hover>
                      <TableCell>{user.username}</TableCell>
                      <TableCell>{user.display_name || '-'}</TableCell>
                      <TableCell>
                        <Chip
                            label={getRoleLabel(user.role)}
                            color={getRoleColor(user.role) as any}
                          size="small"
                            sx={{
                              ...(isDarkMode && {
                                backgroundColor: (() => {
                                  const roleLower = (user.role || 'none').toLowerCase();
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
                        <TableCell>
                          <Chip
                            label={userType === 'local' ? 'Local' : 'AD'}
                            size="small"
                            color={userType === 'local' ? 'success' : 'primary'}
                            sx={{
                              ...(isDarkMode && {
                                backgroundColor: userType === 'local' ? '#2e7d32' : '#1976d2',
                                color: '#ffffff',
                                fontWeight: 600,
                              }),
                            }}
                        />
                      </TableCell>
                      <TableCell>
                        <Chip
                          icon={user.mfa_setup_complete ? <CheckIcon /> : <CloseIcon />}
                          label={user.mfa_setup_complete 
                            ? (t('iam.active') || 'Active')
                            : (t('iam.notSetup') || 'Not Setup')}
                          size="small"
                          color={user.mfa_setup_complete ? 'success' : 'default'}
                          sx={
                            user.mfa_setup_complete && isDarkMode
                              ? {
                                  backgroundColor: theme.palette.success.main,
                                  color: theme.palette.success.contrastText,
                                  fontWeight: 600,
                                }
                              : undefined
                          }
                        />
                      </TableCell>
                      <TableCell>
                        {user.last_verified 
                          ? new Date(user.last_verified).toLocaleString()
                          : '-'}
                      </TableCell>
                      <TableCell>
                        <Tooltip title={t('iam.resetMfa') || 'Reset MFA'}>
                          <span>
                            <IconButton
                              size="small"
                              onClick={() => setResetDialog({ open: true, user })}
                              disabled={!user.mfa_setup_complete}
                            >
                              <KeyIcon />
                            </IconButton>
                          </span>
                        </Tooltip>
                      </TableCell>
                    </TableRow>
                    );
                  })
                )}
              </TableBody>
            </Table>
          </TableContainer>
        </>
      )}

      {/* Config Dialog */}
      <Dialog open={openConfigDialog} onClose={() => setOpenConfigDialog(false)} maxWidth="md" fullWidth fullScreen={isMobile}>
        <DialogTitle>{config ? t('iam.editConfigTitle') : t('iam.addConfigTitle')}</DialogTitle>
        <DialogContent>
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 1 }}>
            <TextField
              label={t('iam.domain')}
              value={formData.domain}
              onChange={(e) => setFormData({ ...formData, domain: e.target.value })}
              fullWidth
              required
              placeholder={t('iam.domainPlaceholder')}
              disabled={adminReadOnly}
            />
            <TextField
              label={t('iam.adServer')}
              value={formData.server}
              onChange={(e) => setFormData({ ...formData, server: e.target.value })}
              fullWidth
              required
              placeholder={t('iam.adServerPlaceholder')}
              disabled={adminReadOnly}
            />
            <TextField
              label={t('iam.port')}
              type="number"
              value={formData.port}
              onChange={(e) => setFormData({ ...formData, port: parseInt(e.target.value) || 389 })}
              fullWidth
              required
              disabled={adminReadOnly}
            />
            <TextField
              label={t('iam.baseDN')}
              value={formData.base_dn}
              onChange={(e) => setFormData({ ...formData, base_dn: e.target.value })}
              fullWidth
              required
              placeholder={t('iam.baseDnPlaceholder')}
              disabled={adminReadOnly}
            />
            <TextField
              label={t('iam.bindUsername')}
              value={formData.bind_username}
              onChange={(e) => setFormData({ ...formData, bind_username: e.target.value })}
              fullWidth
              required
              placeholder={t('iam.bindUsernamePlaceholder')}
              disabled={adminReadOnly}
            />
            <TextField
              label={t('iam.bindPassword')}
              type="password"
              value={formData.bind_password}
              onChange={(e) => setFormData({ ...formData, bind_password: e.target.value })}
              fullWidth
              required
              disabled={adminReadOnly}
            />
            <FormControl fullWidth>
              <InputLabel>{t('iam.useSSL')}</InputLabel>
              <Select
                value={formData.use_ssl ? 'true' : 'false'}
                onChange={(e) => {
                  const useSsl = e.target.value === 'true';
                  setFormData({ 
                    ...formData, 
                    use_ssl: useSsl,
                    // SSL seçildiğinde port'u 636'ya, kapatıldığında 389'a ayarla
                    port: useSsl ? 636 : 389
                  });
                }}
                label={t('iam.useSSL')}
                disabled={adminReadOnly}
              >
                <MenuItem value="false">{t('iam.useSSLNo')}</MenuItem>
                <MenuItem value="true">{t('iam.useSSLYes')}</MenuItem>
              </Select>
            </FormControl>

            {/* CA Sertifikası Yükleme (SSL açıkken) */}
            {formData.use_ssl && (
              <Box sx={{ mt: 2, p: 2, bgcolor: 'info.light', borderRadius: 1 }}>
                <Typography variant="subtitle2" sx={{ mb: 1 }}>
                  {t('settings.security.adCertificate')} ({t('settings.security.optional')})
                </Typography>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
                  {t('settings.security.certificateInfo')}
                </Typography>
                
                {/* Sertifika CN Uyarısı */}
                <Alert severity="info" sx={{ mb: 2 }}>
                  <Typography variant="body2">
                    {t('iam.certificateCNWarning')}
                  </Typography>
                </Alert>
                
                <input
                  accept=".pem,.crt,.cer"
                  style={{ display: 'none' }}
                  id="ad-cert-upload-in-form"
                  type="file"
                  onChange={async (e) => {
                    const file = e.target.files?.[0];
                    if (file) {
                      try {
                        const formData = new FormData();
                        formData.append('file', file);
                        await api.post('/iam/certificates/upload/ad', formData, {
                          headers: {
                            'Content-Type': 'multipart/form-data',
                          },
                        });
                        showSnackbar(t('settings.security.certificateUploadedSuccess'), 'success');
                        await checkCertStatus();
                      } catch (error: any) {
                        showSnackbar(
                          error.response?.data?.detail || t('settings.security.certificateUploadFailed'),
                          'error'
                        );
                      }
                    }
                  }}
                />
                <label htmlFor="ad-cert-upload-in-form">
                  <Button 
                    variant="outlined" 
                    component="span" 
                    size="small" 
                    startIcon={<UploadIcon />}
                    disabled={adminReadOnly}
                  >
                    {certStatus?.ad ? t('settings.security.updateCertificate') : t('settings.security.uploadCertificate')}
                  </Button>
                </label>
                {certStatus?.ad && (
                  <Chip 
                    label={t('settings.security.certificateUploaded')} 
                    color="success" 
                    size="small" 
                    sx={{ ml: 1 }}
                  />
                )}
                {!certStatus?.ad && (
                  <Alert severity="warning" sx={{ mt: 1 }}>
                    {t('settings.security.insecureConnection')}
                  </Alert>
                )}
              </Box>
            )}

          </Box>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpenConfigDialog(false)}>{t('common.cancel')}</Button>
          <Button onClick={handleSubmitConfig} variant="contained" disabled={adminReadOnly}>
            {t('common.save')}
          </Button>
        </DialogActions>
      </Dialog>

      {/* Reconnect AD Config Dialog */}
      <Dialog 
        open={openReconnectDialog} 
        onClose={() => setOpenReconnectDialog(false)} 
        maxWidth="sm" 
        fullWidth
      >
        <DialogTitle>{t('iam.reconnectADConfig') || 'Reconnect AD Configuration'}</DialogTitle>
        <DialogContent>
          <Typography variant="body2" sx={{ mb: 2 }}>
            {t('iam.reconnectADConfigDescription') || 'Select an inactive AD configuration to reconnect:'}
          </Typography>
          {allConfigs.filter(c => !c.is_active).length === 0 ? (
            <Typography variant="body2" color="text.secondary">
              {t('iam.noInactiveConfigs') || 'No inactive configurations available.'}
            </Typography>
          ) : (
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
              {allConfigs.filter(c => !c.is_active).map((inactiveConfig) => (
                <Paper
                  key={inactiveConfig.id}
                  elevation={1}
                  sx={{
                    p: 2,
                    cursor: 'pointer',
                    '&:hover': {
                      bgcolor: 'action.hover',
                    },
                    ...(isDarkMode && {
                      bgcolor: 'grey.800',
                      border: '1px solid',
                      borderColor: 'grey.700',
                    }),
                  }}
                  onClick={() => handleReconnect(inactiveConfig.id)}
                >
                  <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <Box>
                      <Typography variant="subtitle1" fontWeight="bold">
                        {inactiveConfig.domain}
                      </Typography>
                      <Typography variant="body2" color="text.secondary">
                        {inactiveConfig.server}:{inactiveConfig.port}
                      </Typography>
                      <Typography variant="caption" color="text.secondary">
                        {inactiveConfig.base_dn}
                      </Typography>
                    </Box>
                    <Box sx={{ display: 'flex', gap: 1 }}>
                      <Button
                        variant="contained"
                        size="small"
                        startIcon={<SyncIcon />}
                        onClick={(e) => {
                          e.stopPropagation();
                          handleReconnect(inactiveConfig.id);
                        }}
                      >
                        {t('iam.reconnect') || 'Reconnect'}
                      </Button>
                      <IconButton
                        size="small"
                        color="error"
                        onClick={(e) => {
                          e.stopPropagation();
                          handleDeleteConfig(inactiveConfig.id);
                        }}
                        title={t('common.delete') || 'Delete'}
                      >
                        <DeleteIcon />
                      </IconButton>
                    </Box>
                  </Box>
                </Paper>
              ))}
            </Box>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpenReconnectDialog(false)}>
            {t('common.cancel')}
          </Button>
        </DialogActions>
      </Dialog>

      {/* Host Target Atama Dialog'u */}
      <Dialog
        open={hostTargetDialogOpen}
        onClose={() => {
          handleCloseContextMenu();
          setHostTargetDialogOpen(false);
          setHostTargetDialogType(null);
          setHostTargetDialogTargetId(null);
          setHostTargetDialogUserType(null);
          setHostTargetDialogGroupSource(null);
          setSelectedHostTargets([]);
        }}
        maxWidth="md"
        fullWidth
        fullScreen={isMobile}
        PaperProps={{
          sx: {
            borderRadius: 2,
            boxShadow: '0 8px 32px rgba(0,0,0,0.12)',
          }
        }}
      >
        <DialogTitle
          sx={{
            pb: 1,
            borderBottom: '1px solid',
            borderColor: 'divider',
            display: 'flex',
            alignItems: 'center',
            gap: 1,
          }}
        >
          <Box
            sx={{
              width: 48,
              height: 48,
              borderRadius: '50%',
              bgcolor: 'primary.main',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: 'white',
              boxShadow: '0 4px 12px rgba(0,0,0,0.15)',
            }}
          >
            <ServerIcon sx={{ fontSize: 28 }} />
          </Box>
          <Box>
            <Typography variant="h6" component="div">
          {hostTargetDialogType === 'user'
            ? t('iam.hostTargetAssignUser')
            : hostTargetDialogType === 'group'
            ? t('iam.hostTargetAssignGroup')
            : t('iam.hostTargetAssign')}
            </Typography>
            <Typography variant="caption" color="text.secondary">
              {hostTargetDialogType === 'user'
                ? t('iam.hostTargetAssignUser')
                : hostTargetDialogType === 'group'
                ? t('iam.hostTargetAssignGroup')
                : t('iam.hostTargetAssign')}
            </Typography>
          </Box>
        </DialogTitle>
        <DialogContent sx={{ pt: 3 }}>
          {availableHostTargets.length === 0 ? (
            <Box
              sx={{
                textAlign: 'center',
                py: 4,
                px: 2,
              }}
            >
              <Typography variant="h6" color="text.secondary" gutterBottom>
              {t('iam.noHostTargets')}
            </Typography>
              <Typography variant="body2" color="text.secondary">
                Henüz host target tanımlanmamış. Önce host target'ları oluşturun.
              </Typography>
            </Box>
          ) : (
            <Box>
              {(() => {
                const dialogUser =
                  hostTargetDialogType === 'user' && hostTargetDialogTargetId != null
                    ? allUsers.find(
                        (u) =>
                          u.id === hostTargetDialogTargetId &&
                          (hostTargetDialogUserType
                            ? u.user_type === hostTargetDialogUserType
                            : true),
                      )
                    : null;
                const visibleHostTargets = availableHostTargets
                  .filter((name) =>
                    name.toLowerCase().includes(hostTargetSearchTerm.toLowerCase()),
                  );
                return (
                  <>
              {dialogUser &&
                hostTargetDialogType === 'user' &&
                localUserHostTargetDialogInheritedOnly(dialogUser) && (
                  <Alert severity="info" sx={{ mb: 2 }}>
                    {t('iam.hostTargetDirectReplacesInherited')}
                  </Alert>
                )}
              <TextField
                fullWidth
                placeholder="Host target ara..."
                variant="outlined"
                size="small"
                sx={{ mb: 2 }}
                value={hostTargetSearchTerm}
                onChange={(e) => setHostTargetSearchTerm(e.target.value)}
                InputProps={{
                  startAdornment: (
                    <InputAdornment position="start">
                      <SearchIcon />
                    </InputAdornment>
                  ),
                }}
              />
              <Box
                sx={{
                  maxHeight: 400,
                  overflowY: 'auto',
                  border: '1px solid',
                  borderColor: 'divider',
                  borderRadius: 1,
                  p: 1,
                }}
              >
                {visibleHostTargets
                  .map((name) => {
                    const isSelected = selectedHostTargets.includes(name);
                    return (
                      <Box
                        key={name}
                        onClick={() => {
                          if (isSelected) {
                            setSelectedHostTargets(
                              selectedHostTargets.filter((t) => t !== name)
                            );
                          } else {
                            setSelectedHostTargets([...selectedHostTargets, name]);
                          }
                        }}
                        sx={{
                          display: 'flex',
                          alignItems: 'center',
                          p: 1.5,
                          mb: 0.5,
                          borderRadius: 1,
                          cursor: 'pointer',
                          bgcolor: isSelected 
                            ? (isDarkMode ? 'primary.dark' : 'primary.light')
                            : 'transparent',
                          '&:hover': {
                            bgcolor: isSelected 
                              ? (isDarkMode ? 'primary.dark' : 'primary.light')
                              : (isDarkMode ? 'action.hover' : 'action.hover'),
                          },
                          transition: 'background-color 0.2s',
                        }}
                      >
                        <Checkbox
                          checked={isSelected}
                          onChange={() => {
                            if (isSelected) {
                              setSelectedHostTargets(
                                selectedHostTargets.filter((t) => t !== name)
                              );
                            } else {
                              setSelectedHostTargets([...selectedHostTargets, name]);
                            }
                          }}
                          sx={{ mr: 1 }}
                        />
                        <Chip
                          label={name}
                          color={isSelected ? 'primary' : 'default'}
                          variant={isSelected ? 'filled' : 'outlined'}
                          sx={{ 
                            flex: 1,
                            ...(isDarkMode && {
                              ...(isSelected ? {} : {
                                backgroundColor: '#424242',
                                color: '#ffffff',
                                borderColor: '#757575',
                              }),
                            }),
                          }}
                        />
                      </Box>
                    );
                  })}
              </Box>
              {selectedHostTargets.length > 0 && (
                <Box sx={{ mt: 2 }}>
                  <Typography variant="subtitle2" color="text.secondary" gutterBottom>
                    Seçili Host Target'lar ({selectedHostTargets.length})
                  </Typography>
                  <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}>
                    {selectedHostTargets.map((target) => (
                      <Chip
                        key={target}
                        label={target}
                        color="primary"
                        onDelete={() => {
                          setSelectedHostTargets(
                            selectedHostTargets.filter((t) => t !== target)
                          );
                        }}
                        sx={{
                          ...(isDarkMode && {
                            backgroundColor: '#1976d2',
                            color: '#ffffff',
                            '& .MuiChip-deleteIcon': {
                              color: '#ffffff',
                              '&:hover': {
                                color: '#ff5252',
                              },
                            },
                          }),
                        }}
                      />
                    ))}
                  </Box>
                  </Box>
                )}
                  </>
                );
              })()}
            </Box>
          )}
        </DialogContent>
        <DialogActions
          sx={{
            px: 3,
            py: 2,
            borderTop: '1px solid',
            borderColor: 'divider',
          }}
        >
          <Button
            onClick={() => {
              handleCloseContextMenu();
              setHostTargetDialogOpen(false);
              setHostTargetDialogType(null);
              setHostTargetDialogTargetId(null);
              setHostTargetDialogUserType(null);
              setHostTargetDialogGroupSource(null);
              setSelectedHostTargets([]);
              setHostTargetSearchTerm('');
            }}
            variant="outlined"
          >
            {t('common.cancel')}
          </Button>
          <Button
            onClick={handleSaveHostTargets}
            variant="contained"
            disabled={availableHostTargets.length === 0}
            sx={{ minWidth: 100 }}
          >
            {t('common.save')}
          </Button>
        </DialogActions>
      </Dialog>

      <Snackbar
        open={snackbar.open}
        autoHideDuration={6000}
        onClose={() => setSnackbar({ ...snackbar, open: false })}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
      >
        <Alert
          onClose={() => setSnackbar({ ...snackbar, open: false })}
          severity={snackbar.severity}
          sx={{ width: '100%' }}
        >
          {snackbar.message}
        </Alert>
      </Snackbar>

      {/* Grup Üyeleri Dialog'u */}
      <Dialog
        open={openMemberDialog}
        onClose={() => setOpenMemberDialog(false)}
        maxWidth="md"
        fullWidth
        fullScreen={isMobile}
      >
        <DialogTitle>
          {selectedGroupName} - Grup Üyeleri
        </DialogTitle>
        <DialogContent>
          {loadingMembers ? (
            <Box sx={{ display: 'flex', justifyContent: 'center', p: 3 }}>
              <CircularProgress />
            </Box>
          ) : selectedGroupMembers.length === 0 ? (
            <Typography sx={{ p: 2 }}>Bu grupta üye bulunmuyor.</Typography>
          ) : (
            <TableContainer>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>{t('iam.username')}</TableCell>
                    <TableCell>{t('iam.displayName')}</TableCell>
                    <TableCell>{t('iam.email')}</TableCell>
                    <TableCell>{t('iam.role')}</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {selectedGroupMembers.map((member) => (
                    <TableRow key={member.id}>
                      <TableCell>{member.username}</TableCell>
                      <TableCell>{member.display_name || '-'}</TableCell>
                      <TableCell>{member.email || '-'}</TableCell>
                      <TableCell>
                        <Chip
                          label={getRoleLabel(member.user_role)}
                          color={getRoleColor(member.user_role) as any}
                          size="small"
                          sx={{
                            ...(isDarkMode && {
                              backgroundColor: member.user_role === 'admin' ? '#d32f2f' : member.user_role === 'customer' ? '#1976d2' : '#616161',
                              color: '#ffffff',
                              fontWeight: 600,
                            }),
                          }}
                        />
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpenMemberDialog(false)}>Kapat</Button>
        </DialogActions>
      </Dialog>

      {/* Host Permissions Dialog */}
      <Dialog
        open={hostPermissionsDialogOpen}
        onClose={handleCloseHostPermissionsDialog}
        maxWidth="md"
        fullWidth
        fullScreen={isMobile}
        PaperProps={{
          sx: {
            borderRadius: 2,
            boxShadow: '0 8px 32px rgba(0,0,0,0.12)',
          }
        }}
      >
        <DialogTitle
          sx={{
            pb: 1,
            borderBottom: '1px solid',
            borderColor: 'divider',
            display: 'flex',
            alignItems: 'center',
            gap: 1,
          }}
        >
          <Box
            sx={{
              width: 48,
              height: 48,
              borderRadius: '50%',
              bgcolor: 'primary.main',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: 'white',
              boxShadow: '0 4px 12px rgba(0,0,0,0.15)',
            }}
          >
            <SecurityIcon sx={{ fontSize: 28 }} />
          </Box>
          <Box>
            <Typography variant="h6" component="div">
          {hostPermissionsDialogType === 'user'
            ? t('iam.hostFunctionPermissionsUser')
            : hostPermissionsDialogType === 'group'
            ? t('iam.hostFunctionPermissionsGroup')
            : t('iam.hostFunctionPermissions')}
            </Typography>
            <Typography variant="caption" color="text.secondary">
              Host fonksiyon yetkilerini yönetin
            </Typography>
          </Box>
        </DialogTitle>
        <DialogContent sx={{ pt: 3 }}>
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
            {/* Console Permission */}
            <Paper
              elevation={0}
              sx={{
                p: 2,
                border: '2px solid',
                borderColor: hostPermissions.console ? 'primary.main' : 'divider',
                borderRadius: 2,
                bgcolor: hostPermissions.console 
                  ? (isDarkMode ? 'primary.dark' : 'primary.light')
                  : (isDarkMode ? 'grey.800' : 'background.paper'),
                transition: 'all 0.2s',
                cursor: 'pointer',
                '&:hover': {
                  borderColor: 'primary.main',
                  bgcolor: hostPermissions.console 
                    ? (isDarkMode ? 'primary.dark' : 'primary.light')
                    : (isDarkMode ? 'grey.700' : 'action.hover'),
                },
              }}
              onClick={() => {
                setHostPermissions({ ...hostPermissions, console: !hostPermissions.console });
            }}
          >
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 2 }}>
                <Checkbox
                  checked={hostPermissions.console}
                  onChange={(e) => {
                    e.stopPropagation();
                    setHostPermissions({ ...hostPermissions, console: e.target.checked });
                  }}
                  onClick={(e) => e.stopPropagation()}
                  sx={{ p: 0 }}
                />
                <Box sx={{ flex: 1 }}>
                  <Typography variant="subtitle1" fontWeight="bold">
                    {t('iam.consolePermissions')}
                  </Typography>
                  <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
                    {t('iam.consolePermissionsDescription')}
                  </Typography>
                </Box>
                <Box
                  sx={{
                    width: 56,
                    height: 56,
                    borderRadius: '50%',
                    bgcolor: hostPermissions.console 
                      ? 'primary.main' 
                      : (isDarkMode ? 'grey.600' : 'grey.300'),
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    color: 'white',
                    boxShadow: hostPermissions.console ? '0 4px 12px rgba(0,0,0,0.2)' : 'none',
                    transition: 'all 0.3s ease',
                  }}
                >
                  <ComputerIcon sx={{ fontSize: 28 }} />
                </Box>
              </Box>
            </Paper>

            {/* Power Permission */}
            <Paper
              elevation={0}
              sx={{
                p: 2,
                border: '2px solid',
                borderColor: hostPermissions.power ? 'primary.main' : 'divider',
                borderRadius: 2,
                bgcolor: hostPermissions.power 
                  ? (isDarkMode ? 'primary.dark' : 'primary.light')
                  : (isDarkMode ? 'grey.800' : 'background.paper'),
                transition: 'all 0.2s',
                cursor: 'pointer',
                '&:hover': {
                  borderColor: 'primary.main',
                  bgcolor: hostPermissions.power 
                    ? (isDarkMode ? 'primary.dark' : 'primary.light')
                    : (isDarkMode ? 'grey.700' : 'action.hover'),
                },
              }}
              onClick={() => {
                setHostPermissions({ ...hostPermissions, power: !hostPermissions.power });
              }}
            >
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 2 }}>
                <Checkbox
                  checked={hostPermissions.power}
                  onChange={(e) => {
                    e.stopPropagation();
                    setHostPermissions({ ...hostPermissions, power: e.target.checked });
                  }}
                  onClick={(e) => e.stopPropagation()}
                  sx={{ p: 0 }}
                />
                <Box sx={{ flex: 1 }}>
                  <Typography variant="subtitle1" fontWeight="bold">
                    {t('iam.powerPermissions')}
                  </Typography>
                  <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
                    {t('iam.powerPermissionsDescription')}
                  </Typography>
                </Box>
                <Box
                  sx={{
                    width: 56,
                    height: 56,
                    borderRadius: '50%',
                    bgcolor: hostPermissions.power 
                      ? 'primary.main' 
                      : (isDarkMode ? 'grey.600' : 'grey.300'),
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    color: 'white',
                    boxShadow: hostPermissions.power ? '0 4px 12px rgba(0,0,0,0.2)' : 'none',
                    transition: 'all 0.3s ease',
                  }}
                >
                  <PowerIcon sx={{ fontSize: 28 }} />
                </Box>
              </Box>
            </Paper>

            {/* ISO Permission */}
            <Paper
              elevation={0}
              sx={{
                p: 2,
                border: '2px solid',
                borderColor: hostPermissions.iso ? 'primary.main' : 'divider',
                borderRadius: 2,
                bgcolor: hostPermissions.iso 
                  ? (isDarkMode ? 'primary.dark' : 'primary.light')
                  : (isDarkMode ? 'grey.800' : 'background.paper'),
                transition: 'all 0.2s',
                cursor: 'pointer',
                '&:hover': {
                  borderColor: 'primary.main',
                  bgcolor: hostPermissions.iso 
                    ? (isDarkMode ? 'primary.dark' : 'primary.light')
                    : (isDarkMode ? 'grey.700' : 'action.hover'),
                },
              }}
              onClick={() => {
                setHostPermissions({ ...hostPermissions, iso: !hostPermissions.iso });
              }}
            >
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 2 }}>
                <Checkbox
                  checked={hostPermissions.iso}
                  onChange={(e) => {
                    e.stopPropagation();
                    setHostPermissions({ ...hostPermissions, iso: e.target.checked });
                  }}
                  onClick={(e) => e.stopPropagation()}
                  sx={{ p: 0 }}
                />
                <Box sx={{ flex: 1 }}>
                  <Typography variant="subtitle1" fontWeight="bold">
                    {t('iam.isoPermissions')}
                  </Typography>
                  <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
                    {t('iam.isoPermissionsDescription')}
                  </Typography>
                </Box>
                <Box
                  sx={{
                    width: 56,
                    height: 56,
                    borderRadius: '50%',
                    bgcolor: hostPermissions.iso 
                      ? 'primary.main' 
                      : (isDarkMode ? 'grey.600' : 'grey.300'),
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    color: 'white',
                    boxShadow: hostPermissions.iso ? '0 4px 12px rgba(0,0,0,0.2)' : 'none',
                    transition: 'all 0.3s ease',
                  }}
                >
                  <IsoIcon sx={{ fontSize: 28 }} />
                </Box>
              </Box>
            </Paper>

            {/* Snapshot Permission */}
            <Paper
              elevation={0}
              sx={{
                p: 2,
                border: '2px solid',
                borderColor: hostPermissions.snapshot ? 'primary.main' : 'divider',
                borderRadius: 2,
                bgcolor: hostPermissions.snapshot 
                  ? (isDarkMode ? 'primary.dark' : 'primary.light')
                  : (isDarkMode ? 'grey.800' : 'background.paper'),
                transition: 'all 0.2s',
                cursor: 'pointer',
                '&:hover': {
                  borderColor: 'primary.main',
                  bgcolor: hostPermissions.snapshot 
                    ? (isDarkMode ? 'primary.dark' : 'primary.light')
                    : (isDarkMode ? 'grey.700' : 'action.hover'),
                },
              }}
              onClick={() => {
                setHostPermissions({ ...hostPermissions, snapshot: !hostPermissions.snapshot });
              }}
            >
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 2 }}>
                <Checkbox
                  checked={hostPermissions.snapshot}
                  onChange={(e) => {
                    e.stopPropagation();
                    setHostPermissions({ ...hostPermissions, snapshot: e.target.checked });
                  }}
                  onClick={(e) => e.stopPropagation()}
                  sx={{ p: 0 }}
                />
                <Box sx={{ flex: 1 }}>
                  <Typography variant="subtitle1" fontWeight="bold">
                    {t('iam.snapshotPermissions')}
                  </Typography>
                  <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
                    {t('iam.snapshotPermissionsDescription')}
                  </Typography>
                </Box>
                <Box
                  sx={{
                    width: 56,
                    height: 56,
                    borderRadius: '50%',
                    bgcolor: hostPermissions.snapshot 
                      ? 'primary.main' 
                      : (isDarkMode ? 'grey.600' : 'grey.300'),
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    color: 'white',
                    boxShadow: hostPermissions.snapshot ? '0 4px 12px rgba(0,0,0,0.2)' : 'none',
                    transition: 'all 0.3s ease',
                  }}
                >
                  <SnapshotIcon sx={{ fontSize: 28 }} />
                </Box>
              </Box>
            </Paper>
          </Box>
        </DialogContent>
        <DialogActions
          sx={{
            px: 3,
            py: 2,
            borderTop: '1px solid',
            borderColor: 'divider',
          }}
        >
          <Button
            onClick={handleCloseHostPermissionsDialog}
            variant="outlined"
          >
            {t('common.cancel')}
          </Button>
          <Button
            onClick={handleSaveHostPermissions}
            variant="contained"
            sx={{ minWidth: 100 }}
          >
            {t('common.save')}
          </Button>
        </DialogActions>
      </Dialog>

      {/* User Permissions View Dialog */}
      <Dialog
        open={userPermissionsViewDialogOpen}
        onClose={() => {
          setUserPermissionsViewDialogOpen(false);
          setSelectedUserForView(null);
          setUserPermissionsData(null);
          setVmSearchTerm('');
        }}
        maxWidth="md"
        fullWidth
        fullScreen={isMobile}
      >
        <DialogTitle>
          {selectedUserForView ? `${selectedUserForView.username} - ${t('iam.userHostPermissions')}` : t('iam.userHostPermissions')}
        </DialogTitle>
        <DialogContent>
          {loadingUserPermissions ? (
            <Box sx={{ display: 'flex', justifyContent: 'center', p: 3 }}>
              <CircularProgress />
            </Box>
          ) : userPermissionsData ? (
            <>
              {/* Admin veya None rolü için mesaj göster */}
              {userPermissionsData.user_role === 'admin' || userPermissionsData.user_role === 'none' ? (
                <Box sx={{ p: 3, textAlign: 'center' }}>
                  <Typography variant="h6" color={userPermissionsData.user_role === 'admin' ? 'success.main' : 'text.secondary'}>
                    {userPermissionsData.message ? t(userPermissionsData.message) : t('iam.noPermissionsData')}
                  </Typography>
                </Box>
              ) : (
                /* Customer rolü için VM listesi göster */
                userPermissionsData.vms && userPermissionsData.vms.length > 0 ? (
                  <>
                    <Box sx={{ mt: 2, mb: 2 }}>
                      <TextField
                        fullWidth
                        placeholder={t('iam.searchVM') || 'VM adı veya vCenter ile ara...'}
                        value={vmSearchTerm}
                        onChange={(e) => setVmSearchTerm(e.target.value)}
                        InputProps={{
                          startAdornment: (
                            <InputAdornment position="start">
                              <SearchIcon />
                            </InputAdornment>
                          ),
                        }}
                      />
                    </Box>
                    <TableContainer component={Paper}>
                      <Table size="small">
                        <TableHead>
                          <TableRow>
                            <TableCell sx={{ fontWeight: 600 }}>{t('iam.vmName')}</TableCell>
                            <TableCell sx={{ fontWeight: 600 }}>{t('iam.vcenter')}</TableCell>
                            <TableCell sx={{ fontWeight: 600 }}>{t('iam.hostTargets')}</TableCell>
                            <TableCell sx={{ fontWeight: 600 }}>{t('iam.consolePermissions')}</TableCell>
                            <TableCell sx={{ fontWeight: 600 }}>{t('iam.powerPermissions')}</TableCell>
                            <TableCell sx={{ fontWeight: 600 }}>{t('iam.isoPermissions')}</TableCell>
                            <TableCell sx={{ fontWeight: 600 }}>{t('iam.snapshotPermissions')}</TableCell>
                          </TableRow>
                        </TableHead>
                        <TableBody>
                          {userPermissionsData.vms
                            .filter((vm) => 
                              vm.vm_name.toLowerCase().includes(vmSearchTerm.toLowerCase()) ||
                              (vm.vcenter_name && vm.vcenter_name.toLowerCase().includes(vmSearchTerm.toLowerCase()))
                            )
                            .map((vm) => (
                          <TableRow key={vm.vm_id}>
                            <TableCell>{vm.vm_name}</TableCell>
                            <TableCell>{vm.vcenter_name || '-'}</TableCell>
                            <TableCell>
                              <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5 }}>
                                {vm.host_targets.length > 0 ? (
                                  vm.host_targets.map((ht) => (
                                    <Chip
                                      key={ht}
                                      label={ht}
                                      size="small"
                                      variant="outlined"
                                      sx={{
                                        ...(isDarkMode && {
                                          backgroundColor: '#424242',
                                          color: '#ffffff',
                                          borderColor: '#757575',
                                        }),
                                      }}
                                    />
                                  ))
                                ) : (
                                  <Typography variant="body2" color="text.secondary">-</Typography>
                                )}
                              </Box>
                            </TableCell>
                            <TableCell>
                              <Chip
                                label={vm.console_permission ? t('common.enabled') : t('common.disabled')}
                                color={vm.console_permission ? 'success' : 'default'}
                                size="small"
                                sx={{
                                  ...(isDarkMode && {
                                    backgroundColor: vm.console_permission ? '#2e7d32' : '#616161',
                                    color: '#ffffff',
                                    fontWeight: 600,
                                  }),
                                }}
                              />
                            </TableCell>
                            <TableCell>
                              <Chip
                                label={vm.power_permission ? t('common.enabled') : t('common.disabled')}
                                color={vm.power_permission ? 'success' : 'default'}
                                size="small"
                                sx={{
                                  ...(isDarkMode && {
                                    backgroundColor: vm.power_permission ? '#2e7d32' : '#616161',
                                    color: '#ffffff',
                                    fontWeight: 600,
                                  }),
                                }}
                              />
                            </TableCell>
                            <TableCell>
                              <Chip
                                label={vm.iso_permission ? t('common.enabled') : t('common.disabled')}
                                color={vm.iso_permission ? 'success' : 'default'}
                                size="small"
                                sx={{
                                  ...(isDarkMode && {
                                    backgroundColor: vm.iso_permission ? '#2e7d32' : '#616161',
                                    color: '#ffffff',
                                    fontWeight: 600,
                                  }),
                                }}
                              />
                            </TableCell>
                            <TableCell>
                              <Chip
                                label={vm.snapshot_permission ? t('common.enabled') : t('common.disabled')}
                                color={vm.snapshot_permission ? 'success' : 'default'}
                                size="small"
                                sx={{
                                  ...(isDarkMode && {
                                    backgroundColor: vm.snapshot_permission ? '#2e7d32' : '#616161',
                                    color: '#ffffff',
                                    fontWeight: 600,
                                  }),
                                }}
                              />
                            </TableCell>
                          </TableRow>
                            ))}
                        </TableBody>
                      </Table>
                    </TableContainer>
                    {userPermissionsData.vms.filter((vm) => 
                      vm.vm_name.toLowerCase().includes(vmSearchTerm.toLowerCase()) ||
                      (vm.vcenter_name && vm.vcenter_name.toLowerCase().includes(vmSearchTerm.toLowerCase()))
                    ).length === 0 && vmSearchTerm && (
                      <Typography variant="body2" color="text.secondary" sx={{ p: 2, textAlign: 'center' }}>
                        {t('iam.noSearchResults')}
                      </Typography>
                    )}
                  </>
                ) : (
                  <Typography variant="body2" color="text.secondary" sx={{ p: 2 }}>
                    {t('iam.noVMAccess')}
                  </Typography>
                )
              )}
            </>
          ) : (
            <Typography variant="body2" color="text.secondary" sx={{ p: 2 }}>
              {t('iam.noPermissionsData')}
            </Typography>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => {
            setUserPermissionsViewDialogOpen(false);
            setSelectedUserForView(null);
            setUserPermissionsData(null);
            setVmSearchTerm('');
          }}>
            {t('common.close')}
          </Button>
        </DialogActions>
      </Dialog>

      {/* Add User Dialog */}
      <Dialog
        open={openAddUserDialog}
        onClose={() => {
          addUserGroupFieldTouchedRef.current = false;
          setOpenAddUserDialog(false);
          setAddUserError('');
          setAddUserFormData({
            username: '',
            password: '',
            password_again: '',
            role: 'none',  // Default is 'none'
            email: '',
            is_unlimited_access: false,
            access_expires_at: '',
            group_names: '',
          });
        }}
        maxWidth="sm"
        fullWidth
      >
        <DialogTitle>{t('iam.addUser') || 'Add User'}</DialogTitle>
        <DialogContent>
          {addUserError && (
            <Alert severity="error" sx={{ mb: 2 }} onClose={() => setAddUserError('')}>
              {addUserError}
            </Alert>
          )}
          <TextField
            fullWidth
            label={t('iam.username')}
            value={addUserFormData.username}
            onChange={(e) => {
              const v = e.target.value;
              setAddUserFormData((prev) => ({
                ...prev,
                username: v,
                ...(!addUserGroupFieldTouchedRef.current ? { group_names: v } : {}),
              }));
            }}
            margin="normal"
            required
          />
          <TextField
            fullWidth
            label={t('iam.password') || 'Password'}
            type="password"
            value={addUserFormData.password}
            onChange={(e) => setAddUserFormData({ ...addUserFormData, password: e.target.value })}
            margin="normal"
            required
          />
          <TextField
            fullWidth
            label={t('iam.passwordAgain') || 'Password Again'}
            type="password"
            value={addUserFormData.password_again}
            onChange={(e) => setAddUserFormData({ ...addUserFormData, password_again: e.target.value })}
            margin="normal"
            required
          />
          <FormControl fullWidth margin="normal">
            <InputLabel>{t('iam.role')}</InputLabel>
            <Select
              value={addUserFormData.role}
              onChange={(e) => setAddUserFormData({ ...addUserFormData, role: e.target.value as 'none' | 'admin' | 'customer' })}
              label={t('iam.role')}
            >
              <MenuItem value="none">{t('iam.roleNone')}</MenuItem>
              <MenuItem value="customer">{t('iam.roleCustomer')}</MenuItem>
              <MenuItem value="admin">{t('iam.roleAdmin')}</MenuItem>
            </Select>
          </FormControl>
          <TextField
            fullWidth
            label={t('iam.email')}
            type="email"
            value={addUserFormData.email}
            onChange={(e) => setAddUserFormData({ ...addUserFormData, email: e.target.value })}
            margin="normal"
          />
          <FormControlLabel
            control={
              <Checkbox
                checked={addUserFormData.is_unlimited_access}
                onChange={(e) => setAddUserFormData({
                  ...addUserFormData,
                  is_unlimited_access: e.target.checked,
                  access_expires_at: e.target.checked ? '' : addUserFormData.access_expires_at,
                })}
              />
            }
            label={t('iam.noneExpire')}
          />
          {!addUserFormData.is_unlimited_access && (
            <TextField
              fullWidth
              label={t('iam.accessExpiresAt')}
              type="datetime-local"
              value={addUserFormData.access_expires_at}
              onChange={(e) => setAddUserFormData({ ...addUserFormData, access_expires_at: e.target.value })}
              margin="normal"
              required
              InputLabelProps={{ shrink: true }}
            />
          )}
          <TextField
            fullWidth
            label={t('iam.localGroups')}
            value={addUserFormData.group_names}
            onChange={(e) => {
              addUserGroupFieldTouchedRef.current = true;
              setAddUserFormData({ ...addUserFormData, group_names: e.target.value });
            }}
            margin="normal"
            placeholder={t('iam.localGroupsPlaceholder')}
            helperText={t('iam.localGroupsHelper')}
          />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => {
            addUserGroupFieldTouchedRef.current = false;
            setOpenAddUserDialog(false);
            setAddUserError('');
            setAddUserFormData({
              username: '',
              password: '',
              password_again: '',
              role: 'customer',
              email: '',
              is_unlimited_access: false,
              access_expires_at: '',
              group_names: '',
            });
          }}>
            {t('common.cancel')}
          </Button>
          <Button
            onClick={async () => {
              if (!addUserFormData.username || !addUserFormData.password || !addUserFormData.password_again) {
                setAddUserError(t('iam.fillAllFields') || 'Please fill all required fields');
                return;
              }
              if (addUserFormData.password !== addUserFormData.password_again) {
                setAddUserError(t('iam.passwordsDoNotMatch') || 'Passwords do not match');
                return;
              }
              if (addUserFormData.password.length < 8) {
                setAddUserError(t('iam.passwordMinLength') || 'Password must be at least 8 characters');
                return;
              }
              if (!addUserFormData.is_unlimited_access && !addUserFormData.access_expires_at) {
                setAddUserError(t('iam.accessExpiresAtRequired'));
                return;
              }
              setCreatingUser(true);
              setAddUserError('');
              try {
                const groupNames = addUserFormData.group_names
                  .split(',')
                  .map((g) => g.trim())
                  .filter(Boolean);
                if (groupNames.length > 1) {
                  setAddUserError(t('iam.localGroupsMaxOneError'));
                  setCreatingUser(false);
                  return;
                }
                const payload = {
                  ...addUserFormData,
                  access_expires_at: addUserFormData.is_unlimited_access || !addUserFormData.access_expires_at
                    ? null
                    : new Date(addUserFormData.access_expires_at).toISOString(),
                  group_names: groupNames,
                };
                await api.post('/iam/local-users', payload);
                showSnackbar(t('iam.userCreated') || 'User created successfully', 'success');
                addUserGroupFieldTouchedRef.current = false;
                setOpenAddUserDialog(false);
                setAddUserFormData({
                  username: '',
                  password: '',
                  password_again: '',
                  role: 'none',  // Default is 'none'
                  email: '',
                  is_unlimited_access: false,
                  access_expires_at: '',
                  group_names: '',
                });
                fetchUsers();
                fetchMFAUsers();
              } catch (error: any) {
                setAddUserError(error.response?.data?.detail || t('iam.userCreationFailed') || 'Failed to create user');
              } finally {
                setCreatingUser(false);
              }
            }}
            variant="contained"
            disabled={creatingUser}
          >
            {creatingUser ? <CircularProgress size={20} /> : (t('common.save') || 'Save')}
          </Button>
        </DialogActions>
      </Dialog>

      {/* Edit User Dialog */}
      <Dialog
        open={openEditUserDialog}
        onClose={() => {
          setOpenEditUserDialog(false);
          setEditingUser(null);
          setEditUserFormData({
            username: '',
            email: '',
            role: 'customer',
            is_active: true,
            is_unlimited_access: false,
            access_expires_at: '',
            group_names: '',
          });
        }}
        maxWidth="sm"
        fullWidth
      >
        <DialogTitle>{t('iam.editUser') || 'Edit User'}</DialogTitle>
        <DialogContent>
          <TextField
            fullWidth
            label={t('iam.username')}
            value={editUserFormData.username}
            onChange={(e) => setEditUserFormData({ ...editUserFormData, username: e.target.value })}
            margin="normal"
            required
          />
          <TextField
            fullWidth
            label={t('iam.email')}
            type="email"
            value={editUserFormData.email}
            onChange={(e) => setEditUserFormData({ ...editUserFormData, email: e.target.value })}
            margin="normal"
          />
          <FormControl fullWidth margin="normal">
            <InputLabel>{t('iam.role')}</InputLabel>
            <Select
              value={editUserFormData.role}
              onChange={(e) => setEditUserFormData({ ...editUserFormData, role: e.target.value as 'none' | 'admin' | 'customer' })}
              label={t('iam.role')}
            >
              <MenuItem value="none">{t('iam.roleNone')}</MenuItem>
              <MenuItem value="customer">{t('iam.roleCustomer')}</MenuItem>
              <MenuItem value="admin">{t('iam.roleAdmin')}</MenuItem>
            </Select>
          </FormControl>
          <FormControlLabel
            control={
              <Checkbox
                checked={editUserFormData.is_unlimited_access}
                onChange={(e) => setEditUserFormData({
                  ...editUserFormData,
                  is_unlimited_access: e.target.checked,
                  access_expires_at: e.target.checked ? '' : editUserFormData.access_expires_at,
                })}
              />
            }
            label={t('iam.noneExpire')}
          />
          {!editUserFormData.is_unlimited_access && (
            <TextField
              fullWidth
              label={t('iam.accessExpiresAt')}
              type="datetime-local"
              value={editUserFormData.access_expires_at}
              onChange={(e) => setEditUserFormData({ ...editUserFormData, access_expires_at: e.target.value })}
              margin="normal"
              required
              InputLabelProps={{ shrink: true }}
            />
          )}
          <TextField
            fullWidth
            label={t('iam.localGroups')}
            value={editUserFormData.group_names}
            onChange={(e) => setEditUserFormData({ ...editUserFormData, group_names: e.target.value })}
            margin="normal"
            placeholder={t('iam.localGroupsPlaceholder')}
            helperText={t('iam.localGroupsHelper')}
          />
          {/* Active checkbox - Only show for AD users, not for local users */}
          {editingUser && editingUser.user_type !== 'local' && (
            <FormControlLabel
              control={
                <Checkbox
                  checked={editUserFormData.is_active}
                  onChange={(e) => setEditUserFormData({ ...editUserFormData, is_active: e.target.checked })}
                />
              }
              label={t('iam.isActive') || 'Active'}
            />
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => {
            setOpenEditUserDialog(false);
            setEditingUser(null);
            setEditUserFormData({
              username: '',
              email: '',
              role: 'none',
              is_active: true,
              is_unlimited_access: false,
              access_expires_at: '',
              group_names: '',
            });
          }}>
            {t('common.cancel')}
          </Button>
          <Button
            onClick={async () => {
              if (!editingUser) return;
              try {
                if (!editUserFormData.is_unlimited_access && !editUserFormData.access_expires_at) {
                  showSnackbar(t('iam.accessExpiresAtRequired'), 'error');
                  return;
                }
                const groupNames = editUserFormData.group_names
                  .split(',')
                  .map((g) => g.trim())
                  .filter(Boolean);
                if (groupNames.length > 1) {
                  showSnackbar(t('iam.localGroupsMaxOneError'), 'error');
                  return;
                }
                const payload = {
                  ...editUserFormData,
                  access_expires_at: editUserFormData.is_unlimited_access || !editUserFormData.access_expires_at
                    ? null
                    : new Date(editUserFormData.access_expires_at).toISOString(),
                  group_names: groupNames,
                };
                await api.put(`/iam/local-users/${editingUser.id}`, payload);
                showSnackbar(t('iam.userUpdated') || 'User updated successfully', 'success');
                setOpenEditUserDialog(false);
                setEditingUser(null);
                fetchUsers();
              } catch (error: any) {
                showSnackbar(error.response?.data?.detail || t('iam.userUpdateFailed') || 'Failed to update user', 'error');
              }
            }}
            variant="contained"
          >
            {t('common.save') || 'Save'}
          </Button>
        </DialogActions>
      </Dialog>

      {/* Delete User Dialog */}
      <Dialog
        open={openDeleteUserDialog}
        onClose={() => {
          setOpenDeleteUserDialog(false);
          setDeletingUser(null);
        }}
      >
        <DialogTitle>{t('iam.deleteUser') || 'Delete User'}</DialogTitle>
        <DialogContent>
          <Typography>
            {deletingUser && (
              <>
                {t('iam.deleteUserConfirm', { username: deletingUser.username }) || 
                `Are you sure you want to delete user "${deletingUser.username}"? This action cannot be undone.`}
              </>
            )}
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => {
            setOpenDeleteUserDialog(false);
            setDeletingUser(null);
          }}>
            {t('common.cancel')}
          </Button>
          <Button
            onClick={async () => {
              if (!deletingUser) return;
              try {
                await api.delete(`/iam/local-users/${deletingUser.id}`);
                showSnackbar(t('iam.userDeleted') || 'User deleted successfully', 'success');
                setOpenDeleteUserDialog(false);
                setDeletingUser(null);
                fetchUsers();
                fetchMFAUsers();
              } catch (error: any) {
                showSnackbar(error.response?.data?.detail || t('iam.userDeleteFailed') || 'Failed to delete user', 'error');
              }
            }}
            color="error"
            variant="contained"
          >
            {t('common.delete') || 'Delete'}
          </Button>
        </DialogActions>
      </Dialog>

      {/* Reset MFA Dialog */}
      <Dialog
        open={resetDialog.open}
        onClose={() => setResetDialog({ open: false, user: null })}
      >
        <DialogTitle>
          {t('iam.resetMfa') || 'Reset MFA'}
        </DialogTitle>
        <DialogContent>
          <Typography>
            {resetDialog.user && (
              <>
                {t('iam.resetMfaConfirm', { username: resetDialog.user.username }) || 
                `Are you sure you want to reset MFA for ${resetDialog.user.username}? The user will need to set up MFA again on next login.`}
              </>
            )}
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setResetDialog({ open: false, user: null })}>
            {t('common.cancel')}
          </Button>
          <Button onClick={handleResetMFA} color="error" variant="contained">
            {t('iam.reset') || 'Reset'}
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
};

export default IAMModule;
