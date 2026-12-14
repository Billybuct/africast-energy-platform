# Test results

> **Historical release record.** `verify_package.py` and `V2_BASELINE/restore_v2.py` are not included in this source snapshot. Use the current package-level verification guide.

Release 1.3.0, 3 November 2026. Environment: Windows 11, Python 3.12.10, Node.js 22.17.0, Chromium-based browser pane
for the browser checks. All numbers below were measured in this release.

## 1. Commands

Historical command retained for provenance:

```powershell
.\.venv\Scripts\python.exe verify_package.py
```

For the current source delivery, follow `00_先读我/系统运行与研究复现指南.md`. The historical release verifier is not included.

Directly (from `AfriCast_Product_MVP`, after `launch.py` has configured the paths once, or with the two variables set):

```powershell
$env:AFRICAST_ENERGY_ROOT = (Resolve-Path '..\国赛调研\energy_v3_20261102').Path
$env:AFRICAST_ENERGY_PYTHON = (Resolve-Path '..\.venv\Scripts\python.exe').Path
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
node tests/test_energy_ui.cjs
node tests/test_energy_charts.cjs
node tests/test_workspace_v2.cjs
node tests/test_energy_state.cjs
node tests/test_v3_frontend.cjs
node tests/test_number_format.cjs
node tests/test_v3_insights.cjs
node tests/test_v3_handover_state.cjs
```

## 2. Automated results

| Check | Result |
|---|---|
| `verify_package.py` | Passed: file hashes, all tests below, a real reference calculation and the V3 workflow (selection, structured review, English and Chinese reports, evidence filters). Written to `verification.json` |
| Python tests | **108 passed** (22 original and 86 new). Recorded in `TEST_RESULTS/python-tests.txt` |
| JavaScript test groups | **8 passed** (4 original and 4 new, including the 17 tests of `test_v3_frontend.cjs` and the 4 of `test_v3_handover_state.cjs`). Recorded in `TEST_RESULTS/node-tests.txt` |
| `V2_BASELINE/restore_v2.py` | Rebuilt the V2 package into an empty folder: all 479 files are byte-identical to the original V2 package; the script refuses a non-empty target |

New Python tests per file: `test_energy_selection.py` 30, `test_energy_events.py` 39, `test_energy_evidence_filters.py` 14, `test_energy_queue.py` 3.

During development every new module was also checked with deliberate faults (36 in total, for example an infeasible plan
that can be adopted, a skipped migration, a wrong time axis, a missing zero line). All of them were detected; one test had
to be strengthened after it missed a fault.

## 3. Real-browser checks (real backend, real calculation)

Performed on the running application, in English and Chinese where stated. Values are those observed.

| Scenario | Observed |
|---|---|
| Default calculation (4 July 2026) | 3,629.9 kWh forecast PV, 658.7 USD, minimum SOC 35%, reserve 2.6 h |
| Five-method comparison | Estimated costs 846.97 (persistence), 801.62 (raw GFS, solver limited, gap 2.05%), 658.65 (corrected GFS), 1,068.82 (HGB), 1,057.97 USD (LightGBM) |
| Adoption without a rationale | The adopt button stays disabled; no request is sent |
| Adoption with a rationale | One selection request; the header changes to the adopted plan; the server stores rationale, quality and gap; the outstanding actions lose `adopt_plan` |
| Adoption of the solver-limited plan | Badge "Feasible · solver limited"; stored quality `limited`, gap 2.05%; the outstanding actions show `review_solver_gap` |
| Refresh | The adopted plan, its rationale and 6 earlier assistant messages are restored |
| Structured reviews | Checks are stored as fields; "needs data" shows "Additional data required", "reviewed" shows "Review completed"; the outstanding list follows the server state after every save |
| Reports | English and Chinese reports contain selection rationale, quality, checks for each review, important windows and the outstanding actions |
| Two-plan overlay | Persistence vs corrected GFS: cost 846.97 vs 658.65 (difference -188.32), diesel energy 1,961.52 vs 1,480.39 kWh; shared axes; initial SOC note |
| Critical events | Lowest charge 35.0% at the end of the hour starting 2026-07-05 07:00; 4 diesel windows (1,480 kWh in total, equal to the diesel energy of the comparison table); 2 water windows of 80 kWh |
| Event click | The power, SOC and equipment charts highlight the same interval |
| Changed conditions (load 1.2, initial SOC 55%) | New plan, estimated cost 1,037.5 USD (+376.36), difference line shows "+0", events recomputed |
| Daily replay | 30 heat-map cells; a selected day loads 96 quarter-hour intervals |
| Selected-hour question and event questions | Local explanation with the values of that hour; "When does the diesel run?" and "When is the lowest battery level?" cite the derived windows; no `-0.00` |
| Forecast evidence filters | LightGBM only: July holdout 22.6% [1.9, 39.3] above zero, August holdout 12.5% [-5.0, 29.1] includes zero; with the 48-hour filter 6 of 12 intervals include zero |
| Overlapping calculations | Two plan requests two seconds apart: the second waited and returned 200 after 20.5 s (before the change it was rejected at once with 503 "busy") |
| Edge sweep | All 6 reference cases at the four corners of the supported ranges (load 0.9 and 1.5, initial SOC 35% and 90%): 24 of 24 calculations succeeded, none infeasible, two solver limited (load 0.9, SOC 35%), the longest took 13.9 s |
| Access control | Without the session cookie, plan, report and selection requests return 401 |
| Narrow screen (375 px) | No whole-page horizontal overflow on the five sections; the two evidence charts scroll inside their container and are readable (about 9 px text) |
| Console | No errors reported after the adoption and review flows |

Screenshots are in `TEST_RESULTS/screenshots/`.

## 4. Not run in this release

The optional Chromium suite and the V2 smoke test in `AfriCast_Product_MVP/tests/browser/`, a second machine, Linux,
Docker, other browsers and paid model calls. See `V3_REMAINING_ISSUES.md`.
