import { Navigate, Outlet, useLocation } from 'react-router-dom';
import type { Role } from '@/api/types';
import { LoadingBlock } from '@/ui';
import { HOME, useAuth } from './AuthProvider';

/** Signed in and (optionally) one of the allowed roles. The server checks again on every request. */
export function RequireRole({ roles }: { roles?: Role[] }) {
  const { me, loading } = useAuth();
  const loc = useLocation();
  if (loading) return <LoadingBlock label="Checking your session" />;
  if (!me) return <Navigate to="/login" replace state={{ from: loc.pathname + loc.search }} />;
  if (roles && !roles.includes(me.role)) return <Navigate to={HOME[me.role]} replace />;
  return <Outlet />;
}

/** `/demo/:role?next=/path` signs in directly. `next` must be a path inside the app. */
export function safeNext(next: string | null, fallback: string): string {
  return next && /^\/(?!\/)[\w\-/.?=&%]*$/.test(next) ? next : fallback;
}
