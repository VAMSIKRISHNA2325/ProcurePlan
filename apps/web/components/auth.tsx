'use client';
import { createContext, useContext, useEffect, useState, ReactNode } from 'react';
import { api, command, Identity, setCsrf } from '../lib/api';

const AuthContext = createContext<{ identity: Identity | null; loading: boolean; refresh: () => Promise<void>; switchWorkspace: (id: string) => Promise<void>; logout: () => Promise<void> }>({ identity: null, loading: true, refresh: async () => {}, switchWorkspace: async () => {}, logout: async () => {} });
export function AuthProvider({ children }: { children: ReactNode }) {
  const [identity, setIdentity] = useState<Identity | null>(null);
  const [loading, setLoading] = useState(true);
  async function refresh() {
    try { const me = await api<Identity>('/auth/me'); setCsrf(me.csrf_token); setIdentity(me); }
    catch { setIdentity(null); setCsrf(''); }
    finally { setLoading(false); }
  }
  useEffect(() => { void refresh(); }, []);
  async function switchWorkspace(id: string) { await command('/auth/workspace', { membership_id: id }); await refresh(); }
  async function logout() { await command('/auth/logout'); setIdentity(null); setCsrf(''); window.location.assign('/login'); }
  return <AuthContext.Provider value={{ identity, loading, refresh, switchWorkspace, logout }}>{children}</AuthContext.Provider>;
}
export const useAuth = () => useContext(AuthContext);
