import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { Icon, type IconName } from './Icon';
import { Button } from './Button';
import s from './Feedback.module.css';

/* ---------- Alert: a message that stays on the page ---------- */
type Tone = 'info' | 'ok' | 'warn' | 'danger';
const TONE_ICON: Record<Tone, IconName> = { info: 'info', ok: 'circle-check', warn: 'alert', danger: 'circle-x' };

export function Alert({ tone = 'info', title, children, action }: { tone?: Tone; title?: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className={[s.alert, s[tone]].join(' ')} role={tone === 'danger' ? 'alert' : 'status'}>
      <Icon name={TONE_ICON[tone]} size={18} />
      <div className={s.alertBody}>
        {title ? <p className={s.alertTitle}>{title}</p> : null}
        {children ? <div>{children}</div> : null}
      </div>
      {action}
    </div>
  );
}

/* ---------- Spinner / Skeleton ---------- */
export function Spinner({ label = 'Loading' }: { label?: string }) {
  return <span className={s.spinner} role="status" aria-label={label} />;
}

export function Skeleton({ lines = 3, height }: { lines?: number; height?: string }) {
  return (
    <div className={s.skeleton} aria-hidden>
      {Array.from({ length: lines }, (_, i) => (
        <span key={i} className={s.skLine} style={{ width: i === lines - 1 && lines > 1 ? '60%' : '100%', height }} />
      ))}
    </div>
  );
}

export function LoadingBlock({ label = 'Loading' }: { label?: string }) {
  return (
    <div className={s.loading} role="status">
      <Spinner label={label} />
      <span>{label}…</span>
    </div>
  );
}

/* ---------- EmptyState ---------- */
export function EmptyState({ icon = 'inbox', title, children, action }: { icon?: IconName; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className={s.empty}>
      <Icon name={icon} size={24} />
      <p className={s.emptyTitle}>{title}</p>
      {children ? <p className={s.emptyText}>{children}</p> : null}
      {action}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const message = error instanceof Error ? error.message : 'Something went wrong.';
  return (
    <Alert tone="danger" title="This could not be loaded" action={onRetry ? <Button size="sm" onClick={onRetry}>Try again</Button> : undefined}>
      {message}
    </Alert>
  );
}

/* ---------- Toast: a short confirmation that disappears ---------- */
interface ToastItem { id: number; tone: Tone; text: string }
const ToastContext = createContext<(text: string, tone?: Tone) => void>(() => undefined);
export const useToast = () => useContext(ToastContext);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const push = useCallback((text: string, tone: Tone = 'ok') => {
    setItems((x) => [...x.slice(-2), { id: Date.now() + Math.random(), tone, text }]);
  }, []);
  const value = useMemo(() => push, [push]);
  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className={s.toasts} aria-live="polite">
        {items.map((t) => <ToastView key={t.id} item={t} onDone={() => setItems((x) => x.filter((i) => i.id !== t.id))} />)}
      </div>
    </ToastContext.Provider>
  );
}

function ToastView({ item, onDone }: { item: ToastItem; onDone: () => void }) {
  useEffect(() => { const t = setTimeout(onDone, 4500); return () => clearTimeout(t); }, [onDone]);
  return (
    <div className={[s.toast, s[item.tone]].join(' ')}>
      <Icon name={TONE_ICON[item.tone]} size={18} />
      <span>{item.text}</span>
      <button type="button" className={s.toastClose} onClick={onDone} aria-label="Dismiss"><Icon name="x" size={14} /></button>
    </div>
  );
}
