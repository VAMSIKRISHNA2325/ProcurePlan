// Central display formatting (NFR-13) and exact decimal arithmetic. Pure functions only: no imports, no browser
// or React dependencies, so they run under `node --test` as well as in the application.
//
// The client never decides money. The arithmetic below is a display aid for live totals that reproduces the
// server's rules exactly, so a form shows the same number the server will accept or reject.

const DASH = '—';

// ---------------------------------------------------------------------------------------------------------
// Existing formatters (moved from lib/api.ts, behavior unchanged)
// ---------------------------------------------------------------------------------------------------------

/** Indian digit grouping of a string of digits: the last three, then pairs (50,00,00,000). */
function groupIndian(whole: string): string {
  const head = whole.length > 3 ? whole.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ',') + ',' : '';
  return head + whole.slice(-3);
}

/**
 * Rupee amount with Indian grouping and no trailing zeros. A third decimal is cut off, not rounded, so round
 * computed values with decimalRound(value, 2) first; backend money always has two decimals.
 */
export function money(value: unknown): string {
  if (value === null || value === undefined || value === '') return DASH;
  const match = String(value).match(/^(-?)(\d+)(?:\.(\d+))?$/);
  if (!match) return DASH;
  const fraction = (match[3] || '').slice(0, 2).replace(/0+$/, '');
  return `${match[1]}₹${groupIndian(match[2])}${fraction ? '.' + fraction : ''}`;
}

export function label(value: unknown): string {
  return String(value ?? DASH).replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
}

export function date(value: unknown): string {
  if (!value) return DASH;
  const d = new Date(String(value));
  return Number.isNaN(d.getTime())
    ? String(value)
    : d.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric', timeZone: 'Asia/Kolkata' });
}

export function instant(value: unknown): string {
  if (!value) return DASH;
  const d = new Date(String(value));
  return Number.isNaN(d.getTime())
    ? String(value)
    : d.toLocaleString('en-IN', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kolkata' }) + ' IST';
}

// ---------------------------------------------------------------------------------------------------------
// Exact decimal arithmetic (no floating point)
//
// A decimal is a BigInt count of units and a scale: value = units / 10^scale. Every function takes a decimal
// string or a finite number and NEVER throws on bad input. Anything that is not a decimal returns null, and
// null propagates through chains, so a total can be recomputed on every keystroke ("", "12.", "abc" -> null).
//
// Accepted text: optional + or -, digits with an optional single point, surrounding spaces ignored. "12." and
// ".5" are valid; "", ".", "1e3", "1,000", "NaN" and anything over 100 characters are not. A number is read as
// its shortest round-trip text (0.1 is 0.1, not 0.1000000000000000055), the same as Python's
// Decimal(str(x)) that the backend uses. Pass money as strings: a float that already lost digits stays lossy.
//
// Results are plain strings without grouping: trailing zeros trimmed (1.50 -> 1.5) unless a number of places
// is requested. Zero never carries a sign.
// ---------------------------------------------------------------------------------------------------------

/** value = units / 10^scale, scale >= 0. Holds a bigint, so keep strings (not this) in React state or JSON. */
export interface ScaledDecimal {
  readonly units: bigint;
  readonly scale: number;
}

const MAX_INPUT_LENGTH = 100;
const MAX_PLACES = 40;
const PLAIN_DECIMAL = /^([+-]?)(\d*)(?:\.(\d*))?$/;
const EXPONENT_NUMBER = /^(-?)(\d+)(?:\.(\d+))?e([+-]\d+)$/;

function isScaled(value: unknown): value is ScaledDecimal {
  return (
    typeof value === 'object' &&
    value !== null &&
    typeof (value as ScaledDecimal).units === 'bigint' &&
    Number.isInteger((value as ScaledDecimal).scale) &&
    (value as ScaledDecimal).scale >= 0
  );
}

function pow10(exponent: number): bigint {
  return 10n ** BigInt(exponent);
}

/** Expands the exponent form JavaScript prints for very large or small numbers (1e+21, 1.5e-7). */
function numberText(value: number): string {
  const text = String(value);
  const match = EXPONENT_NUMBER.exec(text);
  if (!match) return text;
  const [, sign, whole, fraction = '', exponent] = match;
  const digits = whole + fraction;
  const point = whole.length + Number(exponent);
  if (Math.abs(point) > MAX_INPUT_LENGTH) return '';
  if (point <= 0) return `${sign}0.${'0'.repeat(-point)}${digits}`;
  if (point >= digits.length) return `${sign}${digits}${'0'.repeat(point - digits.length)}`;
  return `${sign}${digits.slice(0, point)}.${digits.slice(point)}`;
}

/** Parses a decimal string or finite number. Returns null for anything else; never throws. */
export function parseDecimal(value: unknown): ScaledDecimal | null {
  let text: string;
  if (typeof value === 'number') {
    if (!Number.isFinite(value)) return null;
    text = numberText(value);
  } else if (typeof value === 'string') {
    text = value.trim();
  } else {
    return null;
  }
  if (text.length === 0 || text.length > MAX_INPUT_LENGTH) return null;
  const match = PLAIN_DECIMAL.exec(text);
  if (!match) return null;
  const [, sign, whole, fraction = ''] = match;
  if (whole === '' && fraction === '') return null;
  const units = BigInt(whole + fraction);
  return { units: sign === '-' ? -units : units, scale: fraction.length };
}

function coerce(value: unknown): ScaledDecimal | null {
  return isScaled(value) ? value : parseDecimal(value);
}

function withScale(value: ScaledDecimal, scale: number): bigint {
  return value.units * pow10(scale - value.scale);
}

/** Round half away from zero (Python ROUND_HALF_UP) to `places` decimals. */
function roundScaled(value: ScaledDecimal, places: number): ScaledDecimal {
  if (value.scale <= places) return { units: withScale(value, places), scale: places };
  const divisor = pow10(value.scale - places);
  const magnitude = value.units < 0n ? -value.units : value.units;
  let quotient = magnitude / divisor;
  if ((magnitude % divisor) * 2n >= divisor) quotient += 1n;
  return { units: value.units < 0n ? -quotient : quotient, scale: places };
}

function trimScaled(value: ScaledDecimal): ScaledDecimal {
  let { units, scale } = value;
  while (scale > 0 && units % 10n === 0n) {
    units /= 10n;
    scale -= 1;
  }
  return { units, scale };
}

function scaledText(value: ScaledDecimal): string {
  const magnitude = value.units < 0n ? -value.units : value.units;
  const digits = magnitude.toString().padStart(value.scale + 1, '0');
  const whole = digits.slice(0, digits.length - value.scale);
  const fraction = digits.slice(digits.length - value.scale);
  return `${value.units < 0n ? '-' : ''}${whole}${value.scale > 0 ? '.' + fraction : ''}`;
}

/**
 * Decimal text. Without `places` the exact value with trailing zeros trimmed; with `places` (0 to 40) the
 * value rounded half-up to exactly that many decimals ("2.50", "3"). Null when the input or places is invalid.
 */
export function formatDecimal(value: unknown, places?: number): string | null {
  const parsed = coerce(value);
  if (!parsed) return null;
  if (places === undefined) return scaledText(trimScaled(parsed));
  if (!Number.isInteger(places) || places < 0 || places > MAX_PLACES) return null;
  return scaledText(roundScaled(parsed, places));
}

function addScaled(a: ScaledDecimal, b: ScaledDecimal): ScaledDecimal {
  const scale = Math.max(a.scale, b.scale);
  return { units: withScale(a, scale) + withScale(b, scale), scale };
}

function negateScaled(value: ScaledDecimal): ScaledDecimal {
  return { units: -value.units, scale: value.scale };
}

/** Exact sum, or null if either side is not a decimal. */
export function decimalAdd(a: unknown, b: unknown): string | null {
  const left = coerce(a);
  const right = coerce(b);
  return left && right ? formatDecimal(addScaled(left, right)) : null;
}

/** Exact difference a - b, or null. */
export function decimalSub(a: unknown, b: unknown): string | null {
  const left = coerce(a);
  const right = coerce(b);
  return left && right ? formatDecimal(addScaled(left, negateScaled(right))) : null;
}

/** Exact product (never rounded here), or null. */
export function decimalMul(a: unknown, b: unknown): string | null {
  const left = coerce(a);
  const right = coerce(b);
  if (!left || !right) return null;
  return formatDecimal({ units: left.units * right.units, scale: left.scale + right.scale });
}

/** Rounds half away from zero (Python ROUND_HALF_UP): 1.005 -> 1.01, -0.005 -> -0.01. Fixed places, or null. */
export function decimalRound(value: unknown, places: number): string | null {
  return formatDecimal(value, places);
}

/** -1, 0 or 1 by numeric value (1.50 equals 1.5), or null if either side is not a decimal. */
export function decimalCompare(a: unknown, b: unknown): -1 | 0 | 1 | null {
  const left = coerce(a);
  const right = coerce(b);
  if (!left || !right) return null;
  const scale = Math.max(left.scale, right.scale);
  const x = withScale(left, scale);
  const y = withScale(right, scale);
  return x < y ? -1 : x > y ? 1 : 0;
}

/** Exact sum of a list; an empty list is "0"; null if the list or any entry is not a decimal. */
export function decimalSum(values: readonly unknown[]): string | null {
  const total = sumScaled(values);
  return total ? formatDecimal(total) : null;
}

function sumScaled(values: readonly unknown[]): ScaledDecimal | null {
  if (!Array.isArray(values)) return null;
  let total: ScaledDecimal = { units: 0n, scale: 0 };
  for (const entry of values) {
    const parsed = coerce(entry);
    if (!parsed) return null;
    total = addScaled(total, parsed);
  }
  return total;
}

/** Number of decimals needed to write the value exactly (trailing zeros ignored), or null. */
export function decimalPlaces(value: unknown): number | null {
  const parsed = coerce(value);
  return parsed ? trimScaled(parsed).scale : null;
}

/** True for a decimal the backend accepts in a money field: not negative, at most two decimals. */
export function isMoneyAmount(value: unknown): boolean {
  const parsed = coerce(value);
  return parsed !== null && parsed.units >= 0n && trimScaled(parsed).scale <= 2;
}

// ---------------------------------------------------------------------------------------------------------
// Totals that mirror the backend
// ---------------------------------------------------------------------------------------------------------

/** A quote line as sent in QuoteData.lines. Empty or missing tax, freight and discount count as zero. */
export interface LandedLineInput {
  quantity: unknown;
  unit_rate: unknown;
  tax?: unknown;
  freight?: unknown;
  discount?: unknown;
}

function optionalAmount(value: unknown): ScaledDecimal | null {
  const blank = value === undefined || value === null || (typeof value === 'string' && value.trim() === '');
  return blank ? { units: 0n, scale: 0 } : coerce(value);
}

function landedLineScaled(line: LandedLineInput | null | undefined): ScaledDecimal | null {
  if (!line || typeof line !== 'object') return null;
  const count = coerce(line.quantity);
  const rate = coerce(line.unit_rate);
  const tax = optionalAmount(line.tax);
  const freight = optionalAmount(line.freight);
  const discount = optionalAmount(line.discount);
  if (!count || !rate || !tax || !freight || !discount) return null;
  // line_landed() in apps/api/app/modules/workflow.py: money(quantity * unit_rate + tax + freight - discount).
  // The product and the sum are exact and rounded once, half-up, to two decimals. Python's 28-digit decimal
  // context cannot change this for any value the API schema allows (18 digits, so lines under 10^16).
  const product: ScaledDecimal = { units: count.units * rate.units, scale: count.scale + rate.scale };
  const exact = addScaled(addScaled(addScaled(product, tax), freight), negateScaled(discount));
  return roundScaled(exact, 2);
}

/**
 * Landed cost of one quote line, rounded half-up to two decimals ("1235.57"), or null while a field is not a
 * decimal. The server rejects a line whose result is not above zero (422); this returns the value and leaves
 * that check to the form.
 */
export function landedLineTotal(line: LandedLineInput | null | undefined): string | null {
  const total = landedLineScaled(line);
  return total ? scaledText(total) : null;
}

/**
 * Quote total: the sum of the already rounded line totals ("1235.57"), which the server compares with the
 * submitted total. An empty list gives "0.00". Null if any line is incomplete.
 */
export function landedTotal(lines: readonly LandedLineInput[] | null | undefined): string | null {
  if (!Array.isArray(lines)) return null;
  const totals: ScaledDecimal[] = [];
  for (const line of lines) {
    const total = landedLineScaled(line);
    if (!total) return null;
    totals.push(total);
  }
  const sum = sumScaled(totals);
  return sum ? scaledText(roundScaled(sum, 2)) : null;
}

/**
 * Bid total: materials + fee + works, exactly, shown with at least two decimals ("1250.50"). The server
 * requires the submitted total to equal this sum and each part to pass isMoneyAmount. Null if any part is
 * not a decimal (all three are required).
 */
export function bidTotal(materials: unknown, fee: unknown, works: unknown): string | null {
  const sum = sumScaled([materials, fee, works]);
  if (!sum) return null;
  return scaledText(roundScaled(sum, Math.max(2, trimScaled(sum).scale)));
}

// ---------------------------------------------------------------------------------------------------------
// Display helpers (all return the dash for input that is not usable, never NaN or undefined)
// ---------------------------------------------------------------------------------------------------------

function groupedText(value: ScaledDecimal): string {
  const text = scaledText(trimScaled(value));
  const match = /^(-?)(\d+)(\.\d+)?$/.exec(text);
  return match ? `${match[1]}${groupIndian(match[2])}${match[3] ?? ''}` : text;
}

/** Quantity without trailing zeros and with Indian grouping: ("100.0000", "kg") -> "100 kg". */
export function quantity(value: unknown, unit?: string | null): string {
  const parsed = parseDecimal(value);
  if (!parsed) return DASH;
  const suffix = typeof unit === 'string' ? unit.trim() : '';
  return suffix ? `${groupedText(parsed)} ${suffix}` : groupedText(parsed);
}

/** Capacity in megawatts: "5.0000" -> "5 MW". */
export function megawatts(value: unknown): string {
  return quantity(value, 'MW');
}

/** A fraction as a percentage with a fixed number of decimals, rounded half-up: 0.3333 -> "33.3%". */
export function percent(fraction: unknown, digits = 1): string {
  const text = formatDecimal(decimalMul(fraction, '100'), digits);
  return text === null ? DASH : `${text}%`;
}

/** A score with a fixed number of decimals, rounded half-up: ("0.81234", 3) -> "0.812". */
export function score(value: unknown, digits = 3): string {
  return formatDecimal(value, digits) ?? DASH;
}

/** Count with its noun: (1, "offer") -> "1 offer", (3, "offer") -> "3 offers". Pass the plural for irregular nouns. */
export function plural(n: unknown, singular: string, pluralForm?: string): string {
  const parsed = parseDecimal(n);
  if (!parsed) return DASH;
  const one = decimalCompare(parsed, '1') === 0 || decimalCompare(parsed, '-1') === 0;
  return `${groupedText(parsed)} ${one ? singular : (pluralForm ?? singular + 's')}`;
}

const FILE_UNITS = ['B', 'KB', 'MB', 'GB'] as const;

/**
 * File size in binary units labelled B, KB, MB, GB, like the upload policy text ("Maximum file size: 25 MB"
 * is 25 * 1024 * 1024 bytes): 26214400 -> "25 MB", 1536 -> "1.5 KB". One decimal at most, rounded half-up.
 */
export function fileSize(bytes: unknown): string {
  const parsed = parseDecimal(bytes);
  if (!parsed || parsed.units < 0n) return DASH;
  const whole = roundScaled(parsed, 0).units;
  if (whole < 1024n) return `${whole} B`;
  let unit = 1;
  while (unit < FILE_UNITS.length - 1 && whole >= 1024n ** BigInt(unit + 1)) unit += 1;
  const tenths = (index: number) => {
    const divisor = 1024n ** BigInt(index);
    const scaled = whole * 10n;
    return scaled / divisor + ((scaled % divisor) * 2n >= divisor ? 1n : 0n);
  };
  // 1023.97 KB rounds to 1024 KB, which reads better as 1 MB.
  if (tenths(unit) >= 10240n && unit < FILE_UNITS.length - 1) unit += 1;
  return `${groupedText({ units: tenths(unit), scale: 1 })} ${FILE_UNITS[unit]}`;
}

export interface DueText {
  text: string;
  overdue: boolean;
  /** Calendar days from today to the due day in Asia/Kolkata: 0 today, 3 in three days, -2 two days ago. Null when unknown. */
  days: number | null;
}

const IST_OFFSET_MS = 330 * 60 * 1000;
const DAY_MS = 24 * 60 * 60 * 1000;

function istDayNumber(time: number): number {
  return Math.floor((time + IST_OFFSET_MS) / DAY_MS);
}

/**
 * Due date in words by comparing calendar days in Asia/Kolkata (a deadline earlier today is still "Due today";
 * the server's own `overdue` flag compares instants). `now` is passed in so results are repeatable.
 */
export function dueText(value: unknown, now: Date): DueText {
  const fallback: DueText = { text: DASH, overdue: false, days: null };
  if (!value) return fallback;
  const due = value instanceof Date ? value : new Date(String(value));
  if (Number.isNaN(due.getTime()) || !(now instanceof Date) || Number.isNaN(now.getTime())) return fallback;
  const days = istDayNumber(due.getTime()) - istDayNumber(now.getTime());
  const when = date(due.toISOString());
  if (days === 0) return { text: 'Due today', overdue: false, days };
  if (days === 1) return { text: 'Due tomorrow', overdue: false, days };
  if (days > 1) return { text: `Due in ${plural(days, 'day')} · ${when}`, overdue: false, days };
  return { text: `Overdue by ${plural(-days, 'day')} · ${when}`, overdue: true, days };
}
