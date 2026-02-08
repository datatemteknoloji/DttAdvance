/**
 * XSS Prevention - HTML Sanitization Utility
 * Uses DOMPurify to sanitize HTML content before setting innerHTML
 */
import DOMPurify from 'dompurify';

/**
 * Sanitize HTML string to prevent XSS attacks
 * @param dirty - Unsanitized HTML string
 * @param options - DOMPurify options (optional)
 * @returns Sanitized HTML string safe for innerHTML
 */
export const sanitizeHTML = (dirty: string, options?: DOMPurify.Config): string => {
  if (!dirty) {
    return '';
  }
  
  // Default options: Allow basic formatting but prevent scripts
  const defaultOptions: DOMPurify.Config = {
    ALLOWED_TAGS: ['div', 'span', 'p', 'br', 'strong', 'em', 'u', 'code', 'pre'],
    ALLOWED_ATTR: ['style', 'class', 'id', 'color'],
    ALLOW_DATA_ATTR: false,
    ...options,
  };
  
  return DOMPurify.sanitize(dirty, defaultOptions);
};

/**
 * Sanitize HTML and set it to an element's innerHTML safely
 * @param element - DOM element to set innerHTML
 * @param dirty - Unsanitized HTML string
 * @param options - DOMPurify options (optional)
 */
export const setSanitizedHTML = (
  element: HTMLElement | null,
  dirty: string,
  options?: DOMPurify.Config
): void => {
  if (!element) {
    return;
  }
  
  const sanitized = sanitizeHTML(dirty, options);
  element.innerHTML = sanitized;
};

/**
 * Clear element's innerHTML (safe wrapper)
 * @param element - DOM element to clear
 */
export const clearHTML = (element: HTMLElement | null): void => {
  if (element) {
    element.innerHTML = '';
  }
};

