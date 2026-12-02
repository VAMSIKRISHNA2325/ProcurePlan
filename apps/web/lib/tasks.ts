// Contract for the server-computed task lists (docs/UX_TASK_CONTRACT.md).
// GET /api/v1/projects/{id}/tasks returns ProjectTasks; GET /api/v1/tasks returns HomeTasks.
// Keys are the single source of truth shared with the backend: a backend test compares the sets below with
// the keys emitted by apps/api/app/modules/tasks.py, and lib/vocabulary.test.ts requires copy for every key.
// Pure types and constants only: no imports, runnable under `node --test`.

export const STAGE_KEYS = ['brief', 'contractor', 'engineering', 'suppliers', 'orders', 'complete'] as const;
export type StageKey = (typeof STAGE_KEYS)[number];

/** Stages that have their own page. `complete` is a terminal state shown on the Now page, not a page. */
export const PAGE_STAGE_KEYS = ['brief', 'contractor', 'engineering', 'suppliers', 'orders'] as const;
export type PageStageKey = (typeof PAGE_STAGE_KEYS)[number];

export const RELATIONSHIPS = ['owner', 'reviewer', 'contractor', 'invited_contractor', 'supplier', 'none'] as const;
export type Relationship = (typeof RELATIONSHIPS)[number];

export const RECORD_KINDS = [
  'project', 'tender', 'bid', 'boq', 'schedule', 'rfq', 'quote', 'run', 'portfolio', 'po', 'receipt', 'amendment', 'profile',
] as const;
export type RecordKind = (typeof RECORD_KINDS)[number];

/** Keys of things the signed-in membership can do now. The prefix is always the stage page where the work happens. */
export const TASK_KEYS = [
  'brief.submit',
  'contractor.run_shortlist',
  'contractor.invite',
  'contractor.submit_proposal',
  'contractor.evaluate',
  'contractor.award',
  'contractor.decide_no_qualifying',
  'engineering.submit_plan',
  'engineering.review',
  'engineering.approve',
  'engineering.set_schedule',
  'suppliers.request_quotes',
  'suppliers.submit_quote',
  'suppliers.reply_negotiation',
  'suppliers.weight_criteria',
  'suppliers.rank_offers',
  'suppliers.propose_plan',
  'suppliers.review_disclosure',
  'suppliers.approve_plan',
  'orders.prepare',
  'orders.release',
  'orders.acknowledge',
  'orders.update_progress',
  'orders.record_receipt',
  'orders.inspect',
  'orders.close',
  'orders.review_amendment',
  'orders.approve_amendment',
  'orders.confirm_completion',
] as const;
export type TaskKey = (typeof TASK_KEYS)[number];

/** Keys of things the membership is waiting on someone else for. */
export const WAITING_KEYS = [
  'contractor.wait_for_proposals',
  'contractor.proposal_submitted',
  'contractor.wait_for_evaluation',
  'contractor.not_selected',
  'engineering.wait_for_plan',
  'engineering.wait_for_review',
  'engineering.wait_for_approval',
  'suppliers.wait_for_requests',
  'suppliers.wait_for_offers',
  'suppliers.wait_for_plan',
  'suppliers.quote_submitted',
  'suppliers.wait_for_review',
  'suppliers.wait_for_approval',
  'orders.wait_for_orders',
  'orders.wait_for_release',
  'orders.wait_for_acknowledgement',
  'orders.wait_for_delivery',
  'orders.wait_for_receipt',
  'orders.wait_for_amendment_review',
  'orders.wait_for_amendment_approval',
  'orders.wait_for_closure',
  'orders.wait_for_completion',
] as const;
export type WaitingKey = (typeof WAITING_KEYS)[number];

/** Organization-level (not project-level) work for administrators. */
export const ORGANIZATION_TASK_KEYS = ['admin.verify_profile', 'admin.assign_reviewer'] as const;
export type OrganizationTaskKey = (typeof ORGANIZATION_TASK_KEYS)[number];

export const PARTY_ROLES = ['customer', 'contractor', 'supplier', 'reviewer'] as const;
export type PartyRole = (typeof PARTY_ROLES)[number];

/** The record a task or wait is about. `label` follows the label formats in docs/UX_TASK_CONTRACT.md. */
export interface TaskRecord {
  kind: RecordKind;
  id: string;
  version: number | null;
  label: string;
}

export interface Task {
  key: TaskKey;
  /** Page stage where the work happens (always the key prefix). */
  stage: PageStageKey;
  record: TaskRecord | null;
  /** How many items the task covers, e.g. draft orders to release. At least 1. */
  count: number;
  due_at: string | null;
  overdue: boolean;
}

export interface WaitingParty {
  role: PartyRole;
  /** Null unless the viewer may already see that organization's name through an existing authorized endpoint. */
  org_name: string | null;
  /** Number of parties of that role the wait covers (for example suppliers yet to quote). At least 1. */
  count: number;
}

export interface Waiting {
  key: WaitingKey;
  stage: PageStageKey;
  party: WaitingParty | null;
  record: TaskRecord | null;
  /** When the wait began (creation time of the record the other party must act on). */
  since: string | null;
  due_at: string | null;
  overdue: boolean;
}

export interface ProjectTasks {
  project_id: string;
  project_revision: number;
  /** Current stage for the stepper, derived from sub-records rather than the forward-only project status. */
  stage: StageKey;
  terminal: 'completed' | 'cancelled' | null;
  relationship: Relationship;
  /** Ordered by urgency: overdue first, then earliest due_at, then catalog order. */
  tasks: Task[];
  waiting: Waiting[];
}

export interface HomeTask extends Task {
  project_id: string;
  project_name: string;
}

export interface HomeWaiting extends Waiting {
  project_id: string;
  project_name: string;
}

export interface OrganizationTask {
  key: OrganizationTaskKey;
  count: number;
}

export interface HomeTasks {
  tasks: HomeTask[];
  waiting: HomeWaiting[];
  /** Empty for every role except administrators. */
  organization_tasks: OrganizationTask[];
}

export function stagePageOf(key: string): PageStageKey | null {
  const prefix = key.split('.')[0];
  return (PAGE_STAGE_KEYS as readonly string[]).includes(prefix) ? (prefix as PageStageKey) : null;
}
