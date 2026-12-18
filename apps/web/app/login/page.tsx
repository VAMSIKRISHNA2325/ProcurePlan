'use client';

import { type FormEvent, Suspense, useEffect, useRef, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { api, command, setCsrf, type Identity } from '../../lib/api';
import { Brand, ErrorNotice, Icon, Loading } from '../../components/ui';
import { useAuth } from '../../components/auth';
import { LOGIN_WORKSPACES, loginDestination, loginWorkspace, type LoginWorkspace } from '../../lib/login';
import styles from './login.module.css';

type Mode = 'login' | 'forgot' | 'reset';

function LoginForm() {
  const router = useRouter();
  const search = useSearchParams();
  const { refresh } = useAuth();
  const [workspace, setWorkspace] = useState<LoginWorkspace | null>(() => loginWorkspace(search.get('role')));
  const [mode, setMode] = useState<Mode>(search.get('token') ? 'reset' : 'login');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [message, setMessage] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const submitting = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => { if (workspace || mode === 'reset') heading.current?.focus(); }, [workspace, mode]);

  function choose(next: LoginWorkspace) {
    setWorkspace(next); setMode('login'); setPassword(''); setShowPassword(false); setError(null); setMessage('');
  }

  function backToSelection() {
    setWorkspace(null); setMode('login'); setPassword(''); setShowPassword(false); setError(null); setMessage('');
    const query = new URLSearchParams(search.toString());
    query.delete('role'); query.delete('token');
    window.history.replaceState(null, '', '/login' + (query.size ? '?' + query.toString() : ''));
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting.current || mode === 'login' && !workspace) return;
    submitting.current = true; setBusy(true); setError(null); setMessage('');
    try {
      if (mode === 'forgot') {
        await command('/auth/reset-request', { email });
        setMessage('If this account exists, reset instructions have been requested. Contact your administrator if delivery is unavailable.');
      } else if (mode === 'reset') {
        await command('/auth/reset', { token: search.get('token'), password });
        setPassword(''); setShowPassword(false); setMode('login');
        const query = new URLSearchParams(search.toString()); query.delete('token');
        window.history.replaceState(null, '', '/login' + (query.size ? '?' + query.toString() : ''));
        setMessage('Password updated. Sign in with your new password.');
      } else {
        const result = await api<Identity>('/auth/login', { method: 'POST', body: JSON.stringify({
          email, password, intended_role: workspace!.role,
        }) });
        if (result.csrf_token) setCsrf(result.csrf_token);
        if (!result.active_membership || result.active_membership.role !== workspace!.role) {
          await command('/auth/logout'); await refresh();
          throw new Error('Sign-in is unavailable for this workspace. Check your account and workspace selection.');
        }
        setPassword(''); await refresh();
        router.replace(loginDestination(result.active_membership.role, search.get('next')));
      }
    } catch (problem) { setError(problem); }
    finally { submitting.current = false; setBusy(false); }
  }

  const selecting = !workspace && mode !== 'reset';
  const title = mode === 'reset' ? 'Set a new password' : mode === 'forgot' ? 'Reset your password'
    : 'Sign in as ' + workspace?.label;

  return <div className={styles.page}>
    <header className={styles.header}>
      <Brand />
      <span className={styles.environment}><span />Academic workspace</span>
    </header>
    <main id="main-content" className={styles.main}>
      {selecting ? <section className={styles.selection} aria-labelledby="workspace-heading">
        <div className={styles.intro}>
          <p className={styles.tagline}>Project-driven solar procurement.</p>
          <h1 id="workspace-heading">Choose your workspace</h1>
          <p>Sign in to your part of the procurement process.</p>
        </div>
        {message && <p className={styles.message} role="status">{message}</p>}
        <div className={styles.workspaces}>
          {LOGIN_WORKSPACES.map(option => <button key={option.key} type="button" className={styles.workspace}
            aria-label={option.label + ' Sign In'} onClick={() => choose(option)}>
            <span className={styles.workspaceIcon}><Icon name={option.icon} size={25} /></span>
            <span className={styles.workspaceName}>{option.label}</span>
            <span className={styles.description}>{option.description}</span>
            <span className={styles.workspaceAction}>{option.label} Sign In <Icon name="arrow" size={17} /></span>
          </button>)}
        </div>
        <p className={styles.accessNote}><Icon name="shield" size={16} />Access follows your assigned organization memberships.</p>
      </section> : <section className={styles.formCard} aria-labelledby="signin-heading">
        <div className={styles.formHeader}>
          <span className={styles.workspaceIcon}><Icon name={workspace?.icon || 'shield'} size={25} /></span>
          <p className={styles.formEyebrow}>ProcurePlan Solar</p>
          <h1 id="signin-heading" tabIndex={-1} ref={heading}>{title}</h1>
          <p>{mode === 'reset' ? 'Choose a new password for your account.' : mode === 'forgot'
            ? 'Use the work email associated with your account.' : 'Use your assigned account to continue.'}</p>
        </div>
        <form onSubmit={submit} className={styles.form}>
          {mode !== 'reset' && <label className={styles.field}>
            <span>Work email</span><input type="email" name="email" autoComplete="username" value={email}
              onChange={event => setEmail(event.target.value)} placeholder="you@organization.com" required />
          </label>}
          {mode !== 'forgot' && <label className={styles.field}>
            <span>{mode === 'reset' ? 'New password' : 'Password'}</span>
            <div className={styles.passwordInput}>
              <input type={showPassword ? 'text' : 'password'} name="password"
                aria-label={mode === 'reset' ? 'New password' : 'Password'}
                autoComplete={mode === 'reset' ? 'new-password' : 'current-password'} value={password}
                minLength={mode === 'reset' ? 12 : undefined} onChange={event => setPassword(event.target.value)}
                required placeholder="Enter your password" />
              <button type="button" aria-label={showPassword ? 'Hide password' : 'Show password'}
                aria-pressed={showPassword} onClick={() => setShowPassword(current => !current)}>
                {showPassword ? 'Hide' : 'Show'}
              </button>
            </div>
          </label>}
          <ErrorNotice error={error} />
          {message && <p className={styles.message} role="status">{message}</p>}
          <button className={styles.submit} disabled={busy}>
            {busy ? 'Please wait…' : mode === 'login' ? 'Sign in' : mode === 'forgot' ? 'Request password reset' : 'Update password'}
            {!busy && <Icon name="arrow" size={17} />}
          </button>
        </form>
        {mode !== 'reset' && <button className={styles.textButton} type="button" disabled={busy}
          onClick={() => { setMode(mode === 'login' ? 'forgot' : 'login'); setPassword(''); setShowPassword(false); setError(null); setMessage(''); }}>
          {mode === 'login' ? 'Forgot your password?' : 'Back to sign in'}
        </button>}
        <div className={styles.formFooter}>
          <button type="button" className={styles.backButton} disabled={busy} onClick={backToSelection}>← Back to Role Selection</button>
          <p>Need access? Contact your workspace administrator.</p>
        </div>
      </section>}
    </main>
    <footer className={styles.footer}><span>ProcurePlan Solar</span><span>Simulated procurement · Punjab, India</span></footer>
  </div>;
}

export default function Login() { return <Suspense fallback={<Loading />}><LoginForm /></Suspense>; }
