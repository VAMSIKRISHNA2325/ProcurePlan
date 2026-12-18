'use client';
import { FormEvent, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { Shell } from '../../../components/shell';
import { useAuth } from '../../../components/auth';
import { useRecords } from '../../../components/data';
import { PairedRange } from '../../../components/paired-range';
import { Empty, ErrorNotice, Field, Loading, Section, Table } from '../../../components/ui';
import { command, money } from '../../../lib/api';
import { decimalSub } from '../../../lib/format';
import {
  DEFAULT_PRIORITIES, PRIORITY_KEYS, PROVISION_KEYS, ZERO_PROVISIONS,
  fitProvisions, monetarySliderStep, normalizeFinancialLimits, overLimitProvisions, parsePaise,
  parsePriority, provisionMaximum, redistributePriority, rupeesFromPaise, setProvision,
  sliderBudget, snapMonetarySlider,
  type PriorityWeights, type Provisions,
} from '../../../lib/v2-planning';

type Stage = 0 | 1 | 2 | 3 | 4;
const STAGE_SLUGS = ['details', 'priorities', 'bom', 'contractors', 'confirmation'] as const;
const STAGE_TITLES = ['Project details', 'Customer priorities', 'Generated BOM', 'Contractor recommendations', 'RFQ confirmation'] as const;
const DISTRICTS = [
  'Amritsar', 'Barnala', 'Bathinda', 'Faridkot', 'Fatehgarh Sahib', 'Fazilka',
  'Firozpur', 'Gurdaspur', 'Hoshiarpur', 'Jalandhar', 'Kapurthala', 'Ludhiana',
  'Malerkotla', 'Mansa', 'Moga', 'Pathankot', 'Patiala', 'Rupnagar', 'Sangrur',
  'Sahibzada Ajit Singh Nagar', 'Shaheed Bhagat Singh Nagar', 'Sri Muktsar Sahib',
  'Tarn Taran',
] as const;
const PRIORITY_LABELS = { cost: 'Cost', quality: 'Quality', schedule: 'Schedule', risk: 'Risk' };
const PROVISION_LABELS = { works: 'Works and labour', fee: 'Contractor fee provision', contingency: 'Contingency' };

function setField(form: HTMLFormElement, name: string, value: unknown) {
  const field = form.elements.namedItem(name);
  if (field instanceof HTMLInputElement && field.type === 'checkbox') field.checked = Boolean(value);
  else if (field instanceof HTMLInputElement || field instanceof HTMLSelectElement ||
    field instanceof HTMLTextAreaElement) field.value = String(value ?? '');
}

function CreateProject() {
  const { identity } = useAuth();
  const router = useRouter();
  const categories = useRecords(identity?.active_membership?.role === 'customer' ? '/v2/categories' : null);
  const financialPolicy = useRecords(identity?.active_membership?.role === 'customer' ? '/v2/planning-limits' : null);
  const [choice, setChoice] = useState('');
  const [maxBudget, setMaxBudget] = useState('');
  const [weights, setWeights] = useState<PriorityWeights>({ ...DEFAULT_PRIORITIES });
  const [priorityReset, setPriorityReset] = useState(0);
  const [provisions, setProvisions] = useState<Provisions>({ ...ZERO_PROVISIONS });
  const [stage, setStage] = useState<Stage>(0);
  const [draftId, setDraftId] = useState('');
  const [urlReady, setUrlReady] = useState(false);
  const [hydrated, setHydrated] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [bomDirty, setBomDirty] = useState(false);
  const [selectionDirty, setSelectionDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const hydratedId = useRef('');
  const submitting = useRef(false);
  const formRef = useRef<HTMLFormElement>(null);
  const detail = useRecords(draftId ? '/v2/projects/' + draftId : null);
  const project = detail.rows[0];
  const selected = categories.rows.find(row => row.id === choice) || categories.rows[0];
  const financialLimits = normalizeFinancialLimits(financialPolicy.rows[0]);
  const provisionBudget = sliderBudget(maxBudget);
  const fullBudget = parsePaise(maxBudget);
  const provisionTotal = PROVISION_KEYS.reduce((total, key) => total + provisions[key], 0);
  const dragIncrement = monetarySliderStep(fullBudget ?? 0);
  const policyExcess = fullBudget === null ? [] : overLimitProvisions(provisions, fullBudget, financialLimits);
  const materialAvailable = decimalSub(maxBudget || '0', rupeesFromPaise(provisionTotal));
  const bomEstimate = project?.bom?.data?.estimated_total_inr;
  const remaining = bomEstimate ? decimalSub(materialAvailable, bomEstimate) : materialAvailable;
  const todayInPunjab = new Date(Date.now() + 330 * 60000).toISOString().slice(0, 10);

  useEffect(() => {
    if (draftId || !selected || !formRef.current) return;
    const capacity = formRef.current.elements.namedItem('ac_mw');
    const ratio = formRef.current.elements.namedItem('dc_ac_ratio');
    if (capacity instanceof HTMLInputElement && !capacity.value) capacity.value = selected.min_ac_mw;
    if (ratio instanceof HTMLInputElement && !ratio.value) ratio.value = selected.default_dc_ac_ratio;
  }, [draftId, selected]);

  useEffect(() => {
    const url = new URL(window.location.href);
    const id = url.searchParams.get('draft') || '';
    const requested = STAGE_SLUGS.indexOf(url.searchParams.get('step') as typeof STAGE_SLUGS[number]);
    if (id) {
      setDraftId(id);
      setStage(requested >= 0 ? requested as Stage : 2);
    } else {
      setHydrated(true);
    }
    setUrlReady(true);
  }, []);

  useEffect(() => {
    if (!draftId || !project || categories.loading || !formRef.current || hydratedId.current === draftId) return;
    const form = formRef.current;
    const cfg = project.config || {};
    const opts = cfg.options || {};
    const planning = project.planning || {};
    const category = categories.rows.find(row => row.id === planning.category_id) ||
      categories.rows.find(row => row.id === cfg.category_external_id) ||
      categories.rows.find(row => row.name === project.category);
    const [district, ...siteParts] = String(project.location || '').split(',');
    setChoice(category?.id || '');
    setField(form, 'category_id', category?.id || '');
    setField(form, 'name', project.name);
    setField(form, 'district', district.trim());
    setField(form, 'site', siteParts.join(',').trim());
    setField(form, 'ac_mw', project.ac_mw);
    setField(form, 'dc_ac_ratio', cfg.dc_ac_ratio);
    setField(form, 'site_acres', cfg.site_acres);
    setField(form, 'planned_start_date', project.planned_start_date);
    setField(form, 'target_completion_date', project.target_completion_date);
    setField(form, 'budget_min_inr', project.budget_min_inr);
    setField(form, 'budget_max_inr', project.budget_max_inr);
    setField(form, 'tender_response_days', cfg.tender_response_days);
    setField(form, 'supplier_response_days', cfg.supplier_response_days);
    setField(form, 'acceptance_response_days', planning.acceptance_response_days);
    setField(form, 'max_suppliers', opts.max_suppliers);
    setField(form, 'additional_requirements', opts.additional_requirements ?? project.additional_requirements);
    setField(form, 'include_water_option', opts.include_water);
    setField(form, 'include_rental_option', opts.include_rental);
    setMaxBudget(String(project.budget_max_inr || ''));
    const saved = Object.fromEntries(PRIORITY_KEYS.map(key => [key,
      Number(cfg.weights?.[key] ?? DEFAULT_PRIORITIES[key])])) as PriorityWeights;
    setWeights(PRIORITY_KEYS.every(key => Number.isInteger(saved[key]) && saved[key] >= 0) &&
      PRIORITY_KEYS.reduce((sum, key) => sum + saved[key], 0) === 100 ? saved : { ...DEFAULT_PRIORITIES });
    const savedProvisions = {
      works: parsePaise(String(planning.works_inr ?? project.works_inr ?? '0')) ?? 0,
      fee: parsePaise(String(planning.contractor_fee_inr ?? project.contractor_fee_inr ?? '0')) ?? 0,
      contingency: parsePaise(String(planning.contingency_inr ?? project.contingency_inr ?? '0')) ?? 0,
    };
    setProvisions(fitProvisions(savedProvisions, sliderBudget(String(project.budget_max_inr)) ?? 0));
    hydratedId.current = draftId;
    setHydrated(true);
  }, [draftId, project, categories.loading, categories.rows]);

  useEffect(() => {
    if (!dirty && !bomDirty && !selectionDirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ''; };
    const intercept = (event: MouseEvent) => {
      const anchor = event.target instanceof Element ? event.target.closest('a[href]') : null;
      if (!(anchor instanceof HTMLAnchorElement) || anchor.origin !== window.location.origin ||
        anchor.pathname === window.location.pathname) return;
      if (!window.confirm('You have unsaved project changes. Leave this page?')) {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    };
    window.addEventListener('beforeunload', warn);
    document.addEventListener('click', intercept, true);
    return () => { window.removeEventListener('beforeunload', warn); document.removeEventListener('click', intercept, true); };
  }, [dirty, bomDirty, selectionDirty]);

  function go(next: Stage, id = draftId) {
    setStage(next);
    if (id) window.history.replaceState(null, '', '/marketplace/new?draft=' +
      encodeURIComponent(id) + '&step=' + STAGE_SLUGS[next]);
  }

  function nextDetails() {
    const form = formRef.current;
    if (!form) return;
    // A temporarily invalid manual priority belongs to the next step; do not trap
    // someone on Project Details when they return to correct that input.
    for (const control of form.querySelectorAll<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>(
      '[data-project-details] input, [data-project-details] select, [data-project-details] textarea')) {
      if (!control.reportValidity()) return;
    }
    const data = new FormData(form);
    const start = String(data.get('planned_start_date') || '');
    const finish = String(data.get('target_completion_date') || '');
    const days = (Date.parse(finish + 'T00:00:00Z') - Date.parse(start + 'T00:00:00Z')) / 86400000;
    if (!Number.isInteger(days) || days <= 0 || days > 3650) {
      setError(new Error('Target completion must follow the planned start date by no more than 3650 days.'));
      return;
    }
    if (start < todayInPunjab) {
      setError(new Error('Planned start date must be today or later in Punjab.'));
      return;
    }
    if (Number(data.get('budget_min_inr')) > Number(data.get('budget_max_inr'))) {
      setError(new Error('Minimum budget cannot exceed maximum budget.'));
      return;
    }
    if (sliderBudget(String(data.get('budget_max_inr'))) === null) {
      setError(new Error('Enter a positive budget within the supported slider range.'));
      return;
    }
    if (Number(data.get('supplier_response_days')) >= Number(data.get('tender_response_days'))) {
      setError(new Error('Supplier response days must be shorter than the contractor response window.'));
      return;
    }
    const acceptance = String(data.get('acceptance_response_days') || '');
    if (acceptance && (Number(acceptance) <= Number(data.get('supplier_response_days')) ||
      Number(acceptance) >= Number(data.get('tender_response_days')))) {
      setError(new Error('The contractor acceptance window must fall between the supplier and bid deadlines.'));
      return;
    }
    setError(null);
    go(1);
  }

  async function savePlanning(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!formRef.current || submitting.current) return;
    if (draftId && !dirty && !financialPolicy.loading && !financialPolicy.error &&
        financialPolicy.rows[0] && !policyExcess.length) { go(2); return; }
    const form = new FormData(formRef.current);
    const value = (name: string) => String(form.get(name) || '').trim();
    const days = Math.round((Date.parse(value('target_completion_date') + 'T00:00:00Z') -
      Date.parse(value('planned_start_date') + 'T00:00:00Z')) / 86400000);
    submitting.current = true; setBusy(true); setError(null);
    try {
      if (financialPolicy.loading || financialPolicy.error || !financialPolicy.rows[0])
        throw new Error('Financial limits are unavailable. Refresh the project before saving.');
      if (provisionBudget === null || provisionTotal > provisionBudget) throw new Error('Planning provisions exceed the available budget.');
      if (policyExcess.length) throw new Error('Reduce the ' + policyExcess.map(key => PROVISION_LABELS[key]).join(', ') + ' provision to the current financial limit.');
      if (bomDirty && draftId && !window.confirm('Updating planning inputs will regenerate the BOM and discard unsaved BOM edits. Continue?')) return;
      const payload = {
        name: value('name'), category_id: selected?.id || value('category_id'),
        location: value('district') + ', ' + value('site'), region: 'Punjab',
        ac_mw: value('ac_mw'), dc_ac_ratio: value('dc_ac_ratio'),
        site_acres: value('site_acres') || null, additional_requirements: value('additional_requirements'),
        budget_min_inr: value('budget_min_inr'), budget_max_inr: value('budget_max_inr'),
        planned_start_date: value('planned_start_date'), target_completion_date: value('target_completion_date'),
        target_duration_days: days, tender_response_days: Number(value('tender_response_days')),
        supplier_response_days: Number(value('supplier_response_days')),
        acceptance_response_days: value('acceptance_response_days') ? Number(value('acceptance_response_days')) : null,
        cost_weight_pct: weights.cost, quality_weight_pct: weights.quality,
        schedule_weight_pct: weights.schedule, risk_weight_pct: weights.risk,
        include_water_option: form.get('include_water_option') === 'on',
        include_rental_option: form.get('include_rental_option') === 'on',
        max_suppliers: value('max_suppliers') ? Number(value('max_suppliers')) : null,
        works_inr: rupeesFromPaise(provisions.works), contractor_fee_inr: rupeesFromPaise(provisions.fee),
        contingency_inr: rupeesFromPaise(provisions.contingency),
      };
      if (draftId) {
        if (!project || project.status !== 'DRAFT') throw new Error('Only a draft project can be revised.');
        await command('/v2/projects/' + draftId + '/planning', payload, project.revision, 'PATCH');
        await detail.refresh();
        setBomDirty(false);
        setDirty(false);
        go(2);
      } else {
        const created = await command<{ project_id: string }>('/v2/projects', payload);
        hydratedId.current = created.project_id;
        setDraftId(created.project_id);
        setHydrated(true);
        setDirty(false);
        go(2, created.project_id);
      }
    } catch (problem) { setError(problem); } finally { submitting.current = false; setBusy(false); }
  }

  if (identity?.active_membership?.role !== 'customer') return <div className="page-heading"><h1>Customer workspace required</h1></div>;
  return <>
    <div className="page-heading"><div><span className="eyebrow">Customer · simulated project · step {stage + 1} of 5</span>
      <h1>{STAGE_TITLES[stage]}</h1><p>Plan a Punjab solar project, review its estimated equipment and invite eligible contractors.</p></div>
      <Link className="button secondary v2-back-link" href="/marketplace"><span aria-hidden="true">←</span> Back to My Projects</Link></div>
    <nav className="v2-stepper" aria-label="Project creation progress">
      {STAGE_TITLES.map((title, index) => <span key={title} className={index === stage ? 'current' : index < stage ? 'complete' : ''} aria-current={index === stage ? 'step' : undefined}>{index + 1}. {title}</span>)}
    </nav>
    <ErrorNotice error={categories.error || financialPolicy.error || detail.error || error} />
    {(!urlReady || !hydrated || categories.loading || financialPolicy.loading) && <Loading />}
    <form ref={formRef} onSubmit={savePlanning} onChange={() => setDirty(true)} className="v2-form"
      hidden={!urlReady || !hydrated || financialPolicy.loading || stage > 1}>
      <section className="panel v2-content v2-stage" data-project-details hidden={stage !== 0}>
        <h2>Project brief</h2><div className="v2-grid">
          <Field label="Project name"><input name="name" required minLength={3} maxLength={200} /></Field>
          <Field label="Category"><select name="category_id" value={selected?.id || ''} required onChange={event => {
            setChoice(event.target.value);
            const category = categories.rows.find(row => row.id === event.target.value);
            if (formRef.current && category) {
              setField(formRef.current, 'ac_mw', category.min_ac_mw);
              setField(formRef.current, 'dc_ac_ratio', category.default_dc_ac_ratio);
            }
          }}>{categories.rows.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}</select></Field>
          <Field label="State"><input value="Punjab" readOnly aria-label="State" /></Field>
          <Field label="Punjab district"><select name="district" required defaultValue=""><option value="" disabled>Choose district</option>{DISTRICTS.map(name => <option key={name} value={name}>{name}</option>)}</select></Field>
          <Field label="Site address" hint="Address or village within the selected Punjab district"><input name="site" required minLength={3} maxLength={250} placeholder="Village, road or site landmark" /></Field>
          <Field label="AC capacity (MW)" hint={selected ? selected.min_ac_mw + '–' + selected.max_ac_mw + ' MW for this category' : undefined}><input name="ac_mw" type="number" step="0.001" min={selected?.min_ac_mw || '0.001'} max={selected?.max_ac_mw} defaultValue={selected?.min_ac_mw} required /></Field>
          <Field label="DC/AC ratio"><input name="dc_ac_ratio" type="number" step="0.01" min="0.01" max="2" defaultValue={selected?.default_dc_ac_ratio || '1.2'} required /></Field>
          <Field label="Available land (acres, optional)" hint={selected ? 'Leave blank to use ' + selected.planning_acres_per_mw_ac + ' acres per MW.' : undefined}><input name="site_acres" type="number" step="0.0001" min="0.0001" /></Field>
          <div className="field"><span>Mounting</span><strong>{selected?.mount_type || 'Defined by project category'}</strong></div>
          <Field label="Planned start date"><input name="planned_start_date" type="date" min={todayInPunjab} required /></Field>
          <Field label="Target completion date" hint={selected ? 'Typical planning window: ' + selected.typical_min_days + ' days' : undefined}><input name="target_completion_date" type="date" required /></Field>
          <Field label="Minimum project budget (INR)"><input name="budget_min_inr" type="number" step="0.01" min="0" defaultValue="0" required /></Field>
          <Field label="Maximum project budget (INR)"><input name="budget_max_inr" type="number" step="0.01" min="1" value={maxBudget} onChange={event => {
            setMaxBudget(event.target.value);
            const budget = sliderBudget(event.target.value);
            if (budget !== null) setProvisions(current => fitProvisions(current, budget));
          }} required /></Field>
          <Field label="Contractor response window (days)"><input name="tender_response_days" type="number" min="2" max="90" defaultValue="7" required /></Field>
          <Field label="Supplier response window (days)"><input name="supplier_response_days" type="number" min="1" max="89" defaultValue="3" required /></Field>
          <Field label="Contractor acceptance window (days, optional)" hint="After supplier replies and before the final bid deadline; leave blank for the default midpoint."><input name="acceptance_response_days" type="number" min="2" max="89" /></Field>
          <Field label="Maximum suppliers in final allocation (optional)"><input name="max_suppliers" type="number" min="1" max="48" placeholder="No limit" /></Field>
        </div><div className="v2-actions"><button type="button" className="button primary" onClick={nextDetails}>Next: Customer priorities</button></div>
      </section>
      <section className="panel v2-content v2-stage" hidden={stage !== 1}>
        <h2>Customer priorities and planning provisions</h2>
        <p className="muted">Your priorities guide contractor and supplier evaluation. Planning provisions reserve part of your ceiling; actual fees and works come from bids.</p>
        <div className="v2-slider-list">
          {PRIORITY_KEYS.map(key => <PairedRange key={key + ':' + priorityReset} label={PRIORITY_LABELS[key]}
            sliderLabel={PRIORITY_LABELS[key] + ' priority'} inputLabel={PRIORITY_LABELS[key] + ' priority percentage'}
            value={weights[key]} maximum={100} suffix="%" disabled={stage !== 1}
            parseInput={parsePriority} validateInput={() => null}
            onCommit={amount => { setWeights(current => redistributePriority(current, key, amount)); setDirty(true); }}
            onSlide={amount => { setWeights(current => redistributePriority(current, key, amount)); setDirty(true); }}
            onDraftChange={() => setDirty(true)} />)}
        </div>
        <div className="v2-slider-footer"><strong>Total priority: {PRIORITY_KEYS.reduce((sum, key) => sum + weights[key], 0)}%</strong>
          <button type="button" className="button secondary" onClick={() => { setWeights({ ...DEFAULT_PRIORITIES }); setPriorityReset(current => current + 1); setDirty(true); }}>Reset to Default</button></div>
        <h3>Cost provisions</h3><p className="muted">Drag in {money(rupeesFromPaise(dragIncrement))} steps or enter an exact amount. Keep a positive material allowance.</p>
        {policyExcess.length > 0 && <p className="notice">This saved draft exceeds the current limit for {policyExcess.map(key => PROVISION_LABELS[key]).join(', ')}. Adjust these provisions before saving.</p>}
        <div className="v2-slider-list">
          {PROVISION_KEYS.map(key => {
            const maximum = provisionBudget === null ? 0 : provisionMaximum(provisions, key, provisionBudget, financialLimits, fullBudget ?? provisionBudget);
            const update = (amount: number, dragging: boolean) => {
              if (provisionBudget === null) return;
              setProvisions(current => {
                const cap = provisionMaximum(current, key, provisionBudget, financialLimits, fullBudget ?? provisionBudget);
                return setProvision(current, key, dragging ? snapMonetarySlider(amount, dragIncrement, cap) : amount,
                  provisionBudget, financialLimits, fullBudget ?? provisionBudget);
              });
              setDirty(true);
            };
            return <PairedRange key={key} label={PROVISION_LABELS[key]} sliderLabel={PROVISION_LABELS[key]}
              inputLabel={PROVISION_LABELS[key] + ' amount (INR)'} value={provisions[key]} maximum={maximum}
              prefix="₹" rangeStep="any" keyboardStep={dragIncrement} formatInput={rupeesFromPaise}
              formatted={money(rupeesFromPaise(provisions[key]))}
              disabled={stage !== 1 || provisionBudget === null || provisionBudget === 0 || financialPolicy.loading || Boolean(financialPolicy.error)}
              parseInput={parsePaise} validateInput={amount => amount > maximum
                ? 'Enter an amount up to ' + money(rupeesFromPaise(maximum)) + ' within the budget and provision limit.' : null}
              onCommit={amount => update(amount, false)} onSlide={amount => update(amount, true)}
              onDraftChange={() => setDirty(true)} />;
          })}
        </div>
        <div className="v2-budget-breakdown" aria-live="polite">
          <div><span>Total project budget</span><strong>{money(maxBudget)}</strong></div>
          <div><span>Material budget available</span><strong>{money(materialAvailable)}</strong></div>
          <div><span>Works and labour provision</span><strong>{money(rupeesFromPaise(provisions.works))}</strong></div>
          <div><span>Contractor fee provision</span><strong>{money(rupeesFromPaise(provisions.fee))}</strong></div>
          <div><span>Contingency</span><strong>{money(rupeesFromPaise(provisions.contingency))}</strong></div>
          {bomEstimate && <div><span>Estimated planning BOM</span><strong>{money(bomEstimate)}</strong></div>}
          <div className="total"><span>Remaining unallocated budget</span><strong>{money(remaining)}</strong></div>
        </div>
        <Field label="Additional project requirements"><textarea name="additional_requirements" rows={3} maxLength={3000} placeholder="Site access, installation preferences, or other project needs" /></Field>
        <div className="v2-options"><label className="v2-check"><input type="checkbox" name="include_water_option" /> Include water system</label>
          <label className="v2-check"><input type="checkbox" name="include_rental_option" /> Include equipment rental</label></div>
        <div className="v2-actions"><button type="button" className="button secondary v2-back-link" onClick={() => go(0)}><span aria-hidden="true">←</span> Back to Project Details</button>
          <button className="button primary" disabled={busy || !selected}>{busy ? 'Saving…' : draftId && dirty ? 'Update planning BOM' : draftId ? 'Next: Generated BOM' : 'Generate planning BOM'}</button></div>
      </section>
    </form>
    {draftId && <div hidden={stage < 2}><FinalizeProject id={draftId} detail={detail} stage={stage} onStage={go}
      onBomDirty={setBomDirty} bomDirty={bomDirty} onSelectionDirty={setSelectionDirty} /></div>}
  </>;
}

function FinalizeProject({ id, detail, stage, onStage, onBomDirty, bomDirty, onSelectionDirty }: {
  id: string; detail: ReturnType<typeof useRecords>; stage: Stage; onStage: (stage: Stage) => void;
  onBomDirty: (dirty: boolean) => void; bomDirty: boolean; onSelectionDirty: (dirty: boolean) => void;
}) {
  const router = useRouter();
  const project = detail.rows[0];
  const catalog = useRecords('/v2/equipment');
  const shortlist = useRecords(project?.status === 'DRAFT' ? '/v2/projects/' + id + '/shortlist' : null, project?.revision);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [reason, setReason] = useState('');
  const initializedShortlist = useRef('');
  const sending = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const lines = project?.bom?.data?.lines || [];
  const ranked = shortlist.rows[0]?.top_five || [];
  const excluded: { reasons?: string[] }[] = shortlist.rows[0]?.excluded || [];
  const reasonCounts = excluded.flatMap(row => row.reasons || []).reduce((counts: Record<string, number>, item) => {
    counts[item] = (counts[item] || 0) + 1;
    return counts;
  }, {});
  const commonExclusion = Object.entries(reasonCounts).sort((a, b) => b[1] - a[1])[0];
  const diagnostics = shortlist.rows[0]?.diagnostics;
  useEffect(() => {
    if (!project || shortlist.loading || initializedShortlist.current === String(project.revision)) return;
    setSelectedIds(ranked.map((row: Record<string, string>) => row.org_id));
    initializedShortlist.current = String(project.revision);
    onSelectionDirty(false);
  }, [project, shortlist.loading, ranked]);

  async function saveBom(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!project) return;
    const f = new FormData(event.currentTarget); setBusy(true); setError(null);
    try {
      const replacements = lines.map((line: Record<string, string>) => ({
        line, item_id: String(f.get('replace:' + line.id) || ''),
      })).filter((row: { item_id: string }) => row.item_id);
      const remove_ids = [...new Set([...f.getAll('remove').map(String),
        ...replacements.map((row: { line: Record<string, string> }) => row.line.id)])];
      const add_item = String(f.get('add_item') || '');
      await command('/v2/projects/' + id + '/bom', {
        reason: 'Customer reviewed planning BOM',
        lines: lines.map((line: Record<string, string>) => ({
          id: line.id, quantity: String(f.get('quantity:' + line.id)),
          required_by: String(f.get('date:' + line.id)),
        })).filter((line: Record<string, string>) => !remove_ids.includes(line.id)),
        add_lines: [
          ...replacements.map((row: { line: Record<string, string>; item_id: string }) => ({
            item_id: row.item_id, quantity: String(f.get('quantity:' + row.line.id)),
            required_by: String(f.get('date:' + row.line.id)),
          })),
          ...(add_item ? [{ item_id: add_item, quantity: String(f.get('add_quantity') || '1'),
            required_by: String(f.get('add_date') || project.target_completion_date) }] : []),
        ], remove_ids,
      }, project.revision, 'PATCH');
      await detail.refresh(); await shortlist.refresh(); onBomDirty(false);
    } catch (problem) { setError(problem); } finally { setBusy(false); }
  }

  async function send() {
    if (!project || sending.current || !selectedIds.length) return;
    sending.current = true;
    setBusy(true); setError(null);
    try {
      await command('/v2/projects/' + id + '/tender', { org_ids: selectedIds, reason }, project.revision);
      onSelectionDirty(false);
      router.push('/marketplace');
    } catch (problem) { setError(problem); setBusy(false); sending.current = false; }
  }

  if (detail.loading) return <Loading />;
  if (detail.error) return <ErrorNotice error={detail.error} />;
  if (!project) return <Empty title="Project unavailable" />;
  if (project.status !== 'DRAFT') return <div className="panel v2-content"><p>This project has already moved beyond draft planning.</p>
    <Link href={'/marketplace/projects/' + id} className="button secondary">View Project</Link></div>;
  return <>
    <ErrorNotice error={error || shortlist.error} />
    <div className="v2-summary"><div><span>Category</span><strong>{project.category}</strong></div>
      <div><span>Capacity</span><strong>{project.ac_mw} MW AC</strong></div>
      <div><span>Equipment lines</span><strong>{lines.length}</strong></div></div>
    <div className="v2-stage" hidden={stage !== 2}>
      <Section title="Planning bill of materials" eyebrow="Step 3 · review estimated quantities"><div className="v2-content">
        <p className="muted">These are planning estimates. Review quantities, dates and catalog specifications before inviting contractors.</p>
        <form key={project.bom?.id} onSubmit={saveBom} onChange={() => onBomDirty(true)} className="v2-form">
          <div className="table-scroll bom-table"><table><thead><tr><th>Equipment</th><th>Specification</th><th>Quantity</th><th>Required by</th><th>Remove</th></tr></thead>
            <tbody>{lines.map((line: Record<string, string>) => {
              const variants = catalog.rows.filter((item: Record<string, string>) => item.group_name === line.group_name &&
                !lines.some((current: Record<string, string>) => current.item_id === item.item_id));
              return <tr key={line.id}><td><strong>{line.item_name}</strong><small>{line.group_name}</small></td>
                <td>{line.specification}{variants.length > 0 && <select name={'replace:' + line.id} defaultValue="" aria-label={'Change ' + line.item_name + ' specification'}>
                  <option value="">Keep specification</option>{variants.map((item: Record<string, string>) => <option key={item.item_id} value={item.item_id}>{item.item_name} · {item.specification}</option>)}</select>}</td>
                <td><input aria-label={line.item_name + ' quantity'} name={'quantity:' + line.id} type="number" step="0.0001" min="0.0001" defaultValue={line.quantity} required /> {line.unit}</td>
                <td><input aria-label={line.item_name + ' required by'} name={'date:' + line.id} type="date" defaultValue={line.required_by} required /></td>
                <td><input type="checkbox" name="remove" value={line.id} aria-label={'Remove ' + line.item_name} /></td></tr>;
            })}</tbody></table></div>
          <div className="v2-grid"><Field label="Add catalog item"><select name="add_item" defaultValue=""><option value="">No new item</option>
            {catalog.rows.filter((item: Record<string, string>) => !lines.some((line: Record<string, string>) => line.item_id === item.item_id))
              .map((item: Record<string, string>) => <option key={item.item_id} value={item.item_id}>{item.item_name} · {item.unit}</option>)}</select></Field>
            <Field label="New item quantity"><input name="add_quantity" type="number" step="0.0001" min="0.0001" defaultValue="1" /></Field>
            <Field label="New item required by"><input name="add_date" type="date" defaultValue={project.target_completion_date} /></Field></div>
          <button className="button secondary" disabled={busy}>{busy ? 'Saving…' : 'Save BOM review'}</button>
        </form>
        {bomDirty && <p className="v2-unsaved" role="status">Save your BOM edits before proceeding to contractor recommendations.</p>}
        <div className="v2-actions"><button type="button" className="button secondary v2-back-link" onClick={() => onStage(1)}><span aria-hidden="true">←</span> Back to Customer Priorities</button>
          <button type="button" className="button primary" disabled={bomDirty} onClick={() => onStage(3)}>Next: Contractor recommendations</button></div>
      </div></Section>
    </div>
    <div className="v2-stage" hidden={stage !== 3}>
      <Section title="Recommended Contractors" eyebrow="Step 4 · project matches"><div className="v2-content">
        <p className="muted">These contractors meet the project requirements. Review the matches before sending invitations.</p>
        {shortlist.loading ? <Loading /> : ranked.length === 0 ? <Empty title="No eligible contractors">
          {excluded.length === 0 ? 'No verified contractor capability is available for this project category in Punjab. ' : ''}
          {commonExclusion ? commonExclusion[1] + ' contractors: ' + commonExclusion[0] + '. ' : ''}
          {diagnostics?.fastest_schedule_only_duration_days ? 'The fastest otherwise eligible contractor needs ' +
            diagnostics.fastest_schedule_only_duration_days + ' days. ' : ''}
          Review project capacity and target dates in Project Details.
        </Empty> : <>{ranked.length < 5 && <p className="muted">{ranked.length} eligible contractor{ranked.length === 1 ? '' : 's'} available for these project constraints.</p>}
          <Table rows={ranked} keyName="org_id" columns={[
          { title: 'Invite', render: row => <input type="checkbox" checked={selectedIds.includes(row.org_id)}
            onChange={event => { setSelectedIds(current => event.target.checked ? [...current, row.org_id] : current.filter(id => id !== row.org_id)); onSelectionDirty(true); }}
            aria-label={'Invite ' + row.name} /> },
          { title: 'Contractor', render: row => row.name },
          { title: 'Available capacity', render: row => row.available_capacity_mw + ' MW' },
          { title: 'Similar projects', render: row => row.similar_project_count },
          { title: 'Match score', render: row => Number(row.score).toFixed(3) },
        ]} /></>}
        <Field label="Reason if inviting fewer than the available top five"><input value={reason} onChange={event => { setReason(event.target.value); onSelectionDirty(true); }}
          placeholder="Optional when inviting all five" /></Field>
        <div className="v2-actions"><button type="button" className="button secondary v2-back-link" onClick={() => onStage(2)}><span aria-hidden="true">←</span> Back to BOM</button>
          <button type="button" className="button primary" disabled={!selectedIds.length || selectedIds.length < ranked.length && reason.trim().length < 5}
            onClick={() => onStage(4)}>Next: RFQ confirmation</button></div>
      </div></Section>
    </div>
    <div className="v2-stage" hidden={stage !== 4}>
      <Section title="Confirm contractor RFQ" eyebrow="Step 5 · review before sending"><div className="v2-content">
        <p>You are about to invite {selectedIds.length} contractor{selectedIds.length === 1 ? '' : 's'} to review the saved project and BOM.</p>
        <ul className="v2-confirm-list">{ranked.filter((row: Record<string, string>) => selectedIds.includes(row.org_id))
          .map((row: Record<string, string>) => <li key={row.org_id}>{row.name}</li>)}</ul>
        <p className="muted">This simulated academic RFQ does not make a purchase commitment. The contractor response window is {project.config?.tender_response_days} days.</p>
        <div className="v2-actions"><button type="button" className="button secondary v2-back-link" onClick={() => onStage(3)}><span aria-hidden="true">←</span> Back to Contractor Recommendations</button>
          <button type="button" className="button primary" disabled={busy || !selectedIds.length} onClick={send}>{busy ? 'Sending…' : 'Send RFQ to Selected Contractors'}</button></div>
      </div></Section>
    </div>
  </>;
}

export default function NewV2Page() { return <Shell><CreateProject /></Shell>; }
