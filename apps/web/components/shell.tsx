'use client';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { ReactNode, useEffect, useState } from 'react';
import { useAuth } from './auth';
import { useRecords } from './data';
import { Brand, ErrorNotice, Icon, Loading } from './ui';
import { label } from '../lib/api';
import { safeLoginReturnPath } from '../lib/login';

export function Shell({ children }: { children: ReactNode }) {
  const { identity, loading, switchWorkspace, logout } = useAuth();
  const router = useRouter();
  const path = usePathname();
  const [error, setError] = useState<unknown>(null);
  const [switching, setSwitching] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const active = identity?.active_membership;
  const role = active?.role;
  const observer = role === 'observer';
  const notifications = useRecords(active && !observer && role !== 'admin' ? '/notifications?unread_only=true&offset=0' : null, active?.id);
  const unread = Number(notifications.meta?.unread || 0);
  useEffect(() => {
    if (!loading && !identity) {
      const destination = safeLoginReturnPath(window.location.pathname + window.location.search + window.location.hash);
      router.replace(destination ? '/login?next=' + encodeURIComponent(destination) : '/login');
    }
  }, [identity, loading, router, path]);
  if (loading || !identity) return <Loading />;
  const nav = role === 'customer' ? [
    { href: '/marketplace/new', title: 'New Project', icon: 'project' },
    { href: '/marketplace', title: 'My Projects', icon: 'grid' },
    { href: '/profile', title: 'Profile', icon: 'user' },
    { href: '/inbox', title: 'Inbox', icon: 'inbox' },
  ] : role === 'contractor' || role === 'supplier' ? [
    { href: '/marketplace', title: 'Marketplace', icon: 'project' },
    { href: '/marketplace/overview', title: 'Overview', icon: 'grid' },
    { href: '/profile', title: 'Profile', icon: 'user' },
    { href: '/inbox', title: 'Inbox', icon: 'inbox' },
  ] : observer ? [
    { href: '/admin', title: 'Platform Traffic', icon: 'grid' },
    { href: '/admin/feedback', title: 'Feedback', icon: 'inbox' },
    { href: '/admin/suggestions', title: 'Improvement Suggestions', icon: 'project' },
  ] : [{ href: '/workspace', title: 'Archived workspace', icon: 'shield' }];
  async function change(id: string) {
    setSwitching(true); setError(null);
    try {
      await switchWorkspace(id);
      const chosen = identity?.memberships.find(m => m.id === id);
      window.location.assign(chosen?.role === 'observer' ? '/admin' : chosen?.role === 'admin' ? '/workspace' : '/marketplace');
    } catch (value) { setError(value); setSwitching(false); }
  }
  async function signOut() {
    if (leaving) return;
    setLeaving(true); setError(null);
    try { await logout(); }
    catch (problem) { setError(problem); setLeaving(false); }
  }
  const currentTitle = nav.find(item => item.href === path)?.title ||
    (path.startsWith('/marketplace/invitations') ? 'Project invitation' :
      path.startsWith('/marketplace/requests') ? 'Supplier request' :
        path.startsWith('/marketplace/orders') ? 'Supply order' :
          path.startsWith('/marketplace/projects') ? 'Project' : label(path.split('/')[1]));
  return <div className="app-shell">
    <aside className="sidebar">
      <Brand light />
      <div className="workspace-picker">
        <span className="eyebrow">Current workspace</span>
        <select aria-label="Choose assigned workspace" disabled={switching} value={active?.id || ''} onChange={event => void change(event.target.value)}>
          {!active && <option value="">Choose workspace</option>}
          {identity.memberships.map(m => <option key={m.id} value={m.id}>{m.role === 'observer' ? 'Admin' : label(m.role)} · {m.org_name}</option>)}
        </select>
        <small>{active?.org_name || 'Select an assigned membership'}</small>
      </div>
      <nav aria-label="Primary navigation">{nav.map(item => {
        const selected = path === item.href || (item.href === '/marketplace' && role === 'customer' && path.startsWith('/marketplace/projects'));
        return <Link key={item.href} className={selected ? 'nav-link active' : 'nav-link'}
          aria-current={selected ? 'page' : undefined} href={item.href}
          aria-label={item.href === '/inbox' && unread > 0 ? `Inbox, ${unread} unread updates` : undefined}>
          <Icon name={item.icon} size={18} /><span className="nav-label">{item.title}</span>
          {item.href === '/inbox' && unread > 0 && <span className="nav-count" aria-hidden="true" title={`${unread} unread updates`}>{unread > 99 ? '99+' : unread}</span>}
        </Link>;
      })}</nav>
      <div className="sidebar-bottom">
        <div className="academic-note"><span className="tiny-dot" />Academic workspace<small>Simulated procurement</small></div>
        <div className="user-block"><span className="avatar">{identity.user.name.slice(0, 2).toUpperCase()}</span>
          <div className="user-identity"><strong title={identity.user.name}>{identity.user.name}</strong><small>{observer ? 'Admin' : label(role || 'Choose workspace')}</small></div>
          <button type="button" className="logout" disabled={leaving} onClick={() => void signOut()} aria-label="Sign out" title="Sign out"><Icon name="logout" size={17} /></button>
        </div>
      </div>
    </aside>
    <div className="main-frame">
      <header className="topbar"><div className="breadcrumb"><Link href={observer ? '/admin' : role === 'admin' ? '/workspace' : '/marketplace'}>ProcurePlan</Link> <span>/</span> {currentTitle}</div>
        <div className="topbar-right"><span className="timezone">Asia / Kolkata</span>
          {!observer && role !== 'admin' && <Link href="/inbox" aria-label={`Open inbox${unread ? `, ${unread} unread` : ''}`} className="icon-button topbar-inbox"><Icon name="inbox" />{unread > 0 && <span className="inbox-dot" aria-hidden="true" />}</Link>}
        </div>
      </header>
      <main id="main-content"><ErrorNotice error={error} />{!active ? <div className="workspace-required"><h1>Choose your workspace.</h1></div> : switching ? <Loading /> : children}</main>
      <footer className="app-footer"><span>ProcurePlan Solar</span><span>Simulated procurement · INR</span></footer>
    </div>
  </div>;
}
