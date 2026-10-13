'use client';
import { Entity, instant } from '../lib/api';
import { useAuth } from './auth';
import { useProject } from './project-context';
import { ActionForm, Field, ids, Table, value } from './ui';
import { ReasonField } from './project-overview';
export function Notes({rows,title}:{rows:Entity[];title:string}) {if(!rows.length)return null;return <details className="details"><summary>{title} · {rows.length}</summary><Table rows={rows} columns={[{title:'Message / revision reason',render:n=><strong>{n.data?.message||n.data?.reason}</strong>},{title:'Recorded',render:n=>instant(n.created_at)},{title:'Evidence reference',render:n=>n.id}]} /></details>;}
export function NegotiationAction({rfq,quotes}:{rfq:Entity;quotes:Entity[]}) {
  const {role,mutate}=useProject();const {identity}=useAuth();
  if(!['contractor','supplier'].includes(role)||rfq.status!=='OPEN')return null;
  return <ActionForm title={role==='supplier'?'Reply to private negotiation':'Open private negotiation'} onSubmit={f=>mutate(`/rfqs/${rfq.id}/negotiations`,{org_id:role==='supplier'?identity?.active_membership?.org_id:value(f,'org_id'),message:value(f,'message')})}>{role==='contractor'&&<Field label="Supplier organization"><select name="org_id" required><option value="">Choose supplier</option>{Array.from(new Map(quotes.map(q=>[q.org_id,q])).values()).map(q=><option key={q.org_id} value={q.org_id}>{q.org_name||q.org_id}</option>)}</select></Field>}<ReasonField name="message" label="Private negotiation message"/></ActionForm>;
}
export function DeliveryFields(){return <><Field label="Production / dispatch state"><select name="status"><option value="PRODUCTION">Production</option><option value="DISPATCHED">Dispatched</option><option value="IN_TRANSIT">In transit</option><option value="DELIVERED">Delivered (supplier reported)</option></select></Field><Field label="Expected site arrival"><input name="expected_arrival" type="date"/></Field><Field label="Tracking / dispatch reference"><input name="tracking_reference"/></Field><Field label="Progress note"><textarea name="message" rows={3}/></Field><Field label="Evidence document IDs"><input name="documents" placeholder="Comma-separated document UUIDs"/></Field><p className="muted small">Supplier progress remains separate from the contractor's physical receipt and quality inspection.</p></>;}
export function deliveryData(f:FormData){return {...(value(f,'expected_arrival')?{expected_arrival:value(f,'expected_arrival')}:{}),...(value(f,'tracking_reference')?{tracking_reference:value(f,'tracking_reference')}:{}),...(value(f,'message')?{message:value(f,'message')}:{}),...(value(f,'documents')?{documents:ids(f,'documents')}: {})};}
