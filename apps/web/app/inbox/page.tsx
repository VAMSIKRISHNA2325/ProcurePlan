'use client';
import Link from 'next/link';
import { useState } from 'react';
import { Shell } from '../../components/shell';
import { useAuth } from '../../components/auth';
import { useRecords } from '../../components/data';
import { command, instant } from '../../lib/api';
import { Empty, ErrorNotice, Icon, Loading, Section } from '../../components/ui';
function Inbox() {
  const { identity } = useAuth();
  const [error, setError] = useState<unknown>(null);
  const [filter, setFilter] = useState('all');
  const [offset, setOffset] = useState(0);
  const [reading, setReading] = useState<string | null>(null);
  const inbox = useRecords(`/notifications?unread_only=${filter === 'unread'}&offset=${offset}`, identity?.active_membership?.id);
  const role = identity?.active_membership?.role;
  const fallback = role === 'observer' ? '/admin' : role === 'admin' ? '/workspace' : '/marketplace';

  async function read(id: string) {
    setError(null); setReading(id);
    try {
      await command(`/notifications/${id}/read`);
      if (filter === 'unread' && inbox.rows.length === 1 && offset > 0) setOffset(Math.max(0, offset - 100));
      else await inbox.refresh();
    } catch (problem) { setError(problem); }
    finally { setReading(null); }
  }

  return <>
    <div className="page-heading"><div><span className="eyebrow">Your action inbox</span><h1>Action inbox</h1>
      <p>Private project updates and decisions that need your attention.</p></div>
      <span className="status pending">{inbox.meta?.unread ?? '—'} unread</span>
    </div>
    <Section title="Project notifications" eyebrow={`${inbox.meta?.unread ?? '—'} unread updates`}
      actions={<div className="segmented" role="group" aria-label="Notification filter">
        <button type="button" className={filter === 'all' ? 'active' : ''} aria-pressed={filter === 'all'}
          onClick={() => { setFilter('all'); setOffset(0); }}>All updates</button>
        <button type="button" className={filter === 'unread' ? 'active' : ''} aria-pressed={filter === 'unread'}
          onClick={() => { setFilter('unread'); setOffset(0); }}>Unread</button>
      </div>}>
      <ErrorNotice error={inbox.error || error} />
      {inbox.loading ? <Loading /> : !inbox.rows.length ? <Empty title="You're up to date">
        New approval requests and project changes will arrive here.
      </Empty> : <div className="notification-list">{inbox.rows.map(notification => <article key={notification.id}
        className={notification.read_at ? '' : 'unread'}>
        <span className="notification-icon"><Icon name={notification.read_at ? 'check' : 'inbox'} size={21} /></span>
        <div className="notification-content">
          <div className="notification-heading"><strong>{notification.title}</strong>
            <span className="notification-read-status">{notification.read_at ? 'Read' : 'Unread'}</span>
          </div>
          <small><time dateTime={notification.created_at}>{instant(notification.created_at)}</time>
            {notification.read_at && <> · Read {instant(notification.read_at)}</>}
          </small>
          <Link className="text-link" href={notification.destination || fallback}
            onClick={() => { if (!notification.read_at) void read(notification.id); }}>Open project ↗</Link>
        </div>
        {!notification.read_at && <div className="notification-actions"><button type="button" className="button secondary small"
          disabled={reading === notification.id} onClick={() => void read(notification.id)}>
          {reading === notification.id ? 'Marking read…' : 'Mark as read'}
        </button></div>}
      </article>)}</div>}
      <nav className="panel-pad action-row" aria-label="Notification pages">
        <button type="button" className="button secondary" disabled={offset === 0 || inbox.loading}
          onClick={() => setOffset(Math.max(0, offset - 100))}>Previous</button>
        <span className="muted">{inbox.meta?.total ?? '—'} updates · page {Math.floor(offset / 100) + 1}</span>
        <button type="button" className="button secondary" disabled={!inbox.meta?.has_more || inbox.loading}
          onClick={() => setOffset(offset + 100)}>Next</button>
      </nav>
    </Section>
  </>;
}
export default function InboxPage(){return <Shell><Inbox/></Shell>;}
