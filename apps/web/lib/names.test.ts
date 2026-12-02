// Tests for lib/names.ts.
//
// Expected values never come from the code under test. They come from three independent places:
//  - the label table in docs/UX_TASK_CONTRACT.md, parsed here and filled in by a tiny template renderer;
//  - hand calculation and a Python reference (sorted() over the fixture rows, ordered by created_at then id,
//    as `rows()` in apps/api/app/modules/workflow.py does) whose results are written out below as literals;
//  - literal examples worked out by hand.
// Record shapes come from fixtures/completed_case_v1.json (database rows of a real acceptance run, projected the
// way the API projects them), and a canary group reads the backend sources so these tests fail if the fields
// they rely on are renamed.

import { describe, test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import {
  buildNameIndex,
  criterionHint,
  criterionLabel,
  groupLabel,
  labelAmendment,
  labelBid,
  labelBoq,
  labelPo,
  labelPortfolio,
  labelProfile,
  labelProject,
  labelQuote,
  labelReceipt,
  labelRfq,
  labelRun,
  labelSchedule,
  labelTender,
  ordinals,
  portfolioSuppliers,
  runSubject,
  shortRef,
} from './names.ts';

type Row = Record<string, any>;

const UUID = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/i;
const FORBIDDEN_WORD = /\b(undefined|null)\b/i;

function repoFile(path: string): string {
  return readFileSync(fileURLToPath(new URL(`../../../${path}`, import.meta.url)), 'utf8');
}

function assertClean(value: unknown, context = ''): void {
  const text = String(value);
  assert.equal(typeof value, 'string', `${context}: expected a string, got ${text}`);
  assert.ok(text.trim().length > 0, `${context}: empty label`);
  assert.doesNotMatch(text, UUID, `${context}: contains a UUID: ${text}`);
  assert.doesNotMatch(text, FORBIDDEN_WORD, `${context}: contains undefined/null: ${text}`);
}

// --- fixture records, projected like the API projects them ------------------------------------------------

const fixture = JSON.parse(repoFile('fixtures/completed_case_v1.json'));
const tables: Record<string, Row[]> = fixture.tables;
const projectId: string = fixture.completed_project_id;
const organizationNames = new Map<string, string>(tables.organizations.map(o => [o.id, o.name]));

/** Full name of the one fixture organization ending with `suffix`. */
function organization(suffix: string): string {
  const matches = [...organizationNames.values()].filter(name => name.endsWith(suffix));
  assert.equal(matches.length, 1, `fixture organization ending with ${suffix}`);
  return matches[0];
}

/** The one fixture row whose id starts with `prefix`. */
function row(rows: Row[], prefix: string): Row {
  const matches = rows.filter(r => r.id.startsWith(prefix));
  assert.equal(matches.length, 1, `fixture row ${prefix}`);
  return matches[0];
}

// workflow.py named(): org_name beside org_id or supplier_org_id; purchase orders also get supplier_org_name.
function named(record: Row): Row {
  const orgId = record.org_id ?? record.supplier_org_id;
  const result: Row = { ...record };
  if (orgId && organizationNames.has(orgId)) {
    result.org_name = organizationNames.get(orgId);
    if ('supplier_org_id' in record) result.supplier_org_name = organizationNames.get(orgId);
  }
  return result;
}

// identity.py /profiles: every profile row gains org_name from its organization.
const profiles: Row[] = tables.profiles.map(p => ({ ...p, org_name: organizationNames.get(p.org_id) }));
const bids = tables.bids.map(named);
const quotes = tables.quotes.map(named);
const orders = tables.purchase_orders.filter(p => p.project_id === projectId).map(named);

// Newest first, so a function that trusts input order gets the numbers wrong.
const fixtureIndex = buildNameIndex({
  profiles,
  boqs: [...tables.boqs].reverse(),
  tenders: tables.tenders,
  bids: [...bids].reverse(),
  rfqs: [...tables.rfqs].reverse(),
  quotes: [...quotes].reverse(),
  runs: [...tables.decision_runs].reverse(),
  portfolios: [...tables.portfolios].reverse(),
  purchaseOrders: [...orders].reverse(),
  receipts: [...tables.receipts].reverse(),
});

// --- shortRef -----------------------------------------------------------------------------------------------

describe('shortRef', () => {
  test('is the last six characters', () => {
    assert.equal(shortRef(projectId), 'bcec05');
    assert.equal(shortRef('b1c644a8-0000-4000-8000-0000007726ab'), '7726ab');
  });

  test('keeps short values whole and marks missing ones', () => {
    assert.equal(shortRef('abc'), 'abc');
    assert.equal(shortRef('abcdef'), 'abcdef');
    assert.equal(shortRef(''), '—');
    assert.equal(shortRef(null), '—');
    assert.equal(shortRef(undefined), '—');
    assert.equal(shortRef(42), '—');
  });

  test('never produces something that looks like a UUID', () => {
    for (const record of tables.projects) assert.doesNotMatch(shortRef(record.id), UUID);
  });
});

// --- ordinals -----------------------------------------------------------------------------------------------

describe('ordinals', () => {
  test('numbers records from 1 by creation time', () => {
    const result = ordinals([
      { id: 'c', created_at: '2026-01-02T00:00:00+00:00' },
      { id: 'b', created_at: '2026-01-01T00:00:00+00:00' },
      { id: 'a', created_at: '2026-01-03T00:00:00+00:00' },
    ]);
    assert.deepEqual(Object.fromEntries(result), { b: 1, c: 2, a: 3 });
  });

  test('breaks creation-time ties by id, whatever the input order', () => {
    const records = [
      { id: 'b2', created_at: '2026-01-01T00:00:00+00:00' },
      { id: 'a1', created_at: '2026-01-01T00:00:00+00:00' },
      { id: 'c3', created_at: '2026-01-01T00:00:00+00:00' },
    ];
    const expected = { a1: 1, b2: 2, c3: 3 };
    assert.deepEqual(Object.fromEntries(ordinals(records)), expected);
    assert.deepEqual(Object.fromEntries(ordinals([...records].reverse())), expected);
  });

  test('gives every input order the same result', () => {
    const records = [
      { id: 'd', created_at: '2026-01-01T00:00:00+00:00' },
      { id: 'a', created_at: '2026-01-01T00:00:00+00:00' },
      { id: 'c', created_at: '2026-01-02T00:00:00+00:00' },
      { id: 'b', created_at: '2026-01-03T00:00:00+00:00' },
    ];
    const expected = { a: 1, d: 2, c: 3, b: 4 };
    const permutations = (items: Row[]): Row[][] =>
      items.length <= 1
        ? [items]
        : items.flatMap((item, at) => permutations([...items.slice(0, at), ...items.slice(at + 1)]).map(rest => [item, ...rest]));
    const all = permutations(records);
    assert.equal(all.length, 24);
    for (const order of all) assert.deepEqual(Object.fromEntries(ordinals(order)), expected);
  });

  test('tells apart instants that differ by less than a millisecond', () => {
    // 0.000100 s and 0.000900 s fall in the same millisecond; the id order is the opposite of the time order.
    const result = ordinals([
      { id: 'ffffffff-0000-4000-8000-000000000001', created_at: '2026-10-13T21:29:37.000100+00:00' },
      { id: '00000000-0000-4000-8000-000000000002', created_at: '2026-10-13T21:29:37.000900+00:00' },
    ]);
    assert.equal(result.get('ffffffff-0000-4000-8000-000000000001'), 1);
    assert.equal(result.get('00000000-0000-4000-8000-000000000002'), 2);
  });

  test('treats an instant without fractional seconds as exactly on the second', () => {
    // Python omits ".000000" when the microseconds are zero.
    const result = ordinals([
      { id: 'b', created_at: '2026-10-13T21:29:37.000001+00:00' },
      { id: 'a', created_at: '2026-10-13T21:29:37+00:00' },
    ]);
    assert.deepEqual(Object.fromEntries(result), { a: 1, b: 2 });
  });

  test('compares instants across time zone offsets', () => {
    // 05:30+05:30 is 00:00 UTC, earlier than 01:00 UTC although "05:30" sorts after "01:00" as text.
    const result = ordinals([
      { id: 'late', created_at: '2026-01-01T01:00:00+00:00' },
      { id: 'early', created_at: '2026-01-01T05:30:00+05:30' },
      { id: 'zulu', created_at: '2026-01-01T00:30:00Z' },
    ]);
    assert.deepEqual(Object.fromEntries(result), { early: 1, zulu: 2, late: 3 });
  });

  test('puts records without a usable creation time last, ordered by id', () => {
    const result = ordinals([
      { id: 'z-missing' },
      { id: 'a-garbage', created_at: 'not a date' },
      { id: 'm-dated', created_at: '2026-01-01T00:00:00+00:00' },
      { id: 'b-null', created_at: null },
    ]);
    assert.deepEqual(Object.fromEntries(result), { 'm-dated': 1, 'a-garbage': 2, 'b-null': 3, 'z-missing': 4 });
  });

  test('counts a repeated id once and skips records without an id', () => {
    const result = ordinals([
      { id: 'a', created_at: '2026-01-01T00:00:00+00:00' },
      { id: 'a', created_at: '2026-01-01T00:00:00+00:00' },
      { created_at: '2026-01-02T00:00:00+00:00' },
      null,
      undefined,
      { id: '' },
      { id: 'b', created_at: '2026-01-03T00:00:00+00:00' },
    ]);
    assert.deepEqual(Object.fromEntries(result), { a: 1, b: 2 });
  });

  test('copes with empty and missing input', () => {
    assert.equal(ordinals([]).size, 0);
    assert.equal(ordinals(null).size, 0);
    assert.equal(ordinals(undefined).size, 0);
    assert.equal(ordinals({} as any).size, 0);
  });

  test('never renumbers existing records when a newer one arrives', () => {
    const before = [
      { id: 'x', created_at: '2026-01-01T00:00:00+00:00' },
      { id: 'y', created_at: '2026-01-02T00:00:00+00:00' },
    ];
    const after = [...before, { id: 'a-new', created_at: '2026-01-03T00:00:00+00:00' }];
    const first = ordinals(before);
    const second = ordinals(after);
    assert.equal(second.get('x'), first.get('x'));
    assert.equal(second.get('y'), first.get('y'));
    assert.equal(second.get('a-new'), 3);
  });

  test('can order by a date field before creation time (receipts)', () => {
    const result = ordinals(
      [
        { id: 'r1', received_date: '2027-03-12', created_at: '2026-01-01T00:00:00+00:00' },
        { id: 'r2', received_date: '2027-03-10', created_at: '2026-01-03T00:00:00+00:00' },
        { id: 'r3', received_date: '2027-03-10', created_at: '2026-01-02T00:00:00+00:00' },
      ],
      { sortBy: 'received_date' },
    );
    assert.deepEqual(Object.fromEntries(result), { r3: 1, r2: 2, r1: 3 });
  });

  test('matches the reference order for the purchase orders and portfolios of the acceptance case', () => {
    // Python: sorted(rows, key=lambda r: (r["created_at"], r["id"])), written out by hand.
    const orderPositions = ordinals([...orders].reverse());
    const expectedOrders: [string, number][] = [['bda490e0', 1], ['34b77713', 2], ['c7303743', 3], ['f0b27c48', 4]];
    for (const [prefix, position] of expectedOrders) {
      assert.equal(orderPositions.get(row(orders, prefix).id), position, `order ${prefix}`);
    }
    const planPositions = ordinals([...tables.portfolios].reverse());
    assert.equal(planPositions.get(row(tables.portfolios, '07a55d57').id), 1);
    assert.equal(planPositions.get(row(tables.portfolios, '2dc4cd30').id), 2);
  });
});

// --- label formats ------------------------------------------------------------------------------------------

/** Rows of the "Label formats" table in docs/UX_TASK_CONTRACT.md as kind -> label cell (backticks removed). */
function contractFormats(): Map<string, string> {
  const lines = repoFile('docs/UX_TASK_CONTRACT.md').split(/\r?\n/);
  const start = lines.findIndex(line => /^##\s+Label formats/.test(line));
  assert.notEqual(start, -1, 'docs/UX_TASK_CONTRACT.md has no "Label formats" section');
  const formats = new Map<string, string>();
  for (const line of lines.slice(start + 1)) {
    if (/^##\s/.test(line)) break;
    const cells = line.split('|').map(cell => cell.trim()).filter(cell => cell !== '');
    if (cells.length !== 2 || cells[0] === 'Kind' || /^-+$/.test(cells[0])) continue;
    formats.set(cells[0], cells[1].match(/^`([^`]+)`/)?.[1] ?? cells[1]);
  }
  return formats;
}

describe('label formats from docs/UX_TASK_CONTRACT.md', () => {
  const formats = contractFormats();
  const values: Record<string, string | number> = {
    version: 3,
    n: 2,
    'organization name': 'Aster EPC',
    'supplier name': 'Sun Supply',
    'package name': 'Inverters',
    'order label': 'Order 1 · Sun Supply',
  };

  function render(kind: string): string {
    const template = formats.get(kind);
    assert.ok(template, `contract has no row for ${kind}`);
    return template.replace(/\{([^}]+)\}/g, (_match, name: string) => {
      assert.ok(name in values, `contract placeholder {${name}} is not covered by names.ts tests`);
      return String(values[name]);
    });
  }

  test('lists exactly the kinds names.ts implements', () => {
    assert.deepEqual([...formats.keys()].sort(), [
      'amendment',
      'bid',
      'boq',
      'po',
      'portfolio',
      'profile',
      'project',
      'quote',
      'receipt',
      'rfq',
      'run, kind AHP',
      'run, kind SHORTLIST',
      'run, kind TENDER',
      'run, kind TOPSIS',
      'schedule',
      'tender',
    ]);
  });

  test('tender, bid, boq, schedule and quote', () => {
    assert.equal(labelTender({ version: 3 }), render('tender'));
    assert.equal(labelBid({ org_name: 'Aster EPC', version: 3 }), render('bid'));
    assert.equal(labelBoq({ version: 3 }), render('boq'));
    assert.equal(labelSchedule({ version: 3 }), render('schedule'));
    assert.equal(labelQuote({ org_name: 'Sun Supply', version: 3 }), render('quote'));
  });

  test('names that stand for themselves: project, package, organization', () => {
    assert.equal(formats.get('project'), 'project name');
    assert.equal(formats.get('rfq'), 'package name');
    assert.equal(formats.get('profile'), 'organization name');
    assert.equal(labelProject({ name: 'Punjab Solar' }), 'Punjab Solar');
    assert.equal(labelRfq({ package: 'Inverters' }), 'Inverters');
    assert.equal(labelProfile({ org_name: 'Aster EPC' }), 'Aster EPC');
  });

  test('runs by kind', () => {
    const rfqNames = { 'rfq-1': 'Inverters' };
    assert.equal(labelRun({ kind: 'AHP', rfq_id: 'rfq-1' }, rfqNames), render('run, kind AHP'));
    assert.equal(labelRun({ kind: 'TOPSIS', rfq_id: 'rfq-1' }, rfqNames), render('run, kind TOPSIS'));
    assert.equal(labelRun({ kind: 'TENDER' }), render('run, kind TENDER'));
    assert.equal(labelRun({ kind: 'SHORTLIST' }), render('run, kind SHORTLIST'));
  });

  test('portfolio, order, receipt and amendment', () => {
    assert.equal(labelPortfolio({ id: 'p' }, 2), render('portfolio'));
    assert.equal(labelPo({ supplier_org_name: 'Sun Supply' }, 2), render('po'));
    assert.equal(labelReceipt({ id: 'r' }, 2, 'Order 1 · Sun Supply'), render('receipt'));
    assert.equal(labelAmendment({ id: 'a' }, 2, 'Order 1 · Sun Supply'), render('amendment'));
  });
});

describe('record labels', () => {
  test('use the exact wording and separators of the contract', () => {
    assert.equal(labelTender({ version: 1 }), 'Tender v1');
    assert.equal(labelBoq({ version: 2 }), 'Engineering plan v2');
    assert.equal(labelSchedule({ version: 4 }), 'Schedule v4');
    assert.equal(labelBid({ org_name: 'Helio EPC', version: 1 }), 'Helio EPC proposal v1');
    assert.equal(labelQuote({ org_name: 'Aster Solar', version: 2 }), 'Aster Solar · v2');
    assert.equal(labelRfq({ package: 'Academic modules' }), 'Academic modules');
    assert.equal(labelProject({ name: 'Punjab Solar — 5 MW' }), 'Punjab Solar — 5 MW');
    assert.equal(labelPortfolio({ id: 'p' }, 1), 'Purchase plan v1');
    assert.equal(labelPo({ supplier_org_name: 'Aster Solar' }, 3), 'Order 3 · Aster Solar');
    assert.equal(labelReceipt({ id: 'r' }, 2, 'Order 3 · Aster Solar'), 'Receipt 2 · Order 3 · Aster Solar');
    assert.equal(labelAmendment({ id: 'a' }, 1, 'Order 3 · Aster Solar'), 'Order change 1 · Order 3 · Aster Solar');
  });

  test('read the organization from org_name or from a lookup by id', () => {
    const names = new Map([['org-1', 'Helio EPC']]);
    assert.equal(labelBid({ org_id: 'org-1', version: 1 }, names), 'Helio EPC proposal v1');
    assert.equal(labelBid({ org_id: 'org-1', org_name: 'Own Name', version: 1 }, names), 'Own Name proposal v1');
    assert.equal(labelQuote({ org_id: 'org-1', version: 1 }, { 'org-1': 'Aster Solar' }), 'Aster Solar · v1');
    assert.equal(labelQuote({ org_id: 'org-1', version: 1 }, id => (id === 'org-1' ? 'Gridline' : null)), 'Gridline · v1');
    assert.equal(labelPo({ supplier_org_id: 'org-1' }, 1, names), 'Order 1 · Helio EPC');
  });

  test('read the supplier of an order from supplier_org_name, then org_name', () => {
    assert.equal(labelPo({ supplier_org_name: 'First', org_name: 'Second' }, 1), 'Order 1 · First');
    assert.equal(labelPo({ org_name: 'Second' }, 1), 'Order 1 · Second');
  });

  test('do not take the number from a portfolio revision', () => {
    // revision counts edits of the same plan; the contract numbers plans by creation order.
    assert.equal(labelPortfolio({ id: 'p', revision: 7 }, 2), 'Purchase plan v2');
    assert.equal(labelPortfolio({ id: 'p', revision: 7 }), 'Purchase plan');
  });

  test('read a version that arrives as digits, and refuse anything else', () => {
    assert.equal(labelBoq({ version: '3' }), 'Engineering plan v3');
    assert.equal(labelBoq({ version: 0 }), 'Engineering plan');
    assert.equal(labelBoq({ version: -1 }), 'Engineering plan');
    assert.equal(labelBoq({ version: 1.5 }), 'Engineering plan');
    assert.equal(labelBoq({ version: 'two' }), 'Engineering plan');
  });

  test('profiles use the organization name, then data.name, then a role word', () => {
    assert.equal(labelProfile({ org_name: 'Aster Solar', data: { name: 'Other' } }), 'Aster Solar');
    assert.equal(labelProfile({ data: { name: 'Data Name' } }), 'Data Name');
    assert.equal(labelProfile({ kind: 'contractor' }), 'Contractor');
    assert.equal(labelProfile({ kind: 'supplier' }), 'Supplier');
    assert.equal(labelProfile({}), 'Organization');
  });

  test('every fixture record gets a label made of names only', () => {
    for (const bid of bids) assertClean(labelBid(bid), `bid ${bid.id}`);
    for (const quote of quotes) assertClean(labelQuote(quote), `quote ${quote.id}`);
    for (const boq of tables.boqs) assertClean(labelBoq(boq), `boq ${boq.id}`);
    for (const schedule of tables.schedules) assertClean(labelSchedule(schedule), `schedule ${schedule.id}`);
    for (const tender of tables.tenders) assertClean(labelTender(tender), `tender ${tender.id}`);
    for (const rfq of tables.rfqs) assertClean(labelRfq(rfq), `rfq ${rfq.id}`);
    for (const profile of profiles) assertClean(labelProfile(profile), `profile ${profile.id}`);
    for (const project of tables.projects) assertClean(labelProject(project), `project ${project.id}`);
  });

  test('match the Python reference for the fixture bids, plans, schedules, tender and packages', () => {
    assert.equal(labelBid(row(bids, '9691153d')), `${organization('Helio EPC')} proposal v1`);
    assert.equal(labelBid(row(bids, 'ec630efc')), `${organization('Suncrest Engineering')} proposal v1`);
    assert.equal(labelBid(row(bids, '36bd39d9')), `${organization('Prakash Solar')} proposal v1`);
    assert.equal(labelBoq(row(tables.boqs, 'd2677b0f')), 'Engineering plan v1');
    assert.equal(labelBoq(row(tables.boqs, '2cdece70')), 'Engineering plan v2');
    assert.equal(labelSchedule(row(tables.schedules, 'b3fa1644')), 'Schedule v1');
    assert.equal(labelSchedule(row(tables.schedules, '7551329a')), 'Schedule v2');
    assert.equal(labelTender(row(tables.tenders, '11500309')), 'Tender v1');
    assert.equal(labelRfq(row(tables.rfqs, '1bdb9fd2')), 'Academic modules');
    assert.equal(labelRfq(row(tables.rfqs, '8c5f88f6')), 'Academic civil');
  });

  test('number a purchase order by its project, not by the list it is shown in', () => {
    const other = { id: 'zz-other', project_id: 'project-2', created_at: '2020-01-01T00:00:00+00:00', supplier_org_name: 'Elsewhere' };
    const mixed = [other, ...orders];
    assert.equal(labelPo(row(orders, 'c7303743'), mixed), `Order 3 · ${organization('Aster Solar')}`);
    assert.equal(labelPo(other, mixed), 'Order 1 · Elsewhere');
  });

  test('number a receipt by receipt date within its order', () => {
    const siblings = [
      { id: 'r-b', po_id: 'po-1', received_date: '2027-03-11', created_at: '2026-10-01T00:00:00+00:00' },
      { id: 'r-a', po_id: 'po-1', received_date: '2027-03-10', created_at: '2026-10-02T00:00:00+00:00' },
      { id: 'r-other', po_id: 'po-2', received_date: '2020-01-01', created_at: '2020-01-01T00:00:00+00:00' },
    ];
    assert.equal(labelReceipt(siblings[0], siblings, 'Order 1 · A'), 'Receipt 2 · Order 1 · A');
    assert.equal(labelReceipt(siblings[1], siblings, 'Order 1 · A'), 'Receipt 1 · Order 1 · A');
    assert.equal(labelReceipt(siblings[2], siblings, 'Order 2 · B'), 'Receipt 1 · Order 2 · B');
  });

  test('number order amendments by creation time within their order (shape from amend_order)', () => {
    // workflow.py amend_order stores a proposal as Note(kind="PO_AMENDMENT", resource_id=<order id>, org_id=None,
    // data={changes, reason, po_revision}); the review is a separate note whose resource_id is the proposal.
    const proposal = (id: string, orderId: string, createdAt: string): Row => ({
      id,
      project_id: 'p',
      resource_id: orderId,
      kind: 'PO_AMENDMENT',
      org_id: null,
      data: { changes: { terms: 'Net 45' }, reason: 'Revised payment terms', po_revision: 1 },
      actor_id: 'u',
      created_at: createdAt,
    });
    const notes = [
      proposal('n3', 'po-1', '2026-03-03T00:00:00+00:00'),
      proposal('n1', 'po-1', '2026-03-01T00:00:00+00:00'),
      proposal('n2', 'po-2', '2026-03-02T00:00:00+00:00'),
    ];
    assert.equal(labelAmendment(notes[1], notes, 'Order 1 · A'), 'Order change 1 · Order 1 · A');
    assert.equal(labelAmendment(notes[0], notes, 'Order 1 · A'), 'Order change 2 · Order 1 · A');
    assert.equal(labelAmendment(notes[2], notes, 'Order 2 · B'), 'Order change 1 · Order 2 · B');
  });

  test('leave the number out, never invent one, when the position is unknown', () => {
    const stranger = { id: 'not-in-list', created_at: '2026-01-01T00:00:00+00:00' };
    const siblings = [{ id: 'other', created_at: '2026-01-01T00:00:00+00:00' }];
    assert.equal(labelPortfolio(stranger, siblings), 'Purchase plan');
    assert.equal(labelPo({ id: 'x', supplier_org_name: 'Aster' }, siblings), 'Order · Aster');
    assert.equal(labelPo({ id: 'x' }), 'Unnamed order');
    assert.equal(labelPo({ id: 'x' }, 0), 'Unnamed order');
    assert.equal(labelPo({ id: 'x' }, -2), 'Unnamed order');
    assert.equal(labelReceipt(stranger, siblings, 'Order 1 · A'), 'Receipt · Order 1 · A');
    assert.equal(labelAmendment(stranger, siblings, 'Order 1 · A'), 'Order change · Order 1 · A');
  });

  test('portfolioSuppliers lists each supplier once in plan order', () => {
    // Python reference: unique supplier names of result.selected, in order of first appearance.
    const approved = row(tables.portfolios, '2dc4cd30');
    const expected = ['Verde Energy', 'Solis Components', 'Aster Solar', 'Gridline Systems'].map(organization);
    assert.deepEqual(portfolioSuppliers(approved, fixtureIndex.orgNames), expected);
    assert.deepEqual(portfolioSuppliers(approved), []);
  });

  test('portfolioSuppliers prefers supplier_name on a selected item', () => {
    const portfolio = {
      data: {
        result: {
          selected: [
            { supplier_id: 'org-1', supplier_name: 'Named Inline' },
            { supplier_id: 'org-2' },
            { supplier_id: 'org-2' },
            { supplier_id: 'org-3', supplier_name: 'Named Inline' },
          ],
        },
      },
    };
    assert.deepEqual(portfolioSuppliers(portfolio, { 'org-1': 'Lookup', 'org-2': 'Looked Up' }), ['Named Inline', 'Looked Up']);
    assert.deepEqual(portfolioSuppliers({}), []);
  });
});

describe('decision run labels', () => {
  test('name the package from the lookup, and omit it when unknown', () => {
    const rfqNames = new Map([['rfq-1', 'Academic cables']]);
    assert.equal(labelRun({ kind: 'AHP', rfq_id: 'rfq-1' }, rfqNames), 'Weights (AHP) · Academic cables');
    assert.equal(labelRun({ kind: 'TOPSIS', rfq_id: 'rfq-1' }, rfqNames), 'Offer ranking (TOPSIS) · Academic cables');
    assert.equal(labelRun({ kind: 'AHP', rfq_id: 'rfq-2' }, rfqNames), 'Weights (AHP)');
    assert.equal(labelRun({ kind: 'TOPSIS' }), 'Offer ranking (TOPSIS)');
  });

  test('accept a function, a plain object or a Map as the name source', () => {
    const run = { kind: 'AHP', rfq_id: 'rfq-1' };
    assert.equal(labelRun(run, new Map([['rfq-1', 'A']])), 'Weights (AHP) · A');
    assert.equal(labelRun(run, { 'rfq-1': 'B' }), 'Weights (AHP) · B');
    assert.equal(labelRun(run, id => (id === 'rfq-1' ? 'C' : undefined)), 'Weights (AHP) · C');
    assert.equal(labelRun(run, null), 'Weights (AHP)');
  });

  test('do not read inherited properties as names', () => {
    assert.equal(labelRun({ kind: 'AHP', rfq_id: 'constructor' }, {}), 'Weights (AHP)');
    assert.equal(labelRun({ kind: 'AHP', rfq_id: 'toString' }, {}), 'Weights (AHP)');
  });

  test('tolerate kind in lower case and unknown kinds', () => {
    assert.equal(labelRun({ kind: 'tender' }), 'Contractor evaluation');
    assert.equal(labelRun({ kind: 'ALLOCATION' }), 'Allocation');
    assert.equal(labelRun({}), 'Calculation');
    assert.equal(labelRun({ kind: 7 }), 'Calculation');
  });

  test('runSubject says what the run is about', () => {
    const rfqNames = { 'rfq-1': 'Academic cables' };
    assert.equal(runSubject({ kind: 'AHP', rfq_id: 'rfq-1' }, rfqNames), 'Academic cables');
    assert.equal(runSubject({ kind: 'TOPSIS', rfq_id: 'rfq-1' }, rfqNames), 'Academic cables');
    assert.equal(runSubject({ kind: 'AHP', rfq_id: 'unknown' }, rfqNames), 'This package');
    assert.equal(runSubject({ kind: 'TENDER' }), 'Contractor proposals');
    assert.equal(runSubject({ kind: 'SHORTLIST' }), 'Prequalified contractors');
    assert.equal(runSubject({}), 'This calculation');
    assert.equal(runSubject(null), 'This calculation');
  });
});

// --- fallbacks ----------------------------------------------------------------------------------------------

describe('fallbacks', () => {
  const hostile: unknown[] = [
    undefined,
    null,
    {},
    [],
    'text',
    42,
    true,
    { id: 'b1c644a8-4f0e-4a5b-9d1e-7726c0ffee00' },
    {
      id: 'b1c644a8-4f0e-4a5b-9d1e-7726c0ffee00',
      version: 'abc',
      kind: null,
      org_name: 'b1c644a8-4f0e-4a5b-9d1e-7726c0ffee00',
      supplier_org_name: 'undefined',
      package: 'null',
      name: null,
      data: { name: 'null' },
    },
    { org_name: '   ', package: '', name: '', version: NaN, kind: 'AHP', rfq_id: 'b1c644a8-4f0e-4a5b-9d1e-7726c0ffee00' },
    { org_name: { nested: true }, package: 12, version: [1], kind: {}, project_id: {}, po_id: [], resource_id: 3 },
  ];

  test('every label function returns a clean generic label for missing or malformed fields', () => {
    const functions: [string, (record: any) => string][] = [
      ['labelProject', record => labelProject(record)],
      ['labelTender', record => labelTender(record)],
      ['labelBoq', record => labelBoq(record)],
      ['labelSchedule', record => labelSchedule(record)],
      ['labelBid', record => labelBid(record)],
      ['labelRfq', record => labelRfq(record)],
      ['labelQuote', record => labelQuote(record)],
      ['labelRun', record => labelRun(record)],
      ['runSubject', record => runSubject(record)],
      ['labelPortfolio', record => labelPortfolio(record)],
      ['labelPortfolio with siblings', record => labelPortfolio(record, [record, {}, null])],
      ['labelPo', record => labelPo(record)],
      ['labelPo with siblings', record => labelPo(record, [record, {}, null])],
      ['labelReceipt', record => labelReceipt(record)],
      ['labelReceipt with order label', record => labelReceipt(record, [record], 'null')],
      ['labelAmendment', record => labelAmendment(record)],
      ['labelAmendment with order label', record => labelAmendment(record, [record], record)],
      ['labelProfile', record => labelProfile(record)],
      ['criterionLabel', record => criterionLabel(record)],
      ['criterionHint', record => criterionHint(record)],
      ['groupLabel', record => groupLabel(record)],
    ];
    for (const [name, call] of functions) {
      for (const input of hostile) assertClean(call(input), `${name}(${JSON.stringify(input)})`);
    }
  });

  test('use the documented generic words', () => {
    assert.equal(labelProject(null), 'Untitled project');
    assert.equal(labelTender(null), 'Tender');
    assert.equal(labelBoq({}), 'Engineering plan');
    assert.equal(labelSchedule(undefined), 'Schedule');
    assert.equal(labelBid({ version: 2 }), 'Contractor proposal v2');
    assert.equal(labelBid({}), 'Contractor proposal');
    assert.equal(labelQuote({ version: 2 }), 'Supplier · v2');
    assert.equal(labelQuote({}), 'Supplier');
    assert.equal(labelRfq({}), 'Unnamed package');
    assert.equal(labelPo({}), 'Unnamed order');
    assert.equal(labelPo({}, 2), 'Order 2 · Supplier');
    assert.equal(labelReceipt({}, 2), 'Receipt 2 · Unnamed order');
    assert.equal(labelAmendment({}, 1), 'Order change 1 · Unnamed order');
  });

  test('treat a name that is a UUID, "undefined" or "null" as missing', () => {
    const uuid = 'b1c644a8-4f0e-4a5b-9d1e-7726c0ffee00';
    assert.equal(labelRfq({ package: uuid }), 'Unnamed package');
    assert.equal(labelRfq({ package: 'undefined' }), 'Unnamed package');
    assert.equal(labelRfq({ package: ' null ' }), 'Unnamed package');
    assert.equal(labelBid({ org_name: uuid, version: 1 }), 'Contractor proposal v1');
    assert.equal(labelQuote({ org_name: 'null', version: 1 }), 'Supplier · v1');
    assert.equal(labelPo({ supplier_org_name: uuid }, 1), 'Order 1 · Supplier');
    assert.equal(labelReceipt({ id: 'r' }, 1, uuid), 'Receipt 1 · Unnamed order');
  });

  test('strip a UUID that is embedded in a name', () => {
    const uuid = 'b1c644a8-4f0e-4a5b-9d1e-7726c0ffee00';
    assert.equal(labelRfq({ package: `Modules ${uuid}` }), 'Modules');
    assert.equal(labelBid({ org_name: `Aster ${uuid} EPC`, version: 1 }), 'Aster EPC proposal v1');
  });

  test('keep names that merely contain the letters of a forbidden word', () => {
    assert.equal(labelRfq({ package: 'Nullarbor cables' }), 'Nullarbor cables');
  });

  test('an unresolvable name source yields the generic word, not an error', () => {
    const throwing = () => undefined;
    assert.equal(labelBid({ org_id: 'x', version: 1 }, throwing), 'Contractor proposal v1');
    assert.equal(labelBid({ org_id: 'x', version: 1 }, {}), 'Contractor proposal v1');
    assert.equal(labelBid({ org_id: 42, version: 1 } as any, { 42: 'Numeric' } as any), 'Contractor proposal v1');
  });
});

// --- buildNameIndex -----------------------------------------------------------------------------------------

describe('buildNameIndex with the acceptance case', () => {
  // Python reference (see the header): labels per id prefix, written out by hand.
  test('names every purchase order by position and supplier', () => {
    const expected: [string, number, string][] = [
      ['bda490e0', 1, 'Gridline Systems'],
      ['34b77713', 2, 'Solis Components'],
      ['c7303743', 3, 'Aster Solar'],
      ['f0b27c48', 4, 'Verde Energy'],
    ];
    for (const [prefix, position, supplier] of expected) {
      assert.equal(fixtureIndex.poLabel(row(orders, prefix).id), `Order ${position} · ${organization(supplier)}`);
    }
  });

  test('names every receipt by date within its order, ties broken by creation time', () => {
    const expected: [string, string, number, string, number][] = [
      ['bda490e0', '63c1aada', 1, 'Gridline Systems', 1],
      ['bda490e0', '42a723e1', 2, 'Gridline Systems', 1],
      ['34b77713', '8385cf9e', 1, 'Solis Components', 2],
      ['34b77713', '907c4175', 2, 'Solis Components', 2],
      ['c7303743', '6b243c52', 1, 'Aster Solar', 3],
      ['c7303743', 'fd452ab3', 2, 'Aster Solar', 3],
      ['c7303743', '48708bd3', 3, 'Aster Solar', 3],
      ['c7303743', 'ad042d24', 4, 'Aster Solar', 3],
      ['f0b27c48', 'fb0fc5eb', 1, 'Verde Energy', 4],
      ['f0b27c48', '1b4f50e6', 2, 'Verde Energy', 4],
    ];
    assert.equal(expected.length, tables.receipts.length);
    for (const [orderPrefix, receiptPrefix, position, supplier, orderNumber] of expected) {
      const receipt = row(tables.receipts, receiptPrefix);
      assert.equal(receipt.po_id, row(orders, orderPrefix).id, `fixture receipt ${receiptPrefix} belongs to ${orderPrefix}`);
      assert.equal(
        fixtureIndex.receiptLabel(receipt.id),
        `Receipt ${position} · Order ${orderNumber} · ${organization(supplier)}`,
      );
    }
  });

  test('names the purchase plans v1 and v2 in creation order', () => {
    assert.equal(fixtureIndex.portfolioLabel(row(tables.portfolios, '07a55d57').id), 'Purchase plan v1');
    assert.equal(fixtureIndex.portfolioLabel(row(tables.portfolios, '2dc4cd30').id), 'Purchase plan v2');
  });

  test('names bids, quotes, plans, tender and packages', () => {
    assert.equal(fixtureIndex.bidLabel(row(bids, '9691153d').id), `${organization('Helio EPC')} proposal v1`);
    assert.equal(fixtureIndex.bidLabel(row(bids, '36bd39d9').id), `${organization('Prakash Solar')} proposal v1`);
    assert.equal(fixtureIndex.quoteLabel(row(quotes, '529f2bee').id), `${organization('Aster Solar')} · v1`);
    assert.equal(fixtureIndex.quoteLabel(row(quotes, 'ebd06f1b').id), `${organization('Gridline Systems')} · v1`);
    assert.equal(fixtureIndex.quoteLabel(row(quotes, 'b2ec9b2c').id), `${organization('Aster Solar')} · v2`);
    assert.equal(fixtureIndex.boqLabel(row(tables.boqs, 'd2677b0f').id), 'Engineering plan v1');
    assert.equal(fixtureIndex.boqLabel(row(tables.boqs, '2cdece70').id), 'Engineering plan v2');
    assert.equal(fixtureIndex.tenderLabel(row(tables.tenders, '11500309').id), 'Tender v1');
    assert.equal(fixtureIndex.rfqName(row(tables.rfqs, 'fd7ee03b').id), 'Academic inverters');
    assert.equal(fixtureIndex.rfqName(row(tables.rfqs, '01ec911c').id), 'Academic switchgear');
  });

  test('names every decision run by kind and package', () => {
    const expected: [string, string][] = [
      ['b4121dd2', 'Contractor shortlist'],
      ['6c37f2bd', 'Contractor evaluation'],
      ['24b933d1', 'Weights (AHP) · Academic modules'],
      ['ffde57ad', 'Weights (AHP) · Academic modules'],
      ['12b0607a', 'Offer ranking (TOPSIS) · Academic modules'],
      ['675d7f2c', 'Weights (AHP) · Academic inverters'],
      ['be42ce7b', 'Weights (AHP) · Academic structures'],
      ['b711fd51', 'Offer ranking (TOPSIS) · Academic structures'],
      ['539477c2', 'Offer ranking (TOPSIS) · Academic inverters'],
      ['2babeb23', 'Weights (AHP) · Academic transformer'],
      ['ad71ed59', 'Weights (AHP) · Academic cables'],
      ['9d4324c9', 'Weights (AHP) · Academic switchgear'],
      ['b9d6ecab', 'Weights (AHP) · Academic scada'],
      ['d2fad9b0', 'Offer ranking (TOPSIS) · Academic switchgear'],
      ['7d6c9d1a', 'Offer ranking (TOPSIS) · Academic cables'],
      ['fc1af706', 'Offer ranking (TOPSIS) · Academic transformer'],
      ['f8e160d5', 'Offer ranking (TOPSIS) · Academic scada'],
      ['376da4ca', 'Weights (AHP) · Academic civil'],
      ['b0b55b05', 'Offer ranking (TOPSIS) · Academic modules'],
      ['270bd868', 'Offer ranking (TOPSIS) · Academic civil'],
    ];
    assert.equal(expected.length, tables.decision_runs.length);
    for (const [prefix, label] of expected) {
      const run = row(tables.decision_runs, prefix);
      assert.equal(fixtureIndex.runLabel(run.id), label, `run ${prefix}`);
      assert.equal(labelRun(run, fixtureIndex.rfqNames), label, `labelRun ${prefix}`);
    }
  });

  test('resolves every participating organization from the profiles', () => {
    assert.equal(fixtureIndex.orgName(tables.profiles[0].org_id), organizationNames.get(tables.profiles[0].org_id));
    for (const profile of profiles) {
      assert.equal(fixtureIndex.orgName(profile.org_id), organizationNames.get(profile.org_id), `profile ${profile.id}`);
    }
    assert.equal(fixtureIndex.orgNames.size, profiles.length);
  });

  test('produces no identifier, "undefined" or "null" for any record in the case', () => {
    const lookups: [string, Row[], (id: string) => string][] = [
      ['bid', bids, fixtureIndex.bidLabel],
      ['quote', quotes, fixtureIndex.quoteLabel],
      ['run', tables.decision_runs, fixtureIndex.runLabel],
      ['portfolio', tables.portfolios, fixtureIndex.portfolioLabel],
      ['order', orders, fixtureIndex.poLabel],
      ['receipt', tables.receipts, fixtureIndex.receiptLabel],
      ['boq', tables.boqs, fixtureIndex.boqLabel],
      ['tender', tables.tenders, fixtureIndex.tenderLabel],
      ['rfq', tables.rfqs, fixtureIndex.rfqName],
    ];
    for (const [kind, rows, lookup] of lookups) {
      assert.ok(rows.length > 0, `fixture has ${kind} rows`);
      for (const record of rows) assertClean(lookup(record.id), `${kind} ${record.id}`);
    }
    for (const organizationId of organizationNames.keys()) assertClean(fixtureIndex.orgName(organizationId), 'organization');
  });

  test('the same index is built whatever the order of the input', () => {
    const forward = buildNameIndex({
      profiles,
      bids,
      rfqs: tables.rfqs,
      quotes,
      runs: tables.decision_runs,
      portfolios: tables.portfolios,
      purchaseOrders: orders,
      receipts: tables.receipts,
    });
    for (const order of orders) assert.equal(forward.poLabel(order.id), fixtureIndex.poLabel(order.id));
    for (const receipt of tables.receipts) assert.equal(forward.receiptLabel(receipt.id), fixtureIndex.receiptLabel(receipt.id));
    for (const run of tables.decision_runs) assert.equal(forward.runLabel(run.id), fixtureIndex.runLabel(run.id));
  });
});

describe('buildNameIndex organization names', () => {
  test('come from profile org_name first, then data.name', () => {
    const index = buildNameIndex({
      profiles: [
        { org_id: 'o1', org_name: 'Listed Name', data: { name: 'Profile Name' } },
        { org_id: 'o2', data: { name: 'Profile Only' } },
        { org_id: 'o3', org_name: 'b1c644a8-4f0e-4a5b-9d1e-7726c0ffee00', data: { name: 'Fallback Data Name' } },
      ],
    });
    assert.equal(index.orgName('o1'), 'Listed Name');
    assert.equal(index.orgName('o2'), 'Profile Only');
    assert.equal(index.orgName('o3'), 'Fallback Data Name');
  });

  test('come from org_name on bids, quotes and orders when there is no profile', () => {
    const index = buildNameIndex({
      bids: [{ id: 'b1', org_id: 'o1', org_name: 'Bidder' }],
      quotes: [{ id: 'q1', org_id: 'o2', org_name: 'Quoter' }],
      purchaseOrders: [
        { id: 'p1', supplier_org_id: 'o3', supplier_org_name: 'Order Supplier' },
        { id: 'p2', supplier_org_id: 'o4', org_name: 'Plain Org Name' },
      ],
    });
    assert.equal(index.orgName('o1'), 'Bidder');
    assert.equal(index.orgName('o2'), 'Quoter');
    assert.equal(index.orgName('o3'), 'Order Supplier');
    assert.equal(index.orgName('o4'), 'Plain Org Name');
  });

  test('come from supplier_name on a portfolio selection', () => {
    const index = buildNameIndex({
      portfolios: [{ id: 'f1', data: { result: { selected: [{ supplier_id: 'o1', supplier_name: 'Chosen Supplier' }] } } }],
    });
    assert.equal(index.orgName('o1'), 'Chosen Supplier');
  });

  test('prefer the profile over a record field, and the first record over later ones', () => {
    const index = buildNameIndex({
      profiles: [{ org_id: 'o1', org_name: 'From Profile' }],
      bids: [
        { id: 'b1', org_id: 'o1', org_name: 'From Bid' },
        { id: 'b2', org_id: 'o2', org_name: 'First Seen' },
        { id: 'b3', org_id: 'o2', org_name: 'Second Seen' },
      ],
    });
    assert.equal(index.orgName('o1'), 'From Profile');
    assert.equal(index.orgName('o2'), 'First Seen');
  });

  test('fall back to a generic word, never to the id', () => {
    const index = buildNameIndex({ profiles: [{ org_id: 'o1', org_name: 'Known' }] });
    assert.equal(index.orgName('unknown'), 'Organization');
    assert.equal(index.orgName('unknown', 'Contractor'), 'Contractor');
    assert.equal(index.orgName(null), 'Organization');
    assert.equal(index.orgName(undefined), 'Organization');
    assert.equal(index.orgName('', 'Supplier'), 'Supplier');
    assert.equal(index.orgName('unknown', 'b1c644a8-4f0e-4a5b-9d1e-7726c0ffee00'), 'Organization');
    assert.equal(index.orgNames.has('unknown'), false);
  });
});

describe('buildNameIndex numbering', () => {
  const planOf = (id: string, projectId: string, createdAt: string): Row => ({ id, project_id: projectId, created_at: createdAt });

  test('numbers plans and orders separately inside each project', () => {
    const index = buildNameIndex({
      portfolios: [
        planOf('pf-b1', 'project-b', '2026-02-01T00:00:00+00:00'),
        planOf('pf-a2', 'project-a', '2026-03-01T00:00:00+00:00'),
        planOf('pf-a1', 'project-a', '2026-01-01T00:00:00+00:00'),
      ],
      purchaseOrders: [
        { ...planOf('po-b1', 'project-b', '2026-04-01T00:00:00+00:00'), supplier_org_name: 'Bee' },
        { ...planOf('po-a2', 'project-a', '2026-06-01T00:00:00+00:00'), supplier_org_name: 'Ay Two' },
        { ...planOf('po-a1', 'project-a', '2026-05-01T00:00:00+00:00'), supplier_org_name: 'Ay One' },
      ],
    });
    assert.equal(index.portfolioLabel('pf-a1'), 'Purchase plan v1');
    assert.equal(index.portfolioLabel('pf-a2'), 'Purchase plan v2');
    assert.equal(index.portfolioLabel('pf-b1'), 'Purchase plan v1');
    assert.equal(index.poLabel('po-a1'), 'Order 1 · Ay One');
    assert.equal(index.poLabel('po-a2'), 'Order 2 · Ay Two');
    assert.equal(index.poLabel('po-b1'), 'Order 1 · Bee');
  });

  test('numbers receipts inside their own order and names that order', () => {
    const index = buildNameIndex({
      purchaseOrders: [
        { id: 'po-1', project_id: 'p', created_at: '2026-01-01T00:00:00+00:00', supplier_org_name: 'Aster' },
        { id: 'po-2', project_id: 'p', created_at: '2026-01-02T00:00:00+00:00', supplier_org_name: 'Gridline' },
      ],
      receipts: [
        { id: 'r2', po_id: 'po-1', received_date: '2027-03-10', created_at: '2026-01-03T00:00:00+00:00' },
        { id: 'r1', po_id: 'po-1', received_date: '2027-03-09', created_at: '2026-01-04T00:00:00+00:00' },
        { id: 'r3', po_id: 'po-2', received_date: '2027-03-11', created_at: '2026-01-05T00:00:00+00:00' },
        { id: 'r-orphan', po_id: 'po-missing', received_date: '2027-03-11', created_at: '2026-01-05T00:00:00+00:00' },
      ],
    });
    assert.equal(index.receiptLabel('r1'), 'Receipt 1 · Order 1 · Aster');
    assert.equal(index.receiptLabel('r2'), 'Receipt 2 · Order 1 · Aster');
    assert.equal(index.receiptLabel('r3'), 'Receipt 1 · Order 2 · Gridline');
    assert.equal(index.receiptLabel('r-orphan'), 'Receipt 1 · Unnamed order');
  });

  test('uses profile names for bids and quotes that only carry org_id', () => {
    const index = buildNameIndex({
      profiles: [
        { org_id: 'c1', org_name: 'Helio EPC' },
        { org_id: 's1', org_name: 'Aster Solar' },
      ],
      bids: [{ id: 'b1', org_id: 'c1', version: 2 }],
      quotes: [{ id: 'q1', org_id: 's1', version: 3 }],
      purchaseOrders: [{ id: 'p1', project_id: 'x', supplier_org_id: 's1', created_at: '2026-01-01T00:00:00+00:00' }],
    });
    assert.equal(index.bidLabel('b1'), 'Helio EPC proposal v2');
    assert.equal(index.quoteLabel('q1'), 'Aster Solar · v3');
    assert.equal(index.poLabel('p1'), 'Order 1 · Aster Solar');
  });

  test('uses package names for runs and exposes them as a name source', () => {
    const index = buildNameIndex({
      rfqs: [{ id: 'rfq-1', package: 'Inverters' }, { id: 'rfq-2', package: 'b1c644a8-4f0e-4a5b-9d1e-7726c0ffee00' }],
      runs: [
        { id: 'run-1', kind: 'TOPSIS', rfq_id: 'rfq-1' },
        { id: 'run-2', kind: 'AHP', rfq_id: 'rfq-2' },
      ],
    });
    assert.equal(index.runLabel('run-1'), 'Offer ranking (TOPSIS) · Inverters');
    assert.equal(index.runLabel('run-2'), 'Weights (AHP)');
    assert.equal(labelRun({ kind: 'AHP', rfq_id: 'rfq-1' }, index.rfqNames), 'Weights (AHP) · Inverters');
    assert.equal(index.rfqName('rfq-1'), 'Inverters');
    assert.equal(index.rfqName('rfq-2'), 'Unnamed package');
  });
});

describe('buildNameIndex fallbacks', () => {
  test('an empty or missing input yields generic words only', () => {
    for (const index of [buildNameIndex(), buildNameIndex({}), buildNameIndex({ profiles: null, bids: undefined, receipts: [] })]) {
      const lookups = [
        index.orgName('x'),
        index.rfqName('x'),
        index.quoteLabel('x'),
        index.runLabel('x'),
        index.portfolioLabel('x'),
        index.poLabel('x'),
        index.bidLabel('x'),
        index.boqLabel('x'),
        index.tenderLabel('x'),
        index.receiptLabel('x'),
        index.poLabel(null),
        index.poLabel(undefined),
      ];
      for (const text of lookups) assertClean(text, 'empty index');
      assert.equal(index.orgNames.size, 0);
      assert.equal(index.rfqNames.size, 0);
    }
  });

  test('every lookup accepts a caller fallback, and ignores one that is an id', () => {
    const index = buildNameIndex();
    assert.equal(index.poLabel('missing', 'This order'), 'This order');
    assert.equal(index.rfqName('missing', 'This package'), 'This package');
    assert.equal(index.poLabel('missing', 'b1c644a8-4f0e-4a5b-9d1e-7726c0ffee00'), 'Unnamed order');
  });

  test('tolerates records that are not objects and arrays that are not arrays', () => {
    const index = buildNameIndex({
      profiles: [null, undefined, 'x', 3, []] as any,
      bids: [null, { id: 'b' }] as any,
      rfqs: {} as any,
      purchaseOrders: 'nope' as any,
    });
    assert.equal(index.bidLabel('b'), 'Contractor proposal');
    assert.equal(index.rfqNames.size, 0);
    assert.equal(index.poLabel('anything'), 'Unnamed order');
  });
});

// --- criteria and groups ------------------------------------------------------------------------------------

describe('criteria and groups', () => {
  test('criterionLabel maps the known ids', () => {
    assert.equal(criterionLabel('cost'), 'Price');
    assert.equal(criterionLabel('lead'), 'Lead time');
    assert.equal(criterionLabel('quality'), 'Quality');
    assert.equal(criterionLabel('risk'), 'Risk');
    assert.equal(criterionLabel('schedule'), 'Delivery schedule');
  });

  test('criterionLabel ignores case and surrounding spaces for known ids', () => {
    assert.equal(criterionLabel('COST'), 'Price');
    assert.equal(criterionLabel('  Lead '), 'Lead time');
  });

  test('criterionLabel title-cases every other id', () => {
    assert.equal(criterionLabel('q1'), 'Q1');
    assert.equal(criterionLabel('lead_days'), 'Lead Days');
    assert.equal(criterionLabel('warranty-months'), 'Warranty Months');
    assert.equal(criterionLabel('onTime'), 'On Time');
    assert.equal(criterionLabel('landed_cost'), 'Landed Cost');
    assert.equal(criterionLabel('capacity'), 'Capacity');
  });

  test('criterionLabel never prints an id-like or missing value', () => {
    assert.equal(criterionLabel('b1c644a8-4f0e-4a5b-9d1e-7726c0ffee00'), 'Criterion');
    assert.equal(criterionLabel(null), 'Criterion');
    assert.equal(criterionLabel(undefined), 'Criterion');
    assert.equal(criterionLabel(''), 'Criterion');
    assert.equal(criterionLabel(12), 'Criterion');
  });

  test('criterionHint is one line for each known id and a generic line otherwise', () => {
    assert.equal(criterionHint('cost'), 'Landed price including tax and freight');
    const known = ['cost', 'lead', 'quality', 'risk', 'schedule'].map(criterionHint);
    assert.equal(new Set(known).size, 5);
    for (const hint of known) {
      assertClean(hint, 'hint');
      assert.doesNotMatch(hint, /[\r\n]/);
    }
    assert.equal(criterionHint('q1'), criterionHint('something_else'));
    assert.equal(criterionHint(null), criterionHint('something_else'));
    assertClean(criterionHint('q1'), 'generic hint');
  });

  test('groupLabel names the four customer groups', () => {
    assert.equal(groupLabel('cost'), 'Cost');
    assert.equal(groupLabel('quality'), 'Quality');
    assert.equal(groupLabel('schedule'), 'Schedule');
    assert.equal(groupLabel('risk'), 'Risk');
    assert.equal(groupLabel('RISK'), 'Risk');
  });

  test('groupLabel title-cases other groups and tolerates missing ones', () => {
    assert.equal(groupLabel('experience'), 'Experience');
    assert.equal(groupLabel('supply_chain'), 'Supply Chain');
    assert.equal(groupLabel(null), 'Priority group');
    assert.equal(groupLabel(''), 'Priority group');
  });
});

// --- backend canary -----------------------------------------------------------------------------------------

describe('backend fields the labels rely on', () => {
  const workflow = repoFile('apps/api/app/modules/workflow.py');
  const identity = repoFile('apps/api/app/modules/identity.py');
  const models = repoFile('apps/api/app/models.py');

  test('bids, quotes and purchase orders are projected with org_name (orders also supplier_org_name)', () => {
    assert.match(workflow, /org_id = getattr\(obj, "org_id", None\) or getattr\(obj, "supplier_org_id", None\)/);
    assert.match(workflow, /result\["org_name"\] = organization\.name/);
    assert.match(workflow, /result\["supplier_org_name"\] = organization\.name/);
  });

  test('the profile directory adds org_name', () => {
    assert.match(identity, /value\["org_name"\] = org\.name/);
  });

  test('siblings are ordered by created_at, then id, on the server', () => {
    assert.match(workflow, /select\(cls\)\.filter_by\(\*\*filters\)\.order_by\(cls\.created_at, cls\.id\)/);
  });

  test('order amendments are notes of kind PO_AMENDMENT whose resource is the order', () => {
    assert.match(workflow, /rows\(db, Note, resource_id=po\.id, kind="PO_AMENDMENT"\)/);
    assert.match(workflow, /resource_id=po\.id,\s+kind="PO_AMENDMENT"/);
  });

  test('decision runs are created with the four kinds the labels know', () => {
    for (const kind of ['SHORTLIST', 'TENDER', 'AHP', 'TOPSIS']) {
      assert.match(workflow, new RegExp(`new_run\\(\\s*db, actor, project, "${kind}"`), `run kind ${kind}`);
    }
  });

  test('rfqs carry a package name, receipts a received date, orders a supplier organization', () => {
    assert.match(models, /class Rfq\(Base\):[\s\S]*?package: Mapped\[str\]/);
    assert.match(models, /class Receipt\(Base\):[\s\S]*?received_date: Mapped\[date\]/);
    assert.match(models, /class PurchaseOrder\(Base\):[\s\S]*?supplier_org_id: Mapped\[str\]/);
  });

  test('every record carries created_at', () => {
    assert.match(models, /class Base\(DeclarativeBase\):[\s\S]*?created_at: Mapped\[datetime\]/);
  });
});
