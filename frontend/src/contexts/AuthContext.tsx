import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { authApi } from '../api/auth';
import { setAuthExpiredHandler } from '../api/client';
import type { GuestSession, User } from '../types/api';

interface AuthContextValue {
  user: User | null;
  guestSession: GuestSession | null;
  isAuthenticated: boolean;
  isGuest: boolean;
  isLoading: boolean;
  sessionExpiredMessage: string | null;
  clearExpiredMessage: () => void;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, fullName?: string) => Promise<void>;
  startGuest: () => Promise<void>;
  logout: () => Promise<void>;
  refreshProfile: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const [user, setUser] = useState<User | null>(null);
  const [guestSession, setGuestSession] = useState<GuestSession | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [sessionExpiredMessage, setSessionExpiredMessage] = useState<string | null>(null);

  const handleExpired = useCallback(() => {
    setUser(null);
    setGuestSession(null);
    setSessionExpiredMessage('Your session expired. Please sign in or start a new guest session.');
    queryClient.clear();
  }, [queryClient]);

  useEffect(() => {
    setAuthExpiredHandler(handleExpired);
  }, [handleExpired]);

  const bootstrap = useCallback(async () => {
    setIsLoading(true);
    try {
      const me = await authApi.getMe();
      setUser(me);
      setGuestSession(null);
      setSessionExpiredMessage(null);
    } catch {
      setUser(null);
      setSessionExpiredMessage(null);
      queryClient.clear();
      sessionStorage.removeItem('last_chat_path');
      try {
        // Every full page refresh for a guest invalidates any prior session and starts fresh
        const newGs = await authApi.startGuestSession();
        setGuestSession(newGs);
        setSessionExpiredMessage(null);
      } catch {
        try {
          const retryGs = await authApi.startGuestSession();
          setGuestSession(retryGs);
          setSessionExpiredMessage(null);
        } catch {
          setGuestSession(null);
        }
      }
      if (
        location.pathname !== '/login' &&
        location.pathname !== '/register' &&
        location.pathname !== '/chat'
      ) {
        navigate('/chat', { replace: true });
      }
    } finally {
      setIsLoading(false);
    }
    // Run once on initial mount / full page refresh
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);

  const login = async (email: string, password: string) => {
    const res = await authApi.login({ email, password });
    setUser(res.user);
    setGuestSession(null);
    setSessionExpiredMessage(null);
    queryClient.clear();
  };

  const register = async (email: string, password: string, fullName?: string) => {
    const res = await authApi.register({ email, password, full_name: fullName || undefined });
    setUser(res.user);
    setGuestSession(null);
    setSessionExpiredMessage(null);
    queryClient.clear();
  };

  const startGuest = async () => {
    const gs = await authApi.startGuestSession();
    setGuestSession(gs);
    setUser(null);
    setSessionExpiredMessage(null);
    queryClient.clear();
  };

  const logout = async () => {
    try {
      if (user) {
        await authApi.logout();
      } else if (guestSession) {
        await authApi.endGuestSession();
      }
    } finally {
      setUser(null);
      setGuestSession(null);
      queryClient.clear();
    }
  };

  const refreshProfile = async () => {
    const me = await authApi.getMe();
    setUser(me);
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        guestSession,
        isAuthenticated: Boolean(user || guestSession),
        isGuest: Boolean(!user && guestSession),
        isLoading,
        sessionExpiredMessage,
        clearExpiredMessage: () => setSessionExpiredMessage(null),
        login,
        register,
        startGuest,
        logout,
        refreshProfile,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
}
