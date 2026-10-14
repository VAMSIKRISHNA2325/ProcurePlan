export type Entity = Record<string, any>;
export type Role = 'customer' | 'contractor' | 'supplier' | 'admin';
export interface Membership { id: string; role: Role; org_id: string; org_name: string }
export interface Identity { user: { id: string; name: string; email: string }; memberships: Membership[]; active_membership: Membership | null; csrf_token: string }
export interface Project extends Entity { id: string; name: string; status: string; revision: number; budget: string; capacity_dc: string; capacity_ac: string; simulated: boolean }
export interface ProjectDetail { project: Project; preferences: Entity | null; awards: Entity[]; next_action: string }
export class ApiError extends Error {
  constructor(public status: number, message: string, public requestId?: string) { super(message); this.name = 'ApiError'; }
}
let csrf = '';
export function setCsrf(token: string) { csrf = token; }
export async function api<T = Entity>(path: string, options: RequestInit = {}): Promise<T> {
  const mutation = options.method && !['GET', 'HEAD'].includes(options.method);
  const headers = new Headers(options.headers);
  if (options.body && !(options.body instanceof FormData)) headers.set('Content-Type', 'application/json');
  if (mutation) { headers.set('X-CSRF-Token', csrf); headers.set('Idempotency-Key', crypto.randomUUID()); }
  const response = await fetch(`/api/v1${path}`, { ...options, headers, credentials: 'same-origin', cache: 'no-store' });
  const data = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) {
    let message = data?.detail || (response.status === 413
      ? 'This file is too large. Choose a file within the size limit shown beside the file picker.'
      : response.status >= 500 ? 'The service is temporarily unavailable. Please try again.' : 'The request could not be completed.');
    if (Array.isArray(message)) message = message.map((e: Entity) => `${(e.loc || []).slice(1).join('.')}: ${e.msg}`).join('; ');
    if (typeof message !== 'string') message = JSON.stringify(message);
    throw new ApiError(response.status, message, data?.request_id || response.headers.get('X-Request-ID') || undefined);
  }
  return data as T;
}
export function command<T = Entity>(path: string, payload: Entity = {}, revision?: number, method = 'POST') {
  return api<T>(path, { method, body: JSON.stringify({ ...payload, ...(revision === undefined ? {} : { expected_revision: revision }) }) });
}
export function money(value: unknown): string {
  if(value === null || value === undefined || value === '') return '—';
  const match = String(value).match(/^(-?)(\d+)(?:\.(\d+))?$/);
  if (!match) return '—';
  const whole = match[2]; const head = whole.length > 3 ? whole.slice(0,-3).replace(/\B(?=(\d{2})+(?!\d))/g, ',') + ',' : '';
  const fraction = (match[3] || '').slice(0,2).replace(/0+$/, '');
  return `${match[1]}₹${head}${whole.slice(-3)}${fraction ? '.' + fraction : ''}`;
}
export function label(value: unknown): string { return String(value ?? '—').replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase()); }
export function date(value: unknown): string {
  if (!value) return '—'; const d = new Date(String(value)); return Number.isNaN(d.getTime()) ? String(value) : d.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric', timeZone: 'Asia/Kolkata' });
}
export function instant(value: unknown): string {
  if (!value) return '—'; const d = new Date(String(value));
  return Number.isNaN(d.getTime()) ? String(value) : d.toLocaleString('en-IN', { day:'2-digit',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',timeZone:'Asia/Kolkata' }) + ' IST';
}
