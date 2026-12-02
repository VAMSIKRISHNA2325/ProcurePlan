// Pure parser for failed API responses. No imports and no browser, React or Next dependencies, so it runs
// under `node --test` as well as in the application. lib/api.ts builds every ApiError from parseApiError.
//
// Failure shapes produced by the backend (apps/api/app):
//   { detail: "text" }                                   HTTPException(status, "text"); also main.py handlers,
//                                                        which add request_id next to detail
//   { detail: [{ type, loc, msg, input?, ctx? }] }       FastAPI/Pydantic 422 request validation
//   { detail: { message, current_revision } }            409 stale project revision (core/commands.py)
//   { detail: { code, message, details } }               422 calculation errors (workflow.py mutate)
//   { detail: { message, warnings } }                    422 engineering plan review
//   { detail: { message, result } }                      422 purchase plan without a feasible allocation
//   { detail: { message, violations: [{ code, ... }] } } 409 budget or capacity no longer available
// Empty and non-JSON bodies (proxy failures) arrive as null and use the status fallbacks.

export interface FieldError {
  path: string;
  message: string;
}

/** A failed constraint. Extra keys the server sends (actual, limit, package_id, ...) are preserved. */
export interface Violation {
  code: string;
  message?: string;
  [key: string]: unknown;
}

export interface ParsedError {
  status: number;
  /** Text for a single notice: the server's own text, or the status fallback when it sent none. */
  message: string;
  /** First message per dotted request-body field path, for example data.lines.0.unit_rate. */
  fields: Record<string, string>;
  /** Every field message, in server order. */
  fieldErrors: FieldError[];
  /** Validation messages that belong to no single field (whole-model validators, header or query problems). */
  formErrors: string[];
  code: string | null;
  details: unknown;
  violations: Violation[];
  /** Warning texts. The backend sends objects such as { parent, missing_dependency, message }; see warningItems. */
  warnings: string[];
  /** The warnings as sent, one per entry of `warnings`, so callers can resolve ids to names. */
  warningItems: Record<string, unknown>[];
  result: unknown;
  /** 409 that carries current_revision: the project changed since the caller loaded it. */
  stale: boolean;
  currentRevision: number | null;
  conflict: boolean;
  denied: boolean;
  notFound: boolean;
  unauthenticated: boolean;
  tooLarge: boolean;
  rateLimited: boolean;
  unavailable: boolean;
  requestId: string | null;
}

const TOO_LARGE_MESSAGE = 'This file is too large. Choose a file within the size limit shown beside the file picker.';
const UNAVAILABLE_MESSAGE = 'The service is temporarily unavailable. Please try again.';
const GENERIC_MESSAGE = 'The request could not be completed.';
const INVALID_VALUE_MESSAGE = 'Invalid value';
const REQUIRED_MESSAGE = 'This field is required';

// Request parts other than the JSON body. Their problems are not form fields.
const PARAMETER_LOCATIONS = new Set(['query', 'header', 'path', 'cookie']);

// Pydantic names the failed branch of a union as an extra loc segment, for example "constrained-str" or
// "dict[constrained-str,any]". Real field names are plain identifiers, so these can be told apart.
const UNION_TAG = /^(?:constrained-|function-|lax-or-strict|json-or-python|tagged-union)|[[\]()]/;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function nonEmptyString(value: unknown): string | null {
  return typeof value === 'string' && value.trim() !== '' ? value : null;
}

function fallbackMessage(status: number): string {
  if (status === 413) return TOO_LARGE_MESSAGE;
  return status >= 500 ? UNAVAILABLE_MESSAGE : GENERIC_MESSAGE;
}

function emptyParsed(status: number, requestId: string | null): ParsedError {
  return {
    status,
    message: fallbackMessage(status),
    fields: {},
    fieldErrors: [],
    formErrors: [],
    code: null,
    details: null,
    violations: [],
    warnings: [],
    warningItems: [],
    result: null,
    stale: false,
    currentRevision: null,
    conflict: status === 409,
    denied: status === 403,
    notFound: status === 404,
    unauthenticated: status === 401,
    tooLarge: status === 413,
    rateLimited: status === 429,
    unavailable: status >= 500,
    requestId,
  };
}

function findRequestId(body: unknown, header: string | null | undefined): string | null {
  if (isRecord(body)) {
    const fromBody = nonEmptyString(body.request_id);
    if (fromBody) return fromBody;
  }
  return nonEmptyString(header);
}

/** Light cleanup of a Pydantic message. Only the message text is used, never ctx or input. */
function cleanMessage(type: string, message: string): string {
  if (type === 'missing' || message === 'Field required') return REQUIRED_MESSAGE;
  const stripped = message.replace(/^(?:Value error|Assertion failed),\s*/, '').trim();
  return stripped || INVALID_VALUE_MESSAGE;
}

function segmentsOf(loc: unknown[]): string[] {
  const segments: string[] = [];
  for (const part of loc) {
    if (typeof part === 'number') segments.push(String(part));
    else if (typeof part === 'string' && !UNION_TAG.test(part)) segments.push(part);
  }
  return segments;
}

// The text existing screens already show: "path: message" joined with "; ". The first loc segment (body,
// query, ...) is dropped without looking at it, exactly as the inline logic in api.ts always did.
function legacyLine(loc: unknown[], message: string): string {
  const path = loc
    .slice(1)
    .map(part => (typeof part === 'string' || typeof part === 'number' ? part : ''))
    .join('.');
  return `${path}: ${message}`;
}

function readValidationList(parsed: ParsedError, list: unknown[]): void {
  const lines: string[] = [];
  for (const entry of list) {
    if (typeof entry === 'string') {
      const text = entry.trim();
      if (text) {
        lines.push(text);
        parsed.formErrors.push(text);
      }
      continue;
    }
    if (!isRecord(entry)) continue;
    const loc = Array.isArray(entry.loc) ? entry.loc : [];
    const type = typeof entry.type === 'string' ? entry.type : '';
    const raw = nonEmptyString(entry.msg) ?? INVALID_VALUE_MESSAGE;
    lines.push(legacyLine(loc, raw));
    const text = cleanMessage(type, raw);

    if (type === 'json_invalid') {
      // loc is the character position of the syntax error, not a field.
      parsed.formErrors.push('The request body is not valid JSON.');
    } else if (typeof loc[0] === 'string' && PARAMETER_LOCATIONS.has(loc[0])) {
      const name = segmentsOf(loc.slice(1)).join('.');
      parsed.formErrors.push(name ? `${name}: ${text}` : text);
    } else {
      const path = segmentsOf(loc[0] === 'body' ? loc.slice(1) : loc).join('.');
      if (path) {
        parsed.fieldErrors.push({ path, message: text });
        if (!Object.hasOwn(parsed.fields, path)) parsed.fields[path] = text;
      } else {
        parsed.formErrors.push(type === 'missing' ? 'A request body is required.' : text);
      }
    }
  }
  if (lines.length) parsed.message = lines.join('; ');
}

function readViolations(value: unknown): Violation[] {
  if (!Array.isArray(value)) return [];
  const violations: Violation[] = [];
  for (const entry of value) {
    if (!isRecord(entry)) continue;
    const { code, message, ...rest } = entry;
    if (typeof code !== 'string' || code === '') continue;
    const violation: Violation = { ...rest, code };
    if (typeof message === 'string') violation.message = message;
    violations.push(violation);
  }
  return violations;
}

function readWarnings(parsed: ParsedError, list: unknown[]): void {
  for (const entry of list) {
    const text = typeof entry === 'string' ? entry : isRecord(entry) ? entry.message : undefined;
    if (typeof text !== 'string' || text.trim() === '') continue;
    parsed.warnings.push(text);
    parsed.warningItems.push(isRecord(entry) ? { ...entry } : { message: text });
  }
}

function readObjectDetail(parsed: ParsedError, detail: Record<string, unknown>): void {
  const message = nonEmptyString(detail.message);
  if (message) parsed.message = message;
  parsed.code = nonEmptyString(detail.code);
  parsed.details = detail.details ?? null;
  parsed.result = detail.result ?? null;
  if (Array.isArray(detail.warnings)) readWarnings(parsed, detail.warnings);
  // Violations arrive beside the message (409 budget/capacity), inside the infeasible result (422 purchase
  // plan) or as the details of a SOLVER_FEASIBILITY calculation error. Other details (for example the
  // excluded list of EMPTY_COHORT) have no violation codes and stay in details.
  const resultViolations = isRecord(detail.result) ? detail.result.violations : undefined;
  parsed.violations = [detail.violations, resultViolations, detail.details]
    .map(readViolations)
    .find(found => found.length > 0) ?? [];
  const revision = detail.current_revision;
  if (typeof revision === 'number' && Number.isFinite(revision)) parsed.currentRevision = revision;
}

function inspectBody(parsed: ParsedError, body: unknown): void {
  const detail = isRecord(body) ? body.detail : undefined;
  if (Array.isArray(detail)) {
    readValidationList(parsed, detail);
  } else if (isRecord(detail)) {
    readObjectDetail(parsed, detail);
  } else {
    const text = nonEmptyString(detail);
    if (text) parsed.message = text;
  }
  parsed.stale = parsed.conflict && parsed.currentRevision !== null;
}

/**
 * Turns a failed response into a structured error. Never throws: unknown shapes keep the status fallback.
 * `message` is the same text the inline logic in api.ts produced for strings and validation lists. Where the
 * backend sends an object detail it now reads the object's own `message` instead of printing JSON.
 */
export function parseApiError(status: number, body: unknown, requestIdHeader?: string | null): ParsedError {
  let requestId = nonEmptyString(requestIdHeader);
  try {
    requestId = findRequestId(body, requestId);
    const parsed = emptyParsed(status, requestId);
    inspectBody(parsed, body);
    return parsed;
  } catch {
    return emptyParsed(status, requestId);
  }
}

type FieldSource = Pick<ParsedError, 'fields' | 'fieldErrors'>;

/** Message for a field: an exact path match, else the first message under it (lines.0 finds lines.0.quantity). */
export function fieldError(parsed: FieldSource, path: string): string | undefined {
  if (Object.hasOwn(parsed.fields, path)) return parsed.fields[path];
  const prefix = `${path}.`;
  return parsed.fieldErrors.find(entry => entry.path.startsWith(prefix))?.message;
}

export function hasFieldErrors(parsed: FieldSource): boolean {
  return parsed.fieldErrors.length > 0;
}

/** Path of the first field the server rejected, in server order; null when no field is to blame. */
export function firstErrorPath(parsed: FieldSource): string | null {
  return parsed.fieldErrors[0]?.path ?? null;
}
