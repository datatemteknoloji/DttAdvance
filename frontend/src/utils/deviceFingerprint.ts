/**
 * Device Fingerprinting Utility
 * Generates a unique fingerprint for the current device/browser
 */

export interface DeviceFingerprintData {
  user_agent: string;
  screen_resolution: string;
  timezone: string;
  language: string;
  platform: string;
  canvas_hash?: string;
  webgl_hash?: string;
}

/**
 * Generate device fingerprint data
 */
export function generateDeviceFingerprint(): DeviceFingerprintData {
  const fingerprint: DeviceFingerprintData = {
    user_agent: navigator.userAgent || '',
    screen_resolution: `${window.screen.width}x${window.screen.height}`,
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || '',
    language: navigator.language || '',
    platform: navigator.platform || '',
  };

  // Try to get canvas fingerprint (if available)
  try {
    const canvas = document.createElement('canvas');
    const ctx = canvas.getContext('2d');
    if (ctx) {
      ctx.textBaseline = 'top';
      ctx.font = '14px Arial';
      ctx.fillText('Device fingerprint', 2, 2);
      const canvasData = canvas.toDataURL();
      // Simple hash of canvas data (first 100 chars)
      fingerprint.canvas_hash = canvasData.substring(0, 100);
    }
  } catch (e) {
    // Canvas fingerprinting not available or blocked
  }

  // Try to get WebGL fingerprint (if available)
  try {
    const canvas = document.createElement('canvas');
    const gl =
      (canvas.getContext('webgl') ?? canvas.getContext('experimental-webgl')) as WebGLRenderingContext | null;
    if (gl) {
      const debugInfo = gl.getExtension('WEBGL_debug_renderer_info');
      if (debugInfo) {
        const vendor = gl.getParameter(debugInfo.UNMASKED_VENDOR_WEBGL);
        const renderer = gl.getParameter(debugInfo.UNMASKED_RENDERER_WEBGL);
        fingerprint.webgl_hash = `${vendor}|${renderer}`;
      }
    }
  } catch (e) {
    // WebGL fingerprinting not available or blocked
  }

  return fingerprint;
}

