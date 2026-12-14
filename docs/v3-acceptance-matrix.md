# Acceptance matrix

Requirements are taken from `HANDOFF.md` section 8 (V3 objectives) and section 9 (testing and acceptance).

Evidence types:

- **U**: automated Python test (unit or API).
- **J**: automated JavaScript test (unit tests and tests against a contract mock).
- **B**: real browser check against the real backend (Chromium-based browser pane, real reference calculation).

Status: **Met**, **Partly** (what is missing is stated) or **Not met**.

## P0-A. Unified current plan and adoption

| Requirement | Status | Evidence |
|---|---|---|
| Header, conditions, charts, assistant, review and report refer to the adopted plan | Met | B: header, charts, report link, assistant history after refresh. J: conditions form, assistant view, review form, export links, stored plan reference |
| Infeasible results cannot be adopted; limited results show gap and quality | Met | U: HTTP 409. J: rejection before the request. B: a "solver limited" plan (gap 2.05%) adopted, badge and stored quality shown. None of the real calculations run in the browser was infeasible, so that branch has no browser evidence |
| Late responses cannot overwrite the adopted plan or changed inputs | Met | J: late calculation, assistant, review and history responses; edits during adoption. No browser evidence |
| Refresh restores the adopted plan and rationale within the valid session | Met | B |
| Selection records are separate from numerical snapshots; existing reviews stay traceable | Met | U: packet unchanged after selection and review; reviews bound to plan id and input fingerprint |

## P0-B. Two-plan trajectory comparison

| Requirement | Status | Evidence |
|---|---|---|
| Date, load, initial SOC and facility assumptions match before a comparison is labelled same-condition | Met | J: mismatches of date, timezone, case, load, SOC, scope, assumptions and timeline are refused |
| Shared time and value axes with clear legends | Met | J, B |
| Differences come from the two saved packets and can be recomputed from the hourly details | Met | J, B: cost and reserve from the snapshots, diesel and water energy as sums of the hourly power |
| 24-hour historical execution stays separate from 48-hour plans | Met | J: replay data is refused; B: replay has its own tab |

## P1-A. Operating summary and critical events

| Requirement | Status | Evidence |
|---|---|---|
| Each statement links to a plan and interval; selecting it aligns the three charts | Met | B: the three charts highlight the same interval; every event shows the plan id and the interval |
| Values come from saved results; infeasibility, missing data and solver limits have wording | Met | U: events are derived from the snapshot. B: solver-limit wording. Infeasibility and fallback wording: U and J only |
| Event questions cite the actual values | Met | U, B: lowest battery level, diesel windows and the selected hour |
| Initial SOC boundary; start condition distinguished from end-of-interval SOC | Met | J, B |
| Diesel windows from aggregated power; no per-generator start claims | Met | By design; U |
| Locate identifiable missing-input events | Partly | Only the count of fallback hours exists in the snapshot; no interval can be shown |

## P1-B. Structured reviews and shift handover

| Requirement | Status | Evidence |
|---|---|---|
| Old records without the new fields load and export | Met | U: database created before V3 is migrated in place |
| Checks, people and timestamps are plan-bound and restore after refresh | Met | U: storage and binding. J: restoration. B: checks stored on the server |
| Overview distinguishes pending review, additional data required and completed | Met | B |
| Repeated clicks, language changes and retries keep records consistent | Met | J: retry and language change. U: idempotency (same key stored once, other body rejected) |
| Both report languages include inputs, rationale, quality, checks and outstanding actions | Met | B (English and Chinese); U |

## P2. Data and model interpretation

| Requirement | Status | Evidence |
|---|---|---|
| Source cards linked to the current snapshot | Partly | Initialisation, assumed availability and the Fengyun state come from the snapshot; model hash and input fingerprint are shown. No further per-source usage state |
| Trace model hash, initialisation and assumed availability of the current result | Met | B |
| Existing CSVs for 1, 3, 6, 24 and 48 hour leads and the validation, July and August windows | Met | U, B |
| Keep sample counts, target-day counts and 95% intervals; explain intervals crossing zero | Met | B: counts on every row, position and wording for every interval |
| Source-integration states match the runtime and verification records | Met | B: Fengyun shown as pending; the snapshot field `fengyun_used` decides |

## Section 9 browser scenarios

| Scenario | Status | Evidence |
|---|---|---|
| Default calculation, changed load, five-method comparison, daily replay, selected-hour question | Met | B |
| Consistent state after adoption, refresh and report generation | Met | B |
| Input change during a calculation: stale response rejected | Met | J only |
| Correct review states and duplicate-submission protection | Met | B (states), J and U (protection) |
| Missing research files, calculation failures, no model key, network errors | Met | U and J; B for the missing model key (local explanation) |
| English, Chinese and a narrow viewport without whole-page horizontal overflow | Met | B at 375 px (the narrowest preset available; the handoff names 390 px) for all five sections; the 390 px browser suite was not re-run |
| Restrictions on unauthorised and cross-owner access | Met | U; B: a request without the session cookie receives 401 for plan, report and selection |

## Not covered by this release

Installation on a second machine, Linux deployment, site pilot stages and the other items listed in `V3_REMAINING_ISSUES.md`.
