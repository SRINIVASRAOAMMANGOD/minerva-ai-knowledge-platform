import { apiClient } from './client';
import type { AuthResponse, GuestSession, User } from '../types/api';

export const authApi = {
  register: async (payload: { email: string; password: string; full_name?: string }) => {
    const { data } = await apiClient.post<AuthResponse>('/auth/register', payload);
    return data;
  },

  login: async (payload: { email: string; password: string }) => {
    const { data } = await apiClient.post<AuthResponse>('/auth/login', payload);
    return data;
  },

  logout: async () => {
    await apiClient.post('/auth/logout', {});
  },

  getMe: async () => {
    const { data } = await apiClient.get<User>('/auth/me');
    return data;
  },

  updateMe: async (payload: { full_name?: string; email?: string; password?: string }) => {
    const { data } = await apiClient.patch<User>('/auth/me', payload);
    return data;
  },

  startGuestSession: async () => {
    const { data } = await apiClient.post<GuestSession>('/guest/session');
    return data;
  },

  getGuestSession: async () => {
    const { data } = await apiClient.get<GuestSession>('/guest/session');
    return data;
  },

  endGuestSession: async () => {
    await apiClient.delete('/guest/session');
  },
};
