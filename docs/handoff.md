# AfriCast Website and Energy Runtime Handoff

> **Historical V2 handoff.** This document describes backend 1.2.0 and an earlier package layout. The current delivered backend is 1.4.0. Use `00_先读我/系统运行与研究复现指南.md` for current installation and verification commands.

**Handoff date** — 3 November 2026  
**Historical baseline** — V2 five-section energy workspace, backend version 1.2.0  
**Audience** — Teammates who have read the project proposal and are opening the website and codebase for the first time.

## 1. What you are taking over

The product follows the 3 November 2026 revised AfriCast island clean-energy decision-agent proposal. A copy of that original proposal is included in `reference/`. The initial application concerns off-grid facilities around Praslin, Seychelles, combining photovoltaics, batteries, diesel backup and flexible water-treatment tasks.

The website connects historical weather inputs, a 48-hour PV forecast, constrained equipment scheduling, tool-grounded explanations and operator review. The delivered application already calculates plans, compares methods, answers questions, saves reviews and generates printable reports.

**The next development objective is V3** — complete the workflow from identifying an issue, through comparing and adopting a plan, to checking site conditions and issuing a handover report. The V3 features described in Section 8 are proposed work for the receiving team.

### Suggested reading order

1. Read Section 2 to understand the current product.
2. Read Section 12 to understand the intended final product and delivery criteria.
3. Follow Section 3 to install and launch it.
4. Complete the walkthrough in Section 4.
5. Developers should read Sections 5–7 to locate implementation and data entry points.
6. Assign the V3 tasks in Section 8 and use Section 9 for acceptance testing.

## 2. What V2 already provides

| Section | Available functionality | Proposal reference |
|---|---|---|
| Overview | PV energy, estimated cost, minimum SOC, critical-load energy reserve, selectable-hour equipment flow and quality/review information | Section 4.1, Figure 4-1 |
| Forecast & dispatch | Linked power, SOC and equipment/water timelines, condition changes, recalculation, changes from the previous plan and selected-hour questions | Section 4.2, Figure 4-2 |
| Plan comparison | Five-method comparison under common conditions, cost bars and tables, six-day historical cost heatmap and daily trajectories | Section 4.4, Figure 4-4 |
| Data & models | Sources, versions, solver gap/residual, 48-hour GHI errors and improvement confidence intervals | Section 4.5, Figure 4-5 |
| Review & report | Site-check checklist, plan-bound operator notes and printable bilingual reports with charts, provenance and hourly details | Section 4.3, Figure 4-3 |

### Operating scope and interpretation

- The facility uses research reference parameters. The interface identifies the historical-reference mode.
- The default case starts on 4 July 2026. The reference facility has 360 kWp PV, a 1,100 kWh battery, two 200 kW diesel generators and an assumed 60 kW critical load.
- Supported controls are a fixed-load multiplier of 0.9–1.5 and initial SOC of 35–90%. Review the model constraints before extending these ranges.
- Forecast methods are clear-sky-index persistence, raw GFS, locally corrected GFS, HGB and LightGBM.
- Website cost figures cover a **48-hour forecast-driven plan**. Historical evaluation covers six reference days and five fixed methods, giving **30 separate 24-hour simulations** and 2,880 quarter-hour execution intervals.
- Current 48-hour comparisons show estimated cost, diesel electrical energy, SOC, reserve, water-task energy and solver gap. Fuel litres and diesel-start statistics are available in the historical-replay results.
- FY-4B SSR remains pending sample verification. IOS-net, GFS and IODC use the existing research inputs and availability assumptions.
- Local tool-based explanations work without an API key. Remote model calls use the individual user's configuration when explicitly requested through the interface.

### Known areas for improvement

- A comparison result cannot yet be adopted as the current plan with one action. Two-plan trajectory overlays are also pending.
- The overview lacks an operational summary with links to critical intervals.
- Site-check selections currently enter the saved review mainly through its note. Dedicated structured fields are pending.
- Overview review status needs to distinguish additional-data requests from completed reviews.
- The SOC chart needs an explicit initial-energy boundary and clearer start/end-of-interval semantics.
- Plan and conversation restoration works within the current valid session. Backend restarts and expired sessions require a new calculation. Account-level history restoration remains future work.
- The solver uses a time budget and may return `limited`. Preserve the quality status and reported gap.

## 3. Package contents and first launch

### 3.1 Extracted layout

```text
AfriCast_Team_Handoff_20261103/
  README.md
  HANDOFF.md
  setup.cmd
  start.cmd
  setup_environment.py
  launch.py
  verify_package.py
  requirements-handoff.txt
  AfriCast_Product_MVP/
    server/              Web backend
    static/              HTML, styles, interaction and charts
    tests/               Regression tests
    docs/                Original development records
    data/                Created locally when the application runs
  国赛调研/
    energy_v3_20261102/   Runtime, frozen inputs, models and 30 replays
    energy_v2_20261102/   Forecast metrics and confidence intervals
    塞舌尔能源_基线实验_20261102/data_model.py
    塞舌尔能源_首个案例_20261102/case_spec.json
  reference/             Original project proposal
  package-manifest.json  File hashes and packaging scope
  verification.json     Package verification results
```

Keep these relative paths intact. The Chinese directory names are existing code dependencies and should be preserved. The package includes inputs for running the website and inspecting the frozen results. Full retraining or new data collection requires a separate review of the research scripts and their dependencies.

The root `README.md` and this `HANDOFF.md` are the English onboarding documents. Original research/development records and the supplied proposal retain their original language. Code identifiers and existing data paths are preserved.

### 3.2 Prerequisites

The package targets **Windows with Python 3.12**. The original tested interpreter was Python 3.12.10. Check `python --version` in a terminal. If Python is missing, install Python 3.12 and confirm that the `python` command is available.

First-time dependency installation needs internet access and an accessible Python package index. The requirements file records core versions observed in the working environment. If installation fails, retain the complete error for the teammate responsible for environment setup.

A browser is sufficient for using the application. Node.js is required for the JavaScript regression tests during development.

### 3.3 Install and launch

1. Extract the complete archive, for example to `D:\AfriCast_Team_Handoff_20261103`.
2. Double-click `setup.cmd`. It creates a package-local `.venv` and installs dependencies. The first run may take some time.
3. After successful installation, double-click `start.cmd`.
4. Open `http://127.0.0.1:8000` in your browser. The first visit calculates the default reference plan.
5. Click **EN** in the top bar if the interface initially appears in Chinese.
6. Keep the server terminal running. Press Ctrl+C there to stop it.

Equivalent commands from the extracted package root are shown below.

```powershell
python setup_environment.py
.\.venv\Scripts\python.exe launch.py
```

The launcher sets `AFRICAST_ENERGY_ROOT` and `AFRICAST_ENERGY_PYTHON` relative to the extracted location. The archive excludes the original virtual environment, credentials, private sessions, test databases and logs. Your local records are generated on your own computer.

If port 8000 is occupied, choose another port.

```powershell
.\.venv\Scripts\python.exe launch.py --port 8001
```

### 3.4 Verify the original package

The historical `verify_package.py` release tool is not present in this source snapshot. Use the current commands in `00_先读我/系统运行与研究复现指南.md`.

This verifies file hashes, runs backend regressions and performs a real reference calculation using a temporary database. It writes a local verification result. `--skip-runtime` skips the real calculation. JavaScript tests run when Node is on PATH or is supplied with `--node`.

Hash verification checks the unmodified handoff baseline. After editing files, run the regression commands in Section 9 and create a new manifest for your own release.

At `http://127.0.0.1:8000/api/health`, the current delivered application returns version `1.4.0` and `energy_available: true`. `/api/energy/status` lists six evaluation cases plus three experimental Fengyun cases.

## 4. First website walkthrough

1. Inspect the four overview indicators. The default 4 July locally corrected GFS case produces approximately 3,629.86 kWh PV energy, USD 658.65 estimated cost, 35% minimum SOC and 2.61 hours of critical-load energy reserve. Time-limited optimization can produce small numerical differences, so inspect quality and gap alongside the values.
2. Move the time slider beneath the facility diagram. Observe PV, diesel, battery and water-treatment values.
3. Open **Forecast & dispatch**. Inspect power, SOC and equipment tasks at the same hour. Use **Ask about this hour** to question that interval.
4. Open **Operating conditions**, change the load multiplier from 1 to 1.2 and recalculate. Observe cost and trajectory changes.
5. Open **Plan comparison**. Run the five-method calculation, then inspect **24h historical replay**. Select a heatmap cell to inspect that date and method.
6. Open **Data & models**. Check source metadata, the input fingerprint and model evaluation. Cost and forecast-error evaluations use their stated sample windows.
7. For a test review, enter `QA test` as reviewer, select **Additional data required**, and explicitly describe it as a website test. Open the report and check that inputs, curves, sources and notes refer to the same plan.
8. Test both languages and a narrow browser window.

For a local explanation, uncheck **Use personal model settings**. Testing a configured remote model connection may consume a small amount of provider credit.

## 5. How the application works

### 5.1 Three implementation layers

```text
Browser
  HTML content + CSS layout + JavaScript interaction and charts
       ↓ HTTP requests / JSON
FastAPI backend
  Input validation, sessions, permissions, saved plans, explanations, reports
       ↓ Separate Python process
Research runtime
  Frozen weather and models → PV forecast → constrained dispatch → JSON
```

The research runtime calculates energy, costs and dispatch. The browser presents results. Reports and question-answering read saved snapshots. Recalculation generates a distinct plan ID, with associated input fingerprint and review records.

### 5.2 Main code entry points

Paths below are relative to `AfriCast_Product_MVP/`.

| File | Responsibility | Typical changes |
|---|---|---|
| `static/energy.html` | Five-section structure, forms and fixed text | New sections, buttons, condition drawer |
| `static/energy.css` | Desktop/mobile layout and visual states | Typography, spacing, colors, responsive behavior |
| `static/energy.js` | Current plan, calculation, chat, language and reviews | Plan adoption, asynchronous state, restoration |
| `static/energy-workspace.js` | Section orchestration, comparisons, evidence, replay | Summaries, events, two-plan comparisons |
| `static/energy-charts.js` | Power, SOC, task and facility diagrams | Chart interaction, initial-SOC boundary |
| `static/model-settings.js` | Personal model settings | Configuration interface |
| `server/main.py` | Application entry point, sessions and model configuration | Startup and shared session behavior |
| `server/energy_api.py` | Energy endpoints and request validation | Adoption endpoints, structured review fields |
| `server/energy.py` | Runtime invocation, SQLite storage, owner isolation | Records, schema, review persistence |
| `server/energy_assistant.py` | Read-only tools, local explanations and remote model loop | Event-specific explanations |
| `server/energy_evidence.py` | Research CSV summaries and trajectories | Evaluation filters, provenance and artifact quality |
| `server/energy_report.py` | Escaped bilingual printable reports | Selection rationale, checklists and print layout |
| `server/access.py` | Authenticated external-access gateway | Visitor/team permissions |
| `tests/` | Regression coverage | Validate behavior before and after changes |

### 5.3 Frontend state integration

`energy.js` maintains the current plan and emits events. `energy-workspace.js` consumes them to update the five sections.

| Event | Payload / purpose |
|---|---|
| `energy:plan` | Current `plan` and `language`; updates metrics, charts, provenance and report URL |
| `energy:previous` | Previous plan used for recalculation differences |
| `energy:controls` | `busy`, `dirty`, `hasPlan`; controls action availability |
| `energy:language` | Current language; refreshes workspace content |

Plan adoption should use one coordinated current-plan transition. It needs to update the conditions form, plan ID, conversation view, review form, report link, charts and the localStorage reference consistently.

### 5.4 Main endpoints

| Endpoint | Purpose |
|---|---|
| `GET /api/energy/status` | Initialize session, check runtime, obtain cases |
| `POST /api/energy/plans` | Calculate an independent plan |
| `GET /api/energy/plans/{id}` | Read the owner's snapshot and reviews |
| `POST /api/energy/assistant` | Read-only questions about a plan |
| `GET /api/energy/assistant/{id}?conversation_id=…` | Restore conversation history |
| `POST /api/energy/reviews` | Save a review |
| `GET /api/energy/plans/{id}/report?lang=en` | English printable report; `lang=zh` selects Chinese |
| `GET /api/energy/evidence` | Historical summaries, forecast metrics and confidence intervals |
| `GET /api/energy/replay?case_id=…&method=…` | Daily replay with 96 quarter-hour samples |
| `GET /api/config` | Region, timezone and language configuration |

Example plan request body.

```json
{"case_id":"amitie_07_04","method":"nwp_corrected","load_factor":1.0,"initial_soc":0.6}
```

Mutating requests require the current session and a matching `Origin`. Scripts should first request status, then preserve cookies and the appropriate origin. Reading another owner's plan returns 404.

## 6. Research inputs and computation

- `energy_v3_20261102/runtime.py` accepts one JSON request and returns the calculation packet.
- `features.py` reads raw observations/forecasts and builds causal features.
- `run_energy.py::forecast_pv` connects forecasting and physical PV conversion.
- `constraint_model.py` defines equipment, task and power-balance constraints.
- `stable_dispatch.py` handles solver budgets and quality states.
- `outputs/models.joblib` contains frozen models. The runtime checks their SHA256.
- `operating_windows.json` identifies the six windows. `input_freeze.json` and manifests retain frozen-input provenance.
- `outputs/energy_metrics.csv` contains 30 simulation records. `energy_trace_*.csv` contains quarter-hour trajectories.
- The sibling `energy_v2_20261102/outputs/forecast_metrics.csv` contains forecast evaluation; `day_bootstrap.csv` contains improvement intervals.
- `case_spec.json` supplies facility assumptions. `data_model.py` supplies solar-position and PV conversion functions.

Serialized models depend on compatible Python packages. Some original manifests retain original-machine absolute paths as provenance. The supplied launcher and runtime use the packaged relative files. This release targets Windows. Backslashes in existing manifests and Linux dependency compatibility require explicit work for a cross-platform deployment.

## 7. Constraints to preserve during optimization

1. Label the 48-hour planning and 24-hour replay windows separately. Interpret simulated improvements within their reported samples.
2. Preserve explicit missing-data, fallback, `limited`, infeasible and request-failure states.
3. Retain model hashes, source times, cost assumptions, equipment parameters and load conditions. Fair comparisons share these conditions.
4. Changing inputs pauses questions and reviews for the old plan. Late responses must check plan identity and revision.
5. Keep owner isolation for questions, plans and reviews. Reviews remain linked to their original snapshots.
6. Explanations use the read-only `energy_forecast` and `energy_plan` tools. Authorized site personnel confirm equipment actions.
7. New interface and report text supports English and Chinese. Preserve user-entered names and notes as entered.
8. Before extending load or SOC ranges, review critical load, physical limits, terminal conditions and feasibility.
9. Record reasons, versions and verification whenever changing calculations, weights or baselines. Retain the existing research outputs as a frozen reference.

## 8. V3 optimization objectives and suggested ownership

### P0-A — Unified current-plan state and plan adoption

**Suggested owner** — Frontend lead, supported by a backend developer.

Let the user adopt a feasible comparison result, switch all five sections to that plan and save the selection rationale.

**Files** — `energy.js`, `energy-workspace.js`, `energy_api.py`, `energy.py`, `energy_report.py`.

**Acceptance criteria**

- Header, conditions, charts, assistant, review and report refer to the adopted `plan_id`.
- Infeasible results cannot be adopted. Limited results display their gap and quality state clearly.
- Late responses from earlier requests cannot overwrite the adopted plan or changed inputs.
- Refresh restores the adopted plan and rationale within the valid session.
- Selection records are stored separately from numerical snapshots. Existing reviews remain traceable.

### P0-B — Two-plan trajectory comparison

**Suggested owner** — Visualization developer.

Select two plans under identical conditions, compare power/SOC/equipment timelines and show differences in cost, diesel energy, reserve and water-task energy.

**Files** — `energy-workspace.js`, `energy-charts.js`, `energy.css`.

**Acceptance criteria**

- Date, load multiplier, initial SOC and facility assumptions match before labeling a comparison as same-condition.
- Both plans share time and value axes, with clear plan/equipment legends.
- Differences come from the two saved packets and can be recomputed from hourly details.
- Keep 24-hour historical execution separate from 48-hour forecast plans.

### P1-A — Operational summary and critical events

**Suggested owner** — Product/frontend developer.

Generate a concise overview summary and locate minimum SOC, diesel-generation onset, water-task onset and identifiable missing-input events.

**Files** — `energy-workspace.js`, `energy-charts.js`, `energy_assistant.py`.

**Acceptance criteria**

- Each statement links to a plan and interval. Selecting it aligns the three charts.
- Values come from saved results. Infeasibility, missing data and solver limits have appropriate wording.
- Event questions cite the selected interval's actual values.
- Add the initial SOC boundary and distinguish start conditions from end-of-interval SOC.
- Aggregated diesel power supports generation-window descriptions. Per-generator start claims require per-generator state evidence.

### P1-B — Structured reviews and shift handover

**Suggested owner** — Backend developer, supported by frontend/report developers.

Persist individual check states, confirmer identity and time. Include plan-selection rationale, important windows and outstanding actions in the handover.

**Files** — `energy.py`, `energy_api.py`, `energy.js`, `energy-workspace.js`, `energy_report.py`.

**Acceptance criteria**

- Old records lacking new structured fields still load and export correctly.
- Checks, people and timestamps are plan-bound and restore after refresh.
- Overview distinguishes pending review, additional-data requests and completed review.
- Repeated clicks, language changes and network retries preserve consistent records.
- Both report languages include inputs, selection rationale, quality, checks and outstanding actions.

### P2 — Deeper data and model interpretation

**Suggested owner** — Data/model developer.

Link source cards to the current snapshot. Add lead-time, sample-window and method filters, with error and interval charts based on existing records.

**Files** — `energy_evidence.py`, `energy-workspace.js`, `energy-charts.js`.

**Acceptance criteria**

- Trace the model hash, initialization and assumed availability of the current result.
- Use existing CSVs for 1, 3, 6, 24 and 48-hour leads and validation/July/August windows.
- Retain sample counts, target-day counts and 95% improvement intervals. Explain intervals crossing zero.
- Source-integration states match the actual runtime and supporting verification records.

### Recommended implementation order

Unify current-plan state first, then implement adoption and two-plan comparisons. Follow with summaries/events, structured reviews/reporting, and model-evaluation charts. Before parallel implementation, agree on `plan_id`, input fingerprint, selected interval, selection-record and review-field contracts, and assign file ownership.

## 9. Testing and acceptance

The root verifier runs backend regressions after setting the packaged research paths. For direct execution, use the following commands from the package root.

```powershell
$env:AFRICAST_ENERGY_ROOT = Join-Path $PWD '国赛调研\energy_v3_20261102'
$env:AFRICAST_ENERGY_PYTHON = Join-Path $PWD '.venv\Scripts\python.exe'
Set-Location AfriCast_Product_MVP
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
node tests/test_energy_ui.cjs
node tests/test_energy_charts.cjs
node tests/test_workspace_v2.cjs
node tests/test_energy_state.cjs
```

The delivered baseline passes **22 Python tests and four Node test groups**. Preserve these and add coverage for adoption, old-record compatibility, asynchronous transitions and structured-review persistence.

Browser acceptance should cover the following scenarios.

- Default calculation, changed load, five-method comparison, daily replay and selected-hour questions.
- Consistent state across all sections after adoption, refresh and report generation.
- Input changes during calculation with stale-response rejection.
- Correct review states and duplicate-submission protection.
- Missing research files, calculation failures, no model key and network errors.
- English, Chinese and a 390-pixel narrow viewport without whole-page horizontal overflow.
- Continued restrictions on unauthorized and cross-owner access.

Each release should include changed files, completed goals, test commands/results, remaining work and a recoverable baseline.

## 10. Troubleshooting

| Symptom | First checks |
|---|---|
| Startup window immediately closes | Run `setup.cmd` first; launch from a terminal to retain errors |
| Page loads but energy tools are unavailable | Use root `launch.py`; check research paths and the package-local `.venv` |
| `models.joblib` fails to load | Compare package versions with `requirements-handoff.txt` and verify file hashes |
| Port is occupied | Use `launch.py --port 8001` |
| Old plan cannot restore after restart | Sessions are currently memory-managed; regenerate the plan. Account-level history is future work |
| Five-method comparison takes time | Methods run sequentially; observe progress and retain failed/limited results |
| Questions work without a key | The assistant is using local read-only tool explanations, indicated in the interface |
| Small differences under identical conditions | Check solver time/gap/quality, dependency versions and inputs |

## 11. Verification scope and release practices

`verification.json` records package integrity, backend tests, research-artifact access and a real energy calculation. The English archive is also re-extracted and checked independently before handoff.

These checks use dependencies already available on the original development computer. Fresh-machine package installation, real paid model calls, site-device integration and Linux deployment require separate acceptance by the receiving team.

Before editing, consider committing this handoff as the initial Git baseline. Develop V3 tasks on separate branches and keep a recoverable version.

## 12. Intended final product and completion criteria

### 12.1 The product we intend to deliver

**AfriCast should become a bilingual, facility-level energy decision workspace that an authorized island-facility team can use to prepare, compare, review and hand over a weather-informed operating plan.**

The proposal establishes the initial scope around Praslin off-grid facilities with PV, battery storage, diesel backup, fixed demand and flexible water-treatment tasks. The final experience connects the operational question, its numerical evidence, the selected plan and the responsible person's review in a traceable workflow.

The five existing sections are the permanent information architecture. V3 develops the selection and handover workflow within that architecture. Subsequent engineering makes it portable and suitable for a bounded, authorized site pilot. The milestones below are proposed implementation stages for team planning. They describe intended capabilities, rather than additional claims about the delivered V2 baseline.

### 12.2 What a user should experience

Consider an engineer preparing the next day's operating plan.

1. **Open the facility workspace.** The engineer sees the facility identity, operating mode, local timezone, planning origin, input freshness, current plan and outstanding checks. Historical-reference and site-pilot modes are clearly identified.
2. **Confirm actual conditions.** The engineer reviews available equipment, current battery SOC, demand assumptions, fuel assumptions and the water-treatment requirement. Missing or stale information appears before plan adoption. During a pilot, authorized site configuration replaces research-reference parameters through an agreed onboarding process.
3. **Understand the next 48 hours.** The overview explains the important charging, diesel-generation and water-task windows, the lowest planned SOC and the corresponding critical-load energy reserve. Selecting a statement opens its interval on the linked charts.
4. **Compare alternatives.** The engineer selects two candidates under matching assumptions, inspects cost, reserve, diesel use, task completion and solver quality, then adopts one with a written rationale. Each metric identifies its time window and provenance.
5. **Check the reasoning.** The engineer asks about a selected interval or metric. The assistant cites the current snapshot, numerical tool outputs and relevant source metadata. Missing evidence and calculation limitations remain visible.
6. **Complete the operator review.** Equipment availability, fuel/critical load and flexible tasks are recorded as structured checks with responsible people and timestamps. Outstanding issues remain visible. The review decision is bound to the adopted plan.
7. **Issue a handover.** A printable English or Chinese report contains the selected plan, its rationale, operating windows, inputs, quality, provenance, review status and unresolved actions. Another authorized team member can locate the same record and understand the decision.
8. **Recalculate when conditions change.** A changed input creates a new version. The interface shows the differences and requests a corresponding review. Earlier plans and their decisions remain traceable within the delivered access and retention arrangements.

For a site pilot, planned operation and observed outcomes are subsequently evaluated against the agreed baseline. The proposal's research simulation and the site's prospective operating evidence remain separately identified.

### 12.3 Intended screen-level outcome

| Section | Intended final experience | Evidence of completion |
|---|---|---|
| Overview | A concise operating summary, key indicators, energy-flow view, event list and clearly prioritized pending checks | A first-time user can identify the main operating windows and outstanding decision without opening raw tables |
| Forecast & dispatch | Linked power, SOC and task timelines, an explicit initial-SOC boundary, selected-interval evidence and version differences | The user can trace a summary event to the corresponding interval and reproduce the displayed balance from saved values |
| Plan comparison | Matching-condition alternatives, two-plan overlays, quality-aware adoption and a persisted selection rationale | Adopting a candidate consistently updates the header, conditions, charts, assistant, review and report |
| Data & models | Current-snapshot source usage, time metadata, versions, missingness/fallbacks and filterable evaluation with uncertainty | A reviewer can identify the actual inputs and model used for a displayed result and the scope of each research claim |
| Review & report | Structured site checks, appropriate decision states, ownership, timestamps, outstanding actions and bilingual handover | Saved records restore correctly and the exported report agrees with the adopted snapshot and personnel record |

Visual consistency should support these tasks. Use stable equipment colors, readable units and legends, clear state distinctions and layouts that remain usable on desktop and a narrow screen. English should be fully usable for the receiving team and prospective local operators, alongside Chinese for the project team and competition materials.

### 12.4 Roadmap from the current baseline

| Stage | Target | Exit condition |
|---|---|---|
| Delivered V2 | Working five-section reference workspace | Existing 22 Python regressions and four Node groups pass; real reference calculation and packaged evidence can be inspected |
| V3 — decision workflow | Plan adoption, two-plan comparison, operating summary/events, structured review and improved handover | The complete scenario in Section 12.2 works with historical-reference data, including refresh, stale-response protection and report consistency |
| Portable release preparation | A reproducible installation, coherent configuration, recoverable records, documented data validity and failure handling | A second computer can install from the package and pass startup, calculation, permissions, reporting and recovery checks with recorded versions |
| Authorized site-pilot preparation | A site-specific configuration, authorized data route, documented existing strategy, agreed cost/constraint definitions and responsible reviewers | A signed-off site task specification states input availability, calculation scope, operating responsibilities, support and acceptance measures |
| Prospective shadow pilot | The proposal's 4–8-week evaluation using authorized site data and operator feedback | The agreed evidence package covers daily plans, input quality, deviations, review/adoption feedback, observed outcomes, support effort and evaluation against the frozen baseline |

Portable-release work and site-pilot preparation may overlap when their dependencies are satisfied. Account-level history, access roles and retention should be specified to support the site's handover and recovery needs. Their exact implementation is a design decision for that delivery stage.

### 12.5 Final acceptance checklist

The team should use the following checklist when deciding whether the intended delivery is ready.

**Operational workflow**

- An authorized user can confirm inputs, calculate alternatives, compare, adopt, explain, review and export a handover without inconsistent plan identities.
- All displayed values come from saved inputs, numerical results, research records or explicitly attributed site records.
- Changing conditions creates a traceable new version, with appropriate review state and comparison to the prior plan.

**Numerical and evidence quality**

- Power balance, SOC evolution, equipment/task constraints, terminal conditions and the cost definition are checked for the supported configuration.
- Sources, available-time assumptions or actual receipt metadata, model versions, solver states and gaps are retained with results.
- Evaluation windows, sample counts, baselines and uncertainty remain visible. Prospective site results are evaluated under a protocol agreed before interpreting outcomes.

**Human review and records**

- Selection rationale, structured checks, reviewer identity, timestamps and unresolved actions persist against the correct plan.
- Additional-data requests, pending review and completed reviews have distinct behavior and presentation.
- Authorized handover, record retrieval, backup and recovery meet the agreed service arrangement.

**Engineering and usability**

- Installation and operation succeed on a second supported machine with documented dependencies and paths.
- Missing/stale data, runtime failure, timeout, unavailable model service and interrupted requests produce explicit, recoverable states.
- English and Chinese, keyboard/chart interactions, printable reports and narrow-screen layouts pass the agreed tests.
- Owner isolation, access permissions and credential handling remain covered by regressions.

**Pilot readiness and value evidence**

- The site owner/operator has authorized the data, facility assumptions, baseline, review responsibilities and trial scope.
- Pilot acceptance thresholds for availability, calculation quality, operating constraints, cost comparisons, adoption and support are agreed for that site. The research sample does not supply a universal annual-savings threshold.
- The final pilot report distinguishes forecast plans, simulated evidence and observed site outcomes, and supports a documented decision about continuing service.

### 12.6 What “finished” means for the next team

For the immediate optimization assignment, finish the V3 workflow against the packaged historical-reference baseline and document the result against Section 8. For the eventual proposal-aligned delivery, continue through portability and an authorized prospective pilot using the checklist above.

Maintain separate status labels for delivered, in development, proposed and awaiting external/site input. This lets the project team show the intended final experience while reporting the actual implementation and evidence stage accurately.
