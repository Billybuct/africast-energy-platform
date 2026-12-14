# V3 API contract

Status: implemented. Backend: sections 1 to 3, 6 to 13. Frontend: section 4 (adoption with rationale, two-plan overlays,
structured reviews, critical events, outstanding actions and evidence filters).
Based on the V2 package of 3 November 2026.
Rule: no change to calculations, constraints or frozen results.

## Facts this contract relies on (verified in code)

- Every plan, including each of the five comparison plans, is already stored server-side
  by `POST /api/energy/plans` (table `energy_plans`, owner = session actor).
  Adopting a comparison result therefore only needs its `plan_id`.
- Reading another owner's plan returns 404.
- Mutating requests need the session cookie and a matching `Origin`.
- Reviews are editor-only: `POST /api/energy/reviews` returns 403 for gateway role `viewer`.
  Through the gateway, any POST other than plans / assistant / model-settings is already editor-only.
- `Review` and `Scenario` request models use `extra='forbid'`: new fields must be added to the model.
- `energy.js` keeps the current plan in a closure and exposes no function to replace it.

## 1. Selection record (backend)

`POST /api/energy/selections`

Request: `{ "plan_id": "<uuid>", "rationale": "<1..1000 chars>" }`

Access: same rule as reviews. Rejected with 403 when the request carries gateway role `viewer`
(`x-afri-gateway-role`). Direct local access has no gateway role and is allowed, exactly like reviews today.

Success 200:
```json
{ "selection_id": 1, "plan_id": "...", "input_hash": "...", "rationale": "...",
  "quality": "converged|limited", "mip_gap": 0.0156, "created_at": "ISO-8601 UTC" }
```

Errors (detail is a string, as `energy.js` request() expects):
- 404 plan not found or not owned by the caller
- 409 plan is not feasible (`packet.feasible` false or `packet.plan` null): cannot be adopted
- 400 / 422 empty or too long rationale

Storage: NEW table `energy_selections` (id, actor, plan_id, input_hash, rationale, created_at).
The numerical packet in `energy_plans` is never modified.

`GET /api/energy/plans/{id}` gains a field `selection`: latest selection for that plan or `null`.
Old plans without a selection must still load.

## 2. Structured review checks (backend)

`POST /api/energy/reviews` accepts an optional field
`checks: { "equipment": bool, "fuel": bool, "water": bool }`.
Stored in a new nullable column `checks` (JSON text) of `energy_reviews`.
Reviews returned by `POST /api/energy/reviews` and `GET /api/energy/plans/{id}` carry `checks` (`null` when none were sent or for old rows).
All three keys are required when `checks` is sent; values must be real booleans.
The existing note text behaviour stays valid (frontend currently prepends the checks to the note).

## 3. Report (backend)

`GET /api/energy/plans/{id}/report?lang=zh|en` additionally shows, when present:
the selection rationale (escaped), the three checks with reviewer and timestamp.
Old plans without these fields must render as before.

## 4. Frontend behaviour

- Add an "Adopt this plan" action on a comparison row (feasible only; show gap when `limited`).
- After a successful adopt, re-read the plan and make it the single current plan:
  header, conditions form, charts, assistant, review form, report link, `localStorage`.
  `energy.js` must expose one function for this (for example `window.EnergyApp.adopt(record)`).
- Late responses from earlier requests must not overwrite the adopted plan
  (reuse the existing `revision` guard).
- Two-plan overlay: only when date, load factor and initial SOC are equal for both plans.
- Rationale input: a text field (1..1000 chars) next to the adopt action; the adopted rationale
  is shown again after refresh from `plan.selection`.
- Review form: send the three site checks as the structured `checks` field (keep the note text
  working as before) and show review state from `plan.reviews[*].status` and `checks`.
- Frontend tests (`tests/*.cjs`) are owned by the frontend developer; they must keep passing.

## 5. Acceptance (HANDOFF.md section 8; see V3_ACCEPTANCE_MATRIX.md for the evidence)

- Infeasible results cannot be adopted; limited results show gap and quality.
- Refresh restores the adopted plan and rationale within the valid session.
- Old records without new fields load and export.
- Existing tests keep passing; new tests added for each new behaviour.

## 6. Derived plan fields (backend, additive)

`POST /api/energy/plans` and `GET /api/energy/plans/{id}` return three more fields. They are derived on
every read from the saved numerical snapshot, reviews and selection. They are never stored, so they cannot
disagree with the plan. Existing fields are unchanged.

`review_state`: `"pending"` (no review), `"needs_data"` (latest review asks for more data) or
`"reviewed"` (latest review is complete). Use it for the overview review status.

`events`: ordered list. Warnings come first, then plan facts. Every item has `type` and a ready-made
`text: {"zh": "...", "en": "..."}`; show `text` instead of writing new wording.

| `type` | Extra fields |
|---|---|
| `infeasible` | none |
| `solver_limited` | `mip_gap` |
| `forecast_fallback` | `hours` (count only; the affected hours are not recorded in the snapshot) |
| `minimum_soc` | `index`, `time`, `soc`, `reserve_hours` |
| `diesel_window` | `start_index`, `end_index`, `start_time`, `end_time`, `hours`, `peak_kw`, `energy_kwh` |
| `water_window` | same fields as `diesel_window` |

Time semantics: plan rows are hourly and each row `time` is the START of its hour. `index` values point into
`packet.plan.hourly`, so a click on an event can select that row. Power values are averages over the hour.
The state of charge of a row is the energy at the END of that hour (the solver balance is
`energy[t] = energy[t-1] + charge - discharge`); the initial SOC is the condition before row 0.
For a window, `end_index` is the last active row; the window ends one hour after `end_time`.
Diesel power is aggregated over both units, so only generation windows are reported, never single-unit starts.

`outstanding`: list of what a handover still has to resolve, each with `code`, `text` and optional values:
`adopt_plan`, `complete_review`, `provide_additional_data`, `confirm_check` (`check`: equipment | fuel | water),
`review_solver_gap` (`gap`), `check_forecast_fallback` (`hours`), `resolve_infeasible`.
An empty list means nothing is outstanding.

The handover report (`/report?lang=zh|en`) shows the same events (section "Important windows") and
outstanding actions.

The read-only assistant tool `energy_plan` also returns `events`, and questions about the lowest battery level,
diesel or water treatment are answered from them.

## 7. Evidence filters (backend, additive)

`GET /api/energy/evidence` accepts optional query parameters. Without them the response is unchanged.

| Parameter | Allowed values | Applies to |
|---|---|---|
| `lead_hours` | 1, 3, 6, 24, 48 | `forecast_metrics` and `forecast_intervals` |
| `split` | `validation`, `july_test`, `august_test` | both |
| `method` | `smart_persistence`, `nwp_raw`, `nwp_corrected`, `hgb`, `lightgbm` | both |
| `baseline` | `smart_persistence`, `nwp_raw` | `forecast_intervals` only |

Filters combine as an intersection. A valid filter without matches returns empty lists. Unknown values return 422.
The response echoes the applied filters in `filters`. Sample counts (`n`, `target_days`) are kept on every row.

Every row of `forecast_intervals` with numeric limits gains `interval_position` (`above`, `crosses`, `below`),
`crosses_zero` and a ready-made `reading: {"zh", "en"}`. In the frozen evaluation 34 of 60 intervals include zero,
25 are above zero and 1 is below zero, so the reading must be shown next to the improvement figure.
`improvement_percent` is positive when the method has a lower error than the baseline.

## 8. Review items, site evidence and readiness (backend, additive)

Implemented in backend 1.4.0 (the second upgrade, after the first V3 release). Nothing in sections 1 to 7 changes. All fields below are
added to the plan record returned by `POST /api/energy/plans` and `GET /api/energy/plans/{id}`.

### 8.1 New plan fields

| Field | Type | Meaning |
|---|---|---|
| `review_items` | array | Every review item in a fixed order: input layer, numerical layer, site layer |
| `review_summary` | object | Number of items per state (keys listed in 8.3) |
| `review_readiness` | object | `{state, blocking[], open[], accepted[], text{zh,en}}` (see 8.6) |
| `review_evidence` | array | Every site evidence record of this plan, oldest first (history is kept) |
| `review_acceptances` | array | Every acceptance record of this plan, oldest first |
| `review_source` | object or null | `{file, case_id, version, sha256}` of the case specification the thresholds came from; `null` when it could not be read |

All of them are derived on every read from the immutable numerical snapshot, the case specification and the stored
records. None is stored. Plans created before this change are readable and show the same fields.

### 8.2 Review item

```text
id            string   see 8.4
layer         string   input | numerical | site
mode          string   automatic | operator
responsible   string   system | site_operator
state         string   see 8.3
title         {zh,en}  short name
why           {zh,en}  why the item exists
criterion     {zh,en}  what completes it
source        [string] snapshot fields or records the value comes from
values        object   the numbers behind the state (never empty for a checked item)
text          {zh,en}  one sentence with those numbers; the report uses the same sentence
acceptable    boolean  true when the state is unverified or limitation
acceptance    object or null   latest acceptance {acceptance_id, accepted_by, rationale, created_at}
accepted      boolean  the latest acceptance still applies to the current values
acceptance_stale boolean  an acceptance exists but the item has changed since
```

### 8.3 States

| State | Used by | Meaning |
|---|---|---|
| `passed` | automatic | Checked and within the limits |
| `failed` | automatic | Checked and outside the limits; blocks readiness and cannot be accepted |
| `unverified` | automatic | Cannot be established from the snapshot (for example an assumed time); may be accepted |
| `limitation` | automatic, site | A known limitation; may be accepted with a rationale |
| `confirmed` | site | Evidence recorded and not contradicted |
| `unconfirmed` | site | No evidence recorded yet; evidence is the only way to resolve it |
| `issue` | site | The operator reported a problem; blocks readiness until newer evidence replaces it |

A value that is missing or not finite never produces `passed`: the item is `unverified` with `values.reason = "missing_data"`.

### 8.4 Items

Thresholds come from `case_spec.json`; the parameters used are recorded in `review_source`.

| id | layer | Rule |
|---|---|---|
| `input_availability` | input | Always `unverified`: the forecast availability time is an assumption, no receipt records exist |
| `validity_interval` | input | 48 consecutive hourly rows from the plan origin that equal `forecast.hourly_start` when present; otherwise `failed` |
| `missing_data` | input | `forecast.missing_fallback_hours` is 0 (`passed`), above 0 (`limitation`) or absent (`unverified`) |
| `parameter_source` | input | The 8 facility parameters of the plan equal the case specification; differences are listed (`failed`) |
| `facility_applicability` | input | Always `unverified` while the scope is the historical reference facility |
| `power_balance` | numerical | Per hour: PV + diesel + discharge - charge - load - water. A deficit below -0.01 kW is `failed`; a surplus above that hour's PV is `failed`; a surplus within the PV is curtailment and passes |
| `soc_limits` | numerical | Every hour inside planning minimum and maximum charge (inclusive, tolerance 1e-6) |
| `soc_evolution` | numerical | Energy change per hour equals charging and discharging after efficiency, starting at `input.initial_soc`; largest error above 0.05 kWh is `failed` |
| `water_completion` | numerical | Every complete day (24 rows) delivers the specified water energy (80 kWh, tolerance 0.01) |
| `terminal_energy` | numerical | Final charge equals the specified terminal charge (tolerance 1e-6) |
| `reserve` | numerical | (minimum charge - physical floor) x capacity x discharge efficiency / critical load, compared with `plan.critical_reserve_hours_at_min_soc` (tolerance 1e-6 h); the sentence shows the formula with its numbers |
| `solver` | numerical | `converged` and residual not above 1e-4: `passed`; `limited`: `limitation`; larger residual or no feasible plan: `failed` |
| `equipment`, `fuel`, `critical_load`, `temporary_load`, `maintenance`, `water_requirement` | site | State follows the latest evidence record of that item (8.5). An observed critical load that differs from the plan's `critical_load_kw` is a `limitation` with `reason = "differs_from_plan"` and `plan_value` |

An infeasible plan lists only the input items except `validity_interval`, plus `solver` as `failed`. It has no numerical
or site items and takes no site evidence.

### 8.5 Endpoints

Both require the session cookie and a matching `Origin`, and both are editor-only (gateway role `viewer` gets 403).
Both honour the `Idempotency-Key` header (8 to 160 characters): repeating a request with the same key stores one record.

`POST /api/energy/site-evidence`

```json
{
  "plan_id": "<uuid>",
  "item": "equipment | fuel | critical_load | temporary_load | maintenance | water_requirement",
  "status": "confirmed | issue",
  "value": 2400,
  "unit": "L",
  "observed_at": "2026-07-04T06:30:00+04:00",
  "supplied_by": "Shift log 21",
  "reference": "Log 21, page 3",
  "note": null
}
```

| Field | Rule |
|---|---|
| `value`, `unit` | Only for `fuel` (`L`), `critical_load` (`kW`) and `temporary_load` (`kW`); they go together; finite number from 0 to 1e9. Other items must omit both. A `confirmed` record of these three items needs both |
| `observed_at` | ISO time with a UTC offset (a time without offset is rejected); not later than five minutes from now |
| `supplied_by` | The person or document, 1 to 100 characters |
| `reference`, `note` | Up to 500 and 1000 characters. A `confirmed` record needs a reference or a note; an `issue` needs a note |

Response 200: the stored record `{evidence_id, plan_id, input_hash, item, status, value, unit, observed_at, supplied_by,
reference, note, created_at}`. Records are append-only; the latest record of an item is the current one.

`POST /api/energy/acceptances`

```json
{ "plan_id": "<uuid>", "item": "input_availability", "accepted_by": "Engineer", "rationale": "Reference scenario" }
```

Response 200: `{acceptance_id, plan_id, input_hash, item, basis, accepted_by, rationale, created_at}`. The `basis`
fingerprints the item's state and values at that moment; the acceptance counts only while the item still has them.
Only items whose state is `unverified` or `limitation` can be accepted.

| Status | Cause |
|---|---|
| 403 | Viewer role, or missing same-origin header |
| 404 | Unknown plan, or a plan of another owner |
| 409 | Plan has no site items (infeasible), or the item cannot be accepted in its current state |
| 422 | Invalid body. A schema error (unknown item, extra field, wrong type) returns the standard FastAPI list in `detail`; a rule error (for example a wrong unit) returns an English sentence such as `Unit must be L` |

### 8.6 Readiness

- `blocked`: at least one item is `failed` or `issue`.
- `incomplete`: nothing is blocked but an item is `unverified`, `limitation` or `unconfirmed` and not accepted.
- `ready`: every item is `passed`, `confirmed` or an accepted `unverified`/`limitation`.

`text` is one sentence in each language that names the blocking, open and accepted items. A new plan starts
`incomplete`: the input availability and the facility applicability are `unverified` until an operator accepts them.
`outstanding` (section 6) keeps describing workflow actions (adopt, review); `review_readiness` describes the review items.

### 8.7 Behaviour the frontend can rely on

- Send `observed_at` with an offset, for example the browser's local offset.
- After a successful `POST`, read the plan again; do not recompute states in the browser.
- Show `text[lang]` as written; it already contains the numbers.
- An item with `acceptance_stale = true` needs a new acceptance because its values changed.
- The report (`/api/energy/plans/{id}/report`) shows readiness, the three layers, the evidence table and the accepted limitations.

### 8.8 Not part of this release

- Named responsible people: `responsible` is a role (`system`, `site_operator`).
- A temporary load is recorded as evidence but is not part of the numerical model.

## 9. Configuration record, comparison and identity (backend, additive)

### 9.1 `configuration` on every plan

```text
recorded          boolean   false for plans created before configurations were recorded (then no other field)
config_id         string    case identity, for example SC-PRASLIN-OFFGRID-001
version           string    version of the specification, for example 0.1-design
sha256            string    hash of the exact specification file the calculation read
source_file       string    case_spec.json
case_type         string    research_reference_not_customer_deployment
live_control_enabled boolean  false
parameters        object    simulation parameters used (PV, battery, diesel, fixed load, flexible load, costs)
recorded_at       string    time the plan was created
matches_current   boolean or null  the file on disk still has this hash; null when it cannot be read
```

The record is written once. `review_source` (section 8) is taken from it, and the review item `parameter_source`
compares the plan's assumptions with `parameters`. A calculation is refused with 503 if the specification changed
while it ran.

### 9.2 `GET /api/energy/comparison?plan_a=<uuid>&plan_b=<uuid>`

Owner-scoped, read-only. 422 for a missing or malformed id, 404 for an unknown plan or a plan of another owner.

```text
same_condition  boolean   every check below is true; only the forecast method may differ
differing       [string]  names of the checks that are false
checks          [ {name, same, a, b} ]  in this order:
  window            case_id and origin
  load_factor       load multiplier
  initial_soc       initial state of charge
  terminal_soc      terminal state of charge
  configuration     sha256 of the recorded configuration; plans without a record are compared through their assumptions
  cost_assumptions  fuel_usd_l and battery_wear_usd_kwh
  assumptions       the complete assumptions block
  timeline          48 hourly rows with identical times
methods         {a, b}
quality         {a, b}
metrics         {cost_usd_48h, min_soc, end_soc, critical_reserve_hours_at_min_soc, water_kwh, mip_gap}
                each {a, b, difference}; difference is b minus a, null when either value is missing
```

A value that is missing or not a finite number never counts as the same. The frontend may keep its own check but
should agree with this verdict; both read the same saved records.

### 9.3 Named identities (gateway)

`POST /access/login` additionally accepts `identity`. With it, `password` is that identity's access code and `role`
is ignored; the session gets the identity's role and the owner of all records is `user-<identity>` on every later
request and after every restart. The login form has an optional Identity field. Details and the file format are in
`V3_OPERATIONS.md`.

## 10. Knowledge graph, controlled tools and answer provenance (backend, additive)

### 10.1 Two layers, one query path

The graph has a **general layer** (facility, equipment, constraints, data sources, model version, observation windows,
review rules, indicator definitions, documentation gaps) and a **plan layer** (the plan, its configuration, indicators,
review items, site evidence, acceptances, adoption, reviews, people, report). The general layer is built from its sources at
start-up and kept in `data/knowledge.sqlite3`; its `graph_version` is the SHA256 of its content, so a changed source, rule or
mapping gives a new version. The plan layer is derived from the owner's plan record on every request and is never stored.
The visual graph, the search and the assistant's tools all read through the same code.

Entity: `{id, type, name{zh,en}, attributes, source, scope (general|plan), valid_from, valid_to}`.
Relation: `{subject, predicate, object, source, kind, scope, attributes, valid_from, valid_to}`.
Source: `{id, kind, title, location, version, sha256, author, date, scope, note, available}`.

`kind` keeps rules apart from results: `general_rule`, `parameter`, `status` (general layer) and `observation`,
`plan_result` (plan layer; `observation` is what a person recorded). Every entity and relation names its `source`. A source
that is a file carries the SHA256 of the file. Team-defined rules carry author, date and scope; research files that record
no author say so (`author: null`). Missing documentation is an entity of type `documentation_gap`, not an absent fact.

### 10.2 Endpoints (GET, owner-scoped, session required)

| Endpoint | Parameters | Result |
|---|---|---|
| `/api/energy/knowledge/graph` | `plan_id` (optional), `center` (entity id), `depth` 0 to 3 (default 1), `types` (comma list) | `{graph_version, context, center, depth, entities, relations, sources}`; the centre defaults to the plan, or to the facility without a plan |
| `/api/energy/knowledge/entity` | `id`, `plan_id` (optional) | `{graph_version, context, entity, relations, neighbors, sources}` with relations in both directions |
| `/api/energy/knowledge/search` | `q` (1 to 100 characters), `plan_id` (optional) | `{matches, partial, missing, documentation_gaps, sources}`; a match contains every word; `missing` is true when nothing matches fully or only a documentation gap does |
| `/api/energy/knowledge/sources` | none | every source with version and hash |

`context` is `{plan_id, input_hash, configuration_sha256}` when a plan was given. 404: unknown entity, or a plan of
another owner. 422: malformed parameters.

### 10.3 Assistant tools

Read-only, structured, each fact with its source and version. Arguments are one optional string from a fixed list.

| Tool | Argument | Returns |
|---|---|---|
| `knowledge_equipment` | `equipment`: pv, battery, diesel, fixed-load, critical-load, water-task | parameters with value, unit and the path in the specification; related documentation gaps |
| `knowledge_constraints` | `topic`: power, battery, soc, diesel, water, terminal, reserve, enforced | documented rules and constraints the research model enforces, kept apart (`origin`) |
| `knowledge_source_quality` | `source`: gfs, iodc, amitie, anse-boileau, fengyun | quality, status and availability assumptions of each source and what this plan used |
| `knowledge_review_requirements` | `item`: a review item id | the rule, its source, the plan's state, the values behind it and what is outstanding |
| `knowledge_search` | `query` (required) | the search result of 10.2 |

Every result has `{tool, args, graph_version, context, citations, unresolved}`. A citation is `{entity, name,
source, source_title, source_kind, source_version, source_sha256, source_author, source_date, source_scope}`. `unresolved`
lists what could not be established (missing documentation, assumed times, a pending source, evidence still outstanding).
The model's scheduling is not available as a tool; the existing `energy_forecast` and `energy_plan` tools stay.

### 10.4 Answers

`POST /api/energy/assistant` additionally returns `mode_description` ({zh,en}: how the answer was produced: fixed
template, language model with tools, or fallback after a failed model call), `context` ({graph_version, input_hash,
configuration_sha256} the answer was written against) and `citations` (the earlier plan link, then one entry per cited
entity). Each `tools` entry is `{tool, args, result, entities, unresolved}` and is stored with the answer.
`GET /api/energy/assistant/{plan_id}` returns the same per message plus `citations_current`: true only while the graph version, the
plan and its configuration are what the answer was written against, false afterwards, null for answers saved before this
field existed. A language model may call only the tools above (up to four per round); a call with an unknown tool or an
unexpected argument discards the model's answer and the fixed-template answer is returned (`mode: fallback`).

## 11. Site and source map (backend, additive)

`GET /api/energy/sites` (session required): `{graph_version, objects[], categories[], basemap, bounds, fengyun}`.
An object is `{id, kind, name{zh,en}, latitude, longitude, position_status, position_basis{zh,en}, equipment}`.
`kind` is `observation_station`, `research_reference_facility` or `customer_facility`; the last category has no object yet and is
reported with `state: "pending external authorization"`. `position_status` is `project_sources` (the same coordinates appear in the
research runtime and in the assignments document), `approximate` (read from a public web page for a locality; not a sensor
position) or `region` (an island-level point for a case that has no site coordinates). `basemap` carries the provider, the tile
template (`null` when `AFRICAST_MAP_TILES=off`), the attribution text and link; the schematic frame is the default and tiles
are requested by the browser only when the user switches them on. `fengyun` is `{state, footprint, note}`: `pending` and no
geometry until a gate report exists, then `provisional` with the footprint corners.

`GET /api/energy/sites/object?id=<object id>&plan_id=<uuid, optional>`: `{graph_version, object, external_references[],
equipment[], equipment_note, sources[], plans[], current_plan_linked, graph_entity, fengyun}`. It returns only records that belong to
the object: equipment and their parameters for the facility, the data sources that cover it, and the caller's own plans that relate
to it (`plans[]` rows: `id, created_at, case_id, method, quality, adopted, configuration_version`). 404 for an unknown object or a plan
of another owner, 422 for malformed parameters. Switching objects never changes the current plan.

## 12. Fengyun interface and integration (backend, additive)

`GET /api/energy/fengyun/status` (session required) returns the gate report: `state` (`pending_samples`, `configuration_pending`,
`reader_unavailable`, `reported`, `failed`), `reason`, the request (product, resolution, window, purpose), the target point, folders,
files (original name, size, SHA256, observation interval inferred from the name), the immutability check, and, once computed,
per-file nearest pixel, distance, a provisional footprint, valid-value counts, time alignment and a `fingerprint`. The report has
no pass mark. `integration` is `pending` until the latest owner decision is `verified` and refers to the current fingerprint.
`POST /api/energy/fengyun/verification` (editor) records `{decision: verified|rejected, report_sha256, note}`; 409 when the
fingerprint is not the current report. Plan records add `source_usage` (what each plan actually used, from its snapshot) and
`fengyun_usage` (usage records, empty until an integration writes them). The data root is `AFRICAST_FENGYUN_ROOT`; the product
variable names come from `docs/product_variables.json` inside it. No variable name of the product is assumed.

Registry of the research package: when `processed/forecast_registry.json` exists below the data root, the report is built from it
instead of from the raw-file reader, provided every check passes (envelope schema `africast.fengyun.registry.v1`, canonical content
SHA256, processor `fy4b-ssr-amitie-v1`, variable `SSI`, unit `W/m2`, the station equals the target point, the SHA256 of the look-up
table and of every sample equals the one recorded at ingest, at most 10 MiB). A registry that fails a check gives `state: failed` with
the reason. A valid registry gives `state: reported`, `source: "registry"`, a `registry` summary (`registry_sha256`, `processor_version`,
`samples`, `lut_sha256`, `availability_basis`), per-sample results and a `fingerprint` bound to the registry hash. The report still has
no pass mark and every availability time is marked as assumed (no receipt log).

`source_usage` rows for Fengyun carry `state` (`used`, `fallback`, `pending`, `available_not_used`) and, when the snapshot has a trace,
`details` (`recipe_version`, `experimental`, `registry_sha256`, `availability_basis`, `fallback_reason`, `used_samples[]`). A plan whose
snapshot carries `source.fengyun` also gets the review item `fengyun_inputs` (input layer; `unverified` when the samples were used with
assumed availability, `limitation` when the method fell back); plans without a trace do not have it, so the automatic items are 12, or
13 for such a plan. Knowledge graph additions: `pixel:fy4b-amitie`, `satellite_sample:*` (from a valid registry only),
`interval:amitie_fy_07_04_noon`, and per plan `uses_source`, `uses_sample` / `used_sample:*` or `fell_back_from`.

## 13. Attached files, validity ends, required tools and answer citations (backend, additive)

### 13.1 Attached files

A file supports one site evidence record; it never changes the state of an item.

`POST /api/energy/attachments` (editor only, same origin, `Idempotency-Key` honoured):
`{plan_id, evidence_id, name, content_type (optional), data_base64}`. The server reduces the name to a safe base name, accepts only
`pdf`, `png`, `jpg`, `jpeg`, `txt` and `csv`, checks that the content matches the type (PDF, PNG and JPEG signatures; UTF-8 text without
null bytes), a size from 1 byte to 5 MB, at most 20 files and 20 MB per plan, and stores the bytes with their SHA256. Response:
`{attachment_id, plan_id, evidence_id, name, content_type, size, sha256, created_at}`. 422 with a reason for a refused file or invalid
base64, 404 for an unknown evidence record or a plan of another owner, 403 for a viewer. The gateway accepts bodies up to 7 MB for this
path only; every other request keeps the 64 KiB limit.

`GET /api/energy/attachments/{id}` (owner only; 404 for another owner): the bytes with `Content-Disposition: attachment`,
`X-Content-Type-Options: nosniff`, `Content-Security-Policy: default-src 'none'; sandbox`, `Cache-Control: private, no-store` and
`X-Attachment-SHA256`. A file is always a download, never shown inline.

Plan record: `review_attachments` (metadata of every file) and `attachments` inside each `review_evidence` record. The handover report
lists each file with its item, name, size, SHA256 and a link; the knowledge graph has an `attachment` entity that `supports` its evidence.
Files are stored in `data/energy.sqlite3` and are covered by the verified backup and restore.

### 13.2 Validity ends

In the plan layer of the graph a site evidence record or an acceptance ends (`valid_to`) when the next record of the same item is
saved; the newest record has no end. In the general layer an observation window ends where its hours run out. A missing `valid_to` means
that no end is stated, not that the fact never ends.

### 13.3 Tools a model answer must have called

For a language-model answer the server requires the tools the question needs, in the order of the template answers: a question about a
manual or datasheet needs `knowledge_search`; about why a review item is required, `knowledge_review_requirements`; about the reserve,
`knowledge_review_requirements` and `knowledge_equipment`; about sources or evidence, `knowledge_source_quality`; about a selected
hour of a feasible plan, `knowledge_constraints`. The system prompt names them. An answer written without them is discarded and the
fixed-template answer is returned (`mode: fallback`). Each trace entry has `caller` (`template` or `model`); the trace of a model answer
lists only what the model itself asked for.

### 13.4 Citations in the report

The handover report ends with the assistant answers recorded for the plan (newest 20): question, answer, how it was produced, whether its
citations are still current, and its citations (entity, source, version or hash, author and date where recorded).
