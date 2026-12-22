import { useRef, type KeyboardEvent, type ReactNode } from 'react';
import { Icon } from './Icon';
import { Button, IconButton } from './Button';
import s from './Layout.module.css';

/* ---------- Page structure ---------- */
export function PageHeader({ title, description, actions }: { title: string; description?: ReactNode; actions?: ReactNode }) {
  return (
    <header className={s.pageHeader}>
      <div className={s.pageHeaderText}>
        <h1 className={s.h1}>{title}</h1>
        {description ? <p className={s.lead}>{description}</p> : null}
      </div>
      {actions ? <div className={s.pageActions}>{actions}</div> : null}
    </header>
  );
}

/** A bordered region with an optional heading row. Panels are never nested. */
export function Panel({ title, description, actions, children, flush }: { title?: string; description?: ReactNode; actions?: ReactNode; children: ReactNode; flush?: boolean }) {
  return (
    <section className={s.panel}>
      {title || actions ? (
        <header className={s.panelHead}>
          <div>
            {title ? <h2 className={s.h2}>{title}</h2> : null}
            {description ? <p className={s.panelDesc}>{description}</p> : null}
          </div>
          {actions ? <div className={s.panelActions}>{actions}</div> : null}
        </header>
      ) : null}
      <div className={flush ? s.panelFlush : s.panelBody}>{children}</div>
    </section>
  );
}

export function Stack({ gap = 4, children }: { gap?: 2 | 3 | 4 | 5 | 6 | 8; children: ReactNode }) {
  return <div className={s.stack} style={{ gap: `var(--s-${gap})` }}>{children}</div>;
}

/** A row of figures in one bordered strip. Figures wrap on small screens; values are plain text. */
export function FigureStrip({ items }: { items: { label: string; value: ReactNode; note?: string }[] }) {
  return (
    <dl className={s.strip}>
      {items.map((i) => (
        <div key={i.label} className={s.figure}>
          <dt className={s.figLabel}>{i.label}</dt>
          <dd className={s.figValue}>{i.value}</dd>
          {i.note ? <dd className={s.figNote}>{i.note}</dd> : null}
        </div>
      ))}
    </dl>
  );
}

export function KeyValue({ items, columns = 1 }: { items: { label: string; value: ReactNode }[]; columns?: 1 | 2 }) {
  return (
    <dl className={[s.kv, columns === 2 ? s.kv2 : ''].join(' ')}>
      {items.map((i) => (
        <div key={i.label} className={s.kvRow}>
          <dt>{i.label}</dt>
          <dd>{i.value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Tag({ children, tone = 'neutral' }: { children: ReactNode; tone?: 'neutral' | 'accent' | 'warn' }) {
  return <span className={[s.tag, s[`tag_${tone}`]].join(' ')}>{children}</span>;
}

/* ---------- Tabs ---------- */
export function Tabs<T extends string>({ value, onChange, tabs, label }: { value: T; onChange: (v: T) => void; tabs: { value: T; label: string; count?: number }[]; label: string }) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const move = (e: KeyboardEvent, i: number) => {
    const next = e.key === 'ArrowRight' ? i + 1 : e.key === 'ArrowLeft' ? i - 1 : e.key === 'Home' ? 0 : e.key === 'End' ? tabs.length - 1 : null;
    if (next === null) return;
    e.preventDefault();
    const t = tabs[(next + tabs.length) % tabs.length];
    onChange(t.value);
    refs.current[t.value]?.focus();
  };
  return (
    <div className={s.tabs} role="tablist" aria-label={label}>
      {tabs.map((t, i) => (
        <button
          key={t.value} ref={(el) => { refs.current[t.value] = el; }} type="button" role="tab" id={`tab-${t.value}`} aria-selected={t.value === value}
          aria-controls={`panel-${t.value}`} tabIndex={t.value === value ? 0 : -1} className={s.tab} onClick={() => onChange(t.value)} onKeyDown={(e) => move(e, i)}
        >
          {t.label}{t.count !== undefined ? <span className={s.tabCount}>{t.count}</span> : null}
        </button>
      ))}
    </div>
  );
}

export function TabPanel({ value, active, children }: { value: string; active: string; children: ReactNode }) {
  if (value !== active) return null;
  return <div role="tabpanel" id={`panel-${value}`} aria-labelledby={`tab-${value}`} tabIndex={0}>{children}</div>;
}

/* ---------- Table ---------- */
export interface Column<R> { key: string; header: string; cell: (row: R) => ReactNode; width?: string; align?: 'right' | 'left'; hideBelow?: 'sm' | 'md' }

export function Table<R>({ columns, rows, rowKey, onRowClick, caption, empty }: {
  columns: Column<R>[]; rows: R[]; rowKey: (r: R) => string; onRowClick?: (r: R) => void; caption: string; empty?: ReactNode;
}) {
  if (!rows.length && empty) return <>{empty}</>;
  return (
    <div className={s.tableWrap} tabIndex={0} role="region" aria-label={caption}>
      <table className={s.table}>
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>{columns.map((c) => <th key={c.key} scope="col" style={{ width: c.width, textAlign: c.align }} className={c.hideBelow ? s[`hide_${c.hideBelow}`] : ''}>{c.header}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr
              key={rowKey(r)} className={onRowClick ? s.clickable : ''} onClick={onRowClick ? () => onRowClick(r) : undefined}
              onKeyDown={onRowClick ? (e) => { if (e.key === 'Enter') onRowClick(r); } : undefined} tabIndex={onRowClick ? 0 : undefined}
            >
              {columns.map((c) => <td key={c.key} style={{ textAlign: c.align }} className={c.hideBelow ? s[`hide_${c.hideBelow}`] : ''}>{c.cell(r)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Pagination({ total, limit, offset, onChange }: { total: number; limit: number; offset: number; onChange: (offset: number) => void }) {
  if (total <= limit) return null;
  const from = offset + 1, to = Math.min(offset + limit, total);
  return (
    <nav className={s.pager} aria-label="Pages">
      <span className={s.pagerText}>{from}–{to} of {total}</span>
      <div className={s.pagerBtns}>
        <IconButton icon="chevron-left" label="Previous page" variant="secondary" size="sm" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))} />
        <IconButton icon="chevron-right" label="Next page" variant="secondary" size="sm" disabled={to >= total} onClick={() => onChange(offset + limit)} />
      </div>
    </nav>
  );
}

/* ---------- Code and data ---------- */
export function CodeBlock({ code, label }: { code: string; label?: string }) {
  return (
    <div className={s.code}>
      <div className={s.codeBar}>
        <span>{label ?? 'JSON'}</span>
        <Button size="sm" variant="ghost" icon="copy" onClick={() => navigator.clipboard?.writeText(code)}>Copy</Button>
      </div>
      <pre className={s.pre} tabIndex={0}>{code}</pre>
    </div>
  );
}

export function Timeline({ items }: { items: { title: string; meta?: string; body?: ReactNode }[] }) {
  return (
    <ol className={s.timeline}>
      {items.map((i, n) => (
        <li key={n} className={s.tlItem}>
          <span className={s.tlDot} aria-hidden />
          <div>
            <p className={s.tlTitle}>{i.title}</p>
            {i.meta ? <p className={s.tlMeta}>{i.meta}</p> : null}
            {i.body ? <div className={s.tlBody}>{i.body}</div> : null}
          </div>
        </li>
      ))}
    </ol>
  );
}

/** Horizontal bars with the value written next to each bar. */
export function BarList({ items, max }: { items: { label: string; value: number; tone?: string }[]; max?: number }) {
  const top = max ?? Math.max(1, ...items.map((i) => i.value));
  return (
    <ul className={s.bars} role="list">
      {items.map((i) => (
        <li key={i.label} className={s.barRow}>
          <span className={s.barLabel}>{i.label}</span>
          <span className={s.barTrack} aria-hidden><span className={s.barFill} style={{ width: `${(i.value / top) * 100}%`, background: i.tone ?? 'var(--c-ink)' }} /></span>
          <span className={s.barValue}>{i.value}</span>
        </li>
      ))}
    </ul>
  );
}

export function Disclosure({ summary, children, defaultOpen }: { summary: ReactNode; children: ReactNode; defaultOpen?: boolean }) {
  return (
    <details className={s.disclosure} open={defaultOpen}>
      <summary className={s.summary}><Icon name="chevron-right" size={16} />{summary}</summary>
      <div className={s.disclosureBody}>{children}</div>
    </details>
  );
}
