# Upgrade 2: test results

> **Historical release record.** `verify_package.py` and its package manifest are not included in the current source snapshot. Current verification is documented in `00_先读我/系统运行与研究复现指南.md`.

Release 1.4.0, 4 November 2026. Environment: Windows 11, Python 3.12.10, Node.js 22.17.0, a Chromium-based browser pane,
one computer. The raw logs are `TEST_RESULTS/upgrade2-python-tests.txt` and `TEST_RESULTS/upgrade2-node-tests.txt`.
`verification.json` is the output of `verify_package.py` for this package.

## 1. Commands and results

```powershell
cd AfriCast_Product_MVP
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
node tests\test_energy_ui.cjs        # and the other nine test_*.cjs files
```

| Suite | Result |
|---|---|
| Python | **462 tests passed**, 0 failed, 1 skipped (108 belong to the first V3 release and still pass) |
| Node | **10 groups passed**: `test_energy_ui`, `test_energy_charts`, `test_workspace_v2`, `test_energy_state`, `test_v3_frontend`, `test_number_format`, `test_v3_insights`, `test_v3_handover_state`, `test_v5_frontend` (23 tests), `test_v6_map` (11 tests) |
| Real calculation and workflows | `verify_package.py` runs a real reference calculation and then the V3 and upgrade-2 workflows (selection, review, site evidence, acceptance, comparison, knowledge graph, assistant tools, map, reports) and a real run of the experimental Fengyun case `amitie_fy_07_04_noon` with method `fengyun_blend` (seven cases in total). Without the external Fengyun data that run takes the **fallback path** (`missing_registry_or_source`): the plan carries the trace, review item `fengyun_inputs` is a limitation and source usage is `fallback`; see `verification.json` |

New Python tests per file: `test_energy_review` 44, `test_energy_readiness` 52, `test_identities` 23, `test_energy_config` 24,
`test_backup_restore` 15, `test_knowledge` 85, `test_fengyun_gate` 35, `test_sites` 16, `test_attachments` 29, `test_fengyun_integration` 18.
`test_fengyun` (13 tests) is the project owner's, merged unchanged.

## 2. Mutation checks

For each new module I changed the code on purpose in small ways (a limit, a comparison, a missing check, a swapped state) and
ran the tests of that module. A change that no test notices is a gap in the tests; each survivor was either covered by a new test
or is listed. These mutations were chosen by me; they show that the tests notice these changes, not that no defect remains.

| Module | Mutations | Caught | Note |
|---|---|---|---|
| Automatic review items | 20 | 20 | One survivor (length check) led to a new test |
| Site evidence, acceptance, readiness, report | 28 | 28 | Six survivors led to new tests; one test was vacuous (viewer role) and was corrected |
| Identities and gateway | 16 | 15 | The survivor only changes how a signed cookie with an unexpected field count is read; it cannot be forged without the signing key |
| Configuration record and comparison | 20 | 20 | One survivor led to a new test |
| Backup and verified restore | 13 | 13 | Two survivors led to new tests |
| Knowledge graph, tools, assistant, provenance | 38 | 36 | Eight survivors; six led to new tests, two are equivalent (a visited-set check and a text prefix) |
| Fengyun interface proposal | 22 | 22 | Three survivors led to new tests |
| Fengyun integration (registry checks, review item, plan trace, graph refresh) | 6 | 6 | One survivor (the use flag in the graph) led to a new test |
| Site map backend | 9 | 9 | One survivor led to a new test |
| Attached files (validation, storage, download headers, gateway limits, report, graph), validity ends, tools required of a model answer | 37 | 35 | Four survivors; two led to new tests (invalid UTF-8 text without a null byte, base64 with stray characters); two are equivalent (an earlier rejection by declared length that the later length check also makes, and a cosmetic attribute) |
| Assistant answers query and the report section of answers | 9 | 9 | |

Defects found by the tests while writing them: a crash on plans without hourly rows, the word "None" in a report sentence, a
latitude sign error in the degrees-minutes-seconds conversion (every southern coordinate came out wrong), a file name that began with a dot being accepted, the first version of the rule that a model answer must have called the knowledge tools (it did nothing, because the template answer had already filled the trace; fixed by tracking the model's own calls), a gate report that
carried a fingerprint although some files had failed, and an assistant question about a wind-turbine manual that was answered
with the battery and diesel documentation gap. All were fixed. Two tests that passed vacuously (a viewer-role check and a
tolerance check) were corrected.

## 3. Other checks

- **Robustness.** 447 requests with odd values (empty, 5000 characters, null bytes, emoji, path traversal, SQL text, script
  text, huge or negative numbers, wrong types, broken JSON) against the new endpoints and the assistant gave **no server
  error (no 5xx)**.
- **Real data.** All 36 real plans (6 cases, 2 methods, 3 load and charge conditions) were run through the automatic review
  items: no failed check and no missing value (359 items passed, 72 unverified by design, 1 limitation); 12 plans contain curtailment and are correctly not failures; one plan is
  solver-limited. The largest energy-evolution error was about 6e-11 kWh (limit 0.05 kWh).
- **Speed.** Reading one plan record with 30 evidence records about 4 ms, a depth-3 graph about 7 ms, the plan list for one
  owner about 1 ms.

## 4. Real-browser checks (real calculation, local server)

Made by hand in the browser pane against the real reference calculation; no screenshots are stored in this package.

- Review page: 18 items in three layers with readiness text; evidence saved through the form (the time is saved with the
  browser's UTC offset); a limitation accepted with a rationale; the readiness text and counts changed accordingly.
- Data page: configuration card (identity, version, hash, "research reference case, not a customer deployment"); knowledge graph
  (33 entities at depth 1, 56 at depth 2 for a plan), entity details with relations and sources.
- Assistant: the reserve question returned the formula with 35.0 % and 20.0 %, 1100 kWh, 0.95, 60 kW = 2.61 h, the specification's
  2 h reserve requirement, the parameter paths, and an expandable trace of six entries with the "fixed template, no language
  model" statement.
- Plan comparison: after calculating five methods, the server verdict "same conditions" appeared under the overlay.
- Map: three objects and the empty "authorised customer facilities" category; selecting Amitié showed its position basis, no
  equipment, its four sources and its plan; Enter on a focused marker selected it; both languages; the Fengyun footprint shows
  "pending".
- Fengyun integration, after the merge of the project owner's patch: the case list and the method list show the experimental case
  and method; a calculation of `amitie_fy_07_04_noon` with `fengyun_blend` took the fallback path (no external data), and the
  workspace showed the source card "Fell back to GFS", the review item "Fengyun experimental input" with the recorded reason,
  the graph nodes for the source and the review item, and the map text "No Fengyun sample is available" in both languages;
  all five pages had no horizontal overflow at 375 px. **Not checked at that time:** the path in which samples are used
  and the drawn footprint (no real samples were available then; they were checked later, see below).
- Real Fengyun samples: see `REAL_FENGYUN_DATA_CHECK.md`. Three real sample sets (49 files) passed the packaged verifier and this
  repository's gate, and plans using them were calculated and shown in the review, source usage, graph and report. That check was
  made with scripts run once outside the repository, not with tests of the repository; the browser pane was not used for it.
- Validation tool: 121 tests in `tools/fengyun_validation/tests`, run separately from the product suite
  (`python -m unittest discover -s tools/fengyun_validation/tests -t .`); the product suite is unchanged (462 tests).
- Cache version of the static files raised to `20261104-v7`, because the scripts changed after the earlier release that used
  `v5` and a browser may keep a cached script for up to an hour. An early browser check showed a stale server process started
  from the earlier release, not a defect of the current code.
- Attached files: a PDF chosen in the evidence form was saved with the evidence, listed with a download link, and the download carried `attachment`, the right type and the exact 14 bytes.
- Graph and trace: the validity of an observation window shows "from … to …"; every trace entry says that the template prepared it.
- Narrow screen: at 375 px the five pages have no horizontal overflow.

## 5. Not tested

A second computer, Linux or Docker, other browsers, the OpenStreetMap tile view, a real paid language model, the Playwright
suite of the first V3 release, two browser tabs at once, Fengyun files, a recovery drill on another computer. See
`UPGRADE2_REMAINING_ISSUES.md`.
