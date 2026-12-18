'use client';

import Link from 'next/link';
import type { ReactNode } from 'react';
import { Status } from './ui';

/** Compact project/request presentation; all values and progress counts come from saved records. */
export function RecordCard({ title, href, status, eyebrow, subtitle, meta, progress, children }: {
  title: string; href: string; status: unknown; eyebrow?: string; subtitle?: ReactNode;
  meta: { label: string; value: ReactNode }[];
  progress?: { label: string; current: number; total: number };
  children: ReactNode;
}) {
  return <article className="record-card">
    <header className="record-card-header">
      <div>{eyebrow && <span className="eyebrow">{eyebrow}</span>}
        <h3><Link href={href}>{title}</Link></h3></div>
      <Status value={status} />
    </header>
    {subtitle && <p className="record-card-subtitle">{subtitle}</p>}
    <dl className="record-meta">{meta.map(item => <div key={item.label}>
      <dt>{item.label}</dt><dd>{item.value}</dd>
    </div>)}</dl>
    {progress && <div className="record-progress">
      <div><span>{progress.label}</span><strong>{progress.current} / {progress.total}</strong></div>
      {progress.total > 0 && <progress value={progress.current} max={progress.total}
        aria-label={`${progress.label}: ${progress.current} of ${progress.total}`} />}
    </div>}
    <footer className="record-actions">{children}</footer>
  </article>;
}
