'use client';
import { FormEvent, useEffect, useRef, useState } from 'react';
import { api, date, Entity, instant, label, money } from '../lib/api';
import { useRecords } from './data';
import { useProject } from './project-context';
import { ActionForm, DataView, Empty, ErrorNotice, Field, Loading, Section, Status, Table, value } from './ui';
import { OverviewPanel, DeadlineField, deadline, ReasonField } from './project-overview';
import { TenderPanel, selectedIds } from './project-tender';
import { EngineeringPanel } from './project-engineering';
import { DecisionsPanel, PortfolioPanel } from './project-decisions';
import { OrdersPanel, ReceiptsPanel, SchedulePanel } from './project-execution';
import { ReportsPanel } from './project-reports';
import { TenderResult } from './result-views';

const stepNames = ['Project brief', 'Choose a contractor', 'Approve the engineering plan', 'Approve the purchase plan', 'Orders and delivery', 'Complete'];
const priorityNames = ['cost', 'quality', 'schedule', 'risk', 'experience'];
function priorityValues(pref: Entity) {
  return pref.mapping?.customer_weights || pref.strategic_weights || pref.customer_weights || {};
}

function BriefSummary() {
  const { project: p } = useProject();
  return <dl className="brief-grid customer-brief-summary">
    <div><dt>Site</dt><dd>{p.location}, {p.region}</dd></div>
    <div><dt>Capacity</dt><dd>{p.capacity_dc} MW DC / {p.capacity_ac} MW AC</dd></div>
    <div><dt>Budget</dt><dd>{money(p.budget)}</dd></div>
    <div><dt>Planned dates</dt><dd>{date(p.start_date)} to {date(p.target_date)}</dd></div>
  </dl>;
}

function DraftBrief() {
  const { project: p, preferences, mutate } = useProject();
  const [page, setPage] = useState(0);
  const [weights, setWeights] = useState<Record<string, number>>(() => Object.fromEntries(priorityNames.map(k => [k, Math.round(Number(priorityValues(preferences?.data || {})[k] || 0) * 100)])));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { if (page > 0) heading.current?.focus(); }, [page]);
  async function continuePriorities(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(null);
    const form = new FormData(event.currentTarget);
    const guardrails = {...preferences?.data?.guardrails, max_suppliers: Number(value(form, 'max_suppliers')), min_quality: value(form, 'min_quality')};
    const previous = priorityValues(preferences?.data || {});
    const changed = priorityNames.some(k => weights[k] !== Math.round(Number(previous[k] || 0) * 100))
      || Number(guardrails.max_suppliers) !== Number(preferences?.data?.guardrails?.max_suppliers)
      || Number(guardrails.min_quality) !== Number(preferences?.data?.guardrails?.min_quality);
    try {
      if (changed) await mutate(`/projects/${p.id}/preferences`, {priorities: weights, guardrails, reason: 'Customer reviewed and updated priorities before submitting the project brief'});
      setPage(2);
    } catch (e) { setError(e); } finally { setBusy(false); }
  }
  return <Section title="Prepare your project brief">
    <div className="customer-task-body">
      <p className="muted">Review {page + 1} of 3</p>
      <h3 ref={heading} tabIndex={-1}>{['Check the project details', 'Confirm what matters most', 'Ready to submit?'][page]}</h3>
      {page === 0 && <><p>Check the site, capacity, budget and dates before moving on.</p><BriefSummary/>
        <div className="customer-step-actions"><ActionForm title="Edit brief" onSubmit={f => mutate(`/projects/${p.id}`, Object.fromEntries(['name','location','region','capacity_dc','capacity_ac','budget','start_date','target_date'].map(k => [k, value(f,k)])), 'PATCH')}>
          <div className="form-grid">{[['name','Project name'],['location','Site location'],['region','Service region'],['capacity_dc','DC capacity (MW)'],['capacity_ac','AC capacity (MW)'],['budget','Project budget (INR)'],['start_date','Planned start'],['target_date','Target commissioning']].map(([k,text]) => <Field key={k} label={text}><input name={k} defaultValue={p[k]} required type={k.includes('date')?'date':/capacity|budget/.test(k)?'number':'text'} min={/capacity|budget/.test(k)?'.0001':undefined} step="any"/></Field>)}</div>
        </ActionForm><button className="button primary" onClick={() => setPage(1)}>Continue to priorities</button></div></>}
      {page === 1 && <form onSubmit={continuePriorities}><p>Give more importance to the priorities you care about. Your saved weights will be normalized to 100%.</p>
        <div className="priority-sliders">{priorityNames.map(k => <label key={k}><span>{label(k)}</span><input type="range" min="0" max="100" value={weights[k]} onChange={e => setWeights({...weights, [k]: Number(e.target.value)})}/><output>{weights[k]}</output></label>)}</div>
        <div className="form-grid"><Field label="Maximum number of suppliers"><input name="max_suppliers" type="number" min="1" max="100" defaultValue={preferences?.data?.guardrails?.max_suppliers || 4} required/></Field><Field label="Minimum quality score (0–100)"><input name="min_quality" type="number" min="0" max="100" step="any" defaultValue={preferences?.data?.guardrails?.min_quality ?? 0} required/></Field></div>
        <ErrorNotice error={error}/><div className="customer-step-actions"><button type="button" className="button text" disabled={busy} onClick={() => setPage(0)}>Back</button><button className="button primary" disabled={busy}>{busy?'Saving priorities…':'Continue to submission'}</button></div>
      </form>}
      {page === 2 && <><BriefSummary/><p>Submitting starts contractor qualification. You will choose who to invite after eligible contractors have been identified.</p>
        <details className="details"><summary>Review saved priorities and limits</summary><dl className="brief-grid">{priorityNames.map(k => <div key={k}><dt>{label(k)}</dt><dd>{(Number(priorityValues(preferences?.data || {})[k] || 0)*100).toFixed(1)}%</dd></div>)}<div><dt>Maximum suppliers</dt><dd>{preferences?.data?.guardrails?.max_suppliers}</dd></div><div><dt>Minimum quality score</dt><dd>{preferences?.data?.guardrails?.min_quality}</dd></div></dl></details>
        <div className="customer-step-actions"><button className="button text" onClick={() => setPage(1)}>Back</button><ActionForm primary title="Submit project brief" submit="Submit for prequalification" help="Confirm your project brief and saved priorities. The next step will identify eligible contractors." onSubmit={() => mutate(`/projects/${p.id}/submit`)}><BriefSummary/></ActionForm></div>
      </>}
    </div>
  </Section>;
}

function CustomerContractors() {
  const { project: p, mutate } = useProject();
  const shortlist = useRecords(`/projects/${p.id}/shortlist`, p.revision);
  const tenders = useRecords(`/projects/${p.id}/tenders`, p.revision);
  const runs = useRecords(`/projects/${p.id}/runs`, p.revision);
  const profiles = useRecords('/profiles');
  const tender = tenders.rows.slice().sort((a,b) => b.version-a.version)[0];
  const bids = useRecords(tender ? `/tenders/${tender.id}/bids` : null, p.revision);
  const snapshot = shortlist.rows[0];
  const ranked: Entity[] = snapshot?.data?.result?.rankings || [];
  const excluded: Entity[] = snapshot?.data?.result?.excluded || [];
  const names = Object.fromEntries(profiles.rows.map(r => [r.org_id, r.org_name || r.data?.name || 'Contractor']));
  const name = (id: string) => names[id] || snapshot?.data?.inputs?.organizations?.find((r: Entity) => r.id === id)?.name || 'Contractor';
  const evaluation = runs.rows.filter(r => r.kind === 'TENDER').slice().sort((a,b) => String(b.created_at).localeCompare(String(a.created_at)))[0];
  const result = evaluation?.data?.result || {};
  const bidNames = Object.fromEntries(bids.rows.map(b => [b.id, name(b.org_id)]));
  if (shortlist.loading || tenders.loading || runs.loading || profiles.loading || bids.loading) return <Loading/>;
  const error = shortlist.error || tenders.error || runs.error || profiles.error || bids.error;
  if (error) return <ErrorNotice error={error}/>;
  if (p.status === 'CONTRACTOR_PREQUALIFICATION') return <Section title="Find eligible contractors"><div className="customer-task-body"><p>Check verified contractors against your site, capacity and priorities. You can then choose who to invite.</p><ActionForm primary title="Run contractor shortlist" submit="Apply eligibility & Factor Rating" onSubmit={() => mutate(`/projects/${p.id}/shortlist/run`)}><p>Mandatory checks run first. Capability scores help you create a shortlist; the final award compares actual bids.</p></ActionForm></div></Section>;
  if (p.status === 'CONTRACTOR_SHORTLISTED') return <Section title="Choose contractors to invite">
    <Table rows={ranked} columns={[{title:'Rank',render:r=>r.rank},{title:'Eligible contractor',render:r=>name(r.id)},{title:'Capability score',render:r=>Number(r.score).toFixed(3)}]}/>
    <div className="customer-task-body">{ranked.length ? <ActionForm primary title="Invite contractors" submit="Create tender invitation" help="Selected contractors receive the same scope and deadline. After sending invitations, wait for their proposals." onSubmit={f=>mutate(`/projects/${p.id}/tenders`,{org_ids:selectedIds(f),deadline:deadline(f),reason:value(f,'reason')})}>
      <Field label="Verified contractor organizations" hint="Choose from the eligible shortlist."><select className="multi-select" multiple name="org_ids" required>{ranked.map(r=><option key={r.id} value={r.id}>{name(r.id)} · rank {r.rank}</option>)}</select></Field><DeadlineField/><ReasonField/>
    </ActionForm> : <p>No eligible contractors are available. Review the failure reasons and ask the administrator to update missing evidence.</p>}</div>
    {excluded.length>0&&<details className="details"><summary>Why some contractors were excluded</summary><h3>Excluded before ranking</h3>{excluded.map(r=><p key={r.id}><strong>{name(r.id)}</strong>: {(r.reasons||[]).join('; ')}</p>)}</details>}
  </Section>;
  const ready = p.status === 'CONTRACTOR_RECOMMENDED' && evaluation && !['STALE','REJECTED'].includes(evaluation.status) && result.rankings?.length;
  return <Section title={ready?'Review the contractor recommendation':'Contractor proposals are in progress'}>
    <div className="customer-task-body">{ready ? <><p>The reviewer has checked technical compliance and compared bids on the same scope. Review both score components before choosing a contractor.</p><TenderResult result={result} names={bidNames}/>
      <ActionForm primary title="Award contractor" submit="Approve contractor award" help="Choose a qualifying proposal and explain your decision. A non-top choice requires justification; the server rechecks current evidence." onSubmit={f=>mutate(`/projects/${p.id}/contractor-award`,{bid_id:value(f,'bid_id'),run_id:evaluation.id,reason:value(f,'reason')})}>
        <Field label="Choose contractor"><select aria-label="Choose contractor" name="bid_id" required><option value="">Choose a qualifying proposal</option>{result.rankings.map((r:Entity)=><option key={r.id} value={r.id}>{bidNames[r.id]||'Contractor proposal'} · rank {r.rank} · evaluated cost {money(r.evaluated_cost)}</option>)}</select></Field><ReasonField/>
      </ActionForm></> : <><p>{p.status==='BID_EVALUATION'?'No qualifying recommendation is ready. The technical reviewer must finish or revise the evaluation.':'Invited contractors submit proposals, then the technical reviewer checks and compares them. Your award decision appears here when the recommendation is ready.'}</p>{tender&&<p><strong>Response deadline:</strong> {instant(tender.deadline)}</p>}<p>{bids.rows.length} proposal version{bids.rows.length===1?'':'s'} received. Use Refresh to check for an update.</p></>}
    </div>
    {bids.rows.length>0&&<details className="details"><summary>View submitted proposals and scope</summary><Table rows={bids.rows} columns={[{title:'Contractor',render:b=>name(b.org_id)},{title:'Version',render:b=>b.version},{title:'Submitted total',render:b=>money(b.total)},{title:'Scope',render:b=><details><summary>View proposal</summary><DataView data={b.data}/></details>}]} />{tender&&<details><summary>Common tender scope</summary><DataView data={tender.data}/></details>}</details>}
    {tender&&<details className="details"><summary>Questions, deadlines or other decisions</summary><div className="action-row">
      <ActionForm title="Request clarification" onSubmit={f=>mutate(`/tenders/${tender.id}/clarifications`,{message:value(f,'message')})}><ReasonField name="message" label="Clarification"/></ActionForm>
      <ActionForm title="Reopen response window" onSubmit={f=>mutate(`/tenders/${tender.id}/reopen`,{deadline:deadline(f),reason:value(f,'reason')})}><DeadlineField/><ReasonField/></ActionForm>
      {evaluation&&<ActionForm title="Reject all bids" danger onSubmit={f=>mutate(`/projects/${p.id}/reject-bids`,{reason:value(f,'reason')})}><ReasonField/></ActionForm>}
    </div></details>}
  </Section>;
}

function SupportingDocument() {
  const {project:p} = useProject(); const [file,setFile]=useState<File|null>(null); const [busy,setBusy]=useState(false); const [error,setError]=useState<unknown>(null); const [document,setDocument]=useState<Entity|null>(null);
  async function upload(event:FormEvent<HTMLFormElement>) {event.preventDefault();if(!file)return;setBusy(true);setError(null);try{const body=new FormData();body.set('project_id',p.id);body.set('resource_kind','project');body.set('resource_id',p.id);body.set('file',file);const result=await api('/documents',{method:'POST',body});setDocument(result.document||result);}catch(e){setError(e);}finally{setBusy(false);}}
  return <details className="details customer-supporting-document"><summary>Add a supporting document</summary><form onSubmit={upload}><Field label="Project document"><input type="file" accept=".pdf,.png,.jpg,.jpeg" required onChange={e=>setFile(e.target.files?.[0]||null)}/></Field><ErrorNotice error={error}/><button className="button secondary" disabled={!file||busy}>{busy?'Uploading…':'Upload document'}</button>{document&&<p role="status">Saved. <a className="text-link" href={`/api/v1/documents/${document.id}/download`}>Download {document.filename}</a></p>}</form></details>;
}

export function CustomerJourney({initialSection='overview'}:{initialSection?:string}) {
  const {project:p,mutate} = useProject();
  const afterAward = Boolean(p.contractor_org_id);
  const boqs=useRecords(afterAward?`/projects/${p.id}/boqs`:null,p.revision);
  const portfolios=useRecords(afterAward?`/projects/${p.id}/portfolios`:null,p.revision);
  const orders=useRecords(afterAward?`/projects/${p.id}/purchase-orders`:null,p.revision);
  const profiles=useRecords(afterAward?'/profiles':null);
  const [recordsOpen,setRecordsOpen]=useState(false); const [record,setRecord]=useState('overview'); const [deliveryOpen,setDeliveryOpen]=useState(false);
  const latestBoq=boqs.rows.slice().sort((a,b)=>b.version-a.version)[0];
  const pendingPortfolio=portfolios.rows.some(f=>['PROPOSED','REVIEWED'].includes(f.status));
  const approvedPortfolio=portfolios.rows.some(f=>f.status==='APPROVED');
  const draftOrders=orders.rows.filter(o=>o.status==='DRAFT');
  const currentOrders=orders.rows.filter(o=>!['SUPERSEDED','CANCELLED'].includes(o.status));
  const closed=currentOrders.length>0&&currentOrders.every(o=>o.status==='CLOSED');
  const terminal=['COMPLETED','CANCELLED'].includes(p.status);
  const step=terminal?5:!afterAward?(p.status==='DRAFT'?0:1):!latestBoq||latestBoq.status!=='APPROVED'?2:pendingPortfolio||(!approvedPortfolio&&!currentOrders.length)?3:4;
  const section=step===0?'overview':step===1?'contractors':step===2?'engineering':step===3?'portfolio':'orders';
  const taskKey=`${step}|${p.status}|${draftOrders.length}|${pendingPortfolio}`;
  const previousTask=useRef(taskKey); const heading=useRef<HTMLHeadingElement>(null);
  const handledLink=useRef<string|null>(null);
  useEffect(()=>{if(previousTask.current!==taskKey){setRecordsOpen(false);setDeliveryOpen(false);previousTask.current=taskKey;heading.current?.focus();}},[taskKey]);
  const records=[['overview','Project brief and priorities',0],['contractors','Contractor decision',1],['engineering','Engineering plan and revisions',2],['decisions','Supplier evaluation explanation',3],['portfolio','Purchase plan and approvals',3],['orders','Purchase orders',4],['schedule','Project schedule',3],['receipts','Delivery and quality records',4],['reports','Reports and downloads',0]].filter(([, ,minimum])=>Number(minimum)<=step);
  useEffect(()=>{if(afterAward&&(boqs.loading||portfolios.loading||orders.loading))return;if(handledLink.current===initialSection)return;handledLink.current=initialSection;if(initialSection!=='overview'&&initialSection!==section&&records.some(([key])=>key===initialSection)){setRecord(initialSection);setRecordsOpen(true);}},[initialSection,section,afterAward,boqs.loading,portfolios.loading,orders.loading]); // Resolve a link once; an approval must advance to the next task rather than reopening the old step.
  if(afterAward&&(boqs.loading||portfolios.loading||orders.loading))return <Loading/>;
  const error=boqs.error||portfolios.error||orders.error;
  if(error)return <ErrorNotice error={error}/>;
  const titles=["Let's prepare your project",'Choose your contractor','Review the engineering plan','Review the purchase plan',closed?'Confirm the completed project':draftOrders.length?'Review your purchase orders':'Track delivery and quality',p.status==='CANCELLED'?'Project cancelled':'Project completed'];
  const help=['Start with the brief. We will guide you through priorities and submission next.','Complete one decision at a time. Technical evaluation is handled by the reviewer.','The contractor prepares the quantities and specifications. You approve them after technical review.',pendingPortfolio?'A proposed supplier plan is ready to review.':'The contractor is obtaining and evaluating supplier offers. Your approval appears here when a plan is ready.',closed?'The contractor has closed the current orders. Confirm completion after checking delivered scope and quality.':draftOrders.length?'Review and authorize one order at a time. Each release preserves the agreed supplier, quantities, price and dates.':'Suppliers update progress; the contractor records site receipts and quality inspections.',p.status==='CANCELLED'?'Previous decisions remain available in the project records.':'Review or download the preserved project records whenever needed.'];
  const panels:Record<string,React.ReactNode>={overview:<OverviewPanel/>,contractors:<TenderPanel/>,engineering:<EngineeringPanel/>,decisions:<DecisionsPanel/>,portfolio:<PortfolioPanel/>,orders:<OrdersPanel/>,schedule:<SchedulePanel/>,receipts:<ReceiptsPanel/>,reports:<ReportsPanel/>};
  return <div className="customer-journey">
    <section className="customer-guidance" aria-label="Current project step"><div className="customer-progress-label"><strong>Step {step+1} of 6 · {stepNames[step]}</strong><span>{terminal?'Finished':`Next: ${stepNames[Math.min(step+1,5)]}`}</span></div><progress max={6} value={terminal?6:step+1} aria-label={`Project progress: step ${step+1} of 6`}/><h2 ref={heading} tabIndex={-1}>{titles[step]}</h2><p>{help[step]}</p></section>
    <div hidden={recordsOpen} aria-label="Current step task">
      {step===0&&<><DraftBrief/><SupportingDocument/></>}
      {step===1&&<CustomerContractors/>}
      {step===2&&<EngineeringPanel guided/>}
      {step===3&&(pendingPortfolio?<PortfolioPanel guided/>:<Section title="Waiting for the supplier plan"><Empty title="The contractor is comparing supplier offers">There is nothing to approve yet. You will review the recommended suppliers, cost and any exceptions when the plan is submitted.</Empty></Section>)}
      {step===4&&(draftOrders.length?<OrdersPanel guided/>:<>
        <Section title={closed?'Ready for your final confirmation':'Delivery progress'}><Table rows={currentOrders} columns={[{title:'Supplier',render:o=>o.supplier_org_name||profiles.rows.find(r=>r.org_id===o.supplier_org_id)?.org_name||'Supplier'},{title:'Order value',render:o=>money(o.total)},{title:'Progress',render:o=><Status value={o.status}/>}]}/><div className="customer-task-body">{!currentOrders.length?<p>The contractor is preparing draft purchase orders from the approved plan. Your release approval appears here once they are ready.</p>:closed?<ActionForm primary title="Complete project" submit="Confirm completed scope" onSubmit={f=>mutate(`/projects/${p.id}/complete`,{reason:value(f,'reason')})}><p>Confirm that the latest approved engineering scope, site quantities and inspections are complete. The server verifies reconciliation before closing the project.</p><ReasonField/></ActionForm>:<button className="button primary" onClick={()=>setDeliveryOpen(!deliveryOpen)}>{deliveryOpen?'Hide delivery details':'View delivery and quality'}</button>}</div></Section>
        {deliveryOpen&&<ReceiptsPanel/>}
      </>)}
      {step===5&&<Section title={p.status==='CANCELLED'?'Preserved project history':'Your project records are ready'}><div className="customer-task-body"><BriefSummary/><button className="button primary" onClick={()=>{setRecord('reports');setRecordsOpen(true);}}>View project reports</button></div></Section>}
    </div>
    <details className="customer-records" open={recordsOpen} onToggle={e=>setRecordsOpen(e.currentTarget.open)}><summary>Review project details and previous decisions</summary>{recordsOpen&&<div><div className="customer-record-controls"><Field label="Project record"><select aria-label="Project record" value={record} onChange={e=>{setRecord(e.target.value);window.history.replaceState(null,'',`#${e.target.value}`);}}>{records.map(([key,title])=><option key={String(key)} value={String(key)}>{title}</option>)}</select></Field><button className="button secondary" onClick={()=>{setRecordsOpen(false);window.history.replaceState(null,'','#overview');heading.current?.focus();}}>Return to current step</button></div>{panels[record]||panels.overview}</div>}</details>
  </div>;
}
