/**
 * api.ts  -  Firebase-backend edition
 *
 * All requests go to relative  /api/...  URLs which Firebase Hosting rewrites
 * to the Cloud Function.  No Supabase client, no VITE_BACKEND_URL, no port 8000.
 */
import type { Action, AuthUser, Device, Reading, UserRole } from './types';
import { clearAuthSession, getAuthToken } from './authStore';

export class ApiError extends Error {
  status: number;
  constructor(message: string, status = 0) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

export const API_BASE = (
  (import.meta.env.VITE_API_URL as string | undefined) ||
  (import.meta.env.PROD ? 'https://aging-test.onrender.com/api' : '/api')
).replace(/\/+$/, '');

async function _fetch<T>(
  path: string,
  options: RequestInit = {},
  signal?: AbortSignal,
): Promise<T> {
  const cleanPath = path.startsWith('/') ? path : `/${path}`;
  const url = `${API_BASE}${cleanPath}`;
  const token = getAuthToken();
  const headers = new Headers(options.headers || {});
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  const res = await fetch(url, { ...options, headers, signal });
  if (!res.ok) {
    if (res.status === 401 && !cleanPath.startsWith('/auth/login')) {
      clearAuthSession();
    }
    let msg = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (body?.error) {
        msg = body.error;
      } else if (body?.detail) {
        msg = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail);
      }
    } catch { /* ignore */ }
    throw new ApiError(msg, res.status);
  }
  return res.json() as Promise<T>;
}

// ── Generic API helper (called by App.tsx) ────────────────────────────────────
export async function api<T>(
  path: string,
  body?: unknown,
  signal?: AbortSignal,
  method?: string,
): Promise<T> {
  const cleanPath = path.startsWith('/api') ? path.substring(4) : path;
  const verb = (method || (body === undefined ? 'GET' : 'POST')).toUpperCase();
  const options: RequestInit = { method: verb };
  if (body !== undefined) {
    options.headers = { 'Content-Type': 'application/json' };
    options.body = JSON.stringify(body);
  }
  return _fetch<T>(cleanPath, options, signal);
}

// ── Submit a reading for a given action ──────────────────────────────────────
export async function submit(
  action: Action,
  reading: Reading,
  target?: string,
): Promise<Device> {
  const serial = reading.serial_number;
  if (target && target !== serial) {
    throw new ApiError('Serial mismatch. Capture the selected device.', 409);
  }
  // reading already has capture_token set by the Scanner/App
  return _fetch<Device>(`/readings/${action}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(reading),
  });
}

// ── Auth & User Management APIs ──────────────────────────────────────────────
export async function loginWithPin(username: string, pin: string): Promise<{ token: string; user: AuthUser }> {
  return _fetch<{ token: string; user: AuthUser }>('/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, pin }),
  });
}

export async function fetchUsers(): Promise<AuthUser[]> {
  const res = await _fetch<{ users: AuthUser[] }>('/admin/users');
  return res.users || [];
}

export async function createUser(payload: {
  username: string;
  full_name: string;
  role: UserRole;
  pin: string;
}): Promise<AuthUser> {
  const res = await _fetch<{ user: AuthUser }>('/admin/users', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return res.user;
}

export async function updateUser(
  userId: number,
  payload: { full_name?: string; role?: UserRole; is_active?: boolean; pin?: string },
): Promise<AuthUser> {
  const res = await _fetch<{ user: AuthUser }>(`/admin/users/${userId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return res.user;
}
