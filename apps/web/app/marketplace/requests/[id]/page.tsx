'use client';
import { use, useEffect, useRef, useState, FormEvent } from 'react';
import Link from 'next/link';
import { Shell } from '../../../../components/shell';
import { useAuth } from '../../../../components/auth';
import { useRecords } from '../../../../components/data';
import { Empty, ErrorNotice, Loading, Section, Status, Table } from '../../../../components/ui';
import { api, command, date, instant, money } from '../../../../lib/api';

type Stage = 0 | 1 | 2 | 3 | 4;
const STAGES = ['Review RFQ', 'Quote equipment', 'Delivery and validity', 'Commercial terms', 'Review and submit'] as const;
type RequestLine = Record<string, any>;
type Preview = { id: string; name: string; status: string; quantity: string; price: string; brand: string;
  model: string; delivery: string; valid: string; conditions: string; remarks: string };

function indiaDay(value: string): string {
  const time = Date.parse(value);
  return Number.isFinite(time) ? new Date(time + 330 * 60000).toISOString().slice(0, 10) : '';
}
function addDays(day: string, count: number): string {
  return new Date(Date.parse(day + 'T00:00:00Z') + count * 86400000).toISOString().slice(0, 10);
}
function positive(value: string): boolean { return Number.isFinite(Number(value)) && Number(value) > 0; }
function moneyInput(value: string, allowZero = false): boolean {
  return /^(?:0|[1-9]\d*)(?:\.\d{1,2})?$/.test(value) &&
    Number.isFinite(Number(value)) && (allowZero ? Number(value) >= 0 : Number(value) > 0);
}

function Request({ id }: { id: string }) {
  const { identity } = useAuth();
  const role = identity?.active_membership?.role;
  const allowed = role === 'supplier' || role === 'contractor';
  const detail = useRecords(allowed ? '/v2/requests/' + id : null);
  const request = detail.rows[0];
  const project = useRecords(request?.project_id ? '/v2/projects/' + request.project_id : null, request?.id);
  const messages = useRecords(request?.id ? '/v2/requests/' + id + '/messages' : null, request?.id);
  const [stage, setStage] = useState<Stage>(0);
  const [preview, setPreview] = useState<Preview[]>([]);
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [messageDirty, setMessageDirty] = useState(false);
  const [messageDraft, setMessageDraft] = useState('');
  const [success, setSuccess] = useState(false);
  const [revisionOverride, setRevisionOverride] = useState<number | null>(null);
  const [error, setError] = useState<unknown>(null);
  const formRef = useRef<HTMLFormElement>(null);
  const submissionLock = useRef(false);

  useEffect(() => {
    if (!dirty && !messageDirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ''; };
    const intercept = (event: MouseEvent) => {
      const anchor = event.target instanceof Element ? event.target.closest('a[href]') : null;
      if (!(anchor instanceof HTMLAnchorElement) || anchor.origin !== window.location.origin ||
        anchor.pathname === window.location.pathname) return;
      if (!window.confirm('You have unsent changes. Leave this request?')) {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    };
    window.addEventListener('beforeunload', warn);
    document.addEventListener('click', intercept, true);
    return () => { window.removeEventListener('beforeunload', warn); document.removeEventListener('click', intercept, true); };
  }, [dirty, messageDirty]);

  if (!allowed) return <Empty title="Supplier request unavailable" />;
  if (detail.loading || project.loading) return <Loading />;
  if (detail.error || project.error) return <ErrorNotice error={detail.error || project.error} />;
  if (!request) return <Empty title="Request unavailable" />;

  const lines: RequestLine[] = request.lines || [];
  const revision = revisionOverride ?? project.rows[0]?.revision;
  const today = indiaDay(new Date().toISOString());
  const bidDay = request.bid_deadline ? indiaDay(request.bid_deadline) : '';
  const lastSafeValidity = bidDay ? addDays(bidDay, 1) : addDays(today, 30);
  const defaultValidity = addDays(today, 30) > lastSafeValidity ? addDays(today, 30) : lastSafeValidity;
  const canQuote = role === 'supplier' && request.status === 'OPEN' && Date.parse(request.deadline) > Date.now();

  function values() { return new FormData(formRef.current!); }
  function field(data: FormData, name: string, lineId: string) {
    return String(data.get(name + ':' + lineId) || '').trim();
  }
  function draftRows(data: FormData): Preview[] {
    return lines.map(entry => ({
      id: entry.id, name: entry.data.line.item_name,
      status: field(data, 'status', entry.id) || 'PENDING',
      quantity: field(data, 'quantity', entry.id), price: field(data, 'price', entry.id),
      brand: field(data, 'brand', entry.id), model: field(data, 'model', entry.id),
      delivery: field(data, 'delivery', entry.id), valid: field(data, 'valid', entry.id),
      conditions: field(data, 'conditions', entry.id), remarks: field(data, 'remarks', entry.id),
    }));
  }
  function validate(target: Stage, data: FormData): string | null {
    if (target === 1 || target === 4) {
      for (const entry of lines) {
        const line = entry.data.line;
        const offer = entry.data.indicative_offer;
        const status = field(data, 'status', entry.id);
        if (!['CONFIRMED', 'ALTERNATIVE', 'DECLINED'].includes(status))
          return 'Choose a decision for ' + line.item_name + '.';
        if (status === 'DECLINED') continue;
        const quantity = field(data, 'quantity', entry.id);
        const price = field(data, 'price', entry.id);
        const charges = field(data, 'charges', entry.id) || '0';
        const brand = field(data, 'brand', entry.id);
        const model = field(data, 'model', entry.id);
        if (!positive(quantity) || !moneyInput(price) || !moneyInput(charges, true) || !brand || !model)
          return 'Enter a positive quantity, landed price, included charges, brand and model for ' + line.item_name + '.';
        if (Number(charges) > Number(price))
          return 'Included charges cannot exceed the landed unit price for ' + line.item_name + '.';
        if (status === 'CONFIRMED' && Number(quantity) < Number(line.quantity))
          return 'A full confirmation must cover the requested quantity of ' + line.item_name + '.';
        if (status === 'CONFIRMED' && (brand !== offer.brand || model !== offer.model))
          return 'Use Alternative when proposing a different brand or model for ' + line.item_name + '.';
      }
    }
    if (target === 2 || target === 4) {
      for (const entry of lines) {
        const line = entry.data.line;
        const status = field(data, 'status', entry.id);
        if (status === 'DECLINED') continue;
        const delivery = field(data, 'delivery', entry.id);
        const valid = field(data, 'valid', entry.id);
        if (!delivery || delivery < today)
          return 'Choose a current or future delivery date for ' + line.item_name + '.';
        if (status === 'CONFIRMED' && delivery > line.required_by)
          return 'A full confirmation must arrive by ' + date(line.required_by) + ' for ' + line.item_name + '.';
        if (!valid || valid < lastSafeValidity)
          return 'Keep the quotation for ' + line.item_name + ' valid through at least ' + date(lastSafeValidity) + '.';
      }
    }
    if (target === 3 || target === 4) {
      for (const entry of lines) {
        if (field(data, 'status', entry.id) === 'DECLINED') continue;
        const warranty = field(data, 'warranty', entry.id);
        if (warranty && (!Number.isInteger(Number(warranty)) || Number(warranty) < 0 || Number(warranty) > 360))
          return 'Warranty must be a whole number from 0 to 360 months.';
        if (field(data, 'conditions', entry.id).length > 1000 || field(data, 'remarks', entry.id).length > 1000)
          return 'Commercial conditions and remarks must be at most 1000 characters per item.';
      }
    }
    return null;
  }
  function next() {
    if (stage >= 4 || !formRef.current) return;
    const problem = validate(stage, values());
    if (problem) { setError(new Error(problem)); return; }
    setError(null);
    if (stage === 3) setPreview(draftRows(values()));
    setStage((stage + 1) as Stage);
  }
  function back() { setError(null); setStage((stage - 1) as Stage); }

  async function mutate(path: string, payload: Record<string, unknown>, kind: 'response' | 'message') {
    if (submissionLock.current) return false;
    submissionLock.current = true; setBusy(true); setError(null);
    try {
      await command(path, payload, revision);
      if (kind === 'response') {
        setDirty(false); setSuccess(true); setRevisionOverride(null);
        await project.refresh(); await detail.refresh(); await messages.refresh();
      } else {
        await messages.refresh();
        const latest = await api<{ revision: number }>('/v2/projects/' + request.project_id);
        setRevisionOverride(latest.revision);
      }
      return true;
    } catch (problem) { setError(problem); return false; }
    finally { setBusy(false); submissionLock.current = false; }
  }
  async function respond(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (stage !== 4) { next(); return; }
    if (!formRef.current || !canQuote) return;
    const data = values();
    const problem = validate(4, data);
    if (problem) { setError(new Error(problem)); return; }
    const replies = lines.map(entry => {
      const status = field(data, 'status', entry.id);
      const remarks = field(data, 'remarks', entry.id);
      if (status === 'DECLINED') return { request_line_id: entry.id, status, remarks };
      const line = entry.data.line;
      return {
        request_line_id: entry.id, status,
        quantity: field(data, 'quantity', entry.id), unit_price_inr: field(data, 'price', entry.id),
        brand: field(data, 'brand', entry.id), model: field(data, 'model', entry.id),
        specification: line.specification, unit: line.unit,
        delivery_date: field(data, 'delivery', entry.id),
        valid_until: new Date(field(data, 'valid', entry.id) + 'T23:59:59+05:30').toISOString(),
        included_charges_inr: field(data, 'charges', entry.id) || '0',
        warranty_months: field(data, 'warranty', entry.id) ? Number(field(data, 'warranty', entry.id)) : null,
        commercial_conditions: field(data, 'conditions', entry.id), remarks,
      };
    });
    if (await mutate('/v2/requests/' + id + '/responses', { lines: replies }, 'response')) {
      setStage(0); setPreview([]);
    }
  }
  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const saved = await mutate('/v2/requests/' + id + '/messages',
      { text: messageDraft }, 'message');
    if (saved) { setMessageDraft(''); setMessageDirty(false); }
  }

  return <>
    <div className="page-heading"><div><Link className="text-link" href="/marketplace/overview">
      ← Back to Overview</Link><span className="eyebrow">Simulated · nonbinding supplier RFQ</span>
      <h1>{request.project_name}</h1><p>{role === 'supplier' ? 'From ' + request.contractor_name : 'To ' + request.supplier_name} · {lines.length} requested items</p></div></div>
    <div className="v2-summary"><div><span>Status</span><Status value={request.status} /></div>
      <div><span>Supplier response deadline</span><strong>{instant(request.deadline)}</strong></div>
      <div><span>Response progress</span><strong>{request.responded_count} / {request.line_count} items</strong></div></div>
    {request.bid_deadline && <p className="muted">Contractor bid deadline: {instant(request.bid_deadline)}. Confirmed quotes must remain valid beyond this deadline.</p>}
    <ErrorNotice error={error} />
    {success && <div className="notice good" role="status">Quotation saved. The contractor has been notified of your latest responses.</div>}
    <Section title={role === 'supplier' ? 'Grouped supplier RFQ' : 'Supplier responses'} eyebrow="One grouped request per supplier">
      <div className="v2-content"><p className="muted">Each supplier sees only its addressed lines. A quotation is preliminary and does not reserve stock or release a purchase order.</p>
        {canQuote ? <>
          <div className="segmented" role="group" aria-label="Quotation stages">{STAGES.map((label, index) =>
            <button key={label} type="button" className={stage === index ? 'active' : ''}
              disabled={index > stage} onClick={() => { setError(null); setStage(index as Stage); }}>{index + 1}. {label}</button>)}</div>
          <form ref={formRef} className="v2-form" noValidate onSubmit={respond}
            onChange={() => { setDirty(true); setSuccess(false); }}>
            <div hidden={stage !== 0}>
              <h3>Review the requested equipment</h3><p className="muted">Check quantities and required dates before choosing a response. Saved decisions are shown below.</p>
              <Table rows={lines} keyName="id" columns={[
                { title: 'Equipment', render: row => <><strong>{row.data.line.item_name}</strong><small>{row.data.line.specification}</small></> },
                { title: 'Requested', render: row => row.data.line.quantity + ' ' + row.data.line.unit },
                { title: 'Required by', render: row => date(row.data.line.required_by) },
                { title: 'Saved response', render: row => <Status value={row.response?.status || 'PENDING'} /> },
              ]} />
              <div className="v2-actions"><button type="button" className="button primary" onClick={next}>Next: Quote equipment</button></div>
            </div>
            <div hidden={stage !== 1}>
              <h3>Quote each equipment line</h3><p className="muted">Choose Confirmed for full quantity using your verified catalog product. Use Alternative for partial quantity or a different brand or model.</p>
              {lines.map(entry => {
                const line = entry.data.line; const offer = entry.data.indicative_offer;
                return <div className="v2-order-form" key={entry.id}>
                  <h3>{line.item_name} · {line.quantity} {line.unit}</h3><p className="muted">{line.specification} · required by {date(line.required_by)}</p>
                  <div className="v2-grid">
                    <label className="field"><span>Decision</span><select name={'status:' + entry.id} defaultValue={entry.response?.status || ''}>
                      <option value="">Pending — choose a response</option><option value="CONFIRMED">Confirm full quantity</option>
                      <option value="ALTERNATIVE">Partial quantity or alternative</option><option value="DECLINED">Decline</option></select></label>
                    <label className="field"><span>Available quantity</span><input name={'quantity:' + entry.id} type="number" min="0.0001" step="0.0001"
                      defaultValue={entry.response?.data?.quantity || line.quantity} /></label>
                    <label className="field"><span>Brand</span><input name={'brand:' + entry.id} maxLength={120}
                      defaultValue={entry.response?.data?.brand || offer.brand} /></label>
                    <label className="field"><span>Model</span><input name={'model:' + entry.id} maxLength={120}
                      defaultValue={entry.response?.data?.model || offer.model} /></label>
                    <label className="field"><span>Landed unit price (INR)</span><input name={'price:' + entry.id} type="number" min="0.01" step="0.01"
                      defaultValue={Number(entry.response?.data?.unit_price_inr || offer.unit_price_inr).toFixed(2)} /></label>
                    <label className="field"><span>Charges included in unit price (INR)</span><input name={'charges:' + entry.id}
                      type="number" min="0" step="0.01" defaultValue={entry.response?.data?.included_charges_inr || '0'} /></label>
                  </div>
                </div>;
              })}
              <div className="v2-actions"><button type="button" className="button secondary" onClick={back}>← Back to RFQ Details</button>
                <button type="button" className="button primary" onClick={next}>Next: Delivery and validity</button></div>
            </div>
            <div hidden={stage !== 2}>
              <h3>Delivery and quote validity</h3><p className="muted">Confirmed items must arrive by the requested date. Keep each quote valid past the contractor bid deadline.</p>
              {lines.map(entry => {
                const line = entry.data.line;
                return <div className="v2-order-form" key={entry.id}><h3>{line.item_name}</h3>
                  <p className="muted">Required by {date(line.required_by)} · supplier response due {instant(request.deadline)}</p>
                  <div className="v2-grid">
                    <label className="field"><span>Expected delivery date</span><input name={'delivery:' + entry.id} type="date" min={today}
                      defaultValue={entry.response?.data?.delivery_date || line.required_by} /></label>
                    <label className="field"><span>Quote valid through</span><input name={'valid:' + entry.id} type="date" min={lastSafeValidity}
                      defaultValue={entry.response?.data?.valid_until ? indiaDay(entry.response.data.valid_until) : defaultValidity} /></label>
                  </div></div>;
              })}
              <div className="v2-actions"><button type="button" className="button secondary" onClick={back}>← Back to Equipment Quote</button>
                <button type="button" className="button primary" onClick={next}>Next: Commercial terms</button></div>
            </div>
            <div hidden={stage !== 3}>
              <h3>Commercial terms and remarks</h3><p className="muted">Add warranty, conditions and any explanation for an alternative or declined item.</p>
              {lines.map(entry => {
                const line = entry.data.line;
                return <div className="v2-order-form" key={entry.id}><h3>{line.item_name}</h3>
                  <div className="v2-grid">
                    <label className="field"><span>Warranty months, if applicable</span><input name={'warranty:' + entry.id}
                      type="number" min="0" max="360" defaultValue={entry.response?.data?.warranty_months ?? ''} /></label>
                    <label className="field"><span>Commercial conditions</span><input name={'conditions:' + entry.id}
                      maxLength={1000} defaultValue={entry.response?.data?.commercial_conditions || ''} /></label>
                  </div>
                  <label className="field"><span>Remarks</span><textarea name={'remarks:' + entry.id} rows={2} maxLength={1000}
                    defaultValue={entry.response?.data?.remarks || ''} /></label>
                </div>;
              })}
              <div className="v2-actions"><button type="button" className="button secondary" onClick={back}>← Back to Delivery and Validity</button>
                <button type="button" className="button primary" onClick={next}>Next: Review quotation</button></div>
            </div>
            <div hidden={stage !== 4}>
              <h3>Review before submitting</h3><p className="muted">Submitting saves one response for each requested item and notifies the contractor. You can submit a revised quotation while this RFQ remains open.</p>
              <Table rows={preview} keyName="id" columns={[
                { title: 'Equipment', render: row => <><strong>{row.name}</strong><small>{row.status !== 'DECLINED' && row.brand && row.model ? row.brand + ' · ' + row.model : '—'}</small></> },
                { title: 'Decision', render: row => <Status value={row.status} /> },
                { title: 'Quantity / price', render: row => row.status === 'DECLINED' ? '—' :
                  <>{row.quantity}<small>{money(row.price)} per unit landed</small></> },
                { title: 'Delivery / validity', render: row => row.status === 'DECLINED' ? '—' :
                  <>{date(row.delivery)}<small>Valid through {date(row.valid)}</small></> },
                { title: 'Terms', render: row => row.conditions || row.remarks || '—' },
              ]} />
              <div className="v2-actions"><button type="button" className="button secondary" onClick={back}>← Back to Commercial Terms</button>
                <button className="button primary" disabled={busy}>{busy ? 'Submitting…' : 'Submit Quotation'}</button></div>
            </div>
          </form>
        </> : <Table rows={lines} keyName="id" columns={[
          { title: 'Equipment', render: row => <>{row.data.line.item_name}<small>{row.data.line.quantity} {row.data.line.unit}</small></> },
          { title: 'Decision', render: row => <Status value={row.response?.status || 'PENDING'} /> },
          { title: 'Quote', render: row => ['CONFIRMED', 'ALTERNATIVE'].includes(row.response?.status) ?
            money(row.response.data.line_total_inr) : '—' },
          { title: 'Delivery', render: row => date(row.response?.data?.delivery_date) },
          { title: 'Terms', render: row => row.response?.data?.commercial_conditions || row.response?.data?.remarks || '—' },
        ]} />}
      </div>
    </Section>
    <Section title="Private conversation"><div className="v2-content"><p className="muted">Negotiated changes count only after a new quotation is submitted.</p>
      {messages.rows.length ? <ul className="v2-messages">{messages.rows.map(row => <li key={row.id}>{row.data.text}</li>)}</ul> :
        <p className="muted">No messages yet.</p>}
      {request.status === 'OPEN' && <form onSubmit={sendMessage}><label className="field"><span>Message</span>
        <textarea name="message" minLength={2} rows={3} required value={messageDraft}
          onChange={event => { setMessageDraft(event.target.value); setMessageDirty(true); }} /></label>
        <button className="button secondary" disabled={busy}>Send message</button></form>}</div></Section>
  </>;
}

export default function V2RequestPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return <Shell><Request id={id} /></Shell>;
}
