'use client';
import { FormEvent, useState } from 'react';
import { Shell } from '../../components/shell';
import { useAuth } from '../../components/auth';
import { useRecords } from '../../components/data';
import { command, label } from '../../lib/api';
import { Empty, ErrorNotice, Loading, Section, Status } from '../../components/ui';

function Profile() {
  const { identity, refresh: refreshAuth } = useAuth();
  const role = identity?.active_membership?.role;
  const allowed = role === 'customer' || role === 'contractor' || role === 'supplier';
  const profile = useRecords(allowed ? '/v2/profile' : null, identity?.active_membership?.id);
  const capacity = useRecords(role === 'contractor' ? '/v2/contractor-profile' : null, identity?.active_membership?.id);
  const row = profile.rows[0];
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState('');
  async function saveContact(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!row) return;
    const f = new FormData(event.currentTarget); setBusy(true); setError(null); setNotice('');
    try {
      await command('/v2/profile', { full_name: f.get('full_name'), email: f.get('email'),
        contact_name: f.get('contact_name'), phone: f.get('phone'),
        address: f.get('address'), website: f.get('website') }, row.revision, 'PATCH');
      await profile.refresh(); await refreshAuth(); setNotice('Profile information saved.');
    } catch (value) { setError(value); } finally { setBusy(false); }
  }
  async function saveCapacity(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const current = capacity.rows[0]; if (!current) return;
    const f = new FormData(event.currentTarget); setBusy(true); setError(null); setNotice('');
    try {
      await command('/v2/contractor-profile', { capacity_mw: String(f.get('capacity_mw')),
        committed_mw: String(f.get('committed_mw')),
        regions: String(f.get('regions')).split(',').map(value => value.trim()).filter(Boolean) },
        current.revision, 'PATCH');
      await capacity.refresh(); await profile.refresh(); setNotice('Capacity saved. Verification is required before future shortlists.');
    } catch (value) { setError(value); } finally { setBusy(false); }
  }
  async function sendFeedback(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = event.currentTarget; const f = new FormData(form); setBusy(true); setError(null); setNotice('');
    try {
      await command('/v2/feedback', { category: f.get('category'), subject: f.get('subject'), message: f.get('message') });
      form.reset(); setNotice('Your submission was recorded for the platform Admin.');
    } catch (value) { setError(value); } finally { setBusy(false); }
  }
  if (!allowed) return <Empty title="Participant profile unavailable" />;
  return <>
    <div className="page-heading"><div><span className="eyebrow">{label(role)} workspace</span><h1>Profile</h1><p>Your account and organization details.</p></div></div>
    <ErrorNotice error={error || profile.error || capacity.error} />
    {notice && <div className="notice success" role="status">{notice}</div>}
    {profile.loading ? <Loading /> : row && <>
      <div className="v2-summary"><div><span>Organization</span><strong>{row.organization}</strong></div><div><span>Account</span><strong>{row.name}</strong></div><div><span>Profile status</span><Status value={row.status} /></div></div>
      <Section title="Account and contact information"><div className="v2-content"><form className="v2-form" onSubmit={saveContact} key={row.revision}>
        <div className="v2-grid"><label className="field"><span>Full name</span><input name="full_name" defaultValue={row.name} minLength={2} maxLength={160} required /></label><label className="field"><span>Sign-in email</span><input name="email" type="email" defaultValue={row.email} maxLength={254} required /></label><label className="field"><span>Contact name</span><input name="contact_name" defaultValue={row.contact_name} minLength={2} maxLength={160} required /></label><label className="field"><span>Phone</span><input name="phone" defaultValue={row.phone} maxLength={30} /></label><label className="field"><span>Address / location</span><input name="address" defaultValue={row.address} maxLength={300} /></label><label className="field"><span>Website</span><input name="website" defaultValue={row.website} maxLength={200} /></label></div>
        <button className="button primary" disabled={busy}>Save contact information</button></form></div></Section>
      {role === 'supplier' && <Section title="Supplier catalog"><div className="v2-content"><p>{row.catalog_items} active catalog offers · {row.home_region || 'Service region pending'}</p><p className="muted">Catalog and quotation details are used in matched contractor requests.</p></div></Section>}
      {role === 'contractor' && capacity.rows[0] && <Section title="Contractor capacity"><div className="v2-content"><form className="v2-form" onSubmit={saveCapacity} key={capacity.rows[0].revision}><div className="v2-grid"><label className="field"><span>Capacity (MW)</span><input name="capacity_mw" type="number" step="0.0001" min="0.0001" defaultValue={capacity.rows[0].capacity_mw} required /></label><label className="field"><span>Committed (MW)</span><input name="committed_mw" type="number" step="0.0001" min="0" defaultValue={capacity.rows[0].committed_mw} required /></label></div><label className="field"><span>Service regions, comma separated</span><input name="regions" defaultValue={(capacity.rows[0].regions || []).join(', ')} required /></label><button className="button secondary" disabled={busy}>Save capacity</button></form></div></Section>}
    </>}
    <Section title="Send platform feedback"><div className="v2-content"><form className="v2-form" onSubmit={sendFeedback}><label className="field"><span>Type</span><select name="category"><option value="FEEDBACK">Feedback</option><option value="SUGGESTION">Improvement suggestion</option><option value="ISSUE">Issue</option></select></label><label className="field"><span>Subject</span><input name="subject" minLength={3} maxLength={160} required /></label><label className="field"><span>Message</span><textarea name="message" minLength={8} maxLength={3000} rows={4} required /></label><button className="button secondary" disabled={busy}>Submit feedback</button></form></div></Section>
  </>;
}
export default function ProfilePage() { return <Shell><Profile /></Shell>; }
