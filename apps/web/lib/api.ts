import { parseApiError, type ParsedError } from './errors';

export type Entity = Record<string, any>;
export type Role = 'customer' | 'contractor' | 'supplier' | 'admin' | 'observer';
export interface Membership { id: string; role: Role; org_id: string; org_name: string }
export interface Identity { user: { id: string; name: string; email: string }; memberships: Membership[]; active_membership: Membership | null; csrf_token: string }
export interface Project extends Entity { id: string; name: string; status: string; revision: number; budget: string; capacity_dc: string; capacity_ac: string; simulated: boolean }
export interface ProjectDetail { project: Project; preferences: Entity | null; awards: Entity[]; next_action: string }

export class ApiError extends Error {
  status: number;
  requestId?: string;
  code: string | null;
  fields: Record<string, string>;
  stale: boolean;
  currentRevision: number | null;
  parsed: ParsedError;

  // Callers that only have a message (for example client-side file checks) may omit `parsed`.
  constructor(status: number, message: string, requestId?: string, parsed?: ParsedError) {
    super(message);
    this.name = 'ApiError';
    this.parsed = parsed ?? parseApiError(status, { detail: message }, requestId);
    this.status = status;
    this.requestId = requestId;
    this.code = this.parsed.code;
    this.fields = this.parsed.fields;
    this.stale = this.parsed.stale;
    this.currentRevision = this.parsed.currentRevision;
  }
}

let csrf = '';
export function setCsrf(token: string) { csrf = token; }

export async function api<T = Entity>(path: string, options: RequestInit = {}): Promise<T> {
  const mutation = options.method && !['GET', 'HEAD'].includes(options.method);
  const headers = new Headers(options.headers);
  if (options.body && !(options.body instanceof FormData)) headers.set('Content-Type', 'application/json');
  if (mutation) {
    headers.set('X-CSRF-Token', csrf);
    // A caller retrying the same submission passes its key so the server treats the retry as one command.
    if (!headers.get('Idempotency-Key')) headers.set('Idempotency-Key', crypto.randomUUID());
  }
  const response = await fetch(`/api/v1${path}`, { ...options, headers, credentials: 'same-origin', cache: 'no-store' });
  const data = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) {
    const parsed = parseApiError(response.status, data, response.headers.get('X-Request-ID'));
    throw new ApiError(response.status, parsed.message, parsed.requestId ?? undefined, parsed);
  }
  return data as T;
}

export function command<T = Entity>(path: string, payload: Entity = {}, revision?: number, method = 'POST', idempotencyKey?: string) {
  return api<T>(path, {
    method,
    body: JSON.stringify({ ...payload, ...(revision === undefined ? {} : { expected_revision: revision }) }),
    ...(idempotencyKey ? { headers: { 'Idempotency-Key': idempotencyKey } } : {}),
  });
}

// Display formatting lives in ./format (NFR-13); re-exported so existing imports keep working.
export { money, label, date, instant } from './format';
