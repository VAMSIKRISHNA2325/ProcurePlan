# ProcurePlan Solar UI style guide

Status: working contract for the UX overhaul, following D-19. The direction is plain, generic and usable, with system fonts, borders instead of shadows, one accent colour, and clear type hierarchy. This guide fixes the tokens, class names and markup patterns so that the planned stylesheet (`apps/web/app/styles/`), component kit (`apps/web/components/kit/`) and shell (`components/shell.tsx`) can be built independently and stay consistent. Everything that is not a number or a name here is a judgment call for the implementer; record deviations in this file.

## Principles

1. Content first: no decorative artwork, gradients, animation (other than `prefers-reduced-motion`-safe focus and open/close), or marketing headlines. Headings name the task or the thing ("Engineering plan", "Supplier offers").
2. One primary action per view; secondary actions look secondary; destructive actions are labelled and confirmed.
3. Every state is visible: loading, empty, error, success, waiting, disabled-with-reason.
4. Colour never carries meaning alone: status badges, errors and required fields always include text.
5. Readable at arm's length: body 16 px, tables 14 px, nothing below 12 px.

## Tokens (CSS custom properties on `:root`; hex or `rgb()` only, because the automated contrast checker cannot parse `oklch()` or `color-mix()`)

| Token | Value | Use |
| --- | --- | --- |
| `--color-bg` | `#f8fafc` | page background |
| `--color-surface` | `#ffffff` | cards, bars, inputs |
| `--color-surface-muted` | `#f1f5f9` | table headers, quiet panels |
| `--color-border` | `#d1d5db` | default borders |
| `--color-border-strong` | `#6b7280` | input borders, button outlines (3:1 against white) |
| `--color-text` | `#111827` | body text |
| `--color-text-muted` | `#4b5563` | secondary text (7.5:1 on white) |
| `--color-primary` | `#1d4ed8` | primary buttons, links, active nav |
| `--color-primary-hover` | `#1e40af` | hover and pressed |
| `--color-primary-soft` | `#eff6ff` | selected rows, info backgrounds |
| `--color-on-primary` | `#ffffff` | text on primary |
| `--color-focus` | `#1d4ed8` | 2 px focus ring, 2 px offset |
| `--color-success` / `--color-success-bg` / `--color-success-border` | `#166534` / `#f0fdf4` / `#86efac` | done, approved |
| `--color-warning` / `--color-warning-bg` / `--color-warning-border` | `#854d0e` / `#fefce8` / `#facc15` | waiting, attention, overdue soon |
| `--color-danger` / `--color-danger-bg` / `--color-danger-border` | `#b91c1c` / `#fef2f2` / `#fca5a5` | errors, blocked, overdue |
| `--color-info` / `--color-info-bg` / `--color-info-border` | `#1e40af` / `#eff6ff` / `#93c5fd` | neutral information |
| `--space-1` … `--space-12` | 4, 8, 12, 16, 20, 24, 32, 40, 48 px (steps 1–6 then 8, 10, 12 in 4 px multiples) | spacing; use tokens, not literals |
| `--radius` | `6px` | cards, inputs, buttons |
| `--font` | `system-ui, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif` | all text |
| `--mono` | `ui-monospace, Consolas, 'Liberation Mono', monospace` | audit data only |
| `--topbar-height` | `56px` | top bar |
| `--content-width` | `1200px` | max content width |

Type scale (the only sizes allowed): `--text-xs` 12 px (captions, badges), `--text-sm` 14 px (tables, secondary text, labels), `--text-md` 16 px (body, inputs, buttons), `--text-lg` 18 px (card titles, project card name), `--text-xl` 20 px (section titles), `--text-2xl` 24 px (dialog and stage titles), `--text-3xl` 28 px (page title). Weights 400 and 600 only. Line height 1.5 for text, 1.3 for headings. Numbers in tables use `font-variant-numeric: tabular-nums`.

Hierarchy that must stay strictly decreasing on cards: project name 18 px, current step 16 px, location 14 px, label 12 px.

## Layout

- Top bar (`--topbar-height`, white, 1 px bottom border) with the content area below: centered column, `max-width: var(--content-width)`, side padding 24 px (16 px under 720 px), page top padding 24 px. No left sidebar, no footer slogan.
- Breakpoints: 1024 px (top navigation collapses into a menu button) and 720 px (tables stack, forms single column, controls 44 px, side padding 16 px). Design mobile-first; nothing may cause horizontal page scroll from 320 px up. Wide tables scroll inside their own wrapper only when stacking is unsuitable.
- Vertical rhythm: 24 px between cards, 16 px between a heading and its content, 12 px between related fields.
- Forms are one column up to 720 px and may use two columns above; labels sit above inputs.

## Class and markup contract

Class names below are the public contract between stylesheet and components. The legacy names used by screens that have not been rebuilt yet (`.button`, `.panel`, `.field`, `.notice`, `.status`, `.table-scroll`, `.details`, `.page-heading`, `.eyebrow`, `.dialog`, …) must keep working and look consistent with the new system until Phase 8 removes them; the stylesheet owner inventories every `className` in `apps/web` and styles all of them.

| Component (file in `components/kit/`) | Markup |
| --- | --- |
| Page header | `<header class="page-header"><nav class="breadcrumb" aria-label="Breadcrumb"><ol><li><a>…</a></li><li aria-current="page">…</li></ol></nav><div class="page-header-main"><div><h1>…</h1><p class="page-description">…</p></div><div class="page-actions">…</div></div></header>` |
| Card | `<section class="card" aria-labelledby=…><header class="card-header"><div><h2 class="card-title">…</h2><p class="card-description">…</p></div><div class="card-actions">…</div></header><div class="card-body">…</div><footer class="card-footer">…</footer></section>`; variants `card-tone-warning`, `card-tone-success`, `card-tone-info`, `card-tone-danger` add a 4 px left border and tinted header |
| Buttons | `.btn` with `.btn-primary`, `.btn-secondary`, `.btn-danger`, `.btn-text`; sizes `.btn-sm`; `.btn-block`; loading state sets `aria-busy="true"` and keeps the label |
| Status badge | `<span class="badge badge-neutral|info|success|warning|danger"><span class="badge-mark" aria-hidden="true"></span>Label</span>` (labels and tones come from `lib/vocabulary.ts`) |
| Notice | `<div class="notice notice-info|success|warning|danger" role="status|alert"><span class="notice-icon" aria-hidden="true"></span><div class="notice-body"><strong class="notice-title">…</strong><p>…</p></div><div class="notice-action">…</div></div>` |
| Data table | `<div class="table-wrap"><table class="data-table"><caption class="sr-only">…</caption><thead><tr><th scope="col">…</th></tr></thead><tbody><tr><td data-label="Supplier">…</td></tr></tbody></table></div>`; under 720 px each row becomes a card and `td::before` shows `data-label` |
| Summary list | `<dl class="summary-list"><div><dt>Budget</dt><dd>₹5,00,00,000</dd></div>…</dl>`; two columns above 720 px |
| Disclosure | `<details class="disclosure"><summary>…</summary><div class="disclosure-body">…</div></details>` |
| Stepper | `<nav aria-label="Project stages"><ol class="stepper"><li class="stepper-item is-done|is-current|is-upcoming"><a|span class="stepper-link" aria-current="step">…</a></li></ol></nav>`; numbered markers, links only for reached stages; under 720 px shows "Step 3 of 6 · Engineering" with the list in a disclosure |
| Empty state | `<div class="empty-state"><h3>…</h3><p>…</p><div class="empty-actions">…</div></div>` |
| Project card | `<li class="project-card"><article><h3 class="project-card-title"><a>…</a></h3><p class="project-card-location">…</p><div class="project-card-step"><span>Current step</span><p>…</p></div><div class="project-card-actions">…</div></article></li>` inside `<ul class="project-grid">` (responsive auto-fill grid, min column 280 px) |
| Field | `<div class="field"><label class="field-label" for=…>…<span class="field-required">(required)</span></label><p class="field-hint" id=…>…</p><input class="input" aria-describedby=…><p class="field-error" id=… role="alert">…</p></div>`; inputs `.input`, `.select`, `.textarea`, checkbox and radio `.choice` with a 44 px hit area |
| Dialog | `<div class="dialog-backdrop"><section class="dialog" role="dialog" aria-modal="true" aria-labelledby=…><header class="dialog-header"><h2>…</h2><button class="btn btn-text" aria-label="Close dialog">…</button></header><div class="dialog-body">…</div><footer class="dialog-footer">…</footer></section></div>`; the body scrolls, header and footer stay visible, backdrop covers the viewport |
| Top bar | `<header class="topbar"><div class="topbar-inner"><a class="topbar-brand">…</a><nav class="topnav" aria-label="Primary navigation"><a class="topnav-link" aria-current="page">…</a>…</nav><div class="topbar-right"><label class="sr-only" for=…>Choose assigned workspace</label><select class="select workspace-select">…</select><div class="account-menu">…</div></div><button class="menu-button" aria-expanded aria-controls>Menu</button></div></header>` |
| Utilities | `.sr-only`, `.skip-link`, `.muted`, `.numeric`, `.stack` (vertical gap), `.cluster` (wrapping row), `.grid-2` |

## Interaction and accessibility

- Visible keyboard focus on every interactive element (2 px ring, offset 2 px); skip link first in the tab order; landmark roles for header, nav, main.
- Hit areas: 44 × 44 px under 720 px, at least 40 px tall on desktop; adjacent targets 8 px apart.
- Dialogs trap focus, close on Escape, return focus to the trigger, and never close while a request is running.
- Errors: summary at the top of a form (links to fields), inline message under the field with `role="alert"`, text plus icon.
- Live updates (saved, loaded) use `role="status"`; blocking errors use `role="alert"`.
- Respect `prefers-reduced-motion`; no autoplay, no timers that change content.
- Contrast: text 4.5:1, large text and UI borders 3:1. Verify with the contrast sampler in `tests/e2e/test_workspaces.py` after colour or state changes.

## Content rules

Plain English, sentence case, no exclamation marks or emoji. Buttons say what happens ("Submit for technical review"), not "Submit" or "OK". Status words come from `lib/vocabulary.ts`. Names, never IDs (see `lib/names.ts`). Money, dates, quantities and units come from `lib/format.ts`. Simulated data keeps its "Simulated" badge.
