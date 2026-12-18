# V2 solar execution schedule

At contractor award, the API creates a versioned `PROVISIONAL` schedule in the
same transaction as the award. It derives the activities from the selected BOM,
catalog groups, category duration range, project AC capacity, awarded contractor
duration factor, confirmed supplier lead times, project dates, and the
Asia/Kolkata calendar-day planning convention (decision D-10). It does not
authorize purchase orders. Engineering BOQ approval and customer PO release
remain separate prerequisites. Quoted delivery dates are planning inputs until
a PO is released; released terms remain immutable.

## Simulated activity model

`solar-ground-v2.1` has at most 15 stages: engineering/site assessment,
procurement preparation, site clearance, land preparation, foundations,
mounting, modules, DC, inverter, transformer/AC, earthing, monitoring,
electrical testing, final inspection, commissioning. The stage weights in
`app/v2_schedule_templates.py` are simulated calendar-day durations. The full
network has a 99-day baseline critical path. Category minimum and maximum
duration are interpolated using capacity in that category's permitted AC MW
range, then multiplied by the awarded contractor's recorded duration factor.
The factor has a floor of 0.5 before each stage is rounded to a whole day.
Specialist stages appear when matching BOM lines exist; module and
mounting installation also require their physical foundation prerequisites.
Independent civil and electrical work may run in parallel.

Catalog equipment is assigned to the first activity where it is used. Item
specific exceptions place survey services in engineering, testing services and
protection test kits in electrical testing, fencing/security in site clearance,
and cable trenches in DC work. Every selected line appears exactly once. The
awarded contractor can revise activity durations and assignments only after
the customer approves the separate engineering BOQ. Each revision creates a
new schedule version. Previous versions and the customer's original target
remain available for comparison.

## Date and cost calculations

The CPM engine uses finish-to-start dependencies and a calendar-day forward
pass. For V2 forecasts, an unstarted activity cannot precede the reporting
date. A material's earliest readiness is the later of its confirmed quote date
and reporting date plus PO approval, lead, and safety days, followed by staging
days. The resulting activity start and its successor dates move when this
constraint binds. The customer target does not move activities or compress
durations. A separate backward pass from that target exposes latest starts,
finishes and target float. An infeasible target shows the calculated later
completion, delay days, critical activity path, and binding material IDs.

The JIT planning convention is:

```text
planned delivery / required on site = activity start - inspection and staging days
latest PO initiation = planned delivery - lead - safety - approval days
estimated holding cost = selected line value × annual rate × planned holding days / 365
```

The default buffers are two staging days, three safety days, and two PO
approval days. The default annual holding rate is 0.15 and can be changed in
the approved schedule form. Estimates use decimal arithmetic and are separate
from actual holding cost. The app does not record material consumption, so it
does not report actual holding cost or infer actual consumption from delivery.
Overdue planning dates remain visible as alerts; dates are never silently
changed to today. Each material retains the original unconstrained order date
and any readiness shift, even when its feasible planned order date is later.
Physical completion comes only from recorded milestone
events. The awarded contractor can append actual start dates and 0–99%
progress events for activities in the current approved schedule; percentages
cannot decrease and start dates cannot change through a routine progress
update. A recorded milestone supplies the actual finish and 100% completion.
Progress events retain the schedule version that was current when recorded,
and schedule revisions cannot remove an activity with recorded progress.
Material status and quantities come from supplier delivery updates,
contractor receipts and inspections, and released PO data.

After a delivery, receipt, inspection, activity progress, or milestone event,
`GET /execution` exposes the new evidence immediately and marks an older
forecast stale. The contractor can save a revised forecast with a reason even
after a PO is released. That version uses current supplier expected dates,
actual accepted quantities, completed milestone dates, and a labelled linear
remaining-duration assumption for reported activity percentages. A released
order's original delivery term is retained separately from its latest supplier
forecast; the order and its commercial data are never rewritten by a schedule
recalculation. If the remaining delivery date is unconfirmed or past, the
forecast carries an explicit uncertainty. The first approved schedule remains
available as `baseline_schedule` for planned versus actual comparison.

The execution endpoint adds `schedule_versions`, `activity_progress`, and
event-derived `progress`
while retaining its existing response keys. The current `schedule.data` keeps
`inputs`, `result`, `plan_id`, and `simulated`, with `status`, `source_award_id`,
and `assumptions` added. `PROVISIONAL` has `plan_id: null`; `APPROVED` has the
approved engineering plan ID. `POST /orders/prepare` continues to reject a
provisional schedule. No database migration is needed because schedules are
already versioned JSONB records.
