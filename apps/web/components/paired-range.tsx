'use client';

import { useEffect, useId, useRef, useState, type CSSProperties } from 'react';

/** One canonical value drives both controls; a manual draft is committed on blur or Enter. */
export function PairedRange({ label, sliderLabel, inputLabel, value, maximum, rangeStep = 1,
  keyboardStep = rangeStep, prefix, suffix, disabled, formatted, formatInput = String,
  parseInput, validateInput, onCommit, onSlide, onDraftChange }: {
  label: string; sliderLabel: string; inputLabel: string; value: number; maximum: number;
  rangeStep?: number | 'any'; keyboardStep?: number | 'any'; prefix?: string; suffix?: string;
  disabled?: boolean; formatted?: string; formatInput?: (value: number) => string;
  parseInput: (value: string) => number | null; validateInput: (value: number) => string | null;
  onCommit: (value: number) => void; onSlide: (value: number) => void; onDraftChange: () => void;
}) {
  const id = useId();
  const field = useRef<HTMLInputElement>(null);
  const [draft, setDraft] = useState<string | null>(null);
  const [error, setError] = useState('');
  const committedText = formatInput(value);

  useEffect(() => {
    setDraft(null); setError('');
    field.current?.setCustomValidity('');
  }, [value]);

  function problemFor(text: string): { amount: number | null; problem: string } {
    const amount = parseInput(text);
    return { amount, problem: amount === null ? 'Enter a valid ' + (suffix === '%' ? 'whole percentage from 0 to 100.' : 'amount with up to two decimal places.')
      : validateInput(amount) || '' };
  }

  function commit() {
    if (draft === null) return;
    const { amount, problem } = problemFor(draft);
    field.current?.setCustomValidity(problem);
    setError(problem);
    if (amount === null || problem) return;
    onCommit(amount); setDraft(null);
  }

  function slide(amount: number) {
    setDraft(null); setError(''); field.current?.setCustomValidity('');
    onSlide(amount);
  }

  return <div className="v2-slider-row paired-range">
    <label htmlFor={id + '-slider'}>{label}</label>
    <input id={id + '-slider'} type="range" min="0" max={Math.max(value, maximum)} step={rangeStep}
      value={value} disabled={disabled} aria-label={sliderLabel}
      aria-valuetext={formatted || committedText + (suffix || '')}
      style={{ '--range-progress': `${maximum > 0 ? Math.min(100, value / maximum * 100) : 0}%` } as CSSProperties}
      onChange={event => slide(Number(event.target.value))}
      onKeyDown={event => {
        if (typeof keyboardStep !== 'number' || !['ArrowLeft', 'ArrowRight', 'ArrowDown', 'ArrowUp', 'PageDown', 'PageUp', 'Home', 'End'].includes(event.key)) return;
        event.preventDefault();
        const factor = ['PageDown', 'PageUp'].includes(event.key) ? 10 : 1;
        const direction = ['ArrowLeft', 'ArrowDown', 'PageDown'].includes(event.key) ? -1 : 1;
        slide(event.key === 'Home' ? 0 : event.key === 'End' ? maximum :
          Math.max(0, Math.min(maximum, value + direction * factor * keyboardStep)));
      }} />
    <div className="paired-range-value">
      <div className="paired-range-input">
        {prefix && <span aria-hidden="true">{prefix}</span>}
        <input ref={field} id={id + '-amount'} type="text" inputMode={suffix === '%' ? 'numeric' : 'decimal'}
          autoComplete="off" required disabled={disabled} aria-label={inputLabel}
          aria-invalid={Boolean(error)} aria-describedby={error ? id + '-error' : undefined}
          value={draft ?? committedText}
          onChange={event => {
            const next = event.target.value; setDraft(next); setError(''); onDraftChange();
            event.currentTarget.setCustomValidity(problemFor(next).problem);
          }}
          onBlur={commit}
          onInvalid={() => setError(problemFor(draft ?? committedText).problem)}
          onKeyDown={event => {
            if (event.key === 'Enter') { event.preventDefault(); commit(); }
            if (event.key === 'Escape') {
              event.preventDefault(); setDraft(null); setError(''); event.currentTarget.setCustomValidity('');
            }
          }} />
        {suffix && <span aria-hidden="true">{suffix}</span>}
      </div>
      {formatted && <output>{formatted}</output>}
      {error && <small id={id + '-error'} className="paired-range-error" role="alert">{error}</small>}
    </div>
  </div>;
}
