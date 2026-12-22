import s from './Brand.module.css';

/** Wordmark with a small mark: two stacked sheets, the front one checked. Drawn here, not an icon from the set. */
export function Brand({ compact }: { compact?: boolean }) {
  return (
    <span className={s.brand}>
      <svg width="24" height="24" viewBox="0 0 24 24" fill="none" aria-hidden>
        <rect x="3.5" y="2.5" width="13" height="15" rx="2.5" stroke="currentColor" strokeWidth="1.75" opacity="0.45" />
        <rect x="7.5" y="6.5" width="13" height="15" rx="2.5" fill="currentColor" />
        <path d="M11.5 14l2.4 2.4 4-4.6" stroke="var(--c-surface)" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      {compact ? <span className="sr-only">TruthGuard</span> : <span className={s.word}>TruthGuard</span>}
    </span>
  );
}
