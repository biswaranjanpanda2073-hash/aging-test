import type { AuthUser, UserRole } from './types';

const TOKEN_KEY = 'tohands_auth_token';
const USER_KEY = 'tohands_auth_user';
const AUTH_EVENT = 'tohands-auth-changed';

export interface AuthSession {
  token: string;
  user: AuthUser;
}

export function getAuthToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function getStoredUser(): AuthUser | null {
  try {
    const raw = localStorage.getItem(USER_KEY);
    if (!raw) return null;
    return JSON.parse(raw) as AuthUser;
  } catch {
    return null;
  }
}

export function saveAuthSession(token: string, user: AuthUser): void {
  try {
    localStorage.setItem(TOKEN_KEY, token);
    localStorage.setItem(USER_KEY, JSON.stringify(user));
  } catch {
    /* ignore storage errors */
  }
  window.dispatchEvent(new CustomEvent(AUTH_EVENT));
}

export function clearAuthSession(): void {
  try {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
  } catch {
    /* ignore storage errors */
  }
  window.dispatchEvent(new CustomEvent(AUTH_EVENT));
}

export function subscribeAuthChange(cb: () => void): () => void {
  window.addEventListener(AUTH_EVENT, cb);
  return () => window.removeEventListener(AUTH_EVENT, cb);
}

export function canManageUsers(role?: UserRole | null): boolean {
  return role === 'admin';
}

export function canDeleteDevice(role?: UserRole | null): boolean {
  return role === 'admin' || role === 'supervisor';
}

export function canRestartDevice(role?: UserRole | null): boolean {
  return role === 'admin' || role === 'supervisor' || role === 'quality';
}

export function canExportExcel(role?: UserRole | null): boolean {
  return role === 'admin' || role === 'supervisor' || role === 'quality';
}

export function formatRoleLabel(role: UserRole): string {
  switch (role) {
    case 'admin':
      return 'Admin';
    case 'supervisor':
      return 'Supervisor';
    case 'quality':
      return 'Quality';
    case 'operator':
      return 'Operator';
    default:
      return role;
  }
}
