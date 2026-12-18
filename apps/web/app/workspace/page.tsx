'use client';
import Link from 'next/link';
import { useState } from 'react';
import { Shell } from '../../components/shell';
import { WorkQueue } from '../../components/work-queue';
import { useAuth } from '../../components/auth';
import { useRecords } from '../../components/data';
import { Empty, ErrorNotice, Icon, Loading, Section, Status, Table } from '../../components/ui';
import { date, label, money } from '../../lib/api';

const intros = {
  customer: { title: 'Projects', text: 'Review projects, approvals, orders and delivery status.', badge: 'Project owner' },
  contractor: { title: 'Contractor workspace', text: 'Build the engineering baseline and keep procurement moving with the schedule.', badge: 'Engineering & procurement' },
  supplier: { title: 'Supplier workspace', text: 'Respond to assigned RFQs and maintain the commitments entrusted to your organization.', badge: 'Supply partner' },
  admin: { title: 'Reviewer workspace', text: 'Verify organizations, review engineering, and inspect the evidence behind decisions.', badge: 'Administration & review' },
  observer: { title: 'Directory', text: 'Browse simulated organizations.', badge: 'Observer' },
};
const customerSteps: Record<string, string> = {
  DRAFT: 'Prepare your brief',
  CONTRACTOR_PREQUALIFICATION: 'Find eligible contractors',
  CONTRACTOR_SHORTLISTED: 'Invite contractors',
  TENDER_OPEN: 'Wait for proposals',
  BID_EVALUATION: 'Technical review in progress',
  CONTRACTOR_RECOMMENDED: 'Choose a contractor',
  CONTRACTOR_AWARDED: 'Engineering plan in preparation',
  DETAILED_BOQ_REVIEW: 'Review the engineering plan',
  BOQ_APPROVED: 'Supplier sourcing in preparation',
  SUPPLIER_SOURCING: 'Supplier offers in progress',
  SUPPLIER_EVALUATION: 'Supplier comparison in progress',
  PROCUREMENT_APPROVAL: 'Purchase plan and order approvals',
  PO_RELEASED: 'Orders and delivery',
  IN_EXECUTION: 'Delivery and quality',
  COMPLETED: 'Completed',
  CANCELLED: 'Cancelled',
};
function Dashboard() {
  const { identity } = useAuth(); const role = identity?.active_membership?.role || 'customer';
  const projects = useRecords(role === 'observer' ? null : '/projects', identity?.active_membership?.id); const inbox = useRecords(role === 'observer' ? null : '/notifications', identity?.active_membership?.id);
  const [text, setText] = useState('');
  const rows = projects.rows.filter(p => `${p.name} ${p.location} ${p.status}`.toLowerCase().includes(text.toLowerCase()));
  const attention = projects.rows.filter(p => /REVIEW|APPROVAL|EVALUATION|RECOMMENDED/.test(p.status)); const unread = inbox.rows.filter(n => !n.read_at);
  const intro = intros[role];
  if (role === 'observer') return <><div className="page-heading"><h1>Directory access</h1></div><p><Link className="button primary" href="/marketplace">Open directory</Link></p></>;
  if (role === 'customer') return <>
    <div className="page-heading">
      <div><h1>Your projects</h1><p>Open a project to see its current step and what to do next.</p></div>
      <Link className="button primary" href="/marketplace/new">New solar project</Link>
    </div>
    <Section title="Project register" className="project-register customer-project-register" actions={
      <input className="search" type="search" aria-label="Search projects" placeholder="Search projects…" value={text} onChange={e => setText(e.target.value)} />
    }>
      <div id="projects" />
      <ErrorNotice error={projects.error} />
      {projects.loading ? <Loading /> : !rows.length ?
        <Empty title={text ? 'No matching projects' : 'Start your first project'}>
          {text ? 'Try a different project name, location or status.' : 'Create a project brief. We will guide you through priorities, contractor selection and the approvals that follow.'}
        </Empty> :
        <ul className="project-grid" aria-label="Projects">
          {rows.map(p => <li className="project-card" key={p.id}>
            <article aria-labelledby={`project-name-${p.id}`}>
              <div className="project-card-heading">
                {p.simulated && <span className="simulated">Simulated</span>}
                <h3 id={`project-name-${p.id}`}><Link href={`/projects/${p.id}`}>{p.name}</Link></h3>
                <p className="project-card-location">{p.location}</p>
              </div>
              <div className="project-card-step">
                <span>Current step</span>
                <p>{customerSteps[p.status] || label(p.status)}</p>
              </div>
              <div className="project-card-actions">
                <Link className="button secondary" href={`/projects/${p.id}`} aria-label={`Continue ${p.name}`}>Continue</Link>
              </div>
            </article>
          </li>)}
        </ul>}
    </Section>
    <p className="muted"><Link className="text-link" href="/inbox">View project updates{inbox.meta?.unread ? ` (${inbox.meta.unread} unread)` : ''}</Link></p>
  </>;
  return <><div className="page-heading"><div><span className="eyebrow">{intro.badge} / {identity?.active_membership?.org_name}</span><h1>{intro.title}</h1><p>{intro.text}</p></div></div><div className="dashboard-metrics"><div className="metric"><span>Assigned projects</span><strong>{projects.loading ? '—' : projects.rows.length.toString().padStart(2,'0')}</strong><small>Visible to your active workspace</small></div><div className="metric"><span>In review or approval</span><strong>{projects.loading ? '—' : attention.length.toString().padStart(2,'0')}</strong><small>Decisions with a human checkpoint</small></div><div className="metric"><span>Unread updates</span><strong>{inbox.loading ? '—' : Number(inbox.meta?.unread ?? unread.length).toString().padStart(2,'0')}</strong><small><Link href="/inbox">Open your action inbox ↗</Link></small></div><div className="metric metric-accent"><span>Current workspace</span><p>{label(role)}</p><small>Use the role menu to switch workspaces</small></div></div><div className="dashboard-grid"><Section title={role === 'supplier' ? 'Assigned project register' : 'Project register'} eyebrow="Your portfolio" actions={<input className="search" type="search" aria-label="Search projects" placeholder="Search projects…" value={text} onChange={e => setText(e.target.value)} />} className="project-register"><div id="projects" /><ErrorNotice error={projects.error} />{projects.loading ? <Loading /> : !rows.length ? <Empty title={text ? 'No matching projects' : 'Your project register is ready'}>Projects appear when your organization is invited or assigned.</Empty> : <Table rows={rows} columns={[{ title: 'Project / location', render: p => <Link className="project-cell" href={`/projects/${p.id}`}><span className="project-mini-mark"><Icon name="sun" size={19} /></span><span><strong>{p.name}</strong><small>{p.location}{p.simulated && <span className="simulated">Simulated</span>}</small></span></Link> }, { title: 'DC / AC', render: p => <span className="numeric">{p.capacity_dc} / {p.capacity_ac}<small>MW</small></span> }, { title: 'Current stage', render: p => <Status value={p.status} /> }, { title: 'Target', render: p => date(p.target_date) }, { title: 'Budget', render: p => <span className="numeric">{money(p.budget)}</span> }, { title: '', render: p => <Link className="icon-button" href={`/projects/${p.id}`} aria-label={`Open ${p.name}`}><Icon name="arrow" size={17} /></Link> }]} />}</Section><Section title="Latest activity" eyebrow="Action inbox" actions={<Link className="text-link" href="/inbox">View all ↗</Link>}><ErrorNotice error={inbox.error} />{inbox.loading ? <Loading /> : !inbox.rows.length ? <Empty title="All quiet for now">Project updates and approval requests will appear here.</Empty> : <div className="activity-list">{inbox.rows.slice(0,5).map(n => <Link key={n.id} className="activity-item" href={n.destination || '/inbox'}><span className={`activity-dot ${n.read_at ? '' : 'unread'}`} /><div><strong>{n.title}</strong><small>{date(n.created_at)}</small></div><Icon name="arrow" size={15} /></Link>)}</div>}<div className="principle-card"><span className="eyebrow">Procurement principle</span><h3>Feasibility comes first.</h3><p>A competitive price cannot replace technical conformity. Eligibility checks precede every ranking.</p></div></Section></div><WorkQueue projects={projects.rows} role={role} orgId={identity?.active_membership?.org_id}/></>;
}
export default function Workspace() { return <Shell><Dashboard /></Shell>; }
