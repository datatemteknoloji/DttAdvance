/**
 * Faz 1 stabilizasyon: 500ms hot-path polling yerine daha seyrek kontroller.
 * Cross-tab senkron için `storage` event'leri kullanılmaya devam eder.
 */
/** Auth / ProtectedRoute / Dashboard: aynı sekmede token & rol tutarlılığı */
export const TOKEN_STALE_CHECK_MS = 5000;

/** AdminDashboard: snackbar geçmişi (aynı sekme localStorage yazımları için yedek) */
export const SNACKBAR_HISTORY_SYNC_MS = 4000;

/** LanguageContext / ThemeContext: token ile dil/tema yükleme aynası */
export const TOKEN_MIRROR_POLL_MS = 3000;
