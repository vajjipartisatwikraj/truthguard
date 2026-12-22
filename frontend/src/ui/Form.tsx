import {
  cloneElement, isValidElement, useId, useRef, useState,
  type ChangeEvent, type DragEvent, type InputHTMLAttributes, type ReactElement, type ReactNode,
  type SelectHTMLAttributes, type TextareaHTMLAttributes,
} from 'react';
import { Icon } from './Icon';
import s from './Form.module.css';

/* ---------- Field: label + control + hint/error, wired with ids ---------- */
interface FieldProps {
  label: string;
  hint?: ReactNode;
  error?: string | null;
  children: ReactElement<{ id?: string; 'aria-describedby'?: string; 'aria-invalid'?: boolean }>;
  optional?: boolean;
}

export function Field({ label, hint, error, children, optional }: FieldProps) {
  const id = useId();
  const noteId = `${id}-note`;
  const control = isValidElement(children)
    ? cloneElement(children, { id, 'aria-describedby': hint || error ? noteId : undefined, 'aria-invalid': error ? true : undefined })
    : children;
  return (
    <div className={s.field}>
      <label className={s.label} htmlFor={id}>
        {label}
        {optional ? <span className={s.optional}> optional</span> : null}
      </label>
      {control}
      {error ? (
        <p id={noteId} className={s.error} role="alert"><Icon name="alert" size={14} />{error}</p>
      ) : hint ? (
        <p id={noteId} className={s.hint}>{hint}</p>
      ) : null}
    </div>
  );
}

export function TextField(props: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={[s.control, props.className ?? ''].join(' ')} />;
}

export function TextArea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea rows={3} {...props} className={[s.control, s.area, props.className ?? ''].join(' ')} />;
}

export function Select({ children, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <span className={s.selectWrap}>
      <select {...rest} className={[s.control, s.select, rest.className ?? ''].join(' ')}>{children}</select>
      <Icon name="chevron-down" size={16} className={s.selectIcon} />
    </span>
  );
}

/* ---------- Checkbox / Switch ---------- */
interface ToggleProps {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: string;
  hint?: string;
  disabled?: boolean;
}

export function Checkbox({ checked, onChange, label, hint, disabled }: ToggleProps) {
  return (
    <label className={s.toggle}>
      <input type="checkbox" className={s.checkInput} checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span className={s.box} aria-hidden><Icon name="check" size={14} strokeWidth={3} /></span>
      <span><span className={s.toggleLabel}>{label}</span>{hint ? <span className={s.hint}>{hint}</span> : null}</span>
    </label>
  );
}

export function Switch({ checked, onChange, label, hint, disabled }: ToggleProps) {
  return (
    <label className={s.toggle}>
      <input type="checkbox" role="switch" className={s.checkInput} checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span className={s.track} aria-hidden><span className={s.thumb} /></span>
      <span><span className={s.toggleLabel}>{label}</span>{hint ? <span className={s.hint}>{hint}</span> : null}</span>
    </label>
  );
}

/* ---------- SegmentedControl: one choice from a few, always visible ---------- */
interface SegProps<T extends string> {
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: string; count?: number }[];
  label: string;
}

export function SegmentedControl<T extends string>({ value, onChange, options, label }: SegProps<T>) {
  return (
    <div className={s.seg} role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <label key={o.value} className={s.segItem}>
          <input type="radio" className={s.checkInput} name={label} checked={o.value === value} onChange={() => onChange(o.value)} />
          <span className={s.segText}>{o.label}{o.count !== undefined ? <span className={s.segCount}>{o.count}</span> : null}</span>
        </label>
      ))}
    </div>
  );
}

/* ---------- FileDrop ---------- */
interface FileDropProps {
  accept: string[];
  maxMb: number;
  onFile: (file: File) => void;
  busy?: boolean;
  error?: string | null;
}

export function FileDrop({ accept, maxMb, onFile, busy, error }: FileDropProps) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  const take = (file?: File) => {
    if (!file) return;
    const ext = '.' + (file.name.split('.').pop() ?? '').toLowerCase();
    if (!accept.includes(ext)) return setLocalError(`Use one of: ${accept.join(', ')}.`);
    if (file.size > maxMb * 1024 * 1024) return setLocalError(`The file is larger than ${maxMb} MB.`);
    setLocalError(null);
    onFile(file);
  };
  const onDrop = (e: DragEvent) => { e.preventDefault(); setOver(false); take(e.dataTransfer.files[0]); };
  const shown = localError ?? error;

  return (
    <div>
      <div
        className={[s.drop, over ? s.dropOver : ''].join(' ')}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={onDrop}
      >
        <Icon name="upload" size={22} />
        <p className={s.dropTitle}>Drop a document here</p>
        <p className={s.hint}>{accept.join(', ')} up to {maxMb} MB</p>
        <button type="button" className={s.dropBtn} disabled={busy} onClick={() => input.current?.click()}>
          {busy ? 'Uploading…' : 'Choose a file'}
        </button>
        <input ref={input} type="file" accept={accept.join(',')} hidden onChange={(e: ChangeEvent<HTMLInputElement>) => { take(e.target.files?.[0]); e.target.value = ''; }} />
      </div>
      {shown ? <p className={s.error} role="alert"><Icon name="alert" size={14} />{shown}</p> : null}
    </div>
  );
}
