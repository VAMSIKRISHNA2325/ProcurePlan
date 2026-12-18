'use client';
import Link from 'next/link';
import { useState } from 'react';
import { Shell } from '../../components/shell';
import { useAuth } from '../../components/auth';
import { useRecords } from '../../components/data';
import { RecordCard } from '../../components/record-cards';
import { date, instant, money } from '../../lib/api';
import { Empty, ErrorNotice, Loading, Section } from '../../components/ui';

function Home() {
  const { identity } = useAuth();
  const role = identity?.active_membership?.role;
  const path = role === 'customer' ? '/v2/projects' : role === 'contractor' ? '/v2/invitations' : role === 'supplier' ? '/v2/requests' : null;
  const records = useRecords(path, identity?.active_membership?.id);
  const [filter, setFilter] = useState('All Projects');
  const [search, setSearch] = useState('');
  const source = records.rows;
  const rows = source.filter(row => {
    if (role === 'contractor' && !['PENDING', 'SOURCING'].includes(row.status)) return false;
    if (role === 'supplier' && (row.status !== 'OPEN' || row.responded_count >= row.line_count)) return false;
    if (role === 'customer') {
      if (filter === 'Awaiting Bids' && !(row.status === 'TENDER_OPEN' && !row.bids_received)) return false;
      if (filter === 'Bids Received' && !(row.status === 'TENDER_OPEN' && row.bids_received > 0)) return false;
      if (filter === 'Ongoing' && !['CONTRACTOR_AWARDED', 'IN_EXECUTION'].includes(row.status)) return false;
      if (filter === 'Completed' && row.status !== 'COMPLETED') return false;
      if (filter === 'Draft' && row.status !== 'DRAFT') return false;
      if (filter === 'Cancelled' && row.status !== 'CANCELLED') return false;
    }
    return `${row.name || row.project?.name || row.project_name || ''} ${row.category || row.project?.category || ''} ${row.region || row.project?.region || ''} ${row.contractor_name || ''}`.toLowerCase().includes(search.toLowerCase());
  });
  if (!path) return <Empty title="Choose a participant workspace" />;
  const title = role === 'customer' ? 'My Projects' : 'Marketplace';
  return <>
    <div className="page-heading"><div><span className="eyebrow">{role === 'customer' ? 'Customer projects' : role === 'contractor' ? 'New customer invitations' : 'New contractor requests'}</span><h1>{title}</h1><p>{role === 'customer' ? 'Track every project from planning through completion.' : role === 'contractor' ? 'Project opportunities addressed to your organization.' : 'Grouped equipment requests addressed to your organization.'}</p></div>{role === 'customer' && <Link href="/marketplace/new" className="button primary">New Project</Link>}</div>
    {role === 'customer' && <div className="segmented" role="group" aria-label="Project status filter">{['All Projects', 'Awaiting Bids', 'Bids Received', 'Ongoing', 'Completed', 'Draft', 'Cancelled'].map(name => <button key={name} className={filter === name ? 'active' : ''} onClick={() => setFilter(name)}>{name}</button>)}</div>}
    <Section title={role === 'customer' ? filter : role === 'contractor' ? 'Incoming RFQs' : 'Incoming supplier RFQs'} actions={<input className="search" aria-label="Search projects and requests" type="search" value={search} onChange={e => setSearch(e.target.value)} placeholder="Search by project, category or region" />}>
      <div className="v2-content"><ErrorNotice error={records.error} />{records.loading ? <Loading /> : !rows.length ? <Empty title="Nothing here yet">{role === 'customer' ? 'Create a project or choose another filter.' : 'New invitations appear here when sent to your organization.'}</Empty> : <div className="record-cards">
        {rows.map(row => role === 'customer' ? <RecordCard key={row.id} title={row.name}
          href={row.status === 'DRAFT' ? `/marketplace/new?draft=${row.id}` : `/marketplace/projects/${row.id}`}
          status={row.status} eyebrow={row.category} subtitle={row.location}
          meta={[
            { label: 'Plant capacity', value: `${row.ac_mw} MW AC` },
            { label: 'Project budget', value: `${money(row.budget_min_inr)} – ${money(row.budget_max_inr)}` },
            { label: 'Created', value: date(row.created_at) },
            { label: 'Contractor bids', value: row.bids_received || 0 },
            { label: 'Bid deadline', value: row.tender_deadline ? instant(row.tender_deadline) : 'RFQ not issued' },
          ]}
          progress={row.contractor_count > 0 ? { label: 'Contractor responses', current: row.responded_count || 0, total: row.contractor_count } : undefined}>
          <span className="muted small">Simulated project</span>
          <Link className="button primary" href={row.status === 'DRAFT' ? `/marketplace/new?draft=${row.id}` : `/marketplace/projects/${row.id}`}>
            {row.status === 'DRAFT' ? 'Continue Planning' : 'View Project'}
          </Link>
        </RecordCard> : role === 'contractor' ? <RecordCard key={row.id} title={row.project?.name || 'Project invitation'}
          href={`/marketplace/invitations/${row.id}`} status={row.status} eyebrow={row.project?.category}
          subtitle={row.project?.customer_name}
          meta={[
            { label: 'Project site', value: row.project?.location || 'Not recorded' },
            { label: 'Plant capacity', value: `${row.project?.ac_mw} MW AC` },
            { label: 'Customer budget', value: `${money(row.project?.budget_min_inr)} – ${money(row.project?.budget_max_inr)}` },
            { label: 'Completion target', value: date(row.project?.target_completion_date) },
            { label: row.status === 'PENDING' ? 'Prepare by' : 'Accept by', value: instant(row.status === 'PENDING' ? row.supplier_deadline : row.acceptance_deadline) },
          ]}>
          <span className="muted small">{row.status === 'SOURCING' ? 'Supplier sourcing in progress' : 'Invited to review'}</span>
          <Link className="button primary" href={`/marketplace/invitations/${row.id}`}>{row.status === 'SOURCING' ? 'Continue Sourcing' : 'View Project'}</Link>
        </RecordCard> : <RecordCard key={row.id} title={row.project_name || 'Supplier request'}
          href={`/marketplace/requests/${row.id}`} status={row.status} eyebrow="Equipment request" subtitle={row.contractor_name}
          meta={[
            { label: 'Requested equipment', value: `${row.line_count} items` },
            { label: 'Response deadline', value: instant(row.deadline) },
          ]} progress={{ label: 'Items answered', current: row.responded_count, total: row.line_count }}>
          <span className="muted small">Preliminary supplier RFQ</span>
          <Link className="button primary" href={`/marketplace/requests/${row.id}`}>View Request</Link>
        </RecordCard>)}
      </div>}</div>
    </Section>
  </>;
}
export default function MarketplacePage() { return <Shell><Home /></Shell>; }
