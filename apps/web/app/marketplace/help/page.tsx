'use client';
import { FormEvent, useState } from 'react';
import Link from 'next/link';
import { Shell } from '../../../components/shell';
import { useRecords } from '../../../components/data';
import { Empty, ErrorNotice, Loading, Section, Status } from '../../../components/ui';
import { command } from '../../../lib/api';

function Help() {
  const [query, setQuery] = useState(''); const [busy, setBusy] = useState(false); const [error, setError] = useState<unknown>(null);
  const data = useRecords(`/v2/help?q=${encodeURIComponent(query)}`);
  const result = data.rows[0];
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = new FormData(event.currentTarget); setBusy(true); setError(null);
    try { await command('/v2/help/tickets', { subject: String(form.get('subject') || ''), message: String(form.get('message') || '') }); await data.refresh(); event.currentTarget.reset(); }
    catch (value) { setError(value); } finally { setBusy(false); }
  }
  return <><div className="page-heading"><div><span className="eyebrow">Marketplace support</span><h1>Help desk</h1><p>Find a quick answer or record a private support request.</p></div><Link className="button secondary" href="/marketplace">Back</Link></div><ErrorNotice error={error || data.error} />
    <Section title="Frequently asked questions" actions={<input aria-label="Search help" type="search" placeholder="Search help" value={query} onChange={event => setQuery(event.target.value)} />}><div className="v2-content">{data.loading ? <Loading /> : !result?.faq?.length ? <Empty title="No matching answers" /> : result.faq.map((item: Record<string, string>) => <details key={item.title}><summary>{item.title}</summary><p>{item.answer}</p></details>)}</div></Section>
    <Section title="Your support requests"><div className="v2-content">{result?.tickets?.length ? <ul className="v2-messages">{result.tickets.map((ticket: Record<string, string>) => <li key={ticket.id}><strong>{ticket.subject}</strong> <Status value={ticket.status} /><p>{ticket.message}</p></li>)}</ul> : <p className="muted">No support requests yet.</p>}
      <form onSubmit={submit} className="v2-form"><label className="field"><span>Subject</span><input name="subject" minLength={3} maxLength={160} required /></label><label className="field"><span>Message</span><textarea name="message" rows={4} minLength={5} maxLength={3000} required /></label><div className="v2-actions"><button className="button primary" disabled={busy}>Record support request</button></div></form>
    </div></Section>
  </>;
}
export default function HelpPage() { return <Shell><Help /></Shell>; }
