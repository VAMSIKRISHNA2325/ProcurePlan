'use client';
import { useState } from 'react';
import { Shell } from './shell';
import { useAuth } from './auth';
import { useRecords } from './data';
import { date } from '../lib/api';
import { Empty, ErrorNotice, Loading, Section, Table } from './ui';

export function PlatformSubmissions({ category }: { category: 'FEEDBACK' | 'SUGGESTION' }) {
  const { identity } = useAuth();
  const allowed = identity?.active_membership?.role === 'observer';
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [kind, setKind] = useState<'FEEDBACK' | 'SUGGESTION' | 'ISSUE'>(category);
  const listing = useRecords(allowed ? `/v2/platform/feedback?category=${kind}&q=${encodeURIComponent(search)}&page=${page}` : null);
  const title = category === 'FEEDBACK' ? 'Feedback' : 'Improvement Suggestions';
  return <Shell>{!allowed ? <Empty title="Admin monitoring workspace required" /> : <>
    <div className="page-heading"><div><span className="eyebrow">Admin · submitted by users</span><h1>{title}</h1><p>Messages from the application feedback form.</p></div></div>
    {category === 'FEEDBACK' && <div className="segmented" role="group" aria-label="Feedback type"><button className={kind === 'FEEDBACK' ? 'active' : ''} onClick={() => { setKind('FEEDBACK'); setPage(1); }}>Feedback</button><button className={kind === 'ISSUE' ? 'active' : ''} onClick={() => { setKind('ISSUE'); setPage(1); }}>Issues</button></div>}
    <Section title={title} actions={<input className="search" aria-label={`Search ${title}`} type="search" value={search} onChange={e => { setSearch(e.target.value); setPage(1); }} placeholder="Search subjects" />}>
      <div className="v2-content"><ErrorNotice error={listing.error} />{listing.loading ? <Loading /> : !listing.rows.length ? <Empty title="No submissions yet" /> : <Table rows={listing.rows} columns={[
        { title: 'Subject', render: row => <><strong>{row.subject}</strong><small>{row.message}</small></> },
        { title: 'From', render: row => row.submitted_by },
        { title: 'Submitted', render: row => date(row.submitted_at) },
      ]} />}
        <div className="v2-actions"><button className="button secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page} · {listing.meta?.total || 0} submissions</span><button className="button secondary" disabled={page * 20 >= Number(listing.meta?.total || 0)} onClick={() => setPage(page + 1)}>Next</button></div>
      </div>
    </Section>
  </>}</Shell>;
}
