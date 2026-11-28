import axios, { AxiosError, InternalAxiosRequestConfig } from 'axios';

export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, '') || 'http://localhost:8000';

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  withCredentials: true,
  timeout: 60000,
  headers: {
    'Content-Type': 'application/json',
  },
});

let refreshPromise: Promise<boolean> | null = null;
let onAuthExpired: (() => void) | null = null;

export function setAuthExpiredHandler(handler: () => void) {
  onAuthExpired = handler;
}

export function extractErrorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  if (axios.isAxiosError(err)) {
    const detail = (err.response?.data as { detail?: string } | undefined)?.detail;
    if (typeof detail === 'string' && detail.trim()) return detail;
    if (err.response?.status === 401) return 'Your session has expired. Please sign in again.';
    if (err.response?.status === 403) return 'You do not have permission to access this resource.';
    if (err.response?.status === 413) return 'File exceeds maximum allowed size.';
    if (err.message) return err.message;
  }
  if (err instanceof Error) return err.message;
  return 'An unexpected error occurred.';
}

async function tryRefreshSession(): Promise<boolean> {
  try {
    await axios.post(
      `${API_BASE_URL}/auth/refresh`,
      {},
      { withCredentials: true, timeout: 10000 },
    );
    return true;
  } catch {
    return false;
  }
}

apiClient.interceptors.response.use(
  (res) => res,
  async (error: AxiosError) => {
    const original = error.config as (InternalAxiosRequestConfig & { _retry?: boolean }) | undefined;
    const url = original?.url || '';

    // Never attempt token refresh on auth/guest endpoints themselves
    const skipRefresh =
      url.includes('/auth/login') ||
      url.includes('/auth/register') ||
      url.includes('/auth/refresh') ||
      url.includes('/auth/logout') ||
      url.includes('/guest/session');

    if (error.response?.status === 401 && original && !original._retry && !skipRefresh) {
      original._retry = true;
      if (!refreshPromise) {
        refreshPromise = tryRefreshSession().finally(() => {
          refreshPromise = null;
        });
      }
      const ok = await refreshPromise;
      if (ok) {
        return apiClient(original);
      }
      onAuthExpired?.();
    }

    return Promise.reject(
      new ApiError(extractErrorMessage(error), error.response?.status || 500),
    );
  },
);
