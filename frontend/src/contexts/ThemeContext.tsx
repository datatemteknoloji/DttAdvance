import React, { createContext, useContext, useState, useEffect, ReactNode } from 'react';
import { ThemeProvider as MUIThemeProvider, createTheme, Theme } from '@mui/material/styles';
import CssBaseline from '@mui/material/CssBaseline';
import api from '../services/api';
import { TOKEN_MIRROR_POLL_MS } from '../config/appTimers';

type ThemeMode = 'light' | 'dark' | 'system';

interface ThemeContextType {
  mode: ThemeMode;
  theme: Theme;
  setMode: (mode: ThemeMode) => void;
  actualMode: 'light' | 'dark';
}

const ThemeContext = createContext<ThemeContextType | undefined>(undefined);

export const useTheme = () => {
  const context = useContext(ThemeContext);
  if (!context) {
    throw new Error('useTheme must be used within a ThemeProvider');
  }
  return context;
};

// System preference'ı kontrol et
const getSystemPreference = (): 'light' | 'dark' => {
  if (typeof window !== 'undefined' && window.matchMedia) {
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }
  return 'light';
};

// LocalStorage'dan tema tercihini al
const getStoredTheme = (): ThemeMode => {
  if (typeof window !== 'undefined') {
    const stored = localStorage.getItem('themeMode');
    if (stored === 'light' || stored === 'dark' || stored === 'system') {
      return stored as ThemeMode;
    }
  }
  return 'light';
};

// Dark mode teması
const createDarkTheme = () => {
  return createTheme({
    palette: {
      mode: 'dark',
      primary: {
        main: '#90caf9',
        light: '#e3f2fd',
        dark: '#42a5f5',
        contrastText: '#000',
      },
      secondary: {
        main: '#ce93d8',
        light: '#f3e5f5',
        dark: '#ab47bc',
        contrastText: '#000',
      },
      background: {
        default: '#0d1117',
        paper: '#161b22',
      },
      text: {
        primary: '#e6edf3',
        secondary: 'rgba(230, 237, 243, 0.7)',
      },
      error: {
        main: '#f85149',
      },
      warning: {
        main: '#d29922',
      },
      info: {
        main: '#58a6ff',
      },
      success: {
        main: '#3fb950',
      },
      divider: 'rgba(230, 237, 243, 0.12)',
      action: {
        hover: 'rgba(230, 237, 243, 0.08)',
        selected: 'rgba(230, 237, 243, 0.12)',
      },
    },
    components: {
      MuiPaper: {
        styleOverrides: {
          root: {
            backgroundImage: 'none',
            border: '1px solid rgba(230, 237, 243, 0.1)',
          },
        },
      },
      MuiAppBar: {
        styleOverrides: {
          root: {
            backgroundImage: 'none',
            borderBottom: '1px solid rgba(230, 237, 243, 0.1)',
          },
        },
      },
      MuiDrawer: {
        styleOverrides: {
          paper: {
            borderRight: '1px solid rgba(230, 237, 243, 0.1)',
          },
        },
      },
      MuiTable: {
        styleOverrides: {
          root: {
            borderColor: 'rgba(230, 237, 243, 0.1)',
          },
        },
      },
      MuiTableCell: {
        styleOverrides: {
          root: {
            borderColor: 'rgba(230, 237, 243, 0.1)',
          },
        },
      },
      MuiChip: {
        styleOverrides: {
          root: {
            backgroundColor: 'rgba(230, 237, 243, 0.1)',
          },
        },
      },
      MuiButton: {
        styleOverrides: {
          root: {
            textTransform: 'none',
          },
        },
      },
    },
  });
};

// Light mode teması (mevcut)
const createLightTheme = () => {
  return createTheme({
    palette: {
      mode: 'light',
    },
    components: {
      MuiButton: {
        styleOverrides: {
          root: {
            textTransform: 'none',
          },
        },
      },
    },
  });
};

interface ThemeProviderProps {
  children: ReactNode;
}

export const ThemeProvider: React.FC<ThemeProviderProps> = ({ children }) => {
  const [mode, setModeState] = useState<ThemeMode>(getStoredTheme);
  const [systemPreference, setSystemPreference] = useState<'light' | 'dark'>(getSystemPreference);
  const [isLoadingProfile, setIsLoadingProfile] = useState(false);

  // Profile'dan tema ayarını yükle
  const loadThemeFromProfile = async () => {
    const token = localStorage.getItem('token');
    if (!token) {
      // Token yoksa varsayılan tema kullan
      return;
    }

    try {
      setIsLoadingProfile(true);
      const response = await api.get('/profile/me');
      const profileTheme = response.data?.theme_mode;
      
      if (profileTheme && (profileTheme === 'light' || profileTheme === 'dark' || profileTheme === 'system')) {
        setModeState(profileTheme as ThemeMode);
        if (typeof window !== 'undefined') {
          localStorage.setItem('themeMode', profileTheme);
        }
      }
    } catch (error) {
      // Profile yüklenemezse (401, network error, vb.) sessizce devam et
      console.debug('Failed to load theme from profile:', error);
    } finally {
      setIsLoadingProfile(false);
    }
  };

  // Token değişikliklerini dinle (login/logout)
  useEffect(() => {
    const checkTokenAndLoadTheme = () => {
      const token = localStorage.getItem('token');
      if (token) {
        // Token varsa profile'dan tema yükle
        loadThemeFromProfile();
      } else {
        // Token yoksa varsayılan tema kullan (localStorage'dan)
        const stored = getStoredTheme();
        setModeState(stored);
      }
    };

    // İlk yükleme
    checkTokenAndLoadTheme();

    // Token değişikliklerini dinle (storage event - cross-tab)
    const handleStorageChange = (e: StorageEvent) => {
      if (e.key === 'token') {
        checkTokenAndLoadTheme();
      }
    };

    window.addEventListener('storage', handleStorageChange);

    // Token değişikliklerini periyodik kontrol et (same-tab)
    const interval = setInterval(() => {
      const currentToken = localStorage.getItem('token');
      const previousToken = localStorage.getItem('_previous_theme_token');
      
      if (currentToken !== previousToken) {
        localStorage.setItem('_previous_theme_token', currentToken || '');
        checkTokenAndLoadTheme();
      }
    }, TOKEN_MIRROR_POLL_MS);

    return () => {
      window.removeEventListener('storage', handleStorageChange);
      clearInterval(interval);
    };
  }, []);

  // System preference değişikliklerini dinle
  useEffect(() => {
    if (typeof window !== 'undefined' && window.matchMedia) {
      const mediaQuery = window.matchMedia('(prefers-color-scheme: dark)');
      const handleChange = (e: MediaQueryListEvent) => {
        setSystemPreference(e.matches ? 'dark' : 'light');
      };

      // Modern browsers
      if (mediaQuery.addEventListener) {
        mediaQuery.addEventListener('change', handleChange);
        return () => mediaQuery.removeEventListener('change', handleChange);
      } else {
        // Fallback for older browsers
        mediaQuery.addListener(handleChange);
        return () => mediaQuery.removeListener(handleChange);
      }
    }
  }, []);

  // Gerçek tema modunu hesapla
  const actualMode: 'light' | 'dark' = mode === 'system' ? systemPreference : mode;

  // Tema oluştur
  const theme = actualMode === 'dark' ? createDarkTheme() : createLightTheme();

  // Tema modunu değiştir ve localStorage'a kaydet
  const setMode = (newMode: ThemeMode) => {
    setModeState(newMode);
    if (typeof window !== 'undefined') {
      localStorage.setItem('themeMode', newMode);
    }
  };

  const value: ThemeContextType = {
    mode,
    theme,
    setMode,
    actualMode,
  };

  return (
    <ThemeContext.Provider value={value}>
      <MUIThemeProvider theme={theme}>
        <CssBaseline />
        {children}
      </MUIThemeProvider>
    </ThemeContext.Provider>
  );
};

