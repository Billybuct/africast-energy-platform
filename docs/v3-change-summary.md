# V3 change summary

> **Historical release record.** References to `verify_package.py`, `package-manifest.json`, `V2_BASELINE/` and `V3_BASELINE/` describe the original V3 release archive. Those archive-only recovery files are not included in this source snapshot.

Baseline: the V2 package of 3 November 2026 (backend 1.2.0). This release: backend 1.3.0.
Paths are relative to the package root. The files below are the complete list of changes;
every other file is byte-identical to the V2 package.

## 1. Not changed

Optimisation model and constraints (`国赛调研/energy_v3_20261102/constraint_model.py`, `stable_dispatch.py`),
the runtime and forecasting code, frozen models, input data, research outputs, existing Python tests and the
four original JavaScript test groups. No calculation result differs from V2 (the solver is time limited, so the
estimated cost of a plan can vary by a few dollars between runs, as before).

## 2. Backend (`AfriCast_Product_MVP/server/`)

| File | Change |
|---|---|
| `energy.py` | New table `energy_selections` (append-only, owner scoped) and `select()`. Reviews accept structured `checks` (equipment, fuel, water); the nullable column is added to existing databases in place. The plan record now also returns `selection`, `events`, `review_state` and `outstanding`. Calculation timeout raised from 35 to 90 seconds so that a cold start does not fail. A request that arrives while another calculation runs now waits for its turn (up to 120 seconds) instead of failing at once with "busy". |
| `energy_events.py` (new) | Derives, from the saved numerical snapshot and the stored reviews, the lowest state of charge, diesel and water-treatment windows, solver limit, forecast fallback hours, infeasibility, the review state and the outstanding actions, with wording in Chinese and English. Nothing is stored; everything is recomputed on read. |
| `energy_api.py` | `POST /api/energy/selections`. `POST /api/energy/reviews` accepts `checks`. `GET /api/energy/evidence` accepts `lead_hours`, `split`, `method`, `baseline`. HTTP 409 for an infeasible plan. |
| `energy_report.py` | The handover report lists the selection rationale, the structured checks per review, the important windows and the outstanding actions (both languages, escaped). |
| `energy_assistant.py` | Questions about the lowest battery level, diesel or water treatment are answered from the derived events. The read-only `energy_plan` tool also returns `events`. Selected-hour answers never print `-0.00`. |
| `energy_evidence.py` | Validated evidence filters. Every 95% interval states whether it is above zero, includes zero or is below zero, with ready wording. |
| `main.py` | Version 1.3.0. |

Access rules: selections are rejected with 403 for the gateway role `viewer`, exactly like reviews.
Selections and reviews honour the `Idempotency-Key` header already used by the interface, so a repeated request
is stored once and a key reused with a different body is rejected with 409.

## 3. Frontend (`AfriCast_Product_MVP/static/`)

| File | Change |
|---|---|
| `energy.js` | One coordinated current-plan transition (calculation, restoration and adoption), adoption with stale-response protection, structured reviews with safe retry, and read-back of the derived handover state after a review is saved. |
| `energy-workspace.js` | Adopt control and rationale per comparison row, two-plan selectors and difference table, review state, critical events and outstanding actions on the overview and the review page, evidence filters with the two new charts, initial SOC on the dispatch SOC chart. |
| `energy-charts.js` | Shared interval time axis (power as steps, SOC at interval ends with an initial point), same-condition validation and overlay charts for two plans, interval chart and error-by-lead chart, event, summary and filter helpers. |
| `energy.html`, `energy.css` | Containers, bilingual labels, filters, event lists; the two evidence charts scroll horizontally on narrow screens. |

## 4. Tests added (`AfriCast_Product_MVP/tests/`)

| File | Content |
|---|---|
| `test_energy_selection.py` | Selection records, ownership, infeasible and limited plans, structured checks, in-place migration, API access rules, idempotency, report content |
| `test_energy_events.py` | Derived events, review state, outstanding actions, wording, assistant answers, report sections |
| `test_energy_evidence_filters.py` | Evidence filters and interval readings |
| `test_energy_queue.py` | Overlapping calculations wait for each other; the wait is limited; the lock is released after a failure |
| `test_v3_frontend.cjs`, `helpers/` | Adoption, restoration, races, comparison validation, structured reviews against a contract mock |
| `test_v3_insights.cjs` | Event, action and filter helpers, interval time axis, new charts, page structure |
| `test_v3_handover_state.cjs` | Handover state is read back from the server after a review |
| `test_number_format.cjs` | A value that rounds to zero is never shown as `-0` |
| `browser/` | Optional Chromium scenarios against a contract mock and a V2 smoke test (need `npm` and a Chromium download; not part of `verify_package.py`) |

## 5. Packaging

- `setup.cmd` selects the Python 3.12 launcher when it exists.
- `verify_package.py` also runs the new JavaScript test groups and the V3 workflow.
- `package-manifest.json` and `verification.json` are regenerated for this release.
- `V2_BASELINE/` is new: the original bytes of the 15 changed files, the V2 manifest and `restore_v2.py`, so that the V2 package
  can be rebuilt from this release (see `V2_BASELINE/RESTORE.md`).
- `README.md` and `AfriCast_Product_MVP/README.md` describe V3. `HANDOFF.md` is the original specification and still describes V2 as its baseline.

## 6. Database

Existing `energy.sqlite3` files keep working: `energy_selections` is created if missing and
`energy_reviews.checks` is added if missing. Old plans and old reviews load with `selection: null` and `checks: null`.
