'use client';
import { FormEvent, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { Suspense } from 'react';
import { api, command, setCsrf } from '../../lib/api';
import { Brand, ErrorNotice, Field, Icon, Loading } from '../../components/ui';
import { useAuth } from '../../components/auth';
function LoginForm() {
  const router = useRouter(); const search = useSearchParams(); const { refresh } = useAuth();
  const [mode, setMode] = useState(search.get('token') ? 'reset' : 'login'); const [busy, setBusy] = useState(false); const [error, setError] = useState<unknown>(null); const [message, setMessage] = useState('');
  async function submit(e: FormEvent<HTMLFormElement>) { e.preventDefault(); const f = new FormData(e.currentTarget); setBusy(true); setError(null); setMessage(''); try {
    if (mode === 'forgot') { await command('/auth/reset-request', { email: f.get('email') }); setMessage('If this account exists, reset instructions have been requested. Contact your administrator if delivery is unavailable.'); }
    else if (mode === 'reset') { await command('/auth/reset', { token: search.get('token'), password: f.get('password') }); setMode('login'); setMessage('Password updated. Sign in with your new password.'); }
    else { const result = await api('/auth/login', { method: 'POST', body: JSON.stringify({ email: f.get('email'), password: f.get('password') }) }); if (result.csrf_token) setCsrf(result.csrf_token); await refresh(); router.push('/workspace'); }
  } catch(e) { setError(e); } finally { setBusy(false); } }
  return <div className="login-page"><header className="login-header"><Brand/></header><main id="main-content" className="login-main"><div className="login-card"><span className="eyebrow">Your procurement workspace</span><h2>{mode === 'forgot' ? 'Reset password' : mode === 'reset' ? 'Set a new password' : 'Sign in'}</h2><p>{mode === 'login' ? 'Sign in with your assigned account. Your organization and roles travel with you.' : 'Use the email associated with your account.'}</p><form onSubmit={submit}>{mode !== 'reset' && <Field label="Work email"><input type="email" name="email" autoComplete="username" placeholder="you@organization.com" required /></Field>}{mode !== 'forgot' && <Field label={mode === 'reset' ? 'New password' : 'Password'}><input type="password" name="password" autoComplete={mode === 'reset' ? 'new-password' : 'current-password'} minLength={mode === 'reset' ? 12 : undefined} required placeholder="Enter your password" /></Field>}<ErrorNotice error={error} />{message && <div className="notice success" role="status">{message}</div>}<button className="button primary wide" disabled={busy}>{busy ? 'Please wait…' : mode === 'login' ? 'Sign in' : mode === 'forgot' ? 'Request password reset' : 'Update password'}<Icon name="arrow" size={18} /></button></form><button className="forgot-link" type="button" onClick={() => {setMode(mode === 'login' ? 'forgot' : 'login'); setError(null); setMessage('');}}>{mode === 'login' ? 'Forgot your password?' : 'Back to sign in'}</button><div className="login-assurance"><Icon name="shield" size={19} /><p>Access follows verified organization memberships.<br />Need an account? Contact your workspace administrator.</p></div></div></main></div>;
}
export default function Login() { return <Suspense fallback={<Loading />}><LoginForm /></Suspense>; }
