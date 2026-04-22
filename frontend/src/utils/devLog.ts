/**
 * Production'da hot-path log gürültüsünü azaltmak için: yalnızca development'ta verbose log.
 */
export const isDevVerboseLogging =
  typeof process !== 'undefined' && process.env.NODE_ENV === 'development';

export function devLog(...args: unknown[]): void {
  if (isDevVerboseLogging) {
    // eslint-disable-next-line no-console
    console.log(...args);
  }
}

export function devWarn(...args: unknown[]): void {
  if (isDevVerboseLogging) {
    // eslint-disable-next-line no-console
    console.warn(...args);
  }
}
