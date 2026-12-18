'use client';
import { Shell } from '../../components/shell';
import { useAuth } from '../../components/auth';
import { useRecords } from '../../components/data';
import { Empty, ErrorNotice, Loading, Section, Table } from '../../components/ui';
import { label } from '../../lib/api';

function Traffic() {
  const { identity } = useAuth();
  const allowed = identity?.active_membership?.role === 'observer';
  const traffic = useRecords(allowed ? '/v2/platform/traffic' : null);
  const data = traffic.rows[0];
  if (!allowed) return <Empty title="Admin monitoring workspace required" />;
  return <>
    <div className="page-heading"><div><span className="eyebrow">Admin · simulated platform</span><h1>Platform Traffic</h1><p>Activity totals from real application records. Project and commercial details stay private.</p></div></div>
    <ErrorNotice error={traffic.error} />
    {traffic.loading ? <Loading /> : !data ? <Empty title="Traffic data unavailable" /> : <>
      <div className="v2-summary"><div><span>Active users</span><strong>{data.active_users}</strong></div><div><span>Successful sign-ins · 7 days</span><strong>{data.successful_logins}</strong></div><div><span>V2 projects</span><strong>{Object.values(data.projects_by_status || {}).reduce((sum: number, value) => sum + Number(value), 0)}</strong></div></div>
      <Section title="Accounts by role"><div className="v2-content"><Table rows={Object.entries(data.accounts_by_role || {}).map(([role, count]) => ({ role, count }))} columns={[{ title: 'Role', render: row => row.role === 'observer' ? 'Admin' : label(row.role) }, { title: 'Accounts', render: row => row.count }]} /></div></Section>
      <Section title="Projects by stage"><div className="v2-content"><Table rows={Object.entries(data.projects_by_status || {}).map(([status, count]) => ({ status, count }))} columns={[{ title: 'Stage', render: row => label(row.status) }, { title: 'Projects', render: row => row.count }]} /></div></Section>
      <Section title="Activity · last 7 days"><div className="v2-content"><Table rows={data.action_counts || []} columns={[{ title: 'Action', render: row => label(row.action) }, { title: 'Count', render: row => row.count }]} /></div></Section>
    </>}
  </>;
}
export default function AdminPage() { return <Shell><Traffic /></Shell>; }
