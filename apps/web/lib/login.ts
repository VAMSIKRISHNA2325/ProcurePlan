/** Workspace intent is sent to the server; it never grants a membership in the client. */
export type LoginServerRole = 'customer' | 'contractor' | 'supplier' | 'observer' | 'admin';
export type LoginWorkspaceKey = 'customer' | 'contractor' | 'supplier' | 'admin' | 'reviewer';
export type LoginWorkspace = {
  key: LoginWorkspaceKey; label: string; role: LoginServerRole; icon: string; description: string;
};

export const LOGIN_WORKSPACES: readonly LoginWorkspace[] = [
  { key: 'customer', label: 'Customer', role: 'customer', icon: 'building',
    description: 'Create projects and manage procurement.' },
  { key: 'contractor', label: 'Contractor', role: 'contractor', icon: 'hardhat',
    description: 'Source materials, submit bids and execute projects.' },
  { key: 'supplier', label: 'Supplier', role: 'supplier', icon: 'package',
    description: 'Respond to requests and manage supply orders.' },
  { key: 'admin', label: 'Admin', role: 'observer', icon: 'shield',
    description: 'Monitor platform activity and feedback.' },
] as const;

export function loginWorkspace(value: string | null): LoginWorkspace | null {
  if (value === 'reviewer') return {
    key: 'reviewer', label: 'Technical Reviewer', role: 'admin', icon: 'shield',
    description: 'Continue to your assigned technical review workspace.',
  };
  return LOGIN_WORKSPACES.find(workspace => workspace.key === value) || null;
}

/** Reject external URLs, encoded host escapes, control characters and sign-in loops. */
export function safeLoginReturnPath(value: string | null): string | null {
  if (!value || value !== value.trim()) return null;
  let decoded = value;
  try {
    for (let index = 0; index < 3; index++) {
      if (!decoded.startsWith('/') || decoded.startsWith('//') || /[\\\x00-\x20\x7f]/.test(decoded)) return null;
      const next = decodeURIComponent(decoded);
      if (next === decoded) break;
      decoded = next;
    }
    if (!decoded.startsWith('/') || decoded.startsWith('//') || /[\\\x00-\x20\x7f]/.test(decoded)) return null;
    const parsed = new URL(value, 'https://procureplan.invalid');
    const decodedUrl = new URL(decoded, 'https://procureplan.invalid');
    if (parsed.origin !== 'https://procureplan.invalid' || decodedUrl.origin !== parsed.origin ||
        /^\/(?:login|api)(?:\/|$)/i.test(decodedUrl.pathname)) return null;
    return parsed.pathname + parsed.search + parsed.hash;
  } catch { return null; }
}

export function loginDestination(role: LoginServerRole, next: string | null): string {
  const safe = safeLoginReturnPath(next);
  if (safe) {
    const pathname = new URL(safe, 'https://procureplan.invalid').pathname;
    if (role === 'observer') {
      if (pathname === '/admin' || pathname.startsWith('/admin/')) return safe;
    } else if (role === 'admin') {
      if (/^\/(?:workspace|projects|profile|inbox)(?:\/|$)/.test(pathname)) return safe;
    } else if (/^\/(?:marketplace|workspace|projects|profile|inbox)(?:\/|$)/.test(pathname)) return safe;
  }
  return role === 'observer' ? '/admin' : role === 'admin' ? '/workspace' : '/marketplace';
}
