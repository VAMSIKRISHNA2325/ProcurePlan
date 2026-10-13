'use client';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { ReactNode, useEffect, useState } from 'react';
import { useAuth } from './auth';
import { Brand, ErrorNotice, Icon, Loading } from './ui';
import { label } from '../lib/api';

export function Shell({ children }: { children: ReactNode }) {
  const { identity, loading, switchWorkspace, logout } = useAuth(); const router = useRouter(); const path = usePathname();
  const [error, setError] = useState<unknown>(null); const [switching, setSwitching] = useState(false);
  useEffect(() => { if (!loading && !identity) router.replace('/login'); }, [identity, loading, router]);
  if (loading || !identity) return <Loading />;
  const active = identity.active_membership;
  const nav = [{ href: '/workspace', title: 'Overview', icon: 'grid' }, { href: '/workspace#projects', title: active?.role === 'supplier' ? 'Assigned projects' : 'Projects', icon: 'project' }, { href: '/inbox', title: 'Action inbox', icon: 'inbox' }, { href: '/profile', title: 'Organization profile', icon: 'user' }, ...(active?.role === 'admin' ? [{ href: '/admin', title: 'Review & verification', icon: 'shield' }] : [])];
  async function change(id: string) { setSwitching(true); setError(null); try { await switchWorkspace(id); window.location.assign('/workspace'); } catch(e) { setError(e); setSwitching(false); } }
  return <div className="app-shell"><aside className="sidebar"><Brand light /><div className="workspace-picker"><span className="eyebrow">Current workspace</span><select aria-label="Choose assigned workspace" disabled={switching} value={active?.id || ''} onChange={e => void change(e.target.value)}>{!active && <option value="">Choose workspace</option>}{identity.memberships.map(m => <option key={m.id} value={m.id}>{label(m.role)} · {m.org_name}</option>)}</select><small>{active?.org_name || 'Select an assigned membership'}</small></div><nav aria-label="Primary navigation">{nav.map(n => <Link key={n.href} className={(path === n.href || (n.title === 'Projects' && path.startsWith('/projects'))) ? 'nav-link active' : 'nav-link'} href={n.href}><Icon name={n.icon} size={18} />{n.title}</Link>)}</nav><div className="sidebar-bottom"><div className="academic-note"><span className="tiny-dot" />Academic workspace<small>Human decisions. Traceable evidence.</small></div><div className="user-block"><span className="avatar">{identity.user.name.slice(0, 2).toUpperCase()}</span><div><strong>{identity.user.name}</strong><small>{label(active?.role || 'Choose workspace')}</small></div><button className="logout" onClick={() => void logout()} aria-label="Sign out">↗</button></div></div></aside><div className="main-frame"><header className="topbar"><div className="breadcrumb">Workspace <span>/</span> {path.startsWith('/projects/') ? 'Project workspace' : path==='/workspace'?'Overview':label(path.split('/')[1])}</div><div className="topbar-right"><span className="timezone">Asia / Kolkata</span><Link href="/inbox" aria-label="Open action inbox" className="icon-button"><Icon name="inbox" /></Link></div></header><main id="main-content"><ErrorNotice error={error} />{!active ? <div className="workspace-required"><h1>Choose your workspace.</h1><p>Your assigned memberships are available in the sidebar.</p></div> : switching ? <Loading/> : children}</main><footer className="app-footer"><span>ProcurePlan Solar</span><span>Project-first procurement · Versioned decisions · INR</span></footer></div></div>;
}
