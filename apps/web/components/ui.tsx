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
  };
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name] || paths.project}</svg>;
}
export function Brand({ light = false }: { light?: boolean }) { return <a className={`brand ${light ? 'brand-light' : ''}`} href="/"><span className="brand-mark"><Icon size={24} /></span><span>ProcurePlan<small>S O L A R</small></span></a>; }
export function Status({ value }: { value: unknown }) { const s = String(value || 'draft').toLowerCase(); const kind = /approved|verified|released|accepted|completed|active/.test(s) ? 'good' : /stale|rejected|blocked|cancel|failed|expired/.test(s) ? 'bad' : /pending|review|open|qualification|submitted/.test(s) ? 'pending' : 'neutral'; return <span className={`status ${kind}`}><i />{label(value)}</span>; }
export function ErrorNotice({ error }: { error: unknown }) {
  if (!error) return null;
  const stale = error instanceof ApiError && error.status === 409;
  return <div className="notice error" role="alert"><strong>{stale ? 'This action needs a fresh review.' : error instanceof ApiError && error.status === 413 ? 'This file is too large.' : error instanceof ApiError && error.status === 403 ? 'Access is restricted.' : 'Unable to complete the request.'}</strong><span>{error instanceof Error ? error.message : String(error)}</span>{error instanceof ApiError && error.requestId && <small>Reference {error.requestId}</small>}{stale && <small>Reload the project to review current inputs before trying again.</small>}</div>;
}
export function Empty({ title = 'Nothing here yet', children }: { title?: string; children?: ReactNode }) { return <div className="empty"><span className="empty-icon"><Icon name="project" size={28} /></span><h3>{title}</h3><p>{children || 'Records will appear here when the next workflow step is completed.'}</p></div>; }
export function Loading() { return <div className="loading" role="status"><span className="spinner" />Loading your workspace…</div>; }
export function Field({ label: title, children, hint, hintId }: { label: string; children: ReactNode; hint?: string; hintId?: string }) { return <label className="field"><span>{title}</span>{children}{hint && <small id={hintId}>{hint}</small>}</label>; }
export function Section({ title, eyebrow, actions, children, className = '' }: { title: string; eyebrow?: string; actions?: ReactNode; children: ReactNode; className?: string }) { return <section className={`panel ${className}`}><div className="panel-heading"><div>{eyebrow && <span className="eyebrow">{eyebrow}</span>}<h2>{title}</h2></div>{actions}</div>{children}</section>; }
export function DataView({ data }: { data: unknown }) { return <pre className="data-view">{JSON.stringify(data, null, 2)}</pre>; }
export function JsonField({ label: title, value, onChange, hint }: { label: string; value: string; onChange: (value: string) => void; hint?: string }) { return <Field label={title} hint={hint}><textarea className="json-input" value={value} onChange={e => onChange(e.target.value)} spellCheck={false} rows={7} /></Field>; }
export function Table({ columns, rows, keyName = 'id' }: { columns: { title: string; render: (row: Entity, index: number) => ReactNode }[]; rows: Entity[]; keyName?: string }) { return <div className="table-scroll"><table><thead><tr>{columns.map(c => <th key={c.title}>{c.title}</th>)}</tr></thead><tbody>{rows.map((row, i) => <tr key={row[keyName] || i}>{columns.map(c => <td key={c.title}>{c.render(row, i)}</td>)}</tr>)}</tbody></table></div>; }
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
