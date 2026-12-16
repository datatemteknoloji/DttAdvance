/**
 * Runtime configuration
 *
 * Production imajı (nginx) derlenmiş statik dosyaları sunar; bu yüzden hostname/IP/port gibi
 * ortama özgü değerler build sırasında değil, konteyner AÇILIRKEN `/config.js` içine yazılır
 * (frontend/nginx/40-runtime-config.sh) ve `window.__APP_CONFIG__` olarak okunur.
 *
 * Öncelik: runtime (`window.__APP_CONFIG__`) → build-time (webpack DefinePlugin) → undefined.
 * Geliştirme sunucusunda (`npm start`) config.js boştur; davranış eskisi gibi build-time değerlerle sürer.
 */

type RuntimeConfig = Record<string, string | undefined>;

// DefinePlugin yalnızca `process.env.REACT_APP_*` ifadelerinin birebir yazımını değiştirir;
// bu yüzden her anahtar burada açıkça listelenir.
const buildTimeConfig: RuntimeConfig = {
  REACT_APP_API_URL: process.env.REACT_APP_API_URL,
  REACT_APP_BACKEND_PORT: process.env.REACT_APP_BACKEND_PORT,
  REACT_APP_FRONTEND_PORT: process.env.REACT_APP_FRONTEND_PORT,
  REACT_APP_GRAFANA_PORT: process.env.REACT_APP_GRAFANA_PORT,
  REACT_APP_HOSTNAME: process.env.REACT_APP_HOSTNAME,
  REACT_APP_IP: process.env.REACT_APP_IP,
  REACT_APP_DOMAIN: process.env.REACT_APP_DOMAIN,
};

export const getEnv = (key: string): string | undefined => {
  const runtime: RuntimeConfig =
    (typeof window !== 'undefined' && (window as unknown as { __APP_CONFIG__?: RuntimeConfig }).__APP_CONFIG__) || {};
  const runtimeValue = runtime[key];
  if (typeof runtimeValue === 'string' && runtimeValue !== '') {
    return runtimeValue;
  }
  return buildTimeConfig[key];
};
