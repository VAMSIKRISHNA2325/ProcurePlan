'use client';
import { use, useEffect, useState, FormEvent } from 'react';
import Link from 'next/link';
import { Shell } from '../../../../../components/shell';
import { useAuth } from '../../../../../components/auth';
import { useRecords } from '../../../../../components/data';
import { command, date, money } from '../../../../../lib/api';
import { Empty, ErrorNotice, Loading, Section, Status, Table } from '../../../../../components/ui';

type Stage = { id: string; name: string; predecessors: string[]; duration: number };
const fallbackStages: Stage[] = [
  { id: 'engineering', name: 'Detailed engineering', predecessors: [], duration: 10 },
  { id: 'civil', name: 'Civil and foundation works', predecessors: ['engineering'], duration: 20 },
  { id: 'procurement', name: 'Procurement and preparation', predecessors: ['engineering'], duration: 15 },
  { id: 'installation', name: 'Equipment installation', predecessors: ['civil', 'procurement'], duration: 25 },
  { id: 'commissioning', name: 'Testing and commissioning', predecessors: ['installation'], duration: 10 },
];

function Execution({ id }: { id: string }) {
  const { identity } = useAuth();
  const role = identity?.active_membership?.role;
  const allowed = role === 'customer' || role === 'contractor';
  const state = useRecords(allowed ? `/v2/projects/${id}/execution` : null, identity?.active_membership?.id);
  const data = state.rows[0];
  const project = data?.project;
  const plan = data?.plan;
  const schedule = data?.schedule;
  const stages: Stage[] = schedule?.data?.inputs?.map((row: Stage) => ({ id: row.id, name: row.name,
    predecessors: row.predecessors, duration: row.duration })) || fallbackStages;
  const orders = data?.orders || [];
  const [materialFilter, setMaterialFilter] = useState('ALL');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState('');
  const [dirtyForms, setDirtyForms] = useState<string[]>([]);
  const hasUnsavedEdits = dirtyForms.length > 0;
  useEffect(() => {
    if (!hasUnsavedEdits) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ''; };
    const intercept = (event: MouseEvent) => {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const link = event.target instanceof Element ? event.target.closest('a[href]') : null;
      if (!(link instanceof HTMLAnchorElement) || link.origin !== window.location.origin ||
        link.pathname === window.location.pathname || link.target === '_blank' || link.hasAttribute('download')) return;
      if (!window.confirm('You have unsaved execution edits. Leave this project?')) {
        event.preventDefault(); event.stopPropagation();
      }
    };
    window.addEventListener('beforeunload', warn);
    document.addEventListener('click', intercept, true);
    return () => { window.removeEventListener('beforeunload', warn); document.removeEventListener('click', intercept, true); };
  }, [hasUnsavedEdits]);
  function markDirty(formId: string) {
    setDirtyForms(current => current.includes(formId) ? current : [...current, formId]);
  }
  async function mutate(suffix: string, payload: Record<string, unknown> = {}, formId?: string): Promise<boolean> {
    if (!project) return false;
    setBusy(true); setError(null); setNotice('');
    try {
      await command(`/v2/projects/${id}/execution${suffix}`, payload, project.revision);
      await state.refresh(); setNotice('Project execution updated.');
      if (formId) setDirtyForms(current => current.filter(value => value !== formId));
      return true;
    } catch (value) { setError(value); return false; } finally { setBusy(false); }
  }
  async function createPlan(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const f = new FormData(event.currentTarget);
    const line_notes = Object.fromEntries((data.award.selected || []).map((line: Record<string, string>) => [line.line_id, String(f.get(`note:${line.line_id}`) || '')]));
    await mutate('/plan', { notes: f.get('notes'), line_notes }, 'engineering');
  }
  async function createSchedule(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const f = new FormData(event.currentTarget);
    const activities = stages.map(stage => ({ id: stage.id, name: stage.name, predecessors: stage.predecessors,
      duration: Number(f.get(`duration:${stage.id}`)),
      material_line_ids: (plan?.data?.lines || []).filter((line: Record<string, string>) => (f.get(`activity:${line.line_id}`) || (schedule ? stages[0]?.id : 'installation')) === stage.id).map((line: Record<string, string>) => line.line_id),
    }));
    await mutate('/schedule', { activities, staging_days: Number(f.get('staging_days')),
      safety_days: Number(f.get('safety_days')), approval_days: Number(f.get('approval_days')),
      annual_holding_rate: String(f.get('annual_holding_rate')), reason: String(f.get('reason') || '') }, 'schedule');
  }
  async function receipt(event: FormEvent<HTMLFormElement>, orderId: string) {
    event.preventDefault(); const form = event.currentTarget; const f = new FormData(form);
    if (await mutate(`/orders/${orderId}/receipt`, { line_id: f.get('line_id'), quantity: String(f.get('quantity')),
      received_date: f.get('received_date') }, `receipt:${orderId}`)) form.reset();
  }
  async function inspection(event: FormEvent<HTMLFormElement>, receiptId: string) {
    event.preventDefault(); const f = new FormData(event.currentTarget);
    await mutate(`/receipts/${receiptId}/inspect`, { accepted: String(f.get('accepted')),
      rejected: String(f.get('rejected')), note: f.get('note') || '' }, `inspection:${receiptId}`);
  }
  if (!allowed) return <Empty title="Customer or awarded contractor workspace required" />;
  if (state.loading) return <Loading />;
  if (state.error) return <ErrorNotice error={state.error} />;
  if (!data) return <Empty title="Execution unavailable" />;
  const selected = data.award.selected || [];
  const requirement = Object.fromEntries((schedule?.data?.result?.material_requirements || []).map((row: Record<string, string>) => [row.id, row]));
  const milestones = new Set((data.milestones || []).map((row: Record<string, string>) => row.activity_id));
  const activityProgress: Record<string, any> = data.activity_progress || {};
  const ganttRows = schedule?.data?.result?.activities || [];
  const baselineRows = data.baseline_schedule?.data?.result?.activities || ganttRows;
  const critical = new Set((schedule?.data?.result?.critical_path || []).filter((row: Record<string, any>) => row.critical).map((row: Record<string, string>) => row.id));
  const start = Date.parse(project.start_date);
  const finish = Date.parse(schedule?.data?.result?.completion_date || project.target_date);
  const chartFinish = Math.max(finish, Date.parse(project.target_date));
  const span = Math.max(86400000, chartFinish - start);
  const spanDays = Math.ceil(span / 86400000);
  const weeklyAxis = spanDays <= 140;
  const ticks = weeklyAxis ? Array.from({ length: Math.floor(spanDays / 7) + 1 }, (_, index) => index * 7) : (() => {
    const offsets = [0]; const cursor = new Date(start); cursor.setUTCDate(1); cursor.setUTCMonth(cursor.getUTCMonth() + 1);
    while (cursor.getTime() <= chartFinish) { offsets.push(Math.round((cursor.getTime() - start) / 86400000)); cursor.setUTCMonth(cursor.getUTCMonth() + 1); }
    return offsets;
  })();
  const targetLeft = Math.max(0, Math.min(100, (Date.parse(project.target_date) - start) / span * 100));
  const forecastLeft = Math.max(0, Math.min(100, (finish - start) / span * 100));
  const today = new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Kolkata' });
  const approvedSchedule = Boolean(schedule?.data?.plan_id && plan?.status === 'APPROVED');
  const materialRows = selected.map((line: Record<string, any>) => {
    const order = orders.find((item: Record<string, any>) => item.lines?.some((part: Record<string, string>) => part.line_id === line.line_id));
    const orderLine = order?.lines?.find((part: Record<string, string>) => part.line_id === line.line_id);
    const delivered = (data.deliveries || []).filter((item: Record<string, string>) => item.line_id === line.line_id && item.status === 'DELIVERED');
    const pendingInspection = (data.receipts || []).some((receipt: Record<string, string>) => receipt.line_id === line.line_id && !(data.inspections || []).some((inspection: Record<string, string>) => inspection.receipt_id === receipt.id));
    const planning = requirement[line.line_id] as Record<string, any> | undefined;
    const actualDelivery = delivered.at(-1)?.actual_date;
    const remaining = Number(orderLine?.remaining ?? line.quantity);
    const delayed = remaining > 0 && Boolean((order?.released_at ? planning?.planned_delivery_date : planning?.planned_order_date) < today);
    const status = pendingInspection ? 'AWAITING_INSPECTION' : delayed ? 'DELAYED' : actualDelivery ? remaining > 0 ? 'PARTIALLY_DELIVERED' : 'DELIVERED' : order?.released_at ? 'UPCOMING_DELIVERY' : 'UPCOMING_ORDER';
    return { ...line, planning, order, orderLine, actualDelivery,
      deliveryVariance: data.delivery_variances?.[line.line_id], remaining, status };
  }).sort((a: Record<string, any>, b: Record<string, any>) => String(a.planning?.material_need_date || '').localeCompare(String(b.planning?.material_need_date || '')));
  const visibleMaterials = materialRows.filter((row: Record<string, any>) => materialFilter === 'ALL' ||
    (materialFilter === 'OUTSTANDING' ? row.remaining > 0 : materialFilter === 'DELIVERED' ? Boolean(row.actualDelivery) : row.status === materialFilter));
  const doneCount = (data.milestones || []).length;
  const revisionReasonRequired = orders.some((row: Record<string, string>) => Boolean(row.released_at)) ||
    doneCount > 0 || Object.values(activityProgress).some((row: any) => row.recorded_version !== null);
  return <>
    <div className="page-heading"><div><span className="eyebrow">Simulated project execution</span><h1>{project.name}</h1><p>Selected contractor: {data.award.contractor_name} · Project target {date(project.target_date)}</p></div><Link href={role === 'customer' ? `/marketplace/projects/${id}` : '/marketplace/overview'} className="button secondary">Back</Link></div>
    <div className="v2-summary"><div><span>Project stage</span><Status value={project.status} /></div><div><span>Selected bid</span><strong>{money(data.award.amount_inr)}</strong></div><div><span>Orders released</span><strong>{orders.filter((row: Record<string, string>) => row.released_at).length} / {orders.length}</strong></div></div>
    <ErrorNotice error={error} />{notice && <div className="notice success" role="status">{notice}</div>}
    <Section title="Approved engineering BOQ" eyebrow="Separate from the selected bid proposal"><div className="v2-content">
      {plan ? <><p><Status value={plan.status} /> · version {plan.version} · {plan.data.notes}</p><Table rows={plan.data.lines || []} keyName="line_id" columns={[
        { title: 'Equipment', render: row => <>{row.item_id}<small>{row.brand} · {row.model}</small></> },
        { title: 'Quantity / specification', render: row => <>{row.quantity} {row.unit}<small>{row.specification}</small></> },
        { title: 'Supplier', render: row => row.supplier_name },
        { title: 'Engineering note', render: row => row.engineering_note || '—' },
      ]} /></> : <p className="muted">The awarded contractor prepares the engineering BOQ for customer approval.</p>}
      {role === 'contractor' && (!plan || plan.status === 'DRAFT') && <form className="v2-form" onChangeCapture={() => markDirty('engineering')} onSubmit={createPlan}><label className="field"><span>Engineering scope and review notes</span><textarea name="notes" rows={3} minLength={5} maxLength={3000} defaultValue={plan?.data?.notes || ''} required /></label><details><summary>Notes for individual equipment lines</summary>{selected.map((line: Record<string, string>) => <label className="field" key={line.line_id}><span>{line.item_id} · {line.brand}</span><input name={`note:${line.line_id}`} defaultValue={plan?.data?.lines?.find((item: Record<string, string>) => item.line_id === line.line_id)?.engineering_note || ''} /></label>)}</details><button className="button primary" disabled={busy}>{plan ? 'Submit revised engineering BOQ' : 'Submit engineering BOQ'}</button></form>}
      {role === 'customer' && plan?.status === 'DRAFT' && <button className="button primary" disabled={busy} onClick={() => void mutate(`/plan/${plan.id}/approve`)}>Approve engineering BOQ</button>}
    </div></Section>
    {(schedule || plan?.status === 'APPROVED') && <Section title="Project and material schedule" eyebrow="Calculated activity and procurement dates"><div className="v2-content">
      {schedule ? <><p><Status value={schedule.data.status || 'APPROVED'} /> · Version {schedule.version} · Calendar days, Asia/Kolkata. {schedule.data.status === 'PROVISIONAL' && 'Engineering approval and customer PO release are pending. Supplier quote dates are planning inputs, not delivery commitments.'}</p><div className="v2-summary"><div><span>Customer target</span><strong>{date(project.target_date)}</strong></div><div><span>Earliest feasible completion</span><strong>{date(schedule.data.result.forecast_completion_date || schedule.data.result.completion_date)}</strong></div><div><span>{schedule.data.result.expected_delay_days > 0 ? 'Expected delay' : 'Available buffer'}</span><strong>{schedule.data.result.expected_delay_days > 0 ? schedule.data.result.expected_delay_days : schedule.data.result.available_buffer_days} calendar days</strong></div></div>
        <p>Recorded progress: {doneCount} of {ganttRows.length} activities completed. Actual starts and percentages appear only after the contractor records them.</p>
        {data.forecast_stale && <div className="notice error">New delivery or activity evidence was recorded after this forecast. The contractor should save a revised forecast; released PO terms stay unchanged.</div>}
        <div className="gantt-legend" aria-label="Schedule legend">{[
          ['is-planned', 'Planned'], ['is-complete', 'Completed'], ['is-critical', 'Critical'],
          ['is-delayed', 'Delayed'], ['is-pending', 'Awaiting actual start'],
        ].map(([kind, title]) => <span key={kind}><i className={`legend-swatch ${kind}`} />{title}</span>)}</div>
        <div className="gantt-scroll" tabIndex={0} role="region" aria-label="Scrollable project timeline"><div role="img" aria-label="Project Gantt chart with customer target and forecast completion" className="v2-gantt">
          <div className="v2-gantt-axis"><span /><div className="gantt-ticks">{ticks.map(tick => <small key={tick} style={{ position: 'absolute', left: `${tick / spanDays * 100}%`, whiteSpace: 'nowrap', transform: 'translateX(-25%)' }}>{new Date(start + tick * 86400000).toLocaleDateString('en-IN', { timeZone: 'UTC', day: 'numeric', month: 'short' })}</small>)}</div><span /></div>
          {ganttRows.map((row: Record<string, any>) => {
            const left = Math.max(0, (Date.parse(row.early_start) - start) / span * 100);
            const width = Math.max(2, (Date.parse(row.early_finish) - Date.parse(row.early_start)) / span * 100);
            const stage = stages.find(item => item.id === row.id);
            const pct = Number(activityProgress[row.id]?.progress_pct || 0);
            const status = milestones.has(row.id) ? 'Completed' : row.early_finish < today ? 'Delayed' : pct > 0 ? 'Ongoing' : row.early_start <= today ? 'Scheduled window' : 'Planned';
            const barClass = status === 'Completed' ? 'is-complete' : status === 'Delayed' ? 'is-delayed'
              : critical.has(row.id) ? 'is-critical' : status === 'Scheduled window' ? 'is-pending' : 'is-planned';
            return <div className="v2-gantt-row" key={row.id}><span>{stage?.name || row.id}{critical.has(row.id) ? ' · critical' : ''}<small>{row.remaining_duration_days ?? stage?.duration} forecast days · after {stage?.predecessors.join(', ') || 'project start'}</small></span>
              <div className="v2-gantt-track"><i className={barClass} style={{ left: `${left}%`, width: `${width}%` }} />
                <b className="gantt-target" title="Customer target" style={{ left: `calc(${targetLeft}% - 1px)` }} />
                <b className="gantt-forecast" title="Forecast completion" style={{ left: `calc(${forecastLeft}% - 1px)` }} /></div>
              <small>{date(row.early_start)} – {date(row.early_finish)} · {status}{pct > 0 && !milestones.has(row.id) ? ` ${pct}%` : ''}</small></div>;
          })}
        </div></div>
        <p className="muted">Dashed navy marker: customer target · Solid teal marker: forecast · {weeklyAxis ? 'Weekly' : 'Monthly'} time axis</p>
        {schedule.data.result.expected_delay_days > 0 && <div className="notice error">The customer target is infeasible by {schedule.data.result.expected_delay_days} calendar days. Critical stages: {(schedule.data.result.delay_causes || []).map((cause: Record<string, any>) => `${stages.find(stage => stage.id === cause.activity_id)?.name || cause.activity_id}${cause.material_ids?.length ? ` (material ${cause.material_ids.join(', ')})` : ''}`).join('; ')}.</div>}
        {!!schedule.data.result.alerts?.filter((alert: Record<string, string>) => alert.code !== 'TARGET_INFEASIBLE').length && <p className="muted">Review {schedule.data.result.alerts.filter((alert: Record<string, string>) => alert.code !== 'TARGET_INFEASIBLE').length} procurement timing alerts in the material table.</p>}
        {!!schedule.data.result.planning_uncertainties?.length && <div className="notice error">{schedule.data.result.planning_uncertainties.length} outstanding material lines have no confirmed complete-delivery date. Their forecast needs supplier follow-up.</div>}
        {!!data.schedule_versions?.length && <p className="muted">Schedule history: {data.schedule_versions.map((version: Record<string, any>) => `v${version.version} ${version.status} (${date(version.forecast_completion_date)})`).join(' · ')}</p>}
      </> : <p className="muted">The awarded contractor creates the execution schedule after engineering approval.</p>}
      {role === 'contractor' && plan?.status === 'APPROVED' && project.status !== 'COMPLETED' && <form className="v2-form" onChangeCapture={() => markDirty('schedule')} onSubmit={createSchedule}><h3>{approvedSchedule ? 'Save revised forecast' : 'Create execution schedule'}</h3><div className="v2-grid">{stages.map(stage => <label className="field" key={stage.id}><span>{stage.name} · full duration in days</span><input name={`duration:${stage.id}`} type="number" min="0" max="3650" defaultValue={schedule?.data?.inputs?.find((row: Record<string, string>) => row.id === stage.id)?.duration ?? stage.duration} required /></label>)}<label className="field"><span>Inspection and staging days</span><input name="staging_days" type="number" min="0" defaultValue={schedule?.data?.assumptions?.staging_days ?? 2} required /></label><label className="field"><span>Safety buffer days</span><input name="safety_days" type="number" min="0" defaultValue={schedule?.data?.assumptions?.safety_days ?? 3} required /></label><label className="field"><span>PO approval days</span><input name="approval_days" type="number" min="0" defaultValue={schedule?.data?.assumptions?.approval_days ?? 2} required /></label><label className="field"><span>Annual inventory holding rate (0–1)</span><input name="annual_holding_rate" type="number" min="0" max="1" step="0.001" defaultValue={schedule?.data?.assumptions?.annual_holding_rate ?? '0.15'} required /></label></div><details><summary>Assign each equipment line to its first required activity</summary>{(plan.data.lines || []).map((line: Record<string, string>) => <label className="field" key={line.line_id}><span>{line.item_id} · {line.brand}</span><select name={`activity:${line.line_id}`} defaultValue={schedule?.data?.inputs?.find((row: Record<string, any>) => row.materials?.some((material: Record<string, string>) => material.id === line.line_id))?.id || stages[0]?.id}>{stages.map(stage => <option key={stage.id} value={stage.id}>{stage.name}</option>)}</select></label>)}</details><label className="field"><span>Reason for revised forecast {revisionReasonRequired ? '(required)' : '(optional)'}</span><textarea name="reason" rows={2} minLength={5} required={revisionReasonRequired} /></label><button className="button primary" disabled={busy}>Calculate and save forecast</button></form>}
    </div></Section>}
    {schedule && <Section title="Material requirements and inventory" eyebrow="Just-in-time plan from each activity's first material need"><div className="v2-content">
      <p>Estimated inventory holding: {money(schedule.data.result.estimated_holding_cost_total_inr || '0')} at an annual rate of {Number(schedule.data.assumptions?.annual_holding_rate || 0) * 100}%. Actual holding cost is unavailable until consumption is recorded.</p>
      <label className="field"><span>Filter materials</span><select value={materialFilter} onChange={event => setMaterialFilter(event.target.value)}>{[['ALL', 'All materials'], ['UPCOMING_ORDER', 'Upcoming orders'], ['UPCOMING_DELIVERY', 'Upcoming deliveries'], ['DELIVERED', 'Delivered materials'], ['DELAYED', 'Delayed materials'], ['AWAITING_INSPECTION', 'Awaiting inspection'], ['OUTSTANDING', 'Outstanding requirements']].map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
      <Table rows={visibleMaterials} keyName="line_id" columns={[
        { title: 'Equipment / supplier', render: row => <>{row.equipment_name || row.item_id}<small>{row.item_id} · {row.supplier_name}</small></> },
        { title: 'Activity / lead', render: row => <>{stages.find(stage => stage.id === row.planning?.activity_id)?.name || row.planning?.activity_id}<small>{row.planning?.supplier_lead_days ?? '—'} calendar days</small></> },
        { title: 'Order / delivery plan', render: row => <>Order {date(row.planning?.planned_order_date || row.planning?.latest_po_date)}<small>Deliver {date(row.planning?.planned_delivery_date || row.planning?.required_on_site)}</small></> },
        { title: 'Need / actual', render: row => <>Need {date(row.planning?.material_need_date)}<small>Quote {date(row.delivery_date)} · Forecast {date(row.planning?.forecast_delivery_date)} · Actual {date(row.actualDelivery)}</small>{row.deliveryVariance !== null && row.deliveryVariance !== undefined && <small>Completed delivery variance: {row.deliveryVariance > 0 ? '+' : ''}{row.deliveryVariance} days</small>}</> },
        { title: 'Quantity', render: row => <>{row.quantity} {row.unit}<small>{row.orderLine?.received || 0} received · {row.orderLine?.accepted || 0} accepted · {row.remaining} remaining</small></> },
        { title: 'Holding estimate / status', render: row => <>{money(row.planning?.estimated_holding_cost_inr || '0')}<small>{row.planning?.holding_days ?? 0} days · <Status value={row.status} /></small></> },
      ]} />
    </div></Section>}
    {schedule && <Section title="Purchase orders"><div className="v2-content"><p className="muted">Order values come from the selected, confirmed supplier allocation. The customer releases each order. The awarded project budget already reserves these materials.</p>
      {role === 'contractor' && !orders.length && approvedSchedule && <button className="button primary" disabled={busy} onClick={() => void mutate('/orders/prepare')}>Prepare grouped purchase orders</button>}
      {!approvedSchedule && <p className="muted">Purchase orders can be prepared after the engineering BOQ is approved and the execution schedule is saved.</p>}
      {orders.length > 0 && <Table rows={orders} columns={[
        { title: 'Supplier', render: row => <>{row.supplier_name}<small>{row.lines.length} equipment lines</small></> },
        { title: 'Amount', render: row => money(row.total_inr) },
        { title: 'Status', render: row => <Status value={row.status} /> },
        { title: 'Released', render: row => date(row.released_at) },
        { title: '', render: row => role === 'customer' && row.status === 'DRAFT' ? <button className="button secondary" disabled={busy} onClick={() => void mutate(`/orders/${row.id}/release`)}>Release PO</button> : null },
      ]} />}
    </div></Section>}
    {role === 'contractor' && orders.some((row: Record<string, string>) => row.released_at) && <Section title="Physical receipt and inspection"><div className="v2-content"><p className="muted">Supplier shipment reports are separate from physical receipt. Record only received quantities, then inspect each receipt.</p>
      {orders.filter((row: Record<string, string>) => row.status !== 'DRAFT' && row.status !== 'CLOSED').map((order: Record<string, any>) => <form className="v2-form v2-order-form" key={order.id} onChangeCapture={() => markDirty(`receipt:${order.id}`)} onSubmit={e => void receipt(e, order.id)}><h3>{order.supplier_name}</h3><div className="v2-grid"><label className="field"><span>Equipment</span><select name="line_id">{order.lines.map((line: Record<string, string>) => <option value={line.line_id} key={line.line_id}>{line.item_id} · delivered {line.delivered} · received {line.received}</option>)}</select></label><label className="field"><span>Quantity received</span><input name="quantity" type="number" step="0.0001" min="0.0001" required /></label><label className="field"><span>Received date</span><input name="received_date" type="date" required /></label></div><button className="button secondary" disabled={busy}>Record physical receipt</button></form>)}
      {(data.receipts || []).map((receiptRow: Record<string, any>) => { const inspected = (data.inspections || []).find((row: Record<string, string>) => row.receipt_id === receiptRow.id); return <div key={receiptRow.id} className="v2-order-form"><h3>{receiptRow.line_id} · {receiptRow.quantity} received {date(receiptRow.received_date)}</h3>{inspected ? <p>Accepted {inspected.accepted} · rejected {inspected.rejected}</p> : <form className="v2-form" onChangeCapture={() => markDirty(`inspection:${receiptRow.id}`)} onSubmit={e => void inspection(e, receiptRow.id)}><div className="v2-grid"><label className="field"><span>Accepted quantity</span><input name="accepted" type="number" step="0.0001" min="0" defaultValue={receiptRow.quantity} required /></label><label className="field"><span>Rejected quantity</span><input name="rejected" type="number" step="0.0001" min="0" defaultValue="0" required /></label></div><label className="field"><span>Inspection note</span><input name="note" /></label><button className="button secondary" disabled={busy}>Record inspection</button></form>}</div>; })}
    </div></Section>}
    {schedule && <Section title="Project milestones"><div className="v2-content"><Table rows={schedule.data.inputs || []} keyName="id" columns={[
      { title: 'Activity', render: row => row.name },
      { title: 'Original approved plan', render: row => { const planned = baselineRows.find((item: Record<string, string>) => item.id === row.id); return <>{date(planned?.early_start)}<small>Finish {date(planned?.early_finish)}</small></>; } },
      { title: 'Actual dates', render: row => <>Start {date(activityProgress[row.id]?.actual_start_date)}<small>Finish {date(activityProgress[row.id]?.actual_finish_date)}</small></> },
      { title: 'Progress', render: row => <>{activityProgress[row.id]?.progress_pct || '0'}%<small><Status value={milestones.has(row.id) ? 'COMPLETED' : Number(activityProgress[row.id]?.progress_pct || 0) > 0 ? 'ONGOING' : 'PLANNED'} /></small></> },
    ]} />
    {role === 'contractor' && approvedSchedule && project.status !== 'COMPLETED' && <form className="v2-form v2-order-form" onChangeCapture={() => markDirty('progress')} onSubmit={async e => { e.preventDefault(); const f = new FormData(e.currentTarget); await mutate(`/activities/${f.get('activity_id')}/progress`, { actual_start_date: f.get('actual_start_date'), progress_pct: String(f.get('progress_pct')), note: f.get('note') || '' }, 'progress'); }}><h3>Record actual activity progress</h3><div className="v2-grid"><label className="field"><span>Activity</span><select name="activity_id">{(schedule.data.inputs || []).filter((row: Record<string, string>) => !milestones.has(row.id)).map((row: Record<string, string>) => <option key={row.id} value={row.id}>{row.name}</option>)}</select></label><label className="field"><span>Actual start date</span><input name="actual_start_date" type="date" required /></label><label className="field"><span>Progress percent (0–99 until completion)</span><input name="progress_pct" type="number" min="0" max="99" step="0.01" required /></label><label className="field"><span>Progress note</span><input name="note" /></label></div><button className="button secondary" disabled={busy}>Record progress</button></form>}
    {role === 'contractor' && approvedSchedule && project.status !== 'COMPLETED' && <form className="v2-form v2-order-form" onChangeCapture={() => markDirty('milestone')} onSubmit={async e => { e.preventDefault(); const f = new FormData(e.currentTarget); await mutate('/milestones', { activity_id: f.get('activity_id'), completed_date: f.get('completed_date'), note: f.get('note') || '' }, 'milestone'); }}><h3>Record completed activity</h3><div className="v2-grid"><label className="field"><span>Activity</span><select name="activity_id">{(schedule.data.inputs || []).filter((row: Record<string, string>) => !milestones.has(row.id)).map((row: Record<string, string>) => <option key={row.id} value={row.id}>{row.name}</option>)}</select></label><label className="field"><span>Completed date</span><input name="completed_date" type="date" required /></label></div><label className="field"><span>Note</span><input name="note" /></label><button className="button secondary" disabled={busy}>Complete activity</button></form>}</div></Section>}
    {role === 'customer' && project.status === 'IN_EXECUTION' && <Section title="Project completion"><div className="v2-content"><p>Completion requires every released order to be closed after inspection and every scheduled activity to be completed.</p><button className="button primary" disabled={busy || !orders.length || orders.some((row: Record<string, string>) => row.status !== 'CLOSED') || (schedule?.data?.inputs || []).some((row: Record<string, string>) => !milestones.has(row.id))} onClick={() => void mutate('/complete')}>Complete Project</button></div></Section>}
  </>;
}
export default function ExecutionPage({ params }: { params: Promise<{ id: string }> }) { const { id } = use(params); return <Shell><Execution id={id} /></Shell>; }
