import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { fieldError, firstErrorPath, hasFieldErrors, parseApiError } from './errors.ts';

// Independent expectation for the text existing screens already show. This is the inline logic that lived in
// api.ts before parseApiError, copied verbatim; it must not call anything from errors.ts.
function legacyMessage(status: number, data: any): string {
  let message =
    data?.detail ||
    (status === 413
      ? 'This file is too large. Choose a file within the size limit shown beside the file picker.'
      : status >= 500
        ? 'The service is temporarily unavailable. Please try again.'
        : 'The request could not be completed.');
  if (Array.isArray(message)) message = message.map((e: any) => `${(e.loc || []).slice(1).join('.')}: ${e.msg}`).join('; ');
  if (typeof message !== 'string') message = JSON.stringify(message);
  return message;
}

// Bodies below were produced by FastAPI 422 handling of the real models in apps/api/app/modules/schemas.py
// (a throwaway app mounting ProjectCreate, QuoteCreate, BoqCreate, ... as request bodies), and by the
// HTTPException/JSONResponse calls in workflow.py, core/commands.py, identity.py and main.py.

const projectEmpty = {
  detail: [
    { type: 'missing', loc: ['body', 'name'], msg: 'Field required', input: {} },
    { type: 'missing', loc: ['body', 'capacity_dc'], msg: 'Field required', input: {} },
    { type: 'missing', loc: ['body', 'capacity_ac'], msg: 'Field required', input: {} },
    { type: 'missing', loc: ['body', 'location'], msg: 'Field required', input: {} },
    { type: 'missing', loc: ['body', 'region'], msg: 'Field required', input: {} },
    { type: 'missing', loc: ['body', 'budget'], msg: 'Field required', input: {} },
    { type: 'missing', loc: ['body', 'start_date'], msg: 'Field required', input: {} },
    { type: 'missing', loc: ['body', 'target_date'], msg: 'Field required', input: {} },
    { type: 'missing', loc: ['body', 'priorities'], msg: 'Field required', input: {} },
  ],
};

const projectBad = {
  detail: [
    { type: 'string_too_short', loc: ['body', 'name'], msg: 'String should have at least 3 characters', input: 'ab', ctx: { min_length: 3 } },
    { type: 'decimal_max_places', loc: ['body', 'budget'], msg: 'Decimal input should have no more than 2 decimal places', input: '1000.123', ctx: { decimal_places: 2 } },
    {
      type: 'value_error',
      loc: ['body', 'priorities'],
      msg: 'Value error, At least one supplier priority must be positive; experience alone is invalid',
      input: { cost: 0, quality: 0, schedule: 0, risk: 0, experience: 1 },
      ctx: { error: {} },
    },
    { type: 'greater_than_equal', loc: ['body', 'guardrails', 'max_suppliers'], msg: 'Input should be greater than or equal to 1', input: 0, ctx: { ge: 1 } },
    {
      type: 'date_from_datetime_parsing',
      loc: ['body', 'guardrails', 'latest_delivery'],
      msg: 'Input should be a valid date or datetime, input is too short',
      input: 'nope',
      ctx: { error: 'input is too short' },
    },
    { type: 'extra_forbidden', loc: ['body', 'extra'], msg: 'Extra inputs are not permitted', input: 1 },
  ],
};

// Whole-model validator (ProjectCreate.dates): reported at loc ["body"], with the whole request as input.
const projectModelError = {
  detail: [
    {
      type: 'value_error',
      loc: ['body'],
      msg: 'Value error, Target date must follow project start',
      input: { name: 'Solar park', budget: '1000', start_date: '2026-01-01', target_date: '2025-01-01' },
      ctx: { error: {} },
    },
  ],
};

const bidTotalError = {
  detail: [
    {
      type: 'value_error',
      loc: ['body'],
      msg: 'Value error, Total must equal materials + contractor fee + works',
      input: { expected_revision: 1, data: {}, total: '10', materials: '1', fee: '1', works: '1' },
      ctx: { error: {} },
    },
  ],
};

const quoteLines = {
  detail: [
    { type: 'greater_than', loc: ['body', 'data', 'lines', 1, 'quantity'], msg: 'Input should be greater than 0', input: '-1', ctx: { gt: 0 } },
    { type: 'string_too_short', loc: ['body', 'data', 'lines', 1, 'unit'], msg: 'String should have at least 1 character', input: '', ctx: { min_length: 1 } },
    { type: 'decimal_parsing', loc: ['body', 'data', 'lines', 1, 'unit_rate'], msg: 'Input should be a valid decimal', input: 'abc' },
  ],
};

const quoteCriteria = {
  detail: [
    { type: 'value_error', loc: ['body', 'data', 'criteria'], msg: 'Value error, Criteria must be finite nonnegative values', input: {}, ctx: { error: {} } },
  ],
};

const boqLines = {
  detail: [
    { type: 'string_too_short', loc: ['body', 'lines', 1, 'id'], msg: 'String should have at least 1 character', input: '', ctx: { min_length: 1 } },
    { type: 'string_too_short', loc: ['body', 'lines', 1, 'description'], msg: 'String should have at least 2 characters', input: 'x', ctx: { min_length: 2 } },
    { type: 'greater_than', loc: ['body', 'lines', 1, 'quantity'], msg: 'Input should be greater than 0', input: '0', ctx: { gt: 0 } },
    { type: 'string_type', loc: ['body', 'lines', 1, 'dependencies', 0], msg: 'Input should be a valid string', input: 1 },
    { type: 'string_too_short', loc: ['body', 'change_summary'], msg: 'String should have at least 3 characters', input: 'x', ctx: { min_length: 3 } },
  ],
};

const evaluation = {
  detail: [
    {
      type: 'value_error',
      loc: ['body', 'evaluations', 0, 'technical_scores'],
      msg: 'Value error, Every technical score must be finite and between 0 and 100',
      input: { a: 101 },
      ctx: { error: {} },
    },
    { type: 'greater_than_equal', loc: ['body', 'evaluations', 0, 'adjustments', 0, 'amount'], msg: 'Input should be greater than or equal to 0', input: '-1', ctx: { ge: 0 } },
    { type: 'string_too_short', loc: ['body', 'evaluations', 0, 'adjustments', 0, 'reason'], msg: 'String should have at least 3 characters', input: 'rr', ctx: { min_length: 3 } },
  ],
};

// Activity.predecessors is list[str | dict]: the failed union branches appear as extra loc segments.
const schedulePredecessors = {
  detail: [
    { type: 'string_type', loc: ['body', 'activities', 0, 'predecessors', 1, 'constrained-str'], msg: 'Input should be a valid string', input: 5 },
    { type: 'dict_type', loc: ['body', 'activities', 0, 'predecessors', 1, 'dict[constrained-str,any]'], msg: 'Input should be a valid dictionary', input: 5 },
  ],
};

const approvalDecision = {
  detail: [
    {
      type: 'literal_error',
      loc: ['body', 'decision'],
      msg: "Input should be 'approve', 'reject' or 'request_changes'",
      input: 'maybe',
      ctx: { expected: "'approve', 'reject' or 'request_changes'" },
    },
  ],
};

const emptyRequestBody = { detail: [{ type: 'missing', loc: ['body'], msg: 'Field required', input: null }] };

const arrayRequestBody = {
  detail: [{ type: 'model_attributes_type', loc: ['body'], msg: 'Input should be a valid dictionary or object to extract fields from', input: [1, 2] }],
};

const brokenJson = {
  detail: [{ type: 'json_invalid', loc: ['body', 1], msg: 'JSON decode error', input: {}, ctx: { error: 'Expecting property name enclosed in double quotes' } }],
};

const missingHeader = { detail: [{ type: 'missing', loc: ['header', 'Idempotency-Key'], msg: 'Field required', input: null }] };

const badQuery = {
  detail: [{ type: 'int_parsing', loc: ['query', 'limit'], msg: 'Input should be a valid integer, unable to parse string as an integer', input: 'abc' }],
};

const staleRevision = { detail: { message: 'Project changed; reload before continuing', current_revision: 7 } };

const invalidNumber = { detail: { code: 'INVALID_NUMBER', message: 'q1/price must be a finite number', details: null } };

const emptyCohort = {
  detail: {
    code: 'EMPTY_COHORT',
    message: 'No current eligible comparable unexpired quotes are available',
    details: [{ id: 'q1', failures: ['eligible'] }],
  },
};

const solverFeasibility = {
  detail: {
    code: 'SOLVER_FEASIBILITY',
    message: 'Solver result failed exact independent manual feasibility checks',
    details: [
      { code: 'BUDGET', actual: '2500000.00', limit: '2000000.00' },
      { code: 'PACKAGE_ASSIGNMENT', package_id: 'p1', message: 'Exactly one offer from this package must be selected' },
    ],
  },
};

const missingDependencies = {
  detail: {
    message: 'Resolve missing dependent items before approval',
    warnings: [
      { parent: 'l1', missing_dependency: 'l9', message: 'Dependent item or service is missing' },
      { parent: 'l2', missing_dependency: 'l8', message: 'Dependent item or service is missing' },
    ],
  },
};

const infeasiblePlan = {
  detail: {
    message: 'No portfolio satisfies the approved constraints',
    result: {
      feasible: false,
      status: 'INFEASIBLE',
      selection: { p1: 'o1' },
      violations: [
        { code: 'BUDGET', actual: '2500000.00', limit: '2000000.00' },
        { code: 'SUPPLIER_LIMIT', actual: 3, limit: 2 },
      ],
    },
  },
};

const capacityGone = {
  detail: {
    message: 'Budget or capacity is no longer available',
    violations: [
      { code: 'CAPACITY', capacity_key: 'inverters:kW', selected: '500', reserved: '800', limit: '1000' },
      { code: 'BUDGET', actual: '2500000.00', limit: '2000000.00' },
    ],
  },
};

const integrityConflict = {
  detail: 'Conflicting state or invalid relationship; reload and retry',
  request_id: '2f0f6a0e-1111-4c5e-9c1c-aaaaaaaaaaaa',
};

describe('messages stay identical to the inline logic they replace', () => {
  const cases: [string, number, unknown][] = [
    ['project missing fields', 422, projectEmpty],
    ['project mixed field errors', 422, projectBad],
    ['whole-model validator', 422, projectModelError],
    ['bid total validator', 422, bidTotalError],
    ['nested quote lines', 422, quoteLines],
    ['quote criteria validator', 422, quoteCriteria],
    ['boq lines', 422, boqLines],
    ['tender evaluation', 422, evaluation],
    ['schedule union branches', 422, schedulePredecessors],
    ['literal choice', 422, approvalDecision],
    ['empty request body', 422, emptyRequestBody],
    ['array request body', 422, arrayRequestBody],
    ['broken json', 422, brokenJson],
    ['missing header', 422, missingHeader],
    ['bad query', 422, badQuery],
    ['string detail 401', 401, { detail: 'Sign in to continue' }],
    ['string detail 403', 403, { detail: 'CSRF verification failed' }],
    ['string detail 404', 404, { detail: 'Project unavailable' }],
    ['string detail 409', 409, { detail: 'Closed project cannot be changed' }],
    ['string detail 429', 429, { detail: 'Too many attempts; try again later' }],
    ['string detail 413 from the upload handler', 413, { detail: 'This file is too large. Maximum file size: 5 MB.' }],
    ['string detail 503 with request id', 503, { detail: 'Maintenance checkpoint; retry later', request_id: 'abc' }],
    ['integrity handler', 409, integrityConflict],
    ['413 without a body', 413, null],
    ['413 with an unrelated body', 413, { error: 'x' }],
    ['500 without a body', 500, null],
    ['502 from a proxy', 502, null],
    ['503 with an empty object', 503, {}],
    ['404 without a body', 404, null],
    ['400 with an empty object', 400, {}],
    ['422 with an empty detail string', 422, { detail: '' }],
    ['400 with a null body (non-JSON response)', 400, null],
  ];
  for (const [name, status, body] of cases) {
    it(name, () => {
      assert.equal(parseApiError(status, body).message, legacyMessage(status, body));
    });
  }

  it('matches hand-written literals for the common fallbacks', () => {
    assert.equal(
      parseApiError(413, null).message,
      'This file is too large. Choose a file within the size limit shown beside the file picker.',
    );
    assert.equal(parseApiError(500, null).message, 'The service is temporarily unavailable. Please try again.');
    assert.equal(parseApiError(404, null).message, 'The request could not be completed.');
    assert.equal(
      parseApiError(422, bidTotalError).message,
      ': Value error, Total must equal materials + contractor fee + works',
    );
    assert.equal(
      parseApiError(422, quoteLines).message,
      'data.lines.1.quantity: Input should be greater than 0; ' +
        'data.lines.1.unit: String should have at least 1 character; ' +
        'data.lines.1.unit_rate: Input should be a valid decimal',
    );
  });

  it('prefers the 413 fallback over the 5xx fallback and the detail over both', () => {
    assert.equal(legacyMessage(413, null), parseApiError(413, null).message);
    assert.equal(parseApiError(500, { detail: 'Database operation unavailable' }).message, 'Database operation unavailable');
  });
});

describe('object details now read their own message', () => {
  it('the inline logic printed JSON for these; the parser prints the sentence', () => {
    for (const body of [staleRevision, missingDependencies, infeasiblePlan, capacityGone, invalidNumber]) {
      assert.equal(legacyMessage(409, body), JSON.stringify(body.detail));
      assert.equal(parseApiError(409, body).message, body.detail.message);
    }
  });

  it('keeps the status fallback when the object has no usable message', () => {
    assert.equal(parseApiError(422, { detail: { code: 'X' } }).message, 'The request could not be completed.');
    assert.equal(parseApiError(500, { detail: { message: '  ' } }).message, 'The service is temporarily unavailable. Please try again.');
  });
});

describe('field paths', () => {
  it('turns request-body locs into dotted paths and keeps numeric list indices', () => {
    const parsed = parseApiError(422, quoteLines);
    assert.deepEqual(parsed.fields, {
      'data.lines.1.quantity': 'Input should be greater than 0',
      'data.lines.1.unit': 'String should have at least 1 character',
      'data.lines.1.unit_rate': 'Input should be a valid decimal',
    });
    assert.deepEqual(parsed.fieldErrors, [
      { path: 'data.lines.1.quantity', message: 'Input should be greater than 0' },
      { path: 'data.lines.1.unit', message: 'String should have at least 1 character' },
      { path: 'data.lines.1.unit_rate', message: 'Input should be a valid decimal' },
    ]);
    assert.deepEqual(parsed.formErrors, []);
  });

  it('handles lists nested inside lists', () => {
    const parsed = parseApiError(422, evaluation);
    assert.deepEqual(
      parsed.fieldErrors.map(entry => entry.path),
      ['evaluations.0.technical_scores', 'evaluations.0.adjustments.0.amount', 'evaluations.0.adjustments.0.reason'],
    );
    assert.equal(parsed.fields['evaluations.0.technical_scores'], 'Every technical score must be finite and between 0 and 100');
  });

  it('keeps every boq line error, including list items of a list', () => {
    const parsed = parseApiError(422, boqLines);
    assert.deepEqual(Object.keys(parsed.fields), [
      'lines.1.id',
      'lines.1.description',
      'lines.1.quantity',
      'lines.1.dependencies.0',
      'change_summary',
    ]);
  });

  it('cleans required-field messages and the Pydantic value-error prefix', () => {
    const missing = parseApiError(422, projectEmpty);
    assert.equal(missing.fieldErrors.length, 9);
    assert.ok(missing.fieldErrors.every(entry => entry.message === 'This field is required'));
    assert.equal(missing.fields.target_date, 'This field is required');

    const bad = parseApiError(422, projectBad);
    assert.equal(bad.fields.priorities, 'At least one supplier priority must be positive; experience alone is invalid');
    assert.equal(bad.fields['guardrails.max_suppliers'], 'Input should be greater than or equal to 1');
    assert.equal(bad.fields['guardrails.latest_delivery'], 'Input should be a valid date or datetime, input is too short');
    assert.equal(bad.fields.extra, 'Extra inputs are not permitted');
    assert.equal(bad.fields.name, 'String should have at least 3 characters');
    assert.equal(bad.fields.budget, 'Decimal input should have no more than 2 decimal places');
  });

  it('cleans a required message that carries no type', () => {
    const parsed = parseApiError(422, { detail: [{ loc: ['body', 'reason'], msg: 'Field required' }] });
    assert.equal(parsed.fields.reason, 'This field is required');
  });

  it('keeps the first message per path and every message in the ordered list', () => {
    const parsed = parseApiError(422, {
      detail: [
        { type: 'a', loc: ['body', 'reason'], msg: 'First problem' },
        { type: 'b', loc: ['body', 'reason'], msg: 'Second problem' },
        { type: 'c', loc: ['body', 'name'], msg: 'Third problem' },
      ],
    });
    assert.deepEqual(parsed.fields, { reason: 'First problem', name: 'Third problem' });
    assert.deepEqual(
      parsed.fieldErrors.map(entry => entry.message),
      ['First problem', 'Second problem', 'Third problem'],
    );
  });

  it('drops the union branch names Pydantic appends to a loc', () => {
    const parsed = parseApiError(422, schedulePredecessors);
    assert.deepEqual(parsed.fieldErrors, [
      { path: 'activities.0.predecessors.1', message: 'Input should be a valid string' },
      { path: 'activities.0.predecessors.1', message: 'Input should be a valid dictionary' },
    ]);
    assert.deepEqual(parsed.fields, { 'activities.0.predecessors.1': 'Input should be a valid string' });
  });

  it('does not mistake a dictionary key for a union branch', () => {
    const parsed = parseApiError(422, {
      detail: [{ type: 'float_parsing', loc: ['body', 'data', 'criteria', 'landed_cost'], msg: 'Input should be a valid number' }],
    });
    assert.deepEqual(Object.keys(parsed.fields), ['data.criteria.landed_cost']);
  });

  it('accepts a loc that does not start with body', () => {
    const parsed = parseApiError(422, { detail: [{ loc: ['name'], msg: 'Too short' }] });
    assert.deepEqual(parsed.fields, { name: 'Too short' });
  });

  it('does not let a field named like an object prototype member break the lookup', () => {
    const parsed = parseApiError(422, { detail: [{ loc: ['body', 'constructor'], msg: 'Nope' }] });
    assert.equal(fieldError(parsed, 'constructor'), 'Nope');
    assert.equal(fieldError(parseApiError(422, null), 'constructor'), undefined);
    assert.equal(fieldError(parseApiError(422, null), 'toString'), undefined);
  });
});

describe('fieldError, hasFieldErrors and firstErrorPath', () => {
  const parsed = parseApiError(422, quoteLines);

  it('finds an exact path', () => {
    assert.equal(fieldError(parsed, 'data.lines.1.unit'), 'String should have at least 1 character');
  });

  it('finds the first error under a parent path, in server order', () => {
    assert.equal(fieldError(parsed, 'data.lines.1'), 'Input should be greater than 0');
    assert.equal(fieldError(parsed, 'data.lines'), 'Input should be greater than 0');
    assert.equal(fieldError(parsed, 'data'), 'Input should be greater than 0');
  });

  it('does not match a sibling, a partial segment or a child of the lookup', () => {
    assert.equal(fieldError(parsed, 'data.lines.0'), undefined);
    assert.equal(fieldError(parsed, 'data.lines.10'), undefined);
    assert.equal(fieldError(parsed, 'data.line'), undefined);
    assert.equal(fieldError(parsed, 'data.lines.1.unit_rate.extra'), undefined);
    assert.equal(fieldError(parsed, ''), undefined);
  });

  it('prefers an exact match over a deeper one', () => {
    const both = parseApiError(422, {
      detail: [
        { loc: ['body', 'lines', 0, 'unit'], msg: 'Deep problem' },
        { loc: ['body', 'lines', 0], msg: 'Whole line problem' },
      ],
    });
    assert.equal(fieldError(both, 'lines.0'), 'Whole line problem');
  });

  it('reports whether any field is to blame and which one first', () => {
    assert.equal(hasFieldErrors(parsed), true);
    assert.equal(firstErrorPath(parsed), 'data.lines.1.quantity');
    const none = parseApiError(409, { detail: 'Closed project cannot be changed' });
    assert.equal(hasFieldErrors(none), false);
    assert.equal(firstErrorPath(none), null);
  });
});

describe('errors that belong to no field', () => {
  it('whole-model validators land in formErrors without the Pydantic prefix', () => {
    const parsed = parseApiError(422, projectModelError);
    assert.deepEqual(parsed.formErrors, ['Target date must follow project start']);
    assert.deepEqual(parsed.fields, {});
    assert.deepEqual(parsed.fieldErrors, []);
    assert.equal(hasFieldErrors(parsed), false);
    assert.equal(firstErrorPath(parsed), null);

    assert.deepEqual(parseApiError(422, bidTotalError).formErrors, ['Total must equal materials + contractor fee + works']);
  });

  it('separates field errors from form errors in one response', () => {
    const parsed = parseApiError(422, {
      detail: [
        ...missingHeader.detail,
        { type: 'missing', loc: ['body', 'name'], msg: 'Field required', input: {} },
        ...bidTotalError.detail,
      ],
    });
    assert.deepEqual(parsed.fields, { name: 'This field is required' });
    assert.deepEqual(parsed.formErrors, [
      'Idempotency-Key: This field is required',
      'Total must equal materials + contractor fee + works',
    ]);
  });

  it('describes an empty, non-object or unparsable request body', () => {
    assert.deepEqual(parseApiError(422, emptyRequestBody).formErrors, ['A request body is required.']);
    assert.deepEqual(parseApiError(422, arrayRequestBody).formErrors, [
      'Input should be a valid dictionary or object to extract fields from',
    ]);
    const broken = parseApiError(422, brokenJson);
    assert.deepEqual(broken.formErrors, ['The request body is not valid JSON.']);
    assert.deepEqual(broken.fields, {});
  });

  it('treats header and query problems as form errors, never as body fields', () => {
    const header = parseApiError(422, missingHeader);
    assert.deepEqual(header.formErrors, ['Idempotency-Key: This field is required']);
    assert.deepEqual(header.fields, {});
    const query = parseApiError(422, badQuery);
    assert.deepEqual(query.formErrors, ['limit: Input should be a valid integer, unable to parse string as an integer']);
    assert.deepEqual(query.fieldErrors, []);
  });

  it('never repeats ctx values or raw input', () => {
    const secret = 'hunter2-should-never-appear';
    const parsed = parseApiError(422, {
      detail: [
        { type: 'string_too_short', loc: ['body', 'name'], msg: 'String should have at least 3 characters', input: secret, ctx: { min_length: 3, leak: secret } },
        { type: 'value_error', loc: ['body'], msg: 'Value error, Target date must follow project start', input: { token: secret }, ctx: { error: secret } },
        { type: 'missing', loc: ['header', 'X-Thing'], msg: 'Field required', input: secret },
      ],
    });
    assert.ok(!JSON.stringify(parsed).includes(secret));
  });

  it('plain string and object details produce no field or form errors', () => {
    for (const body of [{ detail: 'Project unavailable' }, staleRevision, invalidNumber, capacityGone]) {
      const parsed = parseApiError(409, body);
      assert.deepEqual(parsed.fields, {});
      assert.deepEqual(parsed.fieldErrors, []);
      assert.deepEqual(parsed.formErrors, []);
    }
  });
});

describe('object detail shapes', () => {
  it('stale project revision', () => {
    const parsed = parseApiError(409, staleRevision);
    assert.equal(parsed.message, 'Project changed; reload before continuing');
    assert.equal(parsed.stale, true);
    assert.equal(parsed.currentRevision, 7);
    assert.equal(parsed.conflict, true);
    assert.equal(parsed.code, null);
  });

  it('a revision on a response that is not a conflict is recorded but not stale', () => {
    const parsed = parseApiError(422, staleRevision);
    assert.equal(parsed.stale, false);
    assert.equal(parsed.currentRevision, 7);
  });

  it('other conflicts are not stale', () => {
    for (const detail of [
      'Closed project cannot be changed',
      'Idempotency key was used with a different command',
      'Profile changed; reload',
      'Account is unavailable or already exists',
    ]) {
      const parsed = parseApiError(409, { detail });
      assert.equal(parsed.conflict, true);
      assert.equal(parsed.stale, false);
      assert.equal(parsed.currentRevision, null);
      assert.equal(parsed.message, detail);
    }
  });

  it('ignores a revision that is not a finite number', () => {
    for (const current_revision of ['7', null, Number.NaN, Infinity, {}, []]) {
      const parsed = parseApiError(409, { detail: { message: 'Project changed', current_revision } });
      assert.equal(parsed.currentRevision, null);
      assert.equal(parsed.stale, false);
    }
  });

  it('calculation error with null details', () => {
    const parsed = parseApiError(422, invalidNumber);
    assert.equal(parsed.code, 'INVALID_NUMBER');
    assert.equal(parsed.message, 'q1/price must be a finite number');
    assert.equal(parsed.details, null);
    assert.deepEqual(parsed.violations, []);
  });

  it('calculation error whose details are an excluded list stays in details', () => {
    const parsed = parseApiError(422, emptyCohort);
    assert.equal(parsed.code, 'EMPTY_COHORT');
    assert.deepEqual(parsed.details, [{ id: 'q1', failures: ['eligible'] }]);
    assert.deepEqual(parsed.violations, []);
  });

  it('calculation error whose details are violations exposes them', () => {
    const parsed = parseApiError(422, solverFeasibility);
    assert.equal(parsed.code, 'SOLVER_FEASIBILITY');
    assert.deepEqual(parsed.violations, [
      { code: 'BUDGET', actual: '2500000.00', limit: '2000000.00' },
      { code: 'PACKAGE_ASSIGNMENT', package_id: 'p1', message: 'Exactly one offer from this package must be selected' },
    ]);
    assert.equal(parsed.details, solverFeasibility.detail.details);
  });

  it('engineering review warnings keep both the text and the structured entry', () => {
    const parsed = parseApiError(422, missingDependencies);
    assert.equal(parsed.message, 'Resolve missing dependent items before approval');
    assert.deepEqual(parsed.warnings, ['Dependent item or service is missing', 'Dependent item or service is missing']);
    assert.deepEqual(parsed.warningItems, missingDependencies.detail.warnings);
    assert.notEqual(parsed.warningItems[0], missingDependencies.detail.warnings[0]);
  });

  it('accepts plain string warnings and skips unusable ones', () => {
    const parsed = parseApiError(422, { detail: { message: 'Check', warnings: ['Low margin', 5, null, { x: 1 }, { message: 7 }, '  '] } });
    assert.deepEqual(parsed.warnings, ['Low margin']);
    assert.deepEqual(parsed.warningItems, [{ message: 'Low margin' }]);
  });

  it('infeasible purchase plan keeps the result and exposes its violations', () => {
    const parsed = parseApiError(422, infeasiblePlan);
    assert.equal(parsed.message, 'No portfolio satisfies the approved constraints');
    assert.equal(parsed.result, infeasiblePlan.detail.result);
    assert.deepEqual(parsed.violations, [
      { code: 'BUDGET', actual: '2500000.00', limit: '2000000.00' },
      { code: 'SUPPLIER_LIMIT', actual: 3, limit: 2 },
    ]);
  });

  it('budget or capacity no longer available lists its violations', () => {
    const parsed = parseApiError(409, capacityGone);
    assert.equal(parsed.message, 'Budget or capacity is no longer available');
    assert.equal(parsed.conflict, true);
    assert.equal(parsed.stale, false);
    assert.deepEqual(parsed.violations, [
      { code: 'CAPACITY', capacity_key: 'inverters:kW', selected: '500', reserved: '800', limit: '1000' },
      { code: 'BUDGET', actual: '2500000.00', limit: '2000000.00' },
    ]);
  });

  it('violations beside the message win over those inside the result', () => {
    const parsed = parseApiError(422, {
      detail: { message: 'x', violations: [{ code: 'A' }], result: { violations: [{ code: 'B' }] } },
    });
    assert.deepEqual(parsed.violations, [{ code: 'A' }]);
  });

  it('skips violations without a code and ignores a non-string violation message', () => {
    const parsed = parseApiError(409, {
      detail: { message: 'x', violations: [{ actual: 1 }, 'text', null, { code: '' }, { code: 'BUDGET', message: 5, limit: '1' }] },
    });
    assert.deepEqual(parsed.violations, [{ code: 'BUDGET', limit: '1' }]);
  });

  it('does not let a violation named __proto__ change the prototype', () => {
    const body = JSON.parse('{"detail":{"message":"x","violations":[{"code":"A","__proto__":{"polluted":true}}]}}');
    const parsed = parseApiError(409, body);
    assert.equal(parsed.violations.length, 1);
    assert.equal(Object.getPrototypeOf(parsed.violations[0]), Object.prototype);
    assert.equal(({} as any).polluted, undefined);
  });

  it('a body with warnings but no violations has none', () => {
    assert.deepEqual(parseApiError(422, missingDependencies).violations, []);
  });
});

describe('status flags', () => {
  const flags = ['conflict', 'denied', 'notFound', 'unauthenticated', 'tooLarge', 'rateLimited', 'unavailable'] as const;
  const table: [number, (typeof flags)[number] | null][] = [
    [400, null],
    [401, 'unauthenticated'],
    [403, 'denied'],
    [404, 'notFound'],
    [409, 'conflict'],
    [413, 'tooLarge'],
    [422, null],
    [429, 'rateLimited'],
    [500, 'unavailable'],
    [502, 'unavailable'],
    [503, 'unavailable'],
    [599, 'unavailable'],
  ];
  for (const [status, expected] of table) {
    it(`status ${status}`, () => {
      const parsed = parseApiError(status, null);
      assert.equal(parsed.status, status);
      for (const flag of flags) assert.equal(parsed[flag], flag === expected, `${flag} for ${status}`);
    });
  }

  it('flags do not depend on the body', () => {
    assert.equal(parseApiError(403, { detail: 'Authority was revoked; sign in again' }).denied, true);
    assert.equal(parseApiError(503, { detail: 'Database operation unavailable' }).unavailable, true);
    assert.equal(parseApiError(413, { detail: 'This file is too large. Maximum file size: 5 MB.' }).tooLarge, true);
  });

  it('only a conflict can be stale', () => {
    for (const status of [400, 403, 404, 422, 500]) {
      assert.equal(parseApiError(status, staleRevision).stale, false);
    }
  });
});

describe('request id', () => {
  it('reads the body first', () => {
    assert.equal(parseApiError(409, integrityConflict).requestId, '2f0f6a0e-1111-4c5e-9c1c-aaaaaaaaaaaa');
  });

  it('falls back to the response header', () => {
    assert.equal(parseApiError(500, null, 'header-id').requestId, 'header-id');
    assert.equal(parseApiError(422, projectEmpty, 'header-id').requestId, 'header-id');
  });

  it('prefers the body over the header', () => {
    assert.equal(parseApiError(409, integrityConflict, 'header-id').requestId, '2f0f6a0e-1111-4c5e-9c1c-aaaaaaaaaaaa');
  });

  it('is null when neither is usable', () => {
    assert.equal(parseApiError(500, null).requestId, null);
    assert.equal(parseApiError(500, null, null).requestId, null);
    assert.equal(parseApiError(500, null, '').requestId, null);
    assert.equal(parseApiError(500, { request_id: '' }, '').requestId, null);
  });

  it('ignores a body request id that is not text', () => {
    assert.equal(parseApiError(500, { request_id: 42 }, 'header-id').requestId, 'header-id');
    assert.equal(parseApiError(500, { request_id: { a: 1 } }).requestId, null);
  });
});

describe('garbage never throws', () => {
  const bodies: unknown[] = [
    undefined,
    null,
    '',
    'plain text from a proxy',
    '<html><body>502 Bad Gateway</body></html>',
    0,
    42,
    Number.NaN,
    true,
    false,
    [],
    [1, 2, 3],
    [{ detail: 'inside an array' }],
    {},
    { detail: null },
    { detail: 0 },
    { detail: false },
    { detail: 5 },
    { detail: [] },
    { detail: [null, 5, 'text', [], {}, true] },
    { detail: [{ loc: 'body.name', msg: 'string loc' }] },
    { detail: [{ loc: [null, {}, [], true, undefined], msg: 'odd loc segments' }] },
    { detail: [{ loc: ['body', 'x'], msg: 5 }] },
    { detail: [{ loc: ['body', 'x'] }] },
    { detail: [{ type: 7, loc: ['body', 'x'], msg: 'numeric type' }] },
    { detail: [{ loc: [], msg: 'empty loc' }] },
    { detail: [{ loc: ['body', ''], msg: 'empty segment' }] },
    { detail: { message: 5, code: 7, warnings: 'x', violations: 'y', details: undefined, current_revision: 'NaN' } },
    { detail: { warnings: [[], [[]], { message: [] }], violations: [[], [{}]], result: [] } },
    { detail: { result: { violations: 'no' }, details: 'no' } },
    { detail: { code: ['a'], message: ['b'] } },
    { detail: [[[[[[[[[[['deep']]]]]]]]]]] },
    { detail: { a: { b: { c: { d: { e: {} } } } } } },
    { request_id: null, detail: 'x' },
    { detail: 'x'.repeat(100_000) },
    Object.create(null),
    new Date(0),
    () => 1,
    Symbol('x'),
  ];

  it('returns a usable error for every odd body', () => {
    for (const body of bodies) {
      for (const status of [400, 409, 413, 422, 500]) {
        const parsed = parseApiError(status, body, 'header-id');
        assert.equal(typeof parsed.message, 'string');
        assert.notEqual(parsed.message.trim(), '');
        assert.equal(parsed.status, status);
      }
    }
  });

  it('uses the status fallback when nothing readable arrives', () => {
    for (const body of [undefined, null, '', 'text', 42, true, [], {}, { detail: null }, { detail: 0 }, { detail: [] }, { detail: [null, 5] }]) {
      assert.equal(parseApiError(500, body).message, 'The service is temporarily unavailable. Please try again.');
      assert.equal(parseApiError(413, body).message, 'This file is too large. Choose a file within the size limit shown beside the file picker.');
      assert.equal(parseApiError(400, body).message, 'The request could not be completed.');
    }
  });

  it('survives a body that throws when it is read', () => {
    const hostile = new Proxy(
      {},
      {
        get() {
          throw new Error('boom');
        },
        ownKeys() {
          throw new Error('boom');
        },
      },
    );
    const parsed = parseApiError(500, hostile, 'header-id');
    assert.equal(parsed.message, 'The service is temporarily unavailable. Please try again.');
    assert.equal(parsed.requestId, 'header-id');
    assert.deepEqual(parsed.fields, {});

    const throwingList = {
      get detail() {
        throw new Error('boom');
      },
    };
    assert.equal(parseApiError(404, throwingList).message, 'The request could not be completed.');
  });

  it('keeps its invariants for random nested values', () => {
    // mulberry32: a small deterministic generator so a failure can be reproduced.
    let seed = 20261014;
    const random = () => {
      seed = (seed + 0x6d2b79f5) | 0;
      let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
    const keys = ['detail', 'loc', 'msg', 'type', 'message', 'code', 'details', 'violations', 'warnings', 'result', 'current_revision', 'request_id', 'body', 'constructor', '__proto__', 'x'];
    const scalars: unknown[] = ['body', 'name', 'Field required', 'Value error, x', 'missing', 'json_invalid', 'header', 'constrained-str', 0, 1, -1, 2.5, true, false, null, ''];
    const make = (depth: number): unknown => {
      const roll = random();
      if (depth <= 0 || roll < 0.3) return scalars[Math.floor(random() * scalars.length)];
      if (roll < 0.6) return Array.from({ length: Math.floor(random() * 4) }, () => make(depth - 1));
      const out: Record<string, unknown> = {};
      for (let i = Math.floor(random() * 5); i > 0; i--) out[keys[Math.floor(random() * keys.length)]] = make(depth - 1);
      return out;
    };

    for (let round = 0; round < 3000; round++) {
      const status = [200, 400, 401, 403, 404, 409, 413, 422, 429, 500, 503][Math.floor(random() * 11)];
      const parsed = parseApiError(status, make(5), random() < 0.5 ? 'header-id' : null);
      assert.equal(typeof parsed.message, 'string');
      assert.notEqual(parsed.message, '');
      assert.ok(Array.isArray(parsed.fieldErrors) && Array.isArray(parsed.formErrors));
      assert.ok(Array.isArray(parsed.violations) && Array.isArray(parsed.warnings));
      assert.equal(parsed.warnings.length, parsed.warningItems.length);
      for (const entry of parsed.fieldErrors) {
        assert.notEqual(entry.path, '');
        assert.equal(typeof entry.message, 'string');
        assert.equal(parsed.fields[entry.path] === undefined, false);
      }
      for (const [path, message] of Object.entries(parsed.fields)) {
        assert.equal(typeof message, 'string');
        assert.equal(parsed.fieldErrors.find(entry => entry.path === path)?.message, message);
      }
      assert.ok(parsed.formErrors.every(text => typeof text === 'string' && text !== ''));
      assert.ok(parsed.violations.every(entry => typeof entry.code === 'string' && entry.code !== ''));
      assert.ok(parsed.warnings.every(text => typeof text === 'string'));
      if (parsed.stale) assert.ok(parsed.conflict && parsed.currentRevision !== null);
      assert.equal(parsed.unavailable, status >= 500);
      assert.ok(parsed.requestId === null || typeof parsed.requestId === 'string');
    }
  });
});
