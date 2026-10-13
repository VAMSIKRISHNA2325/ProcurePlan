'use client';
import { Entity, date, label } from '../lib/api';
import { useProject } from './project-context';
import { ActionForm, asJson, DataView, Field, Table, value } from './ui';
import { JsonInput, ReasonField } from './project-overview';
export function OrderAmendments({ order, proposals = [] }: { order: Entity; proposals?: Entity[] }) {
  const {role,mutate}=useProject();
  const stage=role==='contractor'?'propose':role==='admin'?'review':role==='customer'?'approve':null;
  if(!stage||!order.released_at||order.status==='SUPERSEDED')return null;
  return <><div className="action-row"><ActionForm title={stage==='propose'?'Propose order amendment':stage==='review'?'Review order amendment':'Approve order amendment'} submit={stage==='propose'?'Submit amendment proposal':stage==='review'?'Record independent review':'Approve preserved successor'} help="An amendment preserves the original released order. The contractor proposes changes, an independent reviewer validates them, and the customer approves a successor order." onSubmit={f=>mutate(`/purchase-orders/${order.id}/amend`,{data:{stage,...(stage==='propose'?{changes:asJson(f,'changes')}:{proposal_id:value(f,'proposal_id')})},reason:value(f,'reason')})}>{stage==='propose'?<JsonInput name="changes" label="Proposed commercial terms / line dates" data={{terms:order.data?.terms||[],line_dates:{}}} hint="Changes support terms and line_dates {BOQ line ID: YYYY-MM-DD}. Quantity and price changes require a new approved procurement baseline."/>:<Field label="Amendment proposal"><input name="proposal_id" list={`proposals-${order.id}`} required placeholder="Proposal UUID"/><datalist id={`proposals-${order.id}`}>{proposals.map(p=><option key={p.id} value={p.id}>{p.data?.reason}</option>)}</datalist></Field>}<ReasonField/></ActionForm></div>{proposals.length>0&&<Table rows={proposals} columns={[{title:'Amendment proposal',render:p=><><strong>{p.id}</strong><small>{date(p.created_at)}</small></>},{title:'Reason',render:p=>p.data?.reason},{title:'Review evidence',render:p=><details><summary>Changes & independent review</summary><DataView data={p}/></details>}]} />}</>;
}
