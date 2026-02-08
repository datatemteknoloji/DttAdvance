import React, { useState } from 'react';
import { Box, Tooltip } from '@mui/material';
import { useTheme } from '@mui/material/styles';

interface OSIconProps {
  osVersion: string | null;
  size?: number;
}

// OS türünü tespit eden fonksiyon
const detectOSType = (osVersion: string | null): string | null => {
  if (!osVersion) return null;
  
  const osLower = osVersion.toLowerCase();
  
  // RedHat / RHEL
  if (osLower.includes('red hat') || osLower.includes('rhel') || osLower.includes('redhat')) {
    return 'redhat';
  }
  
  // Ubuntu
  if (osLower.includes('ubuntu')) {
    return 'ubuntu';
  }
  
  // Windows
  if (osLower.includes('windows') || osLower.includes('microsoft windows') || osLower.includes('win server')) {
    return 'windows';
  }
  
  // CentOS
  if (osLower.includes('centos')) {
    return 'centos';
  }
  
  // SUSE / SLES
  if (osLower.includes('suse') || osLower.includes('sles')) {
    return 'suse';
  }
  
  // Debian
  if (osLower.includes('debian')) {
    return 'debian';
  }
  
  // Oracle Linux (oracle linux kontrolü önce gelmeli, çünkü oracle genel bir kelime)
  if (osLower.includes('oracle linux')) {
    return 'oracle';
  }
  
  // VMware ESXi
  if (osLower.includes('vmware esxi') || osLower.includes('esxi')) {
    return 'esxi';
  }
  
  // Generic Linux (diğer Linux dağıtımları)
  if (osLower.includes('linux')) {
    return 'linux';
  }
  
  return null;
};

// OS Icon Component
const OSIcon: React.FC<OSIconProps> = ({ osVersion, size = 24 }) => {
  const [imgError, setImgError] = useState(false);
  const theme = useTheme();
  const osType = detectOSType(osVersion);
  
  if (!osType) {
    return null;
  }
  
  // Icon path mapping (using public assets)
  const iconPaths: Record<string, string> = {
    redhat: '/assets/os-icons/redhat.svg',
    ubuntu: '/assets/os-icons/ubuntu.svg',
    windows: '/assets/os-icons/windows.svg',
    centos: '/assets/os-icons/centos.svg',
    suse: '/assets/os-icons/suse.svg',
    debian: '/assets/os-icons/debian.svg',
    oracle: '/assets/os-icons/oracle.svg',
    esxi: '/assets/os-icons/esxi.svg',
    linux: '/assets/os-icons/linux.svg',
  };
  
  const iconPath = iconPaths[osType];
  
  if (!iconPath) {
    return null;
  }
  
  // OS display name mapping
  const osNames: Record<string, string> = {
    redhat: 'Red Hat Enterprise Linux',
    ubuntu: 'Ubuntu',
    windows: 'Windows',
    centos: 'CentOS',
    suse: 'SUSE Linux Enterprise',
    debian: 'Debian',
    oracle: 'Oracle Linux',
    esxi: 'VMware ESXi',
    linux: 'Linux',
  };
  
  const osName = osNames[osType] || osType;
  
  // Dark mode'da icon'ları daha parlak yapmak için CSS filter
  const isDarkMode = theme.palette.mode === 'dark';
  
  // Icon yüklenemezse görünmez olur (hata vermez)
  if (imgError) {
    return null;
  }
  
  return (
    <Tooltip title={osName} arrow>
      <Box
        component="img"
        src={iconPath}
        alt={osName}
        onError={() => setImgError(true)}
        sx={{
          width: size,
          height: size,
          objectFit: 'contain',
          verticalAlign: 'middle',
          marginRight: 0.5,
          // Dark mode'da icon'ları daha parlak, kontrastlı ve canlı yap
          // Bazı icon'lar koyu renkli (CentOS mor, Debian koyu kırmızı) olduğu için daha güçlü filter
          filter: isDarkMode 
            ? 'brightness(1.6) contrast(1.4) saturate(1.4) drop-shadow(0 0 2px rgba(255, 255, 255, 0.15))' 
            : 'none',
          opacity: isDarkMode ? 1 : 1,
          transition: 'filter 0.2s ease-in-out',
        }}
      />
    </Tooltip>
  );
};

export default OSIcon;

