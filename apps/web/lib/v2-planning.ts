/** Pure planning-form calculations. The server remains authoritative for saved amounts and weights. */
export const PRIORITY_KEYS = ['cost', 'quality', 'schedule', 'risk'] as const;
export type PriorityKey = typeof PRIORITY_KEYS[number];
export type PriorityWeights = Record<PriorityKey, number>;
export const DEFAULT_PRIORITIES: PriorityWeights = { cost: 40, quality: 30, schedule: 20, risk: 10 };

/** Manual percentage drafts are committed only as whole values in the supported range. */
export function parsePriority(value: string): number | null {
  const text = value.trim();
  if (!/^\d{1,3}$/.test(text)) return null;
  const result = Number(text);
  return result <= 100 ? result : null;
}

const integer = (value: number, max: number) => Number.isFinite(value)
  ? Math.max(0, Math.min(max, Math.round(value))) : 0;

/** Assign integer points by largest remainder; ties use the displayed priority order. */
function apportioned(keys: readonly PriorityKey[], basis: PriorityWeights, total: number): PriorityWeights {
  const sum = keys.reduce((acc, key) => acc + basis[key], 0);
  const shares = keys.map((key, index) => {
    const exact = sum > 0 ? basis[key] * total / sum : total / keys.length;
    return { key, index, whole: Math.floor(exact), fraction: exact - Math.floor(exact) };
  });
  let remaining = total - shares.reduce((acc, share) => acc + share.whole, 0);
  for (const share of [...shares].sort((a, b) => b.fraction - a.fraction || a.index - b.index)) {
    if (remaining-- <= 0) break;
    share.whole += 1;
  }
  return Object.fromEntries(shares.map(share => [share.key, share.whole])) as PriorityWeights;
}

/** Move one slider while redistributing all other weights in proportion to their current values. */
export function redistributePriority(current: PriorityWeights, changed: PriorityKey, requested: number): PriorityWeights {
  const chosen = integer(requested, 100);
  const others = PRIORITY_KEYS.filter(key => key !== changed);
  const basis = others.some(key => current[key] > 0) ? current : DEFAULT_PRIORITIES;
  return { ...apportioned(others, basis, 100 - chosen), [changed]: chosen };
}

export const PROVISION_KEYS = ['works', 'fee', 'contingency'] as const;
export type ProvisionKey = typeof PROVISION_KEYS[number];
export type Provisions = Record<ProvisionKey, number>;
export type FinancialLimits = Record<ProvisionKey, number>;
// Percent of the project ceiling. The API supplies the active policy; these defaults cover initial loading.
export const DEFAULT_FINANCIAL_LIMITS: FinancialLimits = { works: 100, fee: 100, contingency: 100 };
export const ZERO_PROVISIONS: Provisions = { works: 0, fee: 0, contingency: 0 };

/** Accept only complete server policy values; never treat malformed data as a tighter financial rule. */
export function normalizeFinancialLimits(value: unknown): FinancialLimits {
  if (typeof value !== 'object' || value === null) return { ...DEFAULT_FINANCIAL_LIMITS };
  const source = value as Record<string, unknown>;
  const parsed = {} as FinancialLimits;
  for (const key of PROVISION_KEYS) {
    const cap = Number(source[key]);
    if (!Number.isInteger(cap) || cap < 0 || cap > 100) return { ...DEFAULT_FINANCIAL_LIMITS };
    parsed[key] = cap;
  }
  return parsed;
}

/** Parse exact INR paise for range controls; reject values beyond safe slider precision. */
export function parsePaise(value: string): number | null {
  const match = /^(\d+)(?:\.(\d{1,2}))?$/.exec(value.trim());
  if (!match) return null;
  const amount = BigInt(match[1]) * 100n + BigInt((match[2] || '').padEnd(2, '0') || '0');
  return amount <= BigInt(Number.MAX_SAFE_INTEGER) ? Number(amount) : null;
}

export function rupeesFromPaise(paise: number): string {
  if (!Number.isSafeInteger(paise) || paise < 0) return '0.00';
  return String(Math.floor(paise / 100)) + '.' + String(paise % 100).padStart(2, '0');
}

/** Sensible drag increments; exact manual amounts are never passed through this function. */
export function monetarySliderStep(budget: number): number {
  if (budget < 10_000) return 1;
  if (budget < 100_000) return 100;
  if (budget < 10_000_000) return 1_000;
  if (budget < 100_000_000) return 100_000;
  if (budget < 1_000_000_000) return 500_000;
  return 1_000_000;
}

/** Round a drag request to the nearest sensible increment without crossing its active cap. */
export function snapMonetarySlider(requested: number, increment: number, maximum: number): number {
  if (!Number.isFinite(requested) || !Number.isSafeInteger(increment) || increment <= 0 ||
      !Number.isSafeInteger(maximum) || maximum <= 0) return 0;
  if (requested >= maximum) return maximum;
  const snapped = Math.round(Math.max(0, requested) / increment) * increment;
  return Math.min(maximum, snapped);
}

/** Reserve at least one paise for materials, as the API requires. */
export function sliderBudget(value: string): number | null {
  const budget = parsePaise(value);
  return budget !== null && budget > 0 ? budget - 1 : null;
}

export function provisionMaximum(current: Provisions, changed: ProvisionKey, budget: number,
  limits: FinancialLimits = DEFAULT_FINANCIAL_LIMITS, policyBudget = budget): number {
  const others = PROVISION_KEYS.filter(key => key !== changed).reduce((sum, key) => sum + current[key], 0);
  const cap = Number(BigInt(policyBudget) * BigInt(integer(limits[changed], 100)) / 100n);
  return Math.max(0, Math.min(cap, budget - others));
}

export function setProvision(current: Provisions, changed: ProvisionKey, requested: number, budget: number,
  limits: FinancialLimits = DEFAULT_FINANCIAL_LIMITS, policyBudget = budget): Provisions {
  return { ...current, [changed]: integer(requested, provisionMaximum(current, changed, budget, limits, policyBudget)) };
}

/** Validate a saved draft against a policy that may have changed since it was last edited. */
export function overLimitProvisions(current: Provisions, budget: number,
  limits: FinancialLimits): ProvisionKey[] {
  return PROVISION_KEYS.filter(key =>
    BigInt(current[key]) * 100n > BigInt(budget) * BigInt(limits[key]));
}

/** Reduce provisions proportionally if the ceiling falls, retaining an exact paise total. */
export function fitProvisions(current: Provisions, budget: number): Provisions {
  const total = PROVISION_KEYS.reduce((sum, key) => sum + current[key], 0);
  if (total <= budget) return current;
  if (budget <= 0) return { ...ZERO_PROVISIONS };
  const shares = PROVISION_KEYS.map((key, index) => {
    const numerator = BigInt(current[key]) * BigInt(budget);
    return { key, index, whole: Number(numerator / BigInt(total)), remainder: numerator % BigInt(total) };
  });
  let remaining = budget - shares.reduce((sum, share) => sum + share.whole, 0);
  for (const share of [...shares].sort((a, b) => a.remainder === b.remainder
    ? a.index - b.index : a.remainder > b.remainder ? -1 : 1)) {
    if (remaining-- <= 0) break;
    share.whole += 1;
  }
  return Object.fromEntries(shares.map(share => [share.key, share.whole])) as Provisions;
}
