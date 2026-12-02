// Human names for backend records, so that no screen has to show an identifier.
//
// The label formats are fixed in docs/UX_TASK_CONTRACT.md ("Label formats"); the server builds the same strings
// for task records, so any change must be made in both places (names.test.ts reads the contract table).
//
// Every function tolerates missing, null or malformed fields. Whatever the input, the output never contains
// "undefined", "null" or a UUID: a name that is itself a UUID is treated as missing, and a generic fallback such
// as "Supplier" or "Unnamed order" is printed instead. Pure functions only: no browser, React or network access.

/** Any API record. Only the fields a label needs are read, and every one of them may be absent. */
export type Loose = object | null | undefined;

/** Resolves an identifier to a name: a Map, a plain object keyed by id, or a function. */
export type NameSource =
  | ReadonlyMap<string, string>
  | Readonly<Record<string, string | null | undefined>>
  | ((id: string) => string | null | undefined)
  | null
  | undefined;

/**
 * Where a record sits among its siblings (1-based). Pass the number when it is already known, or the sibling
 * records (all of them, in any order) and the position is worked out here.
 */
export type Placement = number | null | undefined | readonly Loose[];

const UUID_ANYWHERE = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/gi;

// --- reading loosely typed records -------------------------------------------------------------------------

function read(record: unknown, key: string): unknown {
  if (record === null || typeof record !== 'object') return undefined;
  return (record as Record<string, unknown>)[key];
}

function readPath(record: unknown, ...keys: string[]): unknown {
  let current: unknown = record;
  for (const key of keys) current = read(current, key);
  return current;
}

/** A usable display string, or null. Rejects blanks, the words "undefined"/"null" and anything that is a UUID. */
function cleanName(value: unknown): string | null {
  if (typeof value !== 'string') return null;
  const text = value.replace(UUID_ANYWHERE, '').replace(/\s+/g, ' ').trim();
  if (!text) return null;
  const lower = text.toLowerCase();
  return lower === 'undefined' || lower === 'null' ? null : text;
}

function firstName(...values: unknown[]): string | null {
  for (const value of values) {
    const name = cleanName(value);
    if (name !== null) return name;
  }
  return null;
}

/** A non-empty identifier string, or null. */
function idString(value: unknown): string | null {
  if (typeof value !== 'string') return null;
  const text = value.trim();
  return text ? text : null;
}

function idOf(record: unknown): string | null {
  return idString(read(record, 'id'));
}

/** A positive whole number from a number or a digit string, or null. */
function whole(value: unknown): number | null {
  const number = typeof value === 'number' ? value : typeof value === 'string' && /^\d+$/.test(value.trim()) ? Number(value) : NaN;
  return Number.isSafeInteger(number) && number >= 1 ? number : null;
}

function list(value: unknown): readonly Loose[] {
  return Array.isArray(value) ? (value as readonly Loose[]) : [];
}

function isList(value: unknown): value is readonly Loose[] {
  return Array.isArray(value);
}

function titleCase(value: string): string {
  return value
    .replace(/([a-z0-9])([A-Z])/g, '$1 $2')
    .replace(/[_\-\s]+/g, ' ')
    .trim()
    .replace(/(^|\s)(\p{L})/gu, (_match, space: string, letter: string) => space + letter.toUpperCase());
}

function lookup(source: NameSource, id: unknown): string | null {
  const key = idString(id);
  if (key === null || source === null || source === undefined) return null;
  let value: unknown;
  if (typeof source === 'function') value = source(key);
  else if (source instanceof Map) value = source.get(key);
  else if (Object.prototype.hasOwnProperty.call(source, key)) value = (source as Record<string, unknown>)[key];
  return cleanName(value);
}

// --- references ---------------------------------------------------------------------------------------------

/**
 * The last six characters of an identifier. For administrator and audit fallbacks only: a short reference lets
 * support find a record but is never a name.
 */
export function shortRef(id: unknown): string {
  const text = idString(id);
  if (text === null) return '—';
  return text.length > 6 ? text.slice(-6) : text;
}

// --- ordering -----------------------------------------------------------------------------------------------

interface Instant {
  seconds: number;
  nanos: number;
}

const INSTANT = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2})(?:[.,](\d{1,9}))?)?)?\s*(Z|[+-]\d{2}(?::?\d{2})?)?$/i;

/**
 * Parses ISO dates and instants at sub-millisecond precision. Python writes microseconds and the server orders
 * rows by that full value, so Date.parse (milliseconds) would tie rows the server tells apart. A value without a
 * zone is read as UTC.
 */
function parseInstant(value: unknown): Instant | null {
  if (typeof value !== 'string') return null;
  const text = value.trim();
  const match = INSTANT.exec(text);
  if (match === null) {
    const millis = Date.parse(text);
    if (Number.isNaN(millis)) return null;
    return { seconds: Math.floor(millis / 1000), nanos: (((millis % 1000) + 1000) % 1000) * 1_000_000 };
  }
  const [, year, month, day, hour = '0', minute = '0', second = '0', fraction = '', zone = ''] = match;
  let offsetMinutes = 0;
  if (zone && zone.toUpperCase() !== 'Z') {
    const digits = zone.slice(1).replace(':', '');
    offsetMinutes = (zone.startsWith('-') ? -1 : 1) * (Number(digits.slice(0, 2)) * 60 + Number(digits.slice(2) || '0'));
  }
  const millis = Date.UTC(Number(year), Number(month) - 1, Number(day), Number(hour), Number(minute), Number(second));
  if (Number.isNaN(millis)) return null;
  return { seconds: millis / 1000 - offsetMinutes * 60, nanos: Number(fraction.padEnd(9, '0')) };
}

/** Missing values sort after present ones. */
function compareInstants(a: Instant | null, b: Instant | null): number {
  if (a === null && b === null) return 0;
  if (a === null) return 1;
  if (b === null) return -1;
  return a.seconds - b.seconds || a.nanos - b.nanos;
}

function compareText(a: string, b: string): number {
  const left = a.toLowerCase();
  const right = b.toLowerCase();
  return left < right ? -1 : left > right ? 1 : 0;
}

export interface OrdinalOptions {
  /** A date field compared before created_at, for example "received_date" for receipts. */
  sortBy?: string;
}

/**
 * Stable 1-based positions keyed by record id, ordered by created_at and then id: the same order the server uses
 * (`ORDER BY created_at, id`), whatever order the records arrive in. Records without an id are skipped and a
 * repeated id counts once. A new record is always created later, so existing positions never change.
 */
export function ordinals(records: readonly Loose[] | null | undefined, options: OrdinalOptions = {}): Map<string, number> {
  const seen = new Set<string>();
  const entries: { id: string; primary: Instant | null; created: Instant | null }[] = [];
  for (const record of list(records)) {
    const id = idOf(record);
    if (id === null || seen.has(id)) continue;
    seen.add(id);
    entries.push({
      id,
      primary: options.sortBy ? parseInstant(read(record, options.sortBy)) : null,
      created: parseInstant(read(record, 'created_at')),
    });
  }
  entries.sort(
    (a, b) => compareInstants(a.primary, b.primary) || compareInstants(a.created, b.created) || compareText(a.id, b.id),
  );
  return new Map(entries.map((entry, index) => [entry.id, index + 1]));
}

interface PlacementRule {
  sortBy?: string;
  /** Siblings are only the records sharing this field's value (for example the same project). */
  within?: string;
}

function positionOf(record: Loose, placement: Placement, rule: PlacementRule = {}): number | null {
  if (typeof placement === 'number') return whole(placement);
  if (!isList(placement)) return null;
  const id = idOf(record);
  if (id === null) return null;
  const group = rule.within ? idString(read(record, rule.within)) : null;
  const siblings = group === null
    ? placement
    : placement.filter(other => {
        const otherGroup = idString(read(other, rule.within as string));
        return otherGroup === null || otherGroup === group;
      });
  return ordinals(siblings, { sortBy: rule.sortBy }).get(id) ?? null;
}

// --- record labels ------------------------------------------------------------------------------------------

function versioned(base: string, version: unknown): string {
  const number = whole(version);
  return number === null ? base : `${base} v${number}`;
}

/** Project name. */
export function labelProject(project: Loose): string {
  return cleanName(read(project, 'name')) ?? 'Untitled project';
}

/** `Tender v{version}` */
export function labelTender(tender: Loose): string {
  return versioned('Tender', read(tender, 'version'));
}

/** `Engineering plan v{version}`: the approved engineering BOQ, never the contractor's proposal scope. */
export function labelBoq(boq: Loose): string {
  return versioned('Engineering plan', read(boq, 'version'));
}

/** `Schedule v{version}` */
export function labelSchedule(schedule: Loose): string {
  return versioned('Schedule', read(schedule, 'version'));
}

/** `{organization name} proposal v{version}`. The name comes from org_name, else from `orgNames` by org_id. */
export function labelBid(bid: Loose, orgNames?: NameSource): string {
  const name = firstName(read(bid, 'org_name')) ?? lookup(orgNames, read(bid, 'org_id')) ?? 'Contractor';
  return versioned(`${name} proposal`, read(bid, 'version'));
}

/** The package name. */
export function labelRfq(rfq: Loose): string {
  return firstName(read(rfq, 'package')) ?? 'Unnamed package';
}

/** `{supplier name} · v{version}`. The name comes from org_name, else from `orgNames` by org_id. */
export function labelQuote(quote: Loose, orgNames?: NameSource): string {
  const name = firstName(read(quote, 'org_name')) ?? lookup(orgNames, read(quote, 'org_id')) ?? 'Supplier';
  const number = whole(read(quote, 'version'));
  return number === null ? name : `${name} · v${number}`;
}

function runKind(run: Loose): string {
  const kind = read(run, 'kind');
  return typeof kind === 'string' ? kind.trim().toUpperCase() : '';
}

function runPackage(run: Loose, rfqNames: NameSource): string | null {
  return lookup(rfqNames, read(run, 'rfq_id'));
}

/**
 * Decision run label by kind. `rfqNames` resolves the run's rfq_id to its package name (a run does not carry the
 * name itself). Without a name the package part is left out rather than guessed.
 */
export function labelRun(run: Loose, rfqNames?: NameSource): string {
  const kind = runKind(run);
  if (kind === 'AHP' || kind === 'TOPSIS') {
    const base = kind === 'AHP' ? 'Weights (AHP)' : 'Offer ranking (TOPSIS)';
    const packageName = runPackage(run, rfqNames);
    return packageName === null ? base : `${base} · ${packageName}`;
  }
  if (kind === 'TENDER') return 'Contractor evaluation';
  if (kind === 'SHORTLIST') return 'Contractor shortlist';
  return cleanName(kind ? titleCase(kind.toLowerCase()) : '') ?? 'Calculation';
}

/** A short "what this run is about": the package for supplier runs, the contractors for the tender runs. */
export function runSubject(run: Loose, rfqNames?: NameSource): string {
  const kind = runKind(run);
  if (kind === 'AHP' || kind === 'TOPSIS') return runPackage(run, rfqNames) ?? 'This package';
  if (kind === 'TENDER') return 'Contractor proposals';
  if (kind === 'SHORTLIST') return 'Prequalified contractors';
  return 'This calculation';
}

/**
 * `Purchase plan v{n}`, n = position by creation time among the project's portfolios. The portfolio's own
 * `revision` is an edit counter, not a version, and is deliberately ignored.
 */
export function labelPortfolio(portfolio: Loose, placement?: Placement): string {
  return versioned('Purchase plan', positionOf(portfolio, placement, { within: 'project_id' }));
}

/**
 * `Order {n} · {supplier name}`, n = position by creation time among the project's purchase orders. The supplier
 * name comes from supplier_org_name or org_name, else from `orgNames` by supplier_org_id.
 */
export function labelPo(po: Loose, placement?: Placement, orgNames?: NameSource): string {
  const number = positionOf(po, placement, { within: 'project_id' });
  const supplier = firstName(read(po, 'supplier_org_name'), read(po, 'org_name')) ?? lookup(orgNames, read(po, 'supplier_org_id'));
  if (number === null && supplier === null) return 'Unnamed order';
  if (number === null) return `Order · ${supplier}`;
  return `Order ${number} · ${supplier ?? 'Supplier'}`;
}

function suffixed(prefix: string, orderLabel: string | null | undefined): string {
  return `${prefix} · ${cleanName(orderLabel) ?? 'Unnamed order'}`;
}

/**
 * `Receipt {n} · {order label}`, n = position by receipt date within the order (ties: creation time, then id).
 * With sibling records, pass the receipts of that order or of several orders: only the same po_id counts.
 */
export function labelReceipt(receipt: Loose, placement?: Placement, orderLabel?: string | null): string {
  const number = positionOf(receipt, placement, { within: 'po_id', sortBy: 'received_date' });
  return suffixed(number === null ? 'Receipt' : `Receipt ${number}`, orderLabel);
}

/**
 * `Order change {n} · {order label}`, n = position by creation time among the order's amendment proposals.
 * Amendments are stored as notes whose resource_id is the order, so only the same resource_id counts.
 */
export function labelAmendment(amendment: Loose, placement?: Placement, orderLabel?: string | null): string {
  const number = positionOf(amendment, placement, { within: 'resource_id' });
  return suffixed(number === null ? 'Order change' : `Order change ${number}`, orderLabel);
}

/** Organization name from a participation profile: org_name, else data.name, else a role word. */
export function labelProfile(profile: Loose): string {
  const name = firstName(read(profile, 'org_name'), readPath(profile, 'data', 'name'));
  if (name !== null) return name;
  const kind = read(profile, 'kind');
  if (kind === 'contractor') return 'Contractor';
  if (kind === 'supplier') return 'Supplier';
  return 'Organization';
}

/** Supplier names of a purchase plan, in the order the plan lists them, without repeats. */
export function portfolioSuppliers(portfolio: Loose, orgNames?: NameSource): string[] {
  const names: string[] = [];
  for (const item of list(readPath(portfolio, 'data', 'result', 'selected'))) {
    const name = firstName(read(item, 'supplier_name')) ?? lookup(orgNames, read(item, 'supplier_id'));
    if (name !== null && !names.includes(name)) names.push(name);
  }
  return names;
}

// --- criteria -----------------------------------------------------------------------------------------------

const CRITERION_LABELS = new Map([
  ['cost', 'Price'],
  ['lead', 'Lead time'],
  ['quality', 'Quality'],
  ['risk', 'Risk'],
  ['schedule', 'Delivery schedule'],
]);

const CRITERION_HINTS = new Map([
  ['cost', 'Landed price including tax and freight'],
  ['lead', 'Days the supplier needs to deliver after an order'],
  ['quality', "Quality score from the supplier's verified profile"],
  ['risk', 'Supply and delivery risk of the offer'],
  ['schedule', 'How well the offer meets the delivery date the project needs'],
]);

const GROUP_LABELS = new Map([
  ['cost', 'Cost'],
  ['quality', 'Quality'],
  ['schedule', 'Schedule'],
  ['risk', 'Risk'],
]);

function lowerKey(value: unknown): string | null {
  const name = cleanName(value);
  return name === null ? null : name.toLowerCase();
}

/** Criterion id to the word a person would use. Unknown ids are title-cased ("lead_days" becomes "Lead Days"). */
export function criterionLabel(id: unknown): string {
  const lowered = lowerKey(id);
  if (lowered === null) return 'Criterion';
  return CRITERION_LABELS.get(lowered) ?? titleCase(cleanName(id) as string);
}

/** One line saying what a criterion measures. Unknown ids get a generic line. */
export function criterionHint(id: unknown): string {
  const lowered = lowerKey(id);
  return (lowered === null ? undefined : CRITERION_HINTS.get(lowered)) ?? 'Additional criterion defined for this package';
}

/** One of the four customer groups (cost, quality, schedule, risk) as a heading. Other values are title-cased. */
export function groupLabel(group: unknown): string {
  const lowered = lowerKey(group);
  if (lowered === null) return 'Priority group';
  return GROUP_LABELS.get(lowered) ?? titleCase(cleanName(group) as string);
}

// --- lookup by id -------------------------------------------------------------------------------------------

export interface NameIndexInput {
  profiles?: readonly Loose[] | null;
  boqs?: readonly Loose[] | null;
  tenders?: readonly Loose[] | null;
  bids?: readonly Loose[] | null;
  rfqs?: readonly Loose[] | null;
  quotes?: readonly Loose[] | null;
  runs?: readonly Loose[] | null;
  portfolios?: readonly Loose[] | null;
  purchaseOrders?: readonly Loose[] | null;
  receipts?: readonly Loose[] | null;
}

/** Each lookup returns the label, or `fallback` (a generic word, never the id) when the record is not loaded. */
export type Lookup = (id: string | null | undefined, fallback?: string) => string;

export interface NameIndex {
  orgName: Lookup;
  rfqName: Lookup;
  quoteLabel: Lookup;
  runLabel: Lookup;
  portfolioLabel: Lookup;
  poLabel: Lookup;
  bidLabel: Lookup;
  boqLabel: Lookup;
  tenderLabel: Lookup;
  receiptLabel: Lookup;
  /** Resolved organization names by id, usable as a NameSource (unknown ids stay absent). */
  orgNames: ReadonlyMap<string, string>;
  /** Resolved package names by RFQ id, usable as a NameSource for labelRun. */
  rfqNames: ReadonlyMap<string, string>;
}

function partition(records: readonly Loose[], field: string): Map<string, Loose[]> {
  const groups = new Map<string, Loose[]>();
  for (const record of records) {
    const group = idString(read(record, field)) ?? '';
    const members = groups.get(group);
    if (members) members.push(record);
    else groups.set(group, [record]);
  }
  return groups;
}

function finder(labels: ReadonlyMap<string, string>, defaultFallback: string): Lookup {
  return (id, fallback) => {
    const found = idString(id);
    return (found === null ? undefined : labels.get(found)) ?? cleanName(fallback) ?? defaultFallback;
  };
}

/**
 * Builds lookups from the records a screen has already loaded, so any reference can be shown by name.
 * Organization names come from profiles (org_name, else data.name) and from the org_name fields the API adds to
 * bids, quotes and purchase orders. Numbered labels (purchase plans, orders, receipts) are numbered within their
 * project or order exactly as the contract describes.
 */
export function buildNameIndex(input: NameIndexInput = {}): NameIndex {
  const orgNames = new Map<string, string>();
  const remember = (id: unknown, ...names: unknown[]) => {
    const orgId = idString(id);
    const name = firstName(...names);
    if (orgId !== null && name !== null && !orgNames.has(orgId)) orgNames.set(orgId, name);
  };

  for (const profile of list(input.profiles)) {
    remember(read(profile, 'org_id'), read(profile, 'org_name'), readPath(profile, 'data', 'name'));
  }
  for (const record of [...list(input.bids), ...list(input.quotes)]) {
    remember(read(record, 'org_id'), read(record, 'org_name'));
  }
  for (const po of list(input.purchaseOrders)) {
    remember(read(po, 'supplier_org_id'), read(po, 'supplier_org_name'), read(po, 'org_name'));
  }
  for (const portfolio of list(input.portfolios)) {
    for (const item of list(readPath(portfolio, 'data', 'result', 'selected'))) {
      remember(read(item, 'supplier_id'), read(item, 'supplier_name'));
    }
  }

  const rfqNames = new Map<string, string>();
  for (const rfq of list(input.rfqs)) {
    const id = idOf(rfq);
    const name = firstName(read(rfq, 'package'));
    if (id !== null && name !== null && !rfqNames.has(id)) rfqNames.set(id, name);
  }

  const boqs = new Map<string, string>();
  const tenders = new Map<string, string>();
  const bids = new Map<string, string>();
  const quotes = new Map<string, string>();
  const runs = new Map<string, string>();
  const portfolios = new Map<string, string>();
  const orders = new Map<string, string>();
  const receipts = new Map<string, string>();

  const simple = (target: Map<string, string>, records: unknown, labeller: (record: Loose) => string) => {
    for (const record of list(records)) {
      const id = idOf(record);
      if (id !== null && !target.has(id)) target.set(id, labeller(record));
    }
  };
  simple(boqs, input.boqs, labelBoq);
  simple(tenders, input.tenders, labelTender);
  simple(bids, input.bids, bid => labelBid(bid, orgNames));
  simple(quotes, input.quotes, quote => labelQuote(quote, orgNames));
  simple(runs, input.runs, run => labelRun(run, rfqNames));

  for (const members of partition(list(input.portfolios), 'project_id').values()) {
    const positions = ordinals(members);
    for (const portfolio of members) {
      const id = idOf(portfolio);
      if (id !== null && !portfolios.has(id)) portfolios.set(id, labelPortfolio(portfolio, positions.get(id)));
    }
  }

  for (const members of partition(list(input.purchaseOrders), 'project_id').values()) {
    const positions = ordinals(members);
    for (const po of members) {
      const id = idOf(po);
      if (id !== null && !orders.has(id)) orders.set(id, labelPo(po, positions.get(id), orgNames));
    }
  }

  for (const members of partition(list(input.receipts), 'po_id').values()) {
    const positions = ordinals(members, { sortBy: 'received_date' });
    for (const receipt of members) {
      const id = idOf(receipt);
      if (id === null || receipts.has(id)) continue;
      const orderId = idString(read(receipt, 'po_id'));
      receipts.set(id, labelReceipt(receipt, positions.get(id), orderId === null ? null : orders.get(orderId)));
    }
  }

  return {
    orgName: finder(orgNames, 'Organization'),
    rfqName: finder(rfqNames, 'Unnamed package'),
    quoteLabel: finder(quotes, 'Supplier quote'),
    runLabel: finder(runs, 'Calculation'),
    portfolioLabel: finder(portfolios, 'Purchase plan'),
    poLabel: finder(orders, 'Unnamed order'),
    bidLabel: finder(bids, 'Contractor proposal'),
    boqLabel: finder(boqs, 'Engineering plan'),
    tenderLabel: finder(tenders, 'Tender'),
    receiptLabel: finder(receipts, 'Receipt'),
    orgNames,
    rfqNames,
  };
}
