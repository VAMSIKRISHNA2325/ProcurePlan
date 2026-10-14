'use client';
import { useState } from 'react';
import { Entity } from '../lib/api';
import { EvidenceUpload } from './evidence-upload';

export function ProfileEvidence({profileId}:{profileId:string}) {
  const [document,setDocument] = useState<Entity|null>(null);
  return <div className="profile-evidence">
    <h3>Capability & certification evidence</h3>
    <p className="muted small">Upload private evidence, then reference its document ID in the relevant certification record.</p>
    <EvidenceUpload fixedTarget={{resource_kind:'profile',resource_id:profileId,label:'Company profile'}} submitLabel="Upload private evidence" onUploaded={setDocument}/>
    {document && <p className="muted small">Document ID {document.id}</p>}
  </div>;
}
