import { createContext, useCallback, useContext, useMemo, type ReactNode } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api, ApiError } from '@/api/client';
import type { Me, PublicConfig, Role } from '@/api/types';

interface AuthValue {
  me: Me | null;
  loading: boolean;
  config: PublicConfig | undefined;
  login: (role: Role) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthValue | null>(null);

export const HOME: Record<Role, string> = { end_user: '/', admin: '/admin', auditor: '/audit' };

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const config = useQuery({ queryKey: ['config'], queryFn: () => api.get<PublicConfig>('/api/config'), staleTime: Infinity });
  const meQuery = useQuery({
    queryKey: ['me'],
    queryFn: async () => {
      try { return await api.get<Me>('/api/auth/me'); }
      catch (e) { if (e instanceof ApiError && e.status === 401) return null; throw e; }
    },
    staleTime: 60_000,
    retry: false,
  });

  // Keep the session and config entries; drop everything else, because it belonged to the previous role.
  const dropRoleData = useCallback(() => qc.removeQueries({ predicate: (q) => q.queryKey[0] !== 'me' && q.queryKey[0] !== 'config' }), [qc]);

  const login = useCallback(async (role: Role) => {
    await api.post('/api/auth/demo-login', { role });
    const me = await api.get<Me>('/api/auth/me');
    await qc.cancelQueries({ queryKey: ['me'] });   // an earlier signed-out check must not overwrite this
    dropRoleData();
    qc.setQueryData(['me'], me);
  }, [qc, dropRoleData]);

  const logout = useCallback(async () => {
    await api.post('/api/auth/logout').catch(() => undefined);
    dropRoleData();
    qc.setQueryData(['me'], null);
  }, [qc, dropRoleData]);
  const value = useMemo<AuthValue>(
    () => ({ me: meQuery.data ?? null, loading: meQuery.isLoading || config.isLoading, config: config.data, login, logout }),
    [meQuery.data, meQuery.isLoading, config.data, config.isLoading, login, logout],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const v = useContext(AuthContext);
  if (!v) throw new Error('useAuth must be used inside AuthProvider');
  return v;
}
