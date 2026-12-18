'use client';
import { use, useState, FormEvent } from 'react';
import Link from 'next/link';
import { Shell } from '../../../../components/shell';
import { useAuth } from '../../../../components/auth';
import { useRecords } from '../../../../components/data';
import { command, date, money } from '../../../../lib/api';
import { Empty, ErrorNotice, Loading, Section, Status, Table } from '../../../../components/ui';

function Order({ id }: { id: string }) {
  const { identity } = useAuth();
  const allowed = identity?.active_membership?.role === 'supplier';
  const record = useRecords(allowed ? `/v2/orders/${id}` : null);
  const row = record.rows[0];
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  async function update(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!row) return;
    const form = event.currentTarget; const f = new FormData(form); setBusy(true); setError(null);
    try {
      await command(`/v2/projects/${row.project_id}/execution/orders/${id}/delivery`, {
        line_id: f.get('line_id'), status: f.get('status'), quantity: String(f.get('quantity')),
        expected_date: f.get('expected_date'), actual_date: f.get('actual_date') || null,
        note: f.get('note') || '',
      }, row.project_revision);
      form.reset(); await record.refresh();
    } catch (value) { setError(value); } finally { setBusy(false); }
  }
  if (!allowed) return <Empty title="Supplier workspace required" />;
  if (record.loading) return <Loading />;
  if (record.error) return <ErrorNotice error={record.error} />;
  if (!row) return <Empty title="Order unavailable" />;
  return <>
    <div className="page-heading"><div><span className="eyebrow">Released supplier order · simulated</span><h1>{row.project_name}</h1><p>{row.lines?.length} equipment lines · Released {date(row.released_at)}</p></div><Link className="button secondary" href="/marketplace/overview">Overview</Link></div>
    <div className="v2-summary"><div><span>Order status</span><Status value={row.status} /></div><div><span>Amount</span><strong>{money(row.total_inr)}</strong></div></div>
    <ErrorNotice error={error} />
    <Section title="Your equipment obligations"><div className="v2-content"><Table rows={row.lines || []} keyName="line_id" columns={[
      { title: 'Equipment', render: line => <>{line.item_id}<small>{line.brand} · {line.model}</small></> },
      { title: 'Quantity', render: line => `${line.quantity} ${line.unit}` },
      { title: 'Need on site', render: line => date(line.planning?.required_on_site) },
      { title: 'Delivery', render: line => <>{line.delivered} delivered<small>{line.received} received · {line.accepted} accepted</small></> },
      { title: 'Remaining', render: line => line.remaining },
    ]} /></div></Section>
    {row.status !== 'CLOSED' && <Section title="Update delivery"><div className="v2-content"><p className="muted">Shipment updates report progress. The contractor records physical receipt and inspection separately.</p><form className="v2-form" onSubmit={update}>
      <div className="v2-grid"><label className="field"><span>Equipment line</span><select name="line_id" required>{row.lines?.map((line: Record<string, string>) => <option key={line.line_id} value={line.line_id}>{line.item_id} · {line.brand}</option>)}</select></label><label className="field"><span>Status</span><select name="status"><option value="ACKNOWLEDGED">Acknowledged</option><option value="SHIPPED">Shipped</option><option value="DELIVERED">Delivered</option><option value="DELAYED">Delayed</option></select></label><label className="field"><span>Quantity</span><input name="quantity" type="number" step="0.0001" min="0.0001" required /></label><label className="field"><span>Expected date</span><input name="expected_date" type="date" required /></label><label className="field"><span>Actual delivery date (required when delivered)</span><input name="actual_date" type="date" /></label></div><label className="field"><span>Note</span><input name="note" maxLength={1000} /></label><button className="button primary" disabled={busy}>Save delivery update</button></form></div></Section>}
  </>;
}
export default function OrderPage({ params }: { params: Promise<{ id: string }> }) { const { id } = use(params); return <Shell><Order id={id} /></Shell>; }
