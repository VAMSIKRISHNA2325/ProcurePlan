'use client';

import { useState } from 'react';
import { ApiError } from '../lib/api';
import { parseApiError } from '../lib/errors';
import { useRecords } from './data';
import { ErrorNotice, Icon, Loading, Status } from './ui';
import { instant } from '../lib/api';

/** Downloads only the API's saved, authorized snapshot; never serializes frontend form data. */
export function DownloadAction({ path, children, disabled = false, onDownloaded }: {
  path: string; children: React.ReactNode; disabled?: boolean; onDownloaded?: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  async function download() {
    if (busy || disabled) return;
    setBusy(true); setError(null);
    try {
      const response = await fetch('/api/v1' + path, { credentials: 'same-origin', cache: 'no-store' });
      if (!response.ok) {
        const parsed = parseApiError(response.status, await response.json().catch(() => null),
          response.headers.get('X-Request-ID'));
        throw new ApiError(response.status, parsed.message, parsed.requestId || undefined, parsed);
      }
      if (!response.headers.get('Content-Type')?.startsWith('application/pdf'))
        throw new Error('The document could not be downloaded. Please sign in and try again.');
      const blob = await response.blob();
      const filename = /filename="([^"]+)"/.exec(response.headers.get('Content-Disposition') || '')?.[1] || 'ProcurePlan_Report.pdf';
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url; anchor.download = filename; anchor.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      onDownloaded?.();
    } catch (problem) { setError(problem); }
    finally { setBusy(false); }
  }
  return <div className="document-download"><button type="button" className="button secondary"
    disabled={disabled || busy} onClick={() => void download()}><Icon name="download" size={17} />
    {busy ? 'Preparing PDF…' : children}</button><ErrorNotice error={error} /></div>;
}

export function PrivateDocumentHistory({ invitationId }: { invitationId: string }) {
  const [open, setOpen] = useState(false);
  const history = useRecords(open ? `/v2/invitations/${invitationId}/exports` : null);
  return <details className="private-documents" id="documents" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Saved PDF documents</summary>
    <p className="muted">Archived documents retain the saved bytes and generation status. Review the current proposal and quotation validity before using an older report.</p>
    <ErrorNotice error={history.error} />
    {history.loading ? <Loading /> : !history.rows.length ? <p className="muted">Your downloaded PDFs will appear here.</p> :
      <ul className="v2-messages">{history.rows.map(row => <li key={row.id}><strong>{row.family === 'bom' ? 'Proposal BOM' : 'Supplier confirmation'} · revision {row.proposal_version}</strong>
        <p><Status value={row.current ? row.status : 'Superseded archival snapshot'} /> <small>{instant(row.generated_at)}</small></p>
        <DownloadAction path={`/v2/invitations/${invitationId}/exports/${row.id}.pdf`}>Download saved PDF</DownloadAction>
      </li>)}</ul>}
    <button type="button" className="button text" onClick={() => void history.refresh()}>Refresh documents</button>
  </details>;
}
