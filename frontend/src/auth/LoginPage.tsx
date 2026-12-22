import { useEffect, useState } from 'react';
import { Navigate, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import type { Role } from '@/api/types';
import { Alert, Icon, LoadingBlock, type IconName } from '@/ui';
import { Brand } from '@/layout/Brand';
import { HOME, useAuth } from './AuthProvider';
import { safeNext } from './Guards';
import s from './LoginPage.module.css';

const OPTIONS: { role: Role; title: string; icon: IconName; does: string }[] = [
  { role: 'end_user', title: 'End user', icon: 'user', does: 'Ask a policy question, see which document applies, escalate an answer you doubt.' },
  { role: 'admin', title: 'Knowledge admin', icon: 'layers', does: 'Upload documents, work the review queue, decide escalations, set the trust rules.' },
  { role: 'auditor', title: 'Auditor', icon: 'shield', does: 'Read-only. Review the conflict register and evidence passports, verify the audit chain.' },
];

export function LoginPage() {
  const { me, login, config, loading } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const [busy, setBusy] = useState<Role | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (loading) return <LoadingBlock label="Loading" />;
  const from = (loc.state as { from?: string } | null)?.from ?? null;
  if (me) return <Navigate to={safeNext(from, HOME[me.role])} replace />;

  const go = async (role: Role) => {
    setBusy(role); setError(null);
    try {
      await login(role);
      nav(safeNext(from, HOME[role]), { replace: true });
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Sign-in failed.');
      setBusy(null);
    }
  };

  return (
    <main className={s.page}>
      <div className={s.wrap}>
        <Brand />
        <h1 className={s.title}>Policy answers that show their sources</h1>
        <p className={s.lead}>
          TruthGuard answers questions from versioned policy documents. When documents disagree, it decides which one applies and shows why.
        </p>

        <h2 className={s.sub}>Continue as</h2>
        {config && !config.demo_auth ? <Alert tone="warn" title="Demo sign-in is switched off">Ask the administrator to enable it, or sign in with your account.</Alert> : null}
        <ul className={s.options} role="list">
          {OPTIONS.map((o) => (
            <li key={o.role}>
              <button type="button" className={s.option} disabled={!!busy || (config ? !config.demo_auth : false)} onClick={() => go(o.role)}>
                <Icon name={o.icon} size={20} />
                <span className={s.optText}>
                  <span className={s.optTitle}>{o.title}</span>
                  <span className={s.optDoes}>{o.does}</span>
                </span>
                {busy === o.role ? <span className={s.spin} aria-label="Signing in" /> : <Icon name="arrow-right" size={18} />}
              </button>
            </li>
          ))}
        </ul>
        {error ? <Alert tone="danger">{error}</Alert> : null}
        <p className={s.note}>
          Demo sign-in: no password is asked. This is for the MVP only and is replaced by real sign-in before production. Data shown comes from a synthetic corpus.
        </p>
      </div>
    </main>
  );
}

/** `/demo/:role?next=/path`: sign in as a role immediately (used for demos and screenshots). */
export function DemoLoginPage() {
  const { role } = useParams();
  const [params] = useSearchParams();
  const { login } = useAuth();
  const nav = useNavigate();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const r = role as Role;
    if (!['end_user', 'admin', 'auditor'].includes(r)) { setError('Unknown role.'); return; }
    login(r).then(() => nav(safeNext(params.get('next'), HOME[r]), { replace: true })).catch((e) => setError(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [role]);

  return error ? <main className={s.page}><div className={s.wrap}><Alert tone="danger">{error}</Alert></div></main> : <LoadingBlock label="Signing in" />;
}
