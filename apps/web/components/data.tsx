'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { api, Entity } from '../lib/api';
export function useRecords(path: string | null, revision?: number | string) {
  const key = `${path || ''}|${revision ?? ''}`;
  const [result, setResult] = useState<{key: string; rows: Entity[]; meta: Entity | null; error: unknown; loading: boolean}>({key: '', rows: [], meta: null, error: null, loading: true});
  const sequence = useRef(0);
  const refresh = useCallback(async () => { const current = ++sequence.current; setResult({key, rows: [], meta: null, error: null, loading: Boolean(path)}); if (!path) return; try { const d = await api<Entity[] | Entity | null>(path); if(current !== sequence.current) return; const rows = !d ? [] : Array.isArray(d) ? d : d.rows || d.items || d.records || d.profiles || d.notifications || d.events || d.templates || d.purchase_orders || ('profile' in d ? (d.profile ? [d.profile] : []) : [d]); setResult({key, rows, meta: d && !Array.isArray(d) ? d : null, error: null, loading: false}); } catch(error) { if(current === sequence.current) setResult({key, rows: [], meta: null, error, loading: false}); } }, [path, key]);
  useEffect(() => { void refresh(); return () => { sequence.current++; }; }, [refresh]);
  // Mask prior workspace records before the new effect runs.
  return result.key === key ? {...result, refresh} : {rows: [], meta: null, error: null, loading: Boolean(path), refresh};
}
