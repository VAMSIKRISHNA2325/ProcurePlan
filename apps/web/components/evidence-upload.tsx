'use client';
import Link from 'next/link';
import { FormEvent, useId, useState } from 'react';
import { api, ApiError, Entity } from '../lib/api';
import { useAuth } from './auth';
import { useRecords } from './data';
import { ErrorNotice, Field } from './ui';

type Target = { resource_kind: string; resource_id: string; label: string };
type Policy = { max_upload_bytes: number; allowed_types: { extension: string; mime: string }[] };

function fileError(file: File | null, policy: Policy | null): Error | null {
  if (!file || !policy) return null;
  const limit = policy.max_upload_bytes / (1024 * 1024);
  if (file.size > policy.max_upload_bytes) return new ApiError(413, `Maximum file size: ${limit} MB. Choose a smaller file; this file is ${(file.size / (1024 * 1024)).toFixed(1)} MB.`);
  if (!file.size) return new Error('This file is empty. Choose a PDF, PNG or JPEG file.');
  if (!policy.allowed_types.some(type => file.name.toLowerCase().endsWith(type.extension) && (!file.type || file.type === type.mime))) return new Error('Choose a PDF, PNG or JPEG file.');
  return null;
}

export function EvidenceUpload({ projectId, revision, fixedTarget, fileLabel = 'Evidence file', submitLabel = 'Upload evidence', onUploaded }: {
  projectId?: string; revision?: number; fixedTarget?: Target;
  fileLabel?: string; submitLabel?: string; onUploaded?: (document: Entity) => void;
}) {
  const { identity } = useAuth();
  const hintId = useId();
  const scope = `${identity?.active_membership?.id}|${projectId || ''}|${fixedTarget?.resource_kind || ''}|${fixedTarget?.resource_id || ''}`;
  const rules = useRecords('/documents/policy', identity?.active_membership?.id);
  const records = useRecords(!fixedTarget && projectId ? `/projects/${projectId}/document-targets` : null, `${scope}|${revision || ''}`);
  const policy = rules.meta as Policy | null;
  const targets: Target[] = fixedTarget ? [fixedTarget] : records.meta?.targets || [];
  const [selection, setSelection] = useState({ scope: '', id: '' });
  const [chosen, setChosen] = useState<{ scope: string; file: File | null }>({ scope: '', file: null });
  const [outcome, setOutcome] = useState<{ scope: string; error: unknown; document: Entity | null }>({ scope: '', error: null, document: null });
  const [busyScope, setBusyScope] = useState<string | null>(null);
  const target = targets.find(t => selection.scope === scope && `${t.resource_kind}:${t.resource_id}` === selection.id) || targets[0];
  const file = chosen.scope === scope ? chosen.file : null;
  const invalid = fileError(file, policy);
  const busy = busyScope === scope;
  const saved = outcome.scope === scope ? outcome.document : null;
  const error = rules.error || records.error || invalid || (outcome.scope === scope ? outcome.error : null);

  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file || !target || !policy || invalid || busy) return;
    const form = event.currentTarget;
    setBusyScope(scope); setOutcome({ scope, error: null, document: null });
    try {
      const body = new FormData();
      body.set('file', file); body.set('resource_kind', target.resource_kind); body.set('resource_id', target.resource_id);
      if (projectId) body.set('project_id', projectId);
      const result = await api('/documents', { method: 'POST', body });
      const document = result.document || result;
      setOutcome({ scope, error: null, document }); setChosen({ scope, file: null });
      form.reset(); onUploaded?.(document);
    } catch (error) { setOutcome({ scope, error, document: null }); }
    finally { setBusyScope(null); }
  }

  return <div className="evidence-upload">
    <ErrorNotice error={error} />
    {rules.loading || records.loading ? <p className="muted panel-pad" role="status">Loading attachment options…</p> : !policy || rules.error || records.error ? null : !targets.length ?
      <div className="panel-pad"><p className="muted">{records.meta?.message || 'No records are available for attachments yet.'}</p><Link className="text-link" href="/profile">Open company profile</Link></div> :
      <form key={scope} onSubmit={upload}>
        <div className="evidence-form">
          {!fixedTarget && (targets.length > 1 ? <Field label="Attach to"><select value={`${target.resource_kind}:${target.resource_id}`} disabled={busy} onChange={e => setSelection({ scope, id: e.target.value })}>{targets.map(t => <option key={`${t.resource_kind}:${t.resource_id}`} value={`${t.resource_kind}:${t.resource_id}`}>{t.label}</option>)}</select></Field> : <div className="evidence-target"><span>Attach to</span><strong>{target.label}</strong></div>)}
          <Field label={fileLabel} hintId={hintId} hint={`PDF, PNG or JPEG. Maximum file size: ${policy.max_upload_bytes / (1024 * 1024)} MB.`}>
            <input type="file" aria-label={fileLabel} aria-describedby={hintId} accept={policy.allowed_types.map(type => type.extension).join(',')} required disabled={busy} onChange={e => { setChosen({ scope, file: e.target.files?.[0] || null }); setOutcome({ scope, error: null, document: null }); }} />
          </Field>
          <button className="button secondary" disabled={!file || Boolean(invalid) || busy}>{busy ? 'Uploading…' : submitLabel}</button>
        </div>
      </form>}
    {saved && <div className="notice success" role="status"><strong>Evidence saved</strong><a className="text-link" href={`/api/v1/documents/${saved.id}/download`}>Download {saved.filename}</a></div>}
  </div>;
}
