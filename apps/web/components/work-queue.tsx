'use client';
import Link from 'next/link';
import { Entity, instant, money, Role } from '../lib/api';
import { useRecords } from './data';
import { Empty, ErrorNotice, Icon, Loading, Section, Status, Table } from './ui';
function ProjectQueue({project:p,role,orgId}:{project:Entity;role:Role;orgId?:string}) {
  const awarded=role==='contractor'&&p.contractor_org_id===orgId;
  const endpoint=role==='supplier'||awarded?'rfqs':role==='contractor'?'tenders':null;
  const invitations=useRecords(endpoint?`/projects/${p.id}/${endpoint}`:null,p.revision);
  const orders=useRecords(role==='supplier'||awarded?`/projects/${p.id}/purchase-orders`:null,p.revision);
  const summary=useRecords(role==='customer'||role==='admin'?`/projects/${p.id}`:null,p.revision);
  const records=[...invitations.rows.map(r=>({...r,queue_type:endpoint==='tenders'?'Tender':'RFQ',queue_title:r.package||'Contractor tender',queue_target:endpoint==='tenders'?'contractors':'sourcing'})),...orders.rows.map(o=>({...o,queue_type:'Purchase order',queue_title:`PO ${o.id.slice(0,8)}`,queue_target:'orders'}))];
  if(summary.loading||invitations.loading||orders.loading)return <Loading/>;
  return <div className="queue-project"><div className="queue-project-heading"><Link href={`/projects/${p.id}`}><Icon name="sun" size={16}/>{p.name}</Link><Status value={p.status}/></div><ErrorNotice error={summary.error||invitations.error||orders.error}/>{summary.rows[0]?.next_action?<Link className="queue-next" href={`/projects/${p.id}`}><span>{summary.rows[0].next_action}</span><Icon name="arrow" size={17}/></Link>:records.length?<Table rows={records} columns={[{title:'Assigned work',render:r=><Link className="text-link" href={`/projects/${p.id}#${r.queue_target}`}>{r.queue_title}<small>{r.queue_type} · {r.id.slice(0,8)}</small></Link>},{title:'Current state',render:r=><Status value={r.status}/>},{title:'Deadline / commitment',render:r=>r.deadline?instant(r.deadline):money(r.total)},{title:'Workspace',render:r=><Link className="text-link" href={`/projects/${p.id}#${r.queue_target}`}>Review ↗</Link>}]} />:<p className="muted panel-pad small">No current invitations or orders are available for this project.</p>}</div>;
}
export function WorkQueue({projects,role,orgId}:{projects:Entity[];role:Role;orgId?:string}) {
  return <Section title={role==='supplier'?'RFQ invitations & delivery commitments':role==='contractor'?'Assigned tenders & procurement work':'Project decision queue'} eyebrow="Your next actions">{!projects.length?<Empty title="No assigned work yet">Invitations and project decisions appear as your organization joins the workflow.</Empty>:projects.map(p=><ProjectQueue key={p.id} project={p} role={role} orgId={orgId}/>)}</Section>;
}
