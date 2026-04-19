/** License is usable only in these backend states */
const OK = new Set(['active', 'grace_period']);

export function requiresLicenseRecovery(status: string | null | undefined): boolean {
  if (status == null || status === '') return false;
  return !OK.has(String(status).toLowerCase());
}

export function canManageLicense(user: { role?: string; username?: string } | null): boolean {
  if (!user) return false;
  if (user.username?.toLowerCase() === 'root') return true;
  return user.role?.toLowerCase() === 'admin';
}

export function defaultHomePathForUser(user: { role?: string; username?: string } | null): string {
  if (!user) return '/login';
  if (user.role?.toLowerCase() === 'customer' && user.username?.toLowerCase() !== 'root') {
    return '/customer';
  }
  return '/admin';
}
