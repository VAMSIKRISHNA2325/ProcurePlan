'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useParams } from 'next/navigation';
import Link from 'next/link';
import { api, command, Entity, label, ProjectDetail } from '../../../lib/api';
import { useAuth } from '../../../components/auth';
import { Shell } from '../../../components/shell';
import { ProjectContext } from '../../../components/project-context';
import { DataView, ErrorNotice, Icon, Loading, Status } from '../../../components/ui';
import { OverviewPanel } from '../../../components/project-overview';
import { TenderPanel } from '../../../components/project-tender';
import { EngineeringPanel } from '../../../components/project-engineering';
import { SourcingPanel } from '../../../components/project-sourcing';
import { DecisionsPanel, PortfolioPanel } from '../../../components/project-decisions';
import { OrdersPanel, SchedulePanel, ReceiptsPanel } from '../../../components/project-execution';
import { ReportsPanel } from '../../../components/project-reports';
import { CustomerJourney } from '../../../components/customer-project';

const tabs=[['overview','Overview'],['contractors','Contractor selection'],['engineering','Engineering BOQ'],['sourcing','RFQs & quotes'],['decisions','AHP & TOPSIS'],['portfolio','Supplier portfolio'],['orders','Purchase orders'],['schedule','Schedule'],['receipts','Receipts & quality'],['reports','Reports']];
const states=['DRAFT','CONTRACTOR_PREQUALIFICATION','CONTRACTOR_SHORTLISTED','TENDER_OPEN','BID_EVALUATION','CONTRACTOR_RECOMMENDED','CONTRACTOR_AWARDED','DETAILED_BOQ_REVIEW','BOQ_APPROVED','SUPPLIER_SOURCING','SUPPLIER_EVALUATION','PROCUREMENT_APPROVAL','PO_RELEASED','IN_EXECUTION','COMPLETED'];
function ProjectWorkspace() {
  const {id}=useParams<{id:string}>(); const {identity}=useAuth(); const [detail,setDetail]=useState<ProjectDetail|null>(null); const [loading,setLoading]=useState(true); const [error,setError]=useState<unknown>(null); const [notice,setNotice]=useState(''); const [lastResult,setLastResult]=useState<Entity|null>(null); const [tab,setTab]=useState('overview');
  const sequence=useRef(0); const [loadedKey,setLoadedKey]=useState(''); const dataKey=`${id}|${identity?.active_membership?.id||''}`;
  const role=identity?.active_membership?.role||'customer';
  const refresh=useCallback(async()=>{const current=++sequence.current;setError(null);try{const next=await api<ProjectDetail>(`/projects/${id}`);if(current===sequence.current){setDetail(next);setLoadedKey(dataKey);}}catch(e){if(current===sequence.current){setError(e);setLoadedKey(dataKey);}}finally{if(current===sequence.current)setLoading(false);}},[id,dataKey]);
  useEffect(()=>{setDetail(null);setLoading(true);void refresh();return()=>{sequence.current++;};},[refresh]);
  useEffect(()=>{const hash=window.location.hash.slice(1);setTab(tabs.some(([key])=>key===hash)?hash:'overview');},[id]);
  async function mutate(path:string,payload:Entity={},method='POST') { const result=await command(path,payload,detail?.project.revision,method);setLastResult(result);setNotice(role==='customer'?'Saved. Your current step has been updated.':`Saved.${result.id ? ` Reference ${result.id}.` : ''} The project is refreshed.`);await refresh();return result; }
  if(loading||loadedKey!==dataKey)return <Loading/>;
  if(!detail)return <><Link href="/workspace" className="text-link">← Project register</Link><ErrorNotice error={error}/><button className="button secondary" onClick={()=>void refresh()}>Try again</button></>;
  const p=detail.project; const stage=states.indexOf(p.status); const milestone=p.status==='CANCELLED'?-1:stage<=0?0:stage<6?1:stage<9?2:stage<12?3:stage<14?4:5;
  const visible=role==='supplier'?tabs.filter(([t])=>['overview','sourcing','orders','receipts','reports'].includes(t)):role==='contractor'&&p.contractor_org_id!==identity?.active_membership?.org_id?tabs.filter(([t])=>['overview','contractors'].includes(t)):tabs;
  const panels:Record<string,React.ReactNode>={overview:<OverviewPanel/>,contractors:<TenderPanel/>,engineering:<EngineeringPanel/>,sourcing:<SourcingPanel/>,decisions:<DecisionsPanel/>,portfolio:<PortfolioPanel/>,orders:<OrdersPanel/>,schedule:<SchedulePanel/>,receipts:<ReceiptsPanel/>,reports:<ReportsPanel/>};
  const selected=visible.some(([t])=>t===tab)?tab:'overview';
  if(role==='customer')return <ProjectContext.Provider value={{...detail,role,mutate,refresh}}><Link href="/workspace" className="text-link back-link">← Project register</Link><div className="page-heading project-page-heading"><div><span className="eyebrow">{p.location}{p.simulated&&<span className="simulated">Simulated</span>}</span><h1>{p.name}</h1></div><button className="button secondary" onClick={()=>void refresh()}>Refresh status</button></div><ErrorNotice error={error}/>{notice&&<div className="notice success" role="status">{notice}<button className="icon-button" aria-label="Dismiss saved notice" onClick={()=>setNotice('')}><Icon name="close" size={16}/></button></div>}<CustomerJourney key={dataKey} initialSection={tab}/></ProjectContext.Provider>;
  return <ProjectContext.Provider value={{...detail,role,mutate,refresh}}><Link href="/workspace" className="text-link back-link">← Project register</Link><div className="page-heading project-page-heading"><div><span className="eyebrow">{p.location} / {detail.preferences?.data?.project_type==='custom'?'Custom solar procurement':'Ground-mounted solar'}{p.simulated&&<span className="simulated">Simulated</span>}</span><h1>{p.name}</h1><p><span className="capacity-pill">{p.capacity_dc} MW DC / {p.capacity_ac} MW AC</span><span className="project-id">Project {p.id.slice(0,8)} · revision {p.revision}</span></p></div><div className="project-heading-actions"><Status value={p.status}/><button type="button" className="button text" onClick={()=>void refresh()}>Refresh <Icon name="arrow" size={16}/></button></div></div><div className="milestone-ribbon" aria-label="Project lifecycle">{['Brief & priorities','Contractor award','Engineering baseline','Supplier decisions','Orders & delivery','Complete'].map((s,i)=><div key={s} className={milestone===i?'current':milestone>i?'passed':''}><span>{milestone>i?<Icon name="check" size={13}/>:String(i+1).padStart(2,'0')}</span><strong>{s}</strong></div>)}</div><div className="project-tabs" role="tablist" aria-label="Project sections">{visible.map(([key,title])=><button key={key} role="tab" aria-selected={selected===key} aria-controls="project-panel" id={`tab-${key}`} className={selected===key?'active':''} onClick={()=>{setTab(key);window.history.replaceState(null,'',`#${key}`);setNotice('');}}>{title}</button>)}</div><ErrorNotice error={error}/>{notice&&<div className="notice success" role="status"><Icon name="check" size={18}/>{notice}<button className="icon-button" type="button" aria-label="Dismiss saved notice" onClick={()=>setNotice('')}><Icon name="close" size={16}/></button></div>}{notice&&lastResult&&<details className="details action-evidence"><summary>Latest action evidence</summary><DataView data={lastResult}/></details>}<div id="project-panel" role="tabpanel" aria-labelledby={`tab-${selected}`} className="project-content">{panels[selected]}</div></ProjectContext.Provider>;
}
export default function ProjectPage(){return <Shell><ProjectWorkspace/></Shell>;}
