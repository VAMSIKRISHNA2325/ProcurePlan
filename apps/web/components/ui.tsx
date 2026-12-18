'use client';
import { ReactNode, FormEvent, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { ApiError, Entity, label } from '../lib/api';

export function Icon({ name = 'sun', size = 20 }: { name?: string; size?: number }) {
  const paths: Record<string, ReactNode> = {
    sun: <><circle cx="12" cy="12" r="4" /><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5" /></>,
    grid: <><rect x="3" y="3" width="7" height="7" rx="1" /><rect x="14" y="3" width="7" height="7" rx="1" /><rect x="3" y="14" width="7" height="7" rx="1" /><rect x="14" y="14" width="7" height="7" rx="1" /></>,
    project: <><path d="M3 7h7l2 2h9v11H3zM3 7V4h7l2 3" /><path d="M8 13h8m-8 3h5" /></>,
    inbox: <><path d="M4 4h16v16H4zM4 14h5l2 3h2l2-3h5" /><path d="M8 8h8m-8 3h5" /></>,
    user: <><circle cx="12" cy="8" r="4" /><path d="M4 21v-2a8 8 0 0116 0v2" /></>,
    shield: <><path d="M12 3l8 3v6c0 5-8 9-8 9s-8-4-8-9V6z" /><path d="M8 12l3 3 5-6" /></>,
    arrow: <path d="M5 12h14m-5-5l5 5-5 5" />,
    check: <path d="M5 12l4 4L19 6" />,
    plus: <path d="M12 5v14M5 12h14" />,
    clock: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
    download: <><path d="M12 3v12m-4-4l4 4 4-4M4 16v5h16v-5" /></>,
    bolt: <path d="M13 2L4 14h7l-1 8 10-13h-7z" />,
    close: <path d="M6 6l12 12M6 18L18 6" />,
    building: <><path d="M4 21V5l8-3 8 3v16M2 21h20M9 21v-5h6v5" /><path d="M8 7h1m6 0h1M8 10h1m6 0h1M8 13h1m6 0h1" /></>,
    hardhat: <><path d="M3 15v4h18v-4M5 15v-3a7 7 0 0114 0v3M12 5v9M3 15h18M9 4h6" /></>,
    package: <><path d="M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10M7.5 4.5l9 5" /></>,
    truck: <><path d="M3 6h11v12H3zM14 10h4l3 4v4h-7" /><circle cx="7" cy="18" r="2" /><circle cx="18" cy="18" r="2" /></>,
    logout: <><path d="M10 4H4v16h6M14 8l4 4-4 4M9 12h12" /></>,
    'chevron-left': <path d="M15 5l-7 7 7 7" />,
    'chevron-right': <path d="M9 5l7 7-7 7" />,
    eye: <><path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z" /><circle cx="12" cy="12" r="3" /></>,
    'eye-off': <><path d="M3 3l18 18M10 5a12 12 0 012 0c6 0 10 7 10 7a20 20 0 01-4 4M6 6a22 22 0 00-4 6s4 7 10 7a12 12 0 005-1M10 10a3 3 0 004 4" /></>,
    search: <><circle cx="10" cy="10" r="6" /><path d="M15 15l6 6" /></>,
    menu: <path d="M4 6h16M4 12h16M4 18h16" />,
    calendar: <><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M7 3v4m10-4v4M3 10h18M7 14h3m4 0h3M7 17h3" /></>,
    document: <><path d="M5 3h9l5 5v13H5zM14 3v6h5M8 13h8m-8 4h6" /></>,
    chart: <><path d="M3 3v18h18M7 17v-5m5 5V8m5 9V5" /></>,
  };
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name] || paths.project}</svg>;
}
export function Brand({ light = false }: { light?: boolean }) { return <a className={`brand ${light ? 'brand-light' : ''}`} href="/"><span className="brand-mark"><Icon size={24} /></span><span>ProcurePlan<small>S O L A R</small></span></a>; }
export function Status({ value }: { value: unknown }) {
  const status = String(value || 'draft').toLowerCase().replace(/[_-]+/g, ' ');
  const kind = /unverified|inactive|not selected|not covered|no suitable|noncompliant|stale|rejected|declined|blocked|cancel|failed|expired/.test(status)
    ? 'bad' : /pending|review|open|qualification|submitted|sourcing|prepar|awaiting|in progress|unsaved|superseded|archival|provisional|draft|in delivery/.test(status)
      ? 'pending' : /approved|verified|released|accepted|completed|active|confirmed|saved revision|selected|covered|current|ready/.test(status)
        ? 'good' : 'neutral';
  return <span className={`status ${kind}`}><i />{label(value)}</span>;
}
export function ErrorNotice({ error }: { error: unknown }) {
  if (!error) return null;
  const stale = error instanceof ApiError && error.status === 409;
  return <div className="notice error" role="alert"><strong>{stale ? 'This action needs a fresh review.' : error instanceof ApiError && error.status === 413 ? 'This file is too large.' : error instanceof ApiError && error.status === 403 ? 'Access is restricted.' : 'Unable to complete the request.'}</strong><span>{error instanceof Error ? error.message : String(error)}</span>{error instanceof ApiError && error.requestId && <small>Reference {error.requestId}</small>}{stale && <small>Reload the project to review current inputs before trying again.</small>}</div>;
}
export function Empty({ title = 'Nothing here yet', children }: { title?: string; children?: ReactNode }) { return <div className="empty"><span className="empty-icon"><Icon name="project" size={28} /></span><h3>{title}</h3><p>{children || 'Records will appear here when the next workflow step is completed.'}</p></div>; }
export function Loading() { return <div className="loading" role="status"><span className="spinner" />Loading your workspace…</div>; }
export function Field({ label: title, children, hint, hintId }: { label: string; children: ReactNode; hint?: string; hintId?: string }) { return <label className="field"><span>{title}</span>{children}{hint && <small id={hintId}>{hint}</small>}</label>; }
export function Section({ title, eyebrow, actions, children, className = '' }: { title: string; eyebrow?: string; actions?: ReactNode; children: ReactNode; className?: string }) { return <section className={`panel ${className}`}><div className="panel-heading"><div>{eyebrow && <span className="eyebrow">{eyebrow}</span>}<h2>{title}</h2></div>{actions && <div className="panel-actions">{actions}</div>}</div>{children}</section>; }
export function DataView({ data }: { data: unknown }) { return <pre className="data-view">{JSON.stringify(data, null, 2)}</pre>; }
export function JsonField({ label: title, value, onChange, hint }: { label: string; value: string; onChange: (value: string) => void; hint?: string }) { return <Field label={title} hint={hint}><textarea className="json-input" value={value} onChange={e => onChange(e.target.value)} spellCheck={false} rows={7} /></Field>; }
export function Table({ columns, rows, keyName = 'id' }: { columns: { title: string; render: (row: Entity, index: number) => ReactNode }[]; rows: Entity[]; keyName?: string }) { return <div className="table-scroll" tabIndex={0} role="region" aria-label="Scrollable data table"><table><thead><tr>{columns.map(c => <th key={c.title} scope="col">{c.title}</th>)}</tr></thead><tbody>{rows.map((row, i) => <tr key={row[keyName] || i}>{columns.map(c => <td key={c.title}>{c.render(row, i)}</td>)}</tr>)}</tbody></table></div>; }
export function ActionForm({ title, children, onSubmit, submit = 'Save', help, danger = false, primary = false }: { title: string; children: ReactNode; onSubmit: (data: FormData) => Promise<unknown>; submit?: string; help?: string; danger?: boolean; primary?: boolean }) {
  const [open, setOpen] = useState(false); const [busy, setBusy] = useState(false); const [error, setError] = useState<unknown>(null);
  const dialogRef = useRef<HTMLElement>(null); const triggerRef = useRef<HTMLButtonElement>(null);
  useEffect(() => { if(!open) return; const previous = document.body.style.overflow; document.body.style.overflow = 'hidden'; const node = dialogRef.current; const focusable = () => Array.from(node?.querySelectorAll<HTMLElement>('button:not(:disabled), a[href], input:not([type="hidden"]):not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex="0"]') || []); focusable()[0]?.focus(); const handle = (event: KeyboardEvent) => { if(event.key === 'Escape' && !busy) setOpen(false); if(event.key === 'Tab') { const items = focusable(); const first = items[0]; const last = items[items.length-1]; if(event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); } else if(!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); } } }; document.addEventListener('keydown', handle); return () => { document.body.style.overflow = previous; document.removeEventListener('keydown', handle); triggerRef.current?.focus(); }; }, [open,busy]);
  async function handle(e: FormEvent<HTMLFormElement>) { e.preventDefault(); setBusy(true); setError(null); try { await onSubmit(new FormData(e.currentTarget)); setOpen(false); } catch (e) { setError(e); } finally { setBusy(false); } }
  return <><button ref={triggerRef} type="button" className={danger ? 'button danger' : primary ? 'button primary' : 'button secondary'} onClick={() => {setError(null);setOpen(true);}}>{title}</button>{open && createPortal(<div className="dialog-backdrop" onClick={e => { if (e.target === e.currentTarget && !busy) setOpen(false); }}><section ref={dialogRef} className="dialog" role="dialog" aria-modal="true" aria-label={title}><header><div><span className="eyebrow">Controlled workflow action</span><h2>{title}</h2></div><button className="icon-button" type="button" onClick={() => setOpen(false)} aria-label="Close dialog" disabled={busy}><Icon name="close" /></button></header>{help && <p className="dialog-help">{help}</p>}<form onSubmit={handle}><div className="dialog-body">{children}<ErrorNotice error={error} /></div><footer><button type="button" className="button text" disabled={busy} onClick={() => setOpen(false)}>Cancel</button><button className={danger ? 'button danger' : 'button primary'} disabled={busy}>{busy ? 'Saving…' : submit}<Icon name="arrow" size={17} /></button></footer></form></section></div>, document.body)}</>;
}
export function SubmitButton({ children, busy }: { children: ReactNode; busy: boolean }) { return <button className="button primary" disabled={busy}>{busy ? 'Please wait…' : children}</button>; }
export function asJson(form: FormData, key: string, fallback: unknown = {}) { const s = String(form.get(key) || '').trim(); return s ? JSON.parse(s) : fallback; }
export function value(form: FormData, key: string) { return String(form.get(key) || '').trim(); }
export function ids(form: FormData, key: string) { return value(form, key).split(/[\s,]+/).filter(Boolean); }
