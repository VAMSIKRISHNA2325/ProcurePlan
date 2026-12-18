'use client';
import { use, useEffect, useRef, useState, FormEvent } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { Shell } from '../../../../components/shell';
import { useAuth } from '../../../../components/auth';
import { useRecords } from '../../../../components/data';
import { DownloadAction, PrivateDocumentHistory } from '../../../../components/document-download';
import { CoverageMeter, WorkflowStepper } from '../../../../components/workflow-ui';
import { Empty, ErrorNotice, Loading, Section, Status, Table } from '../../../../components/ui';
import { command, date, instant, money } from '../../../../lib/api';

type Row = Record<string, any>;
type ChosenPair = { line_id: string; offer_id: string; supplier_name: string; item_name: string;
  specification: string; quantity: string; unit: string; required_by: string };
const stages = ['Review project', 'Prepare proposal', 'Match suppliers', 'Send requests', 'Check responses', 'Accept invitation', 'Submit bid'];

function MatchList({ rows, interactive, autoSelectFirst, requested, selected, onSelect }: {
  rows: Row[]; interactive: boolean; autoSelectFirst: boolean; requested: Set<string>; selected: Record<string, string[]>;
  onSelect: (lineId: string, offerId: string, checked: boolean, defaults: string[]) => void;
}) {
  if (!rows.length) return <Empty title="No supplier matches available">Review the BOM or refresh supplier matching.</Empty>;
  return <div>{rows.map(row => {
    const top = row.top_five || [];
    const all = row.all_eligible || top;
    const defaults = autoSelectFirst ? top.slice(0, 1).map((offer: Row) => offer.offer_id) : [];
    const columns = [
      ...(interactive ? [{ title: 'Request', render: (offer: Row) => requested.has(`${row.line_id}:${offer.offer_id}`)
        ? 'Requested' : <input type="checkbox" aria-label={`Request ${row.item_name} from ${offer.supplier_name}`}
          checked={(selected[row.line_id] ?? defaults).includes(offer.offer_id)}
          onChange={event => onSelect(row.line_id, offer.offer_id, event.target.checked, defaults)} /> }] : []),
      { title: 'Supplier', render: (offer: Row) => <>{offer.supplier_name}<small>{offer.brand} · {offer.model}</small></> },
      { title: 'Product specification', render: (offer: Row) => offer.specification },
      { title: 'Available', render: (offer: Row) => `${Number(offer.available_quantity).toLocaleString('en-IN', { maximumFractionDigits: 4 })} ${row.unit}` },
      { title: 'Indicative unit', render: (offer: Row) => money(offer.unit_price) },
      { title: 'Lead time', render: (offer: Row) => `${offer.lead_days} days` },
      { title: 'Quality / reliability', render: (offer: Row) => <>{Number(offer.criteria?.quality).toFixed(0)}/100<small>On time {Number(offer.on_time_pct).toFixed(0)}% · risk {Number(offer.criteria?.risk).toFixed(1)}/5</small></> },
      { title: 'Score', render: (offer: Row) => Number(offer.score).toFixed(3) },
    ];
    const reasons = [...new Set((row.excluded || []).flatMap((offer: Row) => offer.reasons || []))];
    return <details key={row.line_id} open={row.line_id === rows[0]?.line_id} style={{ borderTop: '1px solid #d1d5db', padding: '14px 0' }}>
      <summary style={{ cursor: 'pointer' }}><strong>{row.item_name} · {row.quantity} {row.unit}</strong> · {row.eligible_count} eligible offers</summary>
      <p className="muted">Top five eligible offers are shown below. Expand the full list for more options.</p>
      {top.length ? <Table rows={top} keyName="offer_id" columns={columns} /> : <p className="notice">No eligible offer for this line. Review its quantity, required date and supplier limits. {reasons.slice(0, 3).join('; ')}</p>}
      {all.length > top.length && <details><summary>Show all {all.length} eligible offers</summary><Table rows={all} keyName="offer_id" columns={columns} /></details>}
    </details>;
  })}</div>;
}

function Invitation({ id }: { id: string }) {
  const router = useRouter();
  const { identity } = useAuth();
  const role = identity?.active_membership?.role;
  const detail = useRecords(role === 'contractor' ? `/v2/invitations/${id}` : null);
  const item = detail.rows[0];
  const status = String(item?.invitation?.status || '');
  const project = item?.project;
  const proposal = item?.proposal;
  const sourceable = ['PENDING', 'SOURCING', 'ACCEPTED', 'BID_SUBMITTED'].includes(status);
  const projectDetails = useRecords(role === 'contractor' && project ? `/v2/projects/${project.id}` : null, project?.revision);
  const catalog = useRecords(role === 'contractor' && proposal ? '/v2/equipment' : null);
  const matches = useRecords(sourceable ? `/v2/invitations/${id}/matches` : null, proposal?.id || item?.baseline?.id);
  const readiness = useRecords(proposal ? `/v2/invitations/${id}/readiness` : null, proposal?.id);
  const allRequests = useRecords(proposal ? '/v2/requests' : null, proposal?.id);
  const messages = useRecords(item?.bid ? `/v2/invitations/${id}/messages` : null, item?.bid?.id);
  const relatedRequests = allRequests.rows.filter(row => row.invitation_id === id);
  const ready = readiness.rows[0];
  const matchRows: Row[] = matches.rows[0]?.matches || [];
  const lines: Row[] = proposal?.data?.lines || [];
  const baselineLines: Row[] = item?.baseline?.data?.lines || [];
  const planning = projectDetails.rows[0]?.planning;
  const [stage, setStage] = useState(1);
  const [proposalDirty, setProposalDirty] = useState(false);
  const [bidDirty, setBidDirty] = useState(false);
  const [selectionDirty, setSelectionDirty] = useState(false);
  const [messageDirty, setMessageDirty] = useState(false);
  const dirty = proposalDirty || bidDirty || selectionDirty || messageDirty;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [selectedOffers, setSelectedOffers] = useState<Record<string, string[]>>({});
  const progressionRef = useRef('');
  const manuallyNavigatedRef = useRef(false);

  // Workflow progress is reconstructed from server records after a reload. Draft form edits stay in memory only.
  const progression = item ? [id, status, proposal?.id || '', relatedRequests.map(row => row.id).join(','),
    ready?.allocation_id || '', ready?.allocation_current || false, item.bid?.id || ''].join('|') : '';
  useEffect(() => {
    if (!progression || detail.loading || (proposal && (allRequests.loading || readiness.loading))) return;
    if (progression === progressionRef.current) return;
    progressionRef.current = progression;
    if (manuallyNavigatedRef.current) return;
    if (item.bid || status === 'ACCEPTED' || status === 'BID_SUBMITTED') setStage(7);
    else if (status === 'SOURCING' && ready?.allocation_current) setStage(6);
    else if (status === 'SOURCING' && relatedRequests.length) setStage(5);
    else if (status === 'SOURCING') setStage(2);
    else setStage(1);
  }, [progression, detail.loading, proposal, allRequests.loading, readiness.loading, item, status, ready?.allocation_current, relatedRequests.length]);
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ''; };
    const guardLink = (event: MouseEvent) => {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const target = event.target;
      const link = target instanceof Element ? target.closest('a[href]') : null;
      if (!link || link.getAttribute('target') === '_blank' || link.hasAttribute('download')) return;
      if (!window.confirm('You have unsaved edits. Leave this invitation?')) { event.preventDefault(); event.stopPropagation(); }
    };
    window.addEventListener('beforeunload', warn);
    document.addEventListener('click', guardLink, true);
    return () => { window.removeEventListener('beforeunload', warn); document.removeEventListener('click', guardLink, true); };
  }, [dirty]);

  if (role !== 'contractor') return <div className="page-heading"><h1>Contractor workspace required</h1></div>;
  if (detail.loading) return <Loading />;
  if (detail.error) return <ErrorNotice error={detail.error} />;
  if (!item) return <Empty title="Invitation unavailable" />;

  const deadlines = item.deadlines || {};
  const supplierClosed = deadlines.supplier_deadline && new Date(deadlines.supplier_deadline).getTime() <= Date.now();
  const acceptanceClosed = deadlines.acceptance_deadline && new Date(deadlines.acceptance_deadline).getTime() <= Date.now();
  const bidClosed = (deadlines.bid_deadline || item.tender?.deadline) && new Date(deadlines.bid_deadline || item.tender.deadline).getTime() <= Date.now();
  const canPrepare = status === 'PENDING' && project.status === 'TENDER_OPEN' && !supplierClosed;
  const canSource = ['SOURCING', 'ACCEPTED'].includes(status) && project.status === 'TENDER_OPEN' && !supplierClosed;
  const canBid = ['ACCEPTED', 'BID_SUBMITTED'].includes(status) && project.status === 'TENDER_OPEN' && !bidClosed;
  const maxStage = status === 'PENDING' ? 1 : proposal ? (status === 'ACCEPTED' || status === 'BID_SUBMITTED' || item.bid ? 7 : 6) : 1;
  const requestedPairs = new Set<string>((matches.rows[0]?.requested_pairs || []).map((pair: Row) => `${pair.line_id}:${pair.offer_id}`));
  const defaults = (row: Row) => relatedRequests.length ? [] : (row.top_five || []).slice(0, 1).map((offer: Row) => offer.offer_id);
  const chosenPairs: ChosenPair[] = matchRows.flatMap(row => (selectedOffers[row.line_id] ?? defaults(row))
    .filter(offerId => !requestedPairs.has(`${row.line_id}:${offerId}`) &&
      (row.all_eligible || row.top_five || []).some((offer: Row) => offer.offer_id === offerId))
    .map(offerId => ({ line_id: row.line_id, offer_id: offerId,
      supplier_name: (row.all_eligible || []).find((offer: Row) => offer.offer_id === offerId)?.supplier_name || 'Unknown supplier',
      item_name: row.item_name, specification: lines.find(line => line.id === row.line_id)?.specification || '',
      quantity: String(row.quantity), unit: row.unit,
      required_by: lines.find(line => line.id === row.line_id)?.required_by || '' })));
  const groupedPreview = [...new Set(chosenPairs.map(pair => pair.supplier_name))]
    .map(name => ({ name, lines: chosenPairs.filter(pair => pair.supplier_name === name) }));
  const groupedRequests = [...new Set(relatedRequests.map(row => row.supplier_org_id))].map(orgId => {
    const requests = relatedRequests.filter(row => row.supplier_org_id === orgId);
    return { id: orgId, name: requests[0].supplier_name, requests };
  });

  function changeStage(next: number) {
    if (busy || next < 1 || next > maxStage || next === stage) return;
    manuallyNavigatedRef.current = true;
    setStage(next);
  }
  async function mutate(path: string, payload: Record<string, unknown>, method = 'POST', nextStage?: number) {
    setBusy(true); setError(null);
    try {
      await command(path, payload, project.revision, method);
      await detail.refresh();
      await Promise.all([matches.refresh(), readiness.refresh(), allRequests.refresh(), messages.refresh()]);
      if (nextStage) { manuallyNavigatedRef.current = true; setStage(nextStage); }
      return true;
    } catch (value) { setError(value); return false; }
    finally { setBusy(false); }
  }
  function selectOffer(lineId: string, offerId: string, checked: boolean, initial: string[]) {
    const current = selectedOffers[lineId] ?? (relatedRequests.length ? [] : initial);
    setSelectedOffers({ ...selectedOffers, [lineId]: checked ? [...new Set([...current, offerId])] : current.filter(value => value !== offerId) });
    setSelectionDirty(true);
  }
  async function prepare() { await mutate(`/v2/invitations/${id}/respond`, { decision: 'PREPARE' }, 'POST', 2); }
  async function decline() {
    if (dirty && !window.confirm('Discard unsaved edits before declining?')) return;
    if (!window.confirm('Decline this simulated invitation? Open supplier requests will close.')) return;
    await mutate(`/v2/invitations/${id}/respond`, { decision: 'DECLINE', reason: 'Unable to participate' }, 'POST', 1);
  }
  async function editProposal(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const remove_ids = form.getAll('remove').map(String);
    const added = String(form.get('add_item') || '');
    const updated = await mutate(`/v2/invitations/${id}/proposal`, {
      reason: String(form.get('reason') || ''), remove_ids,
      add_lines: added ? [{ item_id: added, quantity: String(form.get('add_quantity') || '1'),
        required_by: String(form.get('add_date') || project.target_completion_date) }] : [],
      lines: lines.filter(line => !remove_ids.includes(line.id)).map(line => ({
        id: line.id, quantity: String(form.get(`quantity:${line.id}`)), required_by: String(form.get(`date:${line.id}`)),
        proposed_specification: String(form.get(`proposed_specification:${line.id}`) || '').trim() || null,
        constraints: {
          acceptable_brand: String(form.get(`brand:${line.id}`) || '').trim() || null,
          max_unit_price_inr: String(form.get(`max_price:${line.id}`) || '').trim() || null,
          min_quality_score_100: String(form.get(`min_quality:${line.id}`) || '').trim() || null,
        },
      })),
    }, 'PATCH', 3);
    if (updated) { setProposalDirty(false); setSelectionDirty(false); setSelectedOffers({}); }
  }
  async function sendRequests() {
    if (proposalDirty) { setError(new Error('Save your proposal edits before sending supplier requests.')); return; }
    if (!chosenPairs.length) { setError(new Error('Choose at least one new supplier offer.')); return; }
    if (!relatedRequests.length && matchRows.some(row => !chosenPairs.some(pair => pair.line_id === row.line_id))) {
      setError(new Error('Choose at least one supplier for every equipment line.')); return;
    }
    const sent = await mutate(`/v2/invitations/${id}/requests`, {
      selected: chosenPairs.map(({ line_id, offer_id }) => ({ line_id, offer_id })),
    }, 'POST', 4);
    if (sent) { setSelectionDirty(false); setSelectedOffers({}); router.push('/marketplace/overview'); }
  }
  async function submitBid(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const submitted = await mutate(`/v2/invitations/${id}/bid`, {
      duration_days: Number(form.get('duration_days')),
      works_inr: String(form.get('works_inr')),
      contractor_fee_inr: String(form.get('contractor_fee_inr')),
      contingency_inr: String(form.get('contingency_inr')),
      transportation_inr: String(form.get('transportation_inr')),
      additional_charges_inr: String(form.get('additional_charges_inr')),
      terms: String(form.get('terms') || ''), scope_notes: String(form.get('scope_notes') || ''),
    }, 'POST', 7);
    if (submitted) setBidDirty(false);
  }
  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const sent = await mutate(`/v2/invitations/${id}/messages`, { text: String(new FormData(form).get('message') || '') });
    if (sent) { form.reset(); setMessageDirty(false); }
  }

  return <>
    <div className="page-heading"><div><span className="eyebrow">Contractor invitation · simulated</span><h1>{project.name}</h1><p>{project.customer_name} · {project.category} · {project.location}, {project.region}</p></div>
      <Link className="button secondary" href="/marketplace">← Back to Marketplace</Link></div>
    <div className="v2-summary"><div><span>Invitation</span><Status value={status} /></div><div><span>Supplier confirmation by</span><strong>{instant(deadlines.supplier_deadline)}</strong></div><div><span>Formal acceptance by</span><strong>{instant(deadlines.acceptance_deadline)}</strong></div><div><span>Contractor bid by</span><strong>{instant(deadlines.bid_deadline || item.tender?.deadline)}</strong></div></div>
    <ErrorNotice error={error} />
    {project.awarded_contractor_org_id === identity?.active_membership?.org_id && <Section title="Selected contractor"><div className="v2-content"><p>Your organization was selected for this simulated project.</p><Link className="button primary" href={`/marketplace/projects/${project.id}/execution`}>Open Project Execution</Link></div></Section>}
    {status === 'NOT_SELECTED' && <div className="notice">Another contractor was selected. Your submitted bid remains in project history.</div>}
    {status === 'DECLINED' && <div className="notice">This invitation was declined. The record remains available for review.</div>}
    <WorkflowStepper steps={stages} current={stage} availableThrough={maxStage} busy={busy}
      completed={[...(proposal ? [1] : []), ...(proposal && !proposalDirty ? [2] : []),
        ...(relatedRequests.length ? [3, 4] : []), ...(ready?.allocation_current ? [5] : []),
        ...(['ACCEPTED', 'BID_SUBMITTED'].includes(status) || item.bid ? [6] : []), ...(item.bid ? [7] : [])]}
      onChange={changeStage} />

    {stage === 1 && <>
      <Section title="Project brief" eyebrow="Review before preparing"><div className="v2-content">
        <div className="v2-grid">
          <p><strong>Customer</strong><br />{project.customer_name}</p><p><strong>Project category</strong><br />{project.category} · {project.mount_type}</p>
          <p><strong>Punjab site</strong><br />{project.location}, {project.region}</p><p><strong>Required capacity</strong><br />{project.ac_mw} MW AC · {project.site_acres} acres</p>
          <p><strong>Budget range</strong><br />{money(project.budget_min_inr)} – {money(project.budget_max_inr)}</p><p><strong>Schedule</strong><br />{date(project.planned_start_date)} to {date(project.target_completion_date)}{planning?.target_duration_days ? ` · ${planning.target_duration_days} days` : ''}</p>
        </div>
        <p><strong>Additional requirements</strong><br />{project.additional_requirements || 'None stated.'}</p>
        <ErrorNotice error={projectDetails.error} />
        {planning && <p className="muted">Customer priorities: cost {planning.cost_weight_pct}% · quality {planning.quality_weight_pct}% · schedule {planning.schedule_weight_pct}% · risk {planning.risk_weight_pct}%. Planning works, fee and contingency are customer provisions; your actual bid may differ.</p>}
      </div></Section>
      <Section title="Complete customer planning BOM" eyebrow="Shared baseline"><div className="v2-content"><p className="muted">All invited contractors received this baseline. Indicative material prices are simulated planning values.</p>
        <Table rows={baselineLines} columns={[
          { title: 'Equipment', render: line => <>{line.item_name}<small>{line.group_name} · {line.item_id}</small></> },
          { title: 'Specification', render: line => line.specification },
          { title: 'Quantity', render: line => `${line.quantity} ${line.unit}` },
          { title: 'Required by', render: line => date(line.required_by) },
          { title: 'Eligible suppliers', render: line => matchRows.find(row => row.line_id === line.id)?.eligible_count ?? (matches.loading ? 'Loading' : '—') },
          { title: 'Indicative total', render: line => money(line.estimated_line_total_inr) },
        ]} />
      </div></Section>
      <Section title="Recommended suppliers for every BOM line" eyebrow="Review before preparing"><div className="v2-content">
        <ErrorNotice error={matches.error} />{matches.loading ? <Loading /> : <MatchList rows={matchRows} interactive={false} autoSelectFirst={false} requested={requestedPairs} selected={selectedOffers} onSelect={selectOffer} />}
        {status === 'PENDING' && <div className="v2-actions"><button type="button" className="button secondary" disabled={busy} onClick={() => void decline()}>Decline invitation</button>
          <button type="button" className="button primary" disabled={busy || !canPrepare || matches.loading} onClick={() => void prepare()}>Prepare private proposal · no acceptance yet</button></div>}
        {status === 'PENDING' && !canPrepare && <p className="notice">The preliminary supplier sourcing deadline has passed. This invitation can no longer be prepared.</p>}
      </div></Section>
    </>}

    {maxStage >= 2 && <div style={{ display: stage === 2 ? undefined : 'none' }}><Section title="Prepare your private proposal" eyebrow="Your project materials" className="proposal-panel"><div className="v2-content">
      <div className="document-toolbar"><p className="muted">Review your project materials. Required customer lines remain in the proposal.</p><Status value={proposalDirty ? 'Unsaved changes' : 'Saved revision'} /></div>
      <ErrorNotice error={catalog.error} />
      <form key={proposal?.id} onChangeCapture={() => setProposalDirty(true)} onSubmit={editProposal}>
        <div className="table-scroll bom-table"><table><thead><tr><th>Equipment</th><th>Specification</th><th>Quantity</th><th>Required by</th><th>Supplier criteria</th><th>Remove own addition</th></tr></thead><tbody>
          {lines.map(line => <tr key={line.id}><td>{line.item_name}</td><td>{line.specification}</td>
            <td><input aria-label={`${line.item_name} quantity`} name={`quantity:${line.id}`} type="number" step="0.0001" min="0.0001" defaultValue={line.quantity} required /> {line.unit}</td>
            <td><input aria-label={`${line.item_name} required by`} name={`date:${line.id}`} type="date" defaultValue={line.required_by} required /></td>
            <td><details><summary>Set limits or propose a specification</summary><label className="field"><span>Proposed specification for customer review</span><input name={`proposed_specification:${line.id}`} maxLength={1000} defaultValue={line.proposed_specification || ''} /></label><small>The required catalog specification remains in force for supplier matching until an authorized revision.</small><label className="field"><span>Required brand</span><input name={`brand:${line.id}`} defaultValue={line.contractor_constraints?.acceptable_brand || ''} /></label><label className="field"><span>Maximum unit price (INR)</span><input name={`max_price:${line.id}`} type="number" step="0.01" min="0.01" defaultValue={line.contractor_constraints?.max_unit_price_inr || ''} /></label><label className="field"><span>Minimum quality (0–100)</span><input name={`min_quality:${line.id}`} type="number" step="0.01" min="0" max="100" defaultValue={line.contractor_constraints?.min_quality_score_100 || ''} /></label></details></td>
            <td>{baselineLines.some(base => base.id === line.id) ? 'Required' : <input type="checkbox" name="remove" value={line.id} aria-label={`Remove ${line.item_name}`} />}</td></tr>)}
        </tbody></table></div>
        <div className="v2-grid"><label className="field"><span>Add catalog item</span><select name="add_item" defaultValue=""><option value="">No new item</option>{catalog.rows.filter(sku => !lines.some(line => line.item_id === sku.item_id)).map(sku => <option key={sku.item_id} value={sku.item_id}>{sku.item_name} · {sku.unit}</option>)}</select></label>
          <label className="field"><span>New item quantity</span><input name="add_quantity" type="number" step="0.0001" min="0.0001" defaultValue="1" /></label>
          <label className="field"><span>New item required by</span><input name="add_date" type="date" defaultValue={project.target_completion_date} /></label></div>
        <div className="v2-actions"><label className="field"><span>Reason for revision</span><input name="reason" minLength={5} defaultValue="Revise contractor proposal" required /></label><button className="button primary" disabled={busy || project.status !== 'TENDER_OPEN'}>Save proposal version</button>
          <DownloadAction path={`/v2/invitations/${id}/exports/bom.pdf?proposal_version=${proposal?.version}`} disabled={busy || proposalDirty}>Download BOM PDF</DownloadAction></div>
        {proposalDirty && <p className="muted">Save your proposal changes before downloading its current BOM.</p>}
      </form>
      {status === 'SOURCING' && <div className="v2-actions"><button className="button secondary" disabled={busy} onClick={() => void decline()}>Withdraw before acceptance</button></div>}
    </div></Section></div>}

    {stage === 3 && <Section title="Choose supplier offers" eyebrow="Top five and all eligible"><div className="v2-content">
      <p className="muted">Each line shows the top five technically eligible offers. Expand a line to review every eligible supplier. Indicative offers need a supplier confirmation before allocation.</p>
      <ErrorNotice error={matches.error} />{matches.loading ? <Loading /> : <MatchList rows={matchRows} interactive={canSource} autoSelectFirst={!relatedRequests.length} requested={requestedPairs} selected={selectedOffers} onSelect={selectOffer} />}
      <h3>Grouped supplier request preview</h3><p className="muted">Each supplier receives only the selected equipment lines below.</p>
      {!groupedPreview.length ? <Empty title="No new offers selected" /> : <Table rows={groupedPreview} keyName="name" columns={[
        { title: 'Supplier', render: row => row.name },
        { title: 'Equipment and requirements', render: row => row.lines.map((line: ChosenPair) => <div key={line.line_id}><strong>{line.item_name}</strong><small>{line.specification} · {line.quantity} {line.unit} · required {date(line.required_by)}</small></div>) },
        { title: 'Lines', render: row => row.lines.length },
        { title: 'Supplier response by', render: () => instant(deadlines.supplier_deadline) },
      ]} />}
      <div className="v2-actions"><button type="button" className="button primary" disabled={busy || !canSource || !matchRows.length || !chosenPairs.length || proposalDirty} onClick={() => void sendRequests()}>{relatedRequests.length ? 'Request additional suppliers' : 'Send Supplier RFQs'}</button></div>
      {proposalDirty && <p className="notice">Save your proposal edits before sending supplier requests.</p>}
      {!canSource && <p className="notice">Supplier sourcing is closed or this invitation is no longer in sourcing.</p>}
    </div></Section>}

    {stage === 4 && <Section title="Supplier requests and responses" eyebrow="Grouped by supplier"><div className="v2-content">
      <ErrorNotice error={allRequests.error} />{allRequests.loading ? <Loading /> : !groupedRequests.length ? <Empty title="No requests sent">Choose eligible offers and send grouped supplier requests.</Empty> : <Table rows={groupedRequests} columns={[
        { title: 'Supplier', render: row => row.name },
        { title: 'Requests', render: row => row.requests.length },
        { title: 'Progress and status', render: row => row.requests.map((request: Row) => <div key={request.id}><Status value={request.status} /> · {request.responded_count}/{request.line_count} lines · deadline {instant(request.deadline)}</div>) },
        { title: 'Open', render: row => row.requests.map((request: Row) => <div key={request.id}><Link className="text-link" href={`/marketplace/requests/${request.id}`}>Request {request.batch_version || ''}</Link></div>) },
      ]} />}
      <div className="v2-actions"><button type="button" className="button secondary" disabled={busy} onClick={() => { void allRequests.refresh(); void readiness.refresh(); void matches.refresh(); }}>Refresh supplier responses</button></div>
    </div></Section>}

    {stage === 5 && <Section title="Verify coverage and allocate" eyebrow="Confirmed supplier quotes"><div className="v2-content">
      <ErrorNotice error={readiness.error} />{readiness.loading ? <Loading /> : ready ? <>
        <CoverageMeter covered={ready.covered_lines} total={ready.total_lines} pending={ready.counts?.pending || 0}
          declined={ready.counts?.declined || 0} missing={ready.missing_line_ids?.length || 0} />
        {(ready.counts?.alternative > 0 || ready.counts?.expired > 0) && <p className="muted">{ready.counts?.alternative || 0} alternative responses · {ready.counts?.expired || 0} expired or invalid confirmations</p>}
        {ready.missing_line_ids?.length > 0 && <p className="notice">Still missing full current confirmations for: {ready.missing_line_ids.map((lineId: string) => lines.find(line => line.id === lineId)?.item_name || lineId).join(', ')}. Request more suppliers or wait for a response.</p>}
        {ready.allocation_id && <p><strong>Allocation:</strong> {ready.allocation_current ? 'Current and feasible' : `Needs rebuilding: ${ready.allocation_reason || 'inputs changed'}`}</p>}
        <div className="v2-actions"><button type="button" className="button secondary" disabled={busy || proposalDirty || !['SOURCING', 'ACCEPTED'].includes(status) || ready.covered_lines !== ready.total_lines} onClick={() => void mutate(`/v2/invitations/${id}/allocation`, {}, 'POST', 6)}>Build feasible allocation</button>
          <button type="button" className="button secondary" disabled={busy} onClick={() => { void readiness.refresh(); void allRequests.refresh(); }}>Refresh coverage</button></div>
      </> : <Empty title="Readiness unavailable" />}
    </div></Section>}

    {stage === 6 && <Section title="Formal contractor acceptance" eyebrow="After supplier confirmation" className="acceptance-panel"><div className="v2-content">
      <p className="muted">Download your sourcing report and formally accept when every required line has a current feasible allocation.</p>
      <ErrorNotice error={readiness.error} />
      {ready && <><CoverageMeter covered={ready.covered_lines} total={ready.total_lines} pending={ready.counts?.pending || 0}
        declined={ready.counts?.declined || 0} missing={ready.missing_line_ids?.length || 0} />
        <p className="muted">Allocation {ready.allocation_current ? 'current and feasible' : 'needs review'} · Accept by {instant(deadlines.acceptance_deadline)}</p></>}
      {ready && !ready.allocation_current && <p className="notice">{ready.allocation_reason || 'Build a feasible allocation before accepting.'}</p>}
      <div className="v2-actions"><DownloadAction path={`/v2/invitations/${id}/exports/confirmation.pdf?proposal_version=${proposal?.version}&allocation_id=${ready?.allocation_id || ''}`}
        disabled={busy || proposalDirty || !ready?.allocation_current || ready?.covered_lines !== ready?.total_lines}>Download Supplier Confirmation Report</DownloadAction></div>
      {(!ready?.allocation_current || ready?.covered_lines !== ready?.total_lines) && <p className="muted">Complete supplier coverage and build an allocation to download the confirmation report.</p>}
      {status === 'SOURCING' ? <div className="v2-actions"><button type="button" className="button primary" disabled={busy || proposalDirty || !ready?.ready_to_accept || acceptanceClosed} onClick={() => void mutate(`/v2/invitations/${id}/respond`, { decision: 'ACCEPT' }, 'POST', 7)}>Accept Project and Proceed to Bid</button></div>
        : <p><Status value={status} /> {status === 'ACCEPTED' || status === 'BID_SUBMITTED' ? 'Formal acceptance is recorded.' : 'Acceptance is unavailable.'}</p>}
      {status === 'SOURCING' && !ready?.ready_to_accept && <p className="muted">Check missing confirmations, rebuild a stale allocation, or review the acceptance deadline.</p>}
      {proposalDirty && <p className="notice">Save your proposal edits before building an allocation or accepting.</p>}
    </div></Section>}

    {maxStage >= 7 && <div style={{ display: stage === 7 ? undefined : 'none' }}>
      {item.bid && <Section title="Submitted bid" eyebrow="Actual contractor proposal"><div className="v2-content">
        <p><strong>{money(item.bid.total)}</strong> · {item.bid.data.duration_days} days</p><Status value={item.bid.status} />
        <p className="muted">Materials {money(item.bid.data.material_total_inr)} · Works {money(item.bid.data.works_inr)} · Fee {money(item.bid.data.fee_inr)} · Contingency {money(item.bid.data.contingency_inr)} · Transport {money(item.bid.data.transportation_inr || '0')} · Additional charges {money(item.bid.data.additional_charges_inr || '0')}. The customer decides after comparing eligible bids.</p>
        <form onChangeCapture={() => setMessageDirty(true)} onSubmit={sendMessage} className="v2-form"><label className="field"><span>Private clarification to customer</span><textarea name="message" minLength={2} rows={3} required /></label><div className="v2-actions"><button className="button secondary" disabled={busy}>Send message</button></div></form>
        {messages.rows.length > 0 && <ul className="v2-messages">{messages.rows.map(row => <li key={row.id}>{row.data.text}</li>)}</ul>}
      </div></Section>}
      <Section title={item.bid ? 'Revise contractor bid' : 'Submit contractor bid'} eyebrow="Only after formal acceptance"><div className="v2-content">
        <p className="muted">Material prices come from current confirmed supplier allocation. Enter your actual works, contractor fee and contingency; the customer planning provisions are only starting values.</p>
        <ErrorNotice error={readiness.error || projectDetails.error} />
        {status !== 'ACCEPTED' && status !== 'BID_SUBMITTED' ? <p className="notice">Formally accept the invitation first.</p> : !ready?.ready_to_bid || !canBid ? <p className="notice">A current full allocation and an open bid deadline are required. {ready?.allocation_reason || ''}</p> : !planning ? <Loading /> :
          <form key={`${item.bid?.id || 'new'}:${ready.allocation_id}`} onChangeCapture={() => setBidDirty(true)} onSubmit={submitBid} className="v2-form">
            <div className="v2-grid"><label className="field"><span>Promised duration (days)</span><input name="duration_days" type="number" min="1" max={planning.target_duration_days} defaultValue={item.bid?.data.duration_days || planning.target_duration_days} required /></label>
              <label className="field"><span>Actual works (INR)</span><input name="works_inr" type="number" min="0" step="0.01" defaultValue={item.bid?.data.works_inr ?? planning.works_inr} required /></label>
              <label className="field"><span>Actual contractor fee (INR)</span><input name="contractor_fee_inr" type="number" min="0" step="0.01" defaultValue={item.bid?.data.fee_inr ?? planning.contractor_fee_inr} required /></label>
              <label className="field"><span>Actual contingency (INR)</span><input name="contingency_inr" type="number" min="0" step="0.01" defaultValue={item.bid?.data.contingency_inr ?? planning.contingency_inr} required /></label>
              <label className="field"><span>Transportation (INR)</span><input name="transportation_inr" type="number" min="0" step="0.01" defaultValue={item.bid?.data.transportation_inr ?? '0'} required /></label>
              <label className="field"><span>Other additional charges (INR)</span><input name="additional_charges_inr" type="number" min="0" step="0.01" defaultValue={item.bid?.data.additional_charges_inr ?? '0'} required /></label></div>
            <label className="field"><span>Proposal terms</span><input name="terms" minLength={5} defaultValue={item.bid?.data.terms || ''} placeholder="Commercial and delivery terms" required /></label>
            <label className="field"><span>Scope notes and disclosed changes</span><textarea name="scope_notes" rows={3} defaultValue={item.bid?.data.scope_notes || ''} /></label>
            <div className="v2-actions"><button className="button primary" disabled={busy}>{item.bid ? 'Submit revised bid' : 'Submit bid to customer'}</button></div>
          </form>}
      </div></Section>
    </div>}
    {proposal && <PrivateDocumentHistory invitationId={id} />}
    <div className="v2-actions" style={{ justifyContent: 'space-between', marginBottom: 24 }}>
      <button type="button" className="button secondary" disabled={busy || stage <= 1} onClick={() => changeStage(stage - 1)}>← Back{stage > 1 ? ` to ${stages[stage - 2]}` : ''}</button>
      {stage < maxStage && <button type="button" className="button secondary" disabled={busy} onClick={() => changeStage(stage + 1)}>Next: {stages[stage]}</button>}
    </div>
  </>;
}

export default function V2InvitationPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return <Shell><Invitation id={id} /></Shell>;
}
