'use client';

import { Icon } from './ui';

/** The caller supplies persisted workflow completion; visiting a step never completes it. */
export function WorkflowStepper({ steps, current, completed, availableThrough, busy, onChange }: {
  steps: string[]; current: number; completed: number[]; availableThrough: number;
  busy?: boolean; onChange: (step: number) => void;
}) {
  return <nav className="workflow-stepper" aria-label="Contractor invitation stages">{steps.map((name, index) => {
    const number = index + 1;
    const done = completed.includes(number);
    const locked = number > availableThrough;
    const state = current === number ? 'is-current' : locked ? 'is-locked' : done ? 'is-complete' : 'is-available';
    return <button type="button" key={name} className={`workflow-step ${state}`} data-step-number={number}
      aria-label={`${number}. ${name}`} aria-current={current === number ? 'step' : undefined}
      disabled={busy || locked} onClick={() => onChange(number)}>
      <span className="step-index" aria-hidden="true">{done && current !== number ? <Icon name="check" size={14} /> : number}</span>
      <span className="step-label">{name}</span>
    </button>;
  })}</nav>;
}

export function CoverageMeter({ covered, total, pending, declined, missing }: {
  covered: number; total: number; pending?: number; declined?: number; missing?: number;
}) {
  const safeTotal = Math.max(0, total);
  const safeCovered = Math.min(safeTotal, Math.max(0, covered));
  return <div className={`coverage-meter ${safeTotal > 0 && safeCovered === safeTotal ? 'is-complete' : ''}`}>
    <div className="coverage-heading"><strong>{safeCovered} of {safeTotal} equipment lines confirmed</strong>
      <span>{safeTotal ? Math.floor(safeCovered / safeTotal * 100) : 0}%</span></div>
    <progress className="coverage-track" max={safeTotal || 1} value={safeCovered}
      aria-label="Confirmed equipment coverage" />
    {(pending !== undefined || declined !== undefined || missing !== undefined) && <div className="coverage-stats">
      <span>{safeCovered} covered lines</span>{pending !== undefined && <span>{pending} pending responses</span>}
      {missing !== undefined && <span>{missing} missing lines</span>}
      {declined !== undefined && <span>{declined} declined responses</span>}
    </div>}
  </div>;
}
