import React, { useRef, useEffect } from 'react';
import * as ContextMenu from '@radix-ui/react-context-menu';
import { styled, Theme } from '@mui/material/styles';
import { Tooltip } from '@mui/material';
import { useLanguage } from '../../contexts/LanguageContext';
import {
  PowerSettingsNew as PowerIcon,
  RestartAlt as RestartIcon,
  CameraAlt as SnapshotIcon,
  Computer as ConsoleIcon,
  InsertDriveFile as ISOMountIcon,
  CloudUpload as ISOUploadIcon,
  Refresh as RefreshIcon,
  Terminal as TerminalIcon,
  OpenInNew as OpenInNewIcon,
  Visibility as VisibilityIcon,
} from '@mui/icons-material';

interface VM {
  id: number;
  name: string;
  vcenter_name: string | null;
  ip_address: string | null;
  power_state: string;
  cpu_count: number;
  memory_mb: number;
  disk_count?: number | null;
  disk_total_gb?: number | null;
  os_version: string | null;
  tags: any[];
  iso_mounted?: boolean;
  iso_mounted_path?: string | null;
}

interface VMContextMenuProps {
  vm: VM;
  children: React.ReactElement;
  onPowerAction: (action: string) => void;
  onRefreshVM: () => void;
  onSnapshot: () => void;
  onConsole: (type: 'text' | 'vmrc' | 'html5') => void;
  onExistingISOMountOpen: () => void;
  onISOUploadOpen: () => void;
  onDisconnectISO?: () => void;
  onSummary?: () => void;
  onSelectVM: (vm: VM) => void;
  onSelectVmMountedIso: (iso: { mounted: boolean; iso_name?: string | null }) => void;
  onHTML5Console?: () => void;
  onOpenChange?: (open: boolean) => void;
  hostPermissions?: {
    console: boolean;
    power: boolean;
    iso: boolean;
    snapshot: boolean;
  };
  vmId?: number; // VM ID'yi prop olarak al (open prop'u kontrol etmek için)
}

// Radix UI Styled Components
const ContextMenuRootAny = ContextMenu.Root as any;
const StyledContextMenuContent = styled(ContextMenu.Content)(({ theme }: { theme: Theme }) => ({
  minWidth: 220,
  backgroundColor: theme.palette.background.paper,
  borderRadius: theme.shape.borderRadius,
  padding: '4px',
  boxShadow: theme.shadows[8],
  border: `1px solid ${theme.palette.divider}`,
  zIndex: theme.zIndex.modal,
}));

const StyledContextMenuItem = styled(ContextMenu.Item)(({ theme }: { theme: Theme }) => ({
  fontSize: theme.typography.body2.fontSize,
  lineHeight: '1.5',
  borderRadius: theme.shape.borderRadius,
  display: 'flex',
  alignItems: 'center',
  padding: '8px 12px',
  position: 'relative',
  userSelect: 'none',
  outline: 'none',
  cursor: 'pointer',
  color: theme.palette.text.primary,
  '&[data-disabled]': {
    color: theme.palette.action.disabled,
    pointerEvents: 'none',
  },
  '&[data-highlighted]': {
    backgroundColor: theme.palette.action.hover,
  },
  '& svg': {
    marginRight: theme.spacing(1),
  },
}));

const StyledContextMenuSubContent = styled(ContextMenu.SubContent)(({ theme }: { theme: Theme }) => ({
  minWidth: 220,
  backgroundColor: theme.palette.background.paper,
  borderRadius: theme.shape.borderRadius,
  padding: '4px',
  boxShadow: theme.shadows[8],
  border: `1px solid ${theme.palette.divider}`,
  marginLeft: '4px',
}));

const StyledContextMenuSubTrigger = styled(ContextMenu.SubTrigger)(({ theme }: { theme: Theme }) => ({
  fontSize: theme.typography.body2.fontSize,
  lineHeight: '1.5',
  borderRadius: theme.shape.borderRadius,
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'space-between',
  padding: '8px 12px',
  position: 'relative',
  userSelect: 'none',
  outline: 'none',
  cursor: 'pointer',
  color: theme.palette.text.primary,
  '&[data-disabled]': {
    color: theme.palette.action.disabled,
    pointerEvents: 'none',
  },
  '&[data-highlighted]': {
    backgroundColor: theme.palette.action.hover,
  },
  '& svg': {
    marginRight: theme.spacing(1),
  },
  '&[data-state="open"]': {
    backgroundColor: theme.palette.action.selected,
  },
}));

const VMContextMenu: React.FC<VMContextMenuProps> = ({
  vm,
  children,
  onPowerAction,
  onRefreshVM,
  onSnapshot,
  onConsole,
  onExistingISOMountOpen,
  onISOUploadOpen,
  onDisconnectISO,
  onSummary,
  onSelectVM,
  onSelectVmMountedIso,
  onHTML5Console,
  onOpenChange,
  hostPermissions = { console: true, power: true, iso: true, snapshot: true },
  vmId,
}) => {
  const { t } = useLanguage();
  const longPressTimerRef = useRef<NodeJS.Timeout | null>(null);
  const touchStartPosRef = useRef<{ x: number; y: number } | null>(null);
  const menuContentRef = useRef<HTMLDivElement | null>(null);
  const LONG_PRESS_DURATION = 500; // 500ms
  const TOUCH_MOVE_THRESHOLD = 10; // 10px

  // Long-press desteği için touch event handler'ları
  const handleTouchStart = (e: React.TouchEvent) => {
    const touch = e.touches[0];
    touchStartPosRef.current = { x: touch.clientX, y: touch.clientY };

    longPressTimerRef.current = setTimeout(() => {
      // Long-press algılandı, context menu'yu aç
      e.preventDefault();
      onSelectVM(vm);
      if (vm.iso_mounted) {
        const isoName = vm.iso_mounted_path?.split('/').pop() || vm.iso_mounted_path || null;
        onSelectVmMountedIso({ mounted: true, iso_name: isoName });
      } else {
        onSelectVmMountedIso({ mounted: false });
      }
      if (onOpenChange) {
        onOpenChange(true);
      }
      // Context menu'yu programatik olarak açmak için
      // Radix UI'nin open prop'unu kullanıyoruz
    }, LONG_PRESS_DURATION);
  };

  const handleTouchMove = (e: React.TouchEvent) => {
    if (!touchStartPosRef.current || !longPressTimerRef.current) return;

    const touch = e.touches[0];
    const deltaX = Math.abs(touch.clientX - touchStartPosRef.current.x);
    const deltaY = Math.abs(touch.clientY - touchStartPosRef.current.y);

    // Kullanıcı çok fazla hareket ettirdiyse long-press'i iptal et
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


  // Children'a touch event handler'larını ekle
  const childrenWithProps = React.cloneElement(children, {
    onTouchStart: handleTouchStart,
    onTouchMove: handleTouchMove,
    onTouchEnd: handleTouchEnd,
    onTouchCancel: handleTouchCancel,
  });

  // Radix UI ContextMenu'un kendi API'sini kullanarak scroll event'lerini yakala
  const handleOpenChange = (isOpen: boolean) => {
    if (onOpenChange) {
      onOpenChange(isOpen);
    }
    if (isOpen) {
      onSelectVM(vm);
      if (vm.iso_mounted) {
        const isoName = vm.iso_mounted_path?.split('/').pop() || vm.iso_mounted_path || null;
        onSelectVmMountedIso({ mounted: true, iso_name: isoName });
      } else {
        onSelectVmMountedIso({ mounted: false });
      }
    }
  };

  // Scroll event listener'ları kaldırıldı - sadece scroll'un çalışması yeterli

  // Radix UI ContextMenu'un internal state'i ile çakışmayı önlemek için
  // open prop'unu kaldırıp uncontrolled mode kullanıyoruz
  // State'i sadece onOpenChange ile yönetiyoruz
  return (
    <ContextMenuRootAny
      onOpenChange={handleOpenChange}
      modal={false}
    >
      <ContextMenu.Trigger asChild>
        {childrenWithProps}
      </ContextMenu.Trigger>
      <ContextMenu.Portal>
        <StyledContextMenuContent>
          <ContextMenu.Sub>
            <StyledContextMenuSubTrigger disabled={!hostPermissions.power}>
              <PowerIcon /> {t('vmList.power')}
              <OpenInNewIcon sx={{ ml: 'auto', fontSize: 'small' }} />
            </StyledContextMenuSubTrigger>
            <ContextMenu.Portal>
              <StyledContextMenuSubContent>
                <StyledContextMenuItem 
                  onClick={() => { onPowerAction('power_on'); }}
                  disabled={vm.power_state === 'poweredOn'}
                >
                  <PowerIcon /> {t('vmList.powerOn')}
                </StyledContextMenuItem>
                <StyledContextMenuItem 
                  onClick={() => { onPowerAction('power_off'); }}
                  disabled={vm.power_state !== 'poweredOn'}
                >
                  <PowerIcon /> {t('vmList.powerOff')}
                </StyledContextMenuItem>
                <StyledContextMenuItem 
                  onClick={() => { onPowerAction('shutdown_guest'); }}
                  disabled={vm.power_state !== 'poweredOn'}
                >
                  <PowerIcon /> {t('vmList.shutdownGuest')}
                </StyledContextMenuItem>
                <StyledContextMenuItem 
                  onClick={() => { onPowerAction('hard_stop'); }}
                  disabled={vm.power_state !== 'poweredOn'}
                >
                  <PowerIcon /> {t('vmList.hardStop')}
                </StyledContextMenuItem>
                <StyledContextMenuItem 
                  onClick={() => { onPowerAction('reset'); }}
                  disabled={vm.power_state !== 'poweredOn'}
                >
                  <PowerIcon /> {t('vmList.reset')}
                </StyledContextMenuItem>
                <StyledContextMenuItem 
                  onClick={() => { onPowerAction('restart_guest'); }}
                  disabled={vm.power_state !== 'poweredOn'}
                >
                  <RestartIcon /> {t('vmList.restartGuest')}
                </StyledContextMenuItem>
              </StyledContextMenuSubContent>
            </ContextMenu.Portal>
          </ContextMenu.Sub>
          <StyledContextMenuItem onClick={() => {
            onSelectVM(vm);
            onRefreshVM();
          }}>
            <RefreshIcon /> {t('common.refresh')}
          </StyledContextMenuItem>
          <StyledContextMenuItem 
            onClick={() => {
              onSelectVM(vm);
              onSnapshot();
            }}
            disabled={!hostPermissions.snapshot}
          >
            <SnapshotIcon /> {t('vmList.snapshot')}
          </StyledContextMenuItem>
          <ContextMenu.Sub>
            <StyledContextMenuSubTrigger
              disabled={vm.power_state !== 'poweredOn' || !hostPermissions.console}
            >
              <ConsoleIcon /> {t('vmList.console')}
              <OpenInNewIcon sx={{ ml: 'auto', fontSize: 'small' }} />
            </StyledContextMenuSubTrigger>
            <ContextMenu.Portal>
              <StyledContextMenuSubContent>
                <StyledContextMenuItem 
                  onClick={() => {
                    onSelectVM(vm);
                    onConsole('vmrc');
                  }}
                  disabled={!hostPermissions.console}
                >
                  <OpenInNewIcon /> {t('vmList.vmrcConsole')}
                </StyledContextMenuItem>
                {onHTML5Console && (
                  <StyledContextMenuItem onClick={() => {
                    onSelectVM(vm);
                    onHTML5Console();
                  }}
                  disabled={!hostPermissions.console}
                  >
                    <OpenInNewIcon /> {t('vmList.html5Console')}
                  </StyledContextMenuItem>
                )}
              </StyledContextMenuSubContent>
            </ContextMenu.Portal>
          </ContextMenu.Sub>
          {onSummary && (
            <StyledContextMenuItem onClick={() => {
              onSelectVM(vm);
              onSummary();
            }}>
              <VisibilityIcon /> {t('vmList.summary')}
            </StyledContextMenuItem>
          )}
          <Tooltip
            title={
              vm.iso_mounted && vm.power_state === 'poweredOn'
                ? 'Bir ISO mounted durumdadır. VM power off duruma getirilerek yeni ISO mount sağlanabilir.'
                : !hostPermissions.iso
                ? 'ISO yetkisi yok'
                : ''
            }
            placement="left"
            arrow
            disableInteractive
          >
            <span>
              <StyledContextMenuItem 
                onClick={() => {
                  onSelectVM(vm);
                  onExistingISOMountOpen();
                }}
                disabled={(vm.iso_mounted && vm.power_state === 'poweredOn') || !hostPermissions.iso}
              >
                <ISOMountIcon /> {t('vmList.connectISO')}
              </StyledContextMenuItem>
            </span>
          </Tooltip>
          <Tooltip
            title={t('vmList.uploadISOTooltip')}
            placement="left"
            arrow
            disableInteractive
          >
            <span>
              <StyledContextMenuItem 
                onClick={() => {
                  onSelectVM(vm);
                  onISOUploadOpen();
                }}
                disabled={!hostPermissions.iso}
              >
                <ISOUploadIcon /> {t('vmList.uploadISO')}
              </StyledContextMenuItem>
            </span>
          </Tooltip>
          {onDisconnectISO && vm.iso_mounted && (
            <Tooltip
              title={!hostPermissions.iso ? t('vmList.isoPermissionDenied') || 'ISO yetkisi yok' : ''}
              placement="left"
              arrow
              disableInteractive
            >
              <span>
                <StyledContextMenuItem 
                  onClick={() => {
                    onSelectVM(vm);
                    onDisconnectISO();
                  }}
                  disabled={!hostPermissions.iso}
                >
                  <ISOMountIcon /> {t('vmList.disconnectISO')}
                </StyledContextMenuItem>
              </span>
            </Tooltip>
          )}
        </StyledContextMenuContent>
      </ContextMenu.Portal>
    </ContextMenuRootAny>
  );
};

export default VMContextMenu;

