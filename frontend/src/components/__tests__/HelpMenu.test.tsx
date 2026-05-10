/**
 * Unit tests for HelpMenu component
 */
import React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import HelpMenu from '../HelpMenu';
import api from '../../services/api';

// Mock API
jest.mock('../../services/api', () => ({
  __esModule: true,
  default: {
    get: jest.fn(),
  },
}));

const mockApiGet = (api.get as jest.Mock);

// Mock LanguageContext
jest.mock('../../contexts/LanguageContext', () => ({
  useLanguage: () => ({
    language: 'en',
    setLanguage: jest.fn(),
    t: (key: string) => {
      const translations: Record<string, string> = {
        'help.title': 'Help',
        'help.setupGuides': 'Setup Guides',
        'help.ssoAdminGuide': 'SSO Admin Setup Guide',
        'help.ssoCustomerGuide': 'SSO Customer Setup Guide',
        'help.mfaGuide': 'MFA Setup Guide',
      };
      return translations[key] || key;
    },
  }),
}));

describe('HelpMenu', () => {
  const defaultProps = {
    collapsed: false,
    isCustomer: false,
  };

  beforeEach(() => {
    jest.clearAllMocks();
    // Default API response
    (mockApiGet as jest.Mock).mockResolvedValue({
      data: {
        app_name: 'dttAdvance platform',
        app_version: '1.1.0',
      },
    });
  });

  const renderComponent = (props = {}) => {
    return render(<HelpMenu {...defaultProps} {...props} />);
  };

  it('renders help icon and text when not collapsed', () => {
    renderComponent();
    
    expect(screen.getByText('Help')).toBeInTheDocument();
  });

  it('does not render text when collapsed', () => {
    renderComponent({ collapsed: true });
    
    // Help icon should still be visible, but text should not
    const helpText = screen.queryByText('Help');
    expect(helpText).not.toBeInTheDocument();
  });

  it('opens menu when clicked', async () => {
    const user = userEvent.setup();
    renderComponent();
    
    const helpButton = screen.getByText('Help').closest('div');
    if (helpButton) {
      await user.click(helpButton);
      
      await waitFor(() => {
        expect(screen.getByText('Setup Guides')).toBeInTheDocument();
      });
    }
  });

  it('displays app name and version when menu is open', async () => {
    const user = userEvent.setup();
    renderComponent();
    
    const helpButton = screen.getByText('Help').closest('div');
    if (helpButton) {
      await user.click(helpButton);
      
      await waitFor(() => {
        expect(screen.getByText('dttAdvance platform')).toBeInTheDocument();
        expect(screen.getByText(/Version/i)).toBeInTheDocument();
      });
    }
  });

  it('shows SSO admin and customer guides for admin users', async () => {
    const user = userEvent.setup();
    renderComponent({ isCustomer: false });

    const helpButton = screen.getByText('Help').closest('div');
    if (helpButton) {
      await user.click(helpButton);

      await waitFor(() => {
        expect(screen.getByText('SSO Admin Setup Guide')).toBeInTheDocument();
        expect(screen.getByText('SSO Customer Setup Guide')).toBeInTheDocument();
      });
    }
  });

  it('hides SSO guides for customer users', async () => {
    const user = userEvent.setup();
    renderComponent({ isCustomer: true });

    const helpButton = screen.getByText('Help').closest('div');
    if (helpButton) {
      await user.click(helpButton);

      await waitFor(() => {
        expect(screen.queryByText('SSO Admin Setup Guide')).not.toBeInTheDocument();
        expect(screen.queryByText('SSO Customer Setup Guide')).not.toBeInTheDocument();
      });
    }
  });

  it('shows MFA guide for all users', async () => {
    const user = userEvent.setup();
    renderComponent();
    
    const helpButton = screen.getByText('Help').closest('div');
    if (helpButton) {
      await user.click(helpButton);
      
      await waitFor(() => {
        expect(screen.getByText('MFA Setup Guide')).toBeInTheDocument();
      });
    }
  });

  it('handles API error gracefully', async () => {
    (mockApiGet as jest.Mock).mockRejectedValue(new Error('API Error'));
    
    renderComponent();
    
    // Component should still render with default values
    await waitFor(() => {
      expect(screen.getByText('Help')).toBeInTheDocument();
    });
  });
});

