# Upgrade 2: requirement-to-test matrix

Source of the requirements: the upgrade assignments and acceptance criteria document (stages 1 to 7). Stages 4 and 5
(Fengyun validation and numerical integration) were carried out by the project owner in a separate copy; that integration patch
is merged here (`FENGYUN_INTEGRATION_EN.md`) and connected to the review, source-usage, graph, map and report layers. Real samples of three dates were loaded and checked (`REAL_FENGYUN_DATA_CHECK.md`); multi-day validation of the method is still pending. Status values: **Met** (implemented and covered by the named tests),
**Partly** (implemented with a stated limit), **Pending** (waits for external input), **Not met**.

Test files are in `AfriCast_Product_MVP/tests/`. "Browser" means the checks made by hand in the real browser pane
against the real calculation (section 4 of `UPGRADE2_TEST_RESULTS.md`).

## Stage 1: review process

| Requirement | Status | Evidence |
|---|---|---|
| Three review layers visible and operational (input, numerical plan, site confirmation) | Met | `test_energy_review.py` (layers, 12 automatic items), `test_energy_readiness.py` (site items), `test_v5_frontend.cjs`; Browser: three layers on the review page |
| Every item has reason, source, responsibility, state and completion criterion | Met | `test_energy_review.py::CleanPlanTests`; responsibility is a role (`system`, `site_operator`), not a named person |
| Shows which items are automatic and which need an operator | Met | `mode` field; `test_energy_review.py`, `test_energy_readiness.py::SiteItemTests` |
| Keeps unverified input, failed numerical check and confirmed site condition apart | Met | states `unverified`, `failed`, `confirmed`; `test_energy_readiness.py::AcceptanceTests` |
| Supporting records with value, unit, time and person or document | Met | `test_energy_readiness.py::ValidationTests`, `::ServiceTests`, `::ApiTests` |
| Attachments or references retrievable by authorised users and included in the handover | Met | Files (pdf, png, jpg, txt, csv, up to 5 MB, 20 per plan) and reference text are stored with their SHA256, owner-scoped, downloadable only by the owner, listed in the report; `test_attachments.py` (29 tests incl. gateway limits, backup and restore), `test_v5_frontend.cjs`; Browser (upload through the form, download with `attachment` headers) |
| Readiness derived from explicit conditions, outstanding items explained | Met | `test_energy_readiness.py::AcceptanceTests::test_readiness_is_blocked_by_failures_...`, `::ServiceTests::test_new_plan_is_incomplete_...` |
| Operator acceptance of a limitation and its rationale persisted | Met | `test_energy_readiness.py::ServiceTests`; survives restart (`test_identities.py`, `test_backup_restore.py`) |
| Report reproduces the plan, evidence and review states of the interface | Met | `test_energy_readiness.py::WalkthroughTests::test_report_wording_equals_the_wording_of_the_items` |
| Walkthrough: questionable input, affected item, evidence, updated handover | Met | `test_energy_readiness.py::WalkthroughTests::test_missing_forecast_hours_to_an_updated_handover`; Browser |
| A numerical inconsistency gives a specific, traceable finding | Met | `test_energy_review.py::PowerBalanceTests` (hour and value), `WalkthroughTests::test_a_numerical_inconsistency_...` |

## Stage 2: configuration and recoverable records

| Requirement | Status | Evidence |
|---|---|---|
| Versioned facility configuration | Partly | Identity, version, file hash and parameters are recorded per plan (`test_energy_config.py`); **a second configuration cannot be selected** because the frozen research runtime reads one fixed specification file |
| Configuration identity and parameters recorded for each plan | Met | `test_energy_config.py::ServiceTests` |
| Same-condition comparison checks configuration, initial/terminal conditions and costs | Met | `test_energy_config.py::ComparisonTests`, `::ApiTests`; Browser (server verdict in the comparison) |
| Documented stable identity and access arrangement | Met | `V3_OPERATIONS.md` sections 1 and 2; `test_identities.py` |
| Adopted plans, rationales, evidence, conversation references and reports survive a restart | Met | `test_identities.py::GatewayTests::test_the_same_identity_reopens_its_records_after_a_restart` |
| Existing V3 records remain readable | Met | migration tests in `test_energy_selection.py`, `test_energy_readiness.py`, `test_energy_config.py`, `test_knowledge.py` |
| Migration, retention, backup and recovery defined | Met | `V3_OPERATIONS.md` sections 4 to 6; `test_backup_restore.py` |
| Another identity keeps the existing restrictions | Met | `test_identities.py::GatewayTests::test_another_identity_keeps_the_existing_restrictions` |
| Without a named identity, records cannot be reopened later | Limit (documented) | `test_identities.py::test_role_code_sessions_and_loopback_sessions_do_not_keep_an_owner` |

## Stage 3: knowledge graph and agent tools

| Requirement | Status | Evidence |
|---|---|---|
| Queryable model of facilities, equipment, constraints, sources, intervals, model versions, plans, indicators, review rules, people, reports | Met | `test_knowledge.py::GeneralLayerTests`, `::PlanLayerTests` |
| Relations record source, version, scope and validity dates | Met (with a stated limit) | Source (with its version and hash), scope and `valid_from` are recorded; `valid_to` is set where an end can be derived (a replaced evidence record or acceptance, an observation window); a missing end means none is stated. `test_knowledge.py::PlanLayerTests::test_replaced_evidence_and_acceptances_end_...`, `::GeneralLayerTests::test_an_observation_window_ends_...` |
| General rule distinguished from observation or plan result; graph and source versions recorded | Met | `kind` values; `graph_version`; `test_knowledge.py::PlanLayerTests::test_results_and_observations_are_kept_apart_...`, `::StoreTests` |
| SQLite implementation | Met | `data/knowledge.sqlite3` (general layer); plan layer derived |
| Every manual, formula and rule identifies its source; team-defined rules show author, date, scope | Met | `test_knowledge.py::GeneralLayerTests::test_sources_are_real_files_...`, `::test_team_defined_rules_...` |
| Research assumptions labelled with author, date, scope | Partly | Scope and date come from the files; **the specification and research code record no author** and the graph says so |
| Missing documentation recorded explicitly | Met | `documentation_gap` entities; `test_knowledge.py::test_missing_documentation_is_recorded_not_guessed` |
| Controlled read-only tools for equipment, constraints, source quality, review requirements | Met | `test_knowledge.py::ToolTests` |
| Structured values and source identifiers in tool results | Met | `citations`, `graph_version`, `context`; `ToolTests` |
| Expandable agent trace (question, lookup, output, evidence, unresolved) | Met | `test_knowledge.py::AssistantTests::test_every_knowledge_trace_entry_...`, `test_v5_frontend.cjs`; Browser |
| Local template answers described accurately in both languages | Met | `mode_description`; `test_knowledge.py::test_the_answer_says_how_it_was_produced_in_both_languages` |
| Language-model explanations retrieve facts through the controlled tools | Met (mock-tested) | Only allow-listed tools with validated arguments are callable; an answer without any tool call is rejected, and the knowledge tools a question needs (manual, review item, reserve, sources, selected hour) must have been called by the model itself or the fixed-template answer is returned; the trace of a model answer lists only the model's own calls. `test_knowledge.py::AssistantTests` (6 tests). **Not evaluated with a real paid language model** |
| Example: the 2.61-hour reserve retrieves minimum charge, capacity, floor, efficiency, critical load, formula, value, snapshot and parameter references | Met | `test_knowledge.py::AssistantTests::test_the_reserve_question_...`; Browser with the real calculation |
| Example: why a review item is required (rule, source/version, outstanding evidence) | Met | `AssistantTests::test_why_is_a_review_item_required_...` |
| Example: selected hour gives actual values and constraints, no causal claim without solver evidence | Met | `AssistantTests::test_a_selected_hour_lists_the_constraints_but_makes_no_causal_claim` |
| Example: unavailable manual reported as missing evidence | Met | `AssistantTests::test_a_missing_manual_is_reported_as_missing_evidence` |
| Changed configuration or plan cannot silently reuse earlier citations | Met | `citations_current`; `AssistantTests::test_citations_are_current_until_the_graph_or_configuration_changes` |
| Visual graph and assistant query the same records; a real entity lookup and its citation shown | Met | `test_knowledge.py::ApiTests::test_the_graph_and_the_assistant_read_the_same_records`; Browser |

## Stages 4 and 5: Fengyun (project owner's patch, merged)

| Requirement | Status | Evidence |
|---|---|---|
| Real samples loaded and checked | Met for three dates | 49 original NC files (2026-07-04, 08-10, 09-09). The SHA256 of each ZIP equals the published value, the packaged verifier passed on all three, and this repository's own gate accepted all three registries (15, 17 and 17 samples, nominal pixel 2.26 km from the station, look-up table equal to the pinned hash). `REAL_FENGYUN_DATA_CHECK.md` section 1. The gate gives no pass mark: positioning is provisional and operator verification is **pending** |
| Joint numerical integration with real samples | Met on three origins | A plan with `fengyun_blend` at 12:00 local time on each date used three real samples and carried the trace into the review item (`unverified`, assumed availability), the source usage (`used`), the knowledge graph and the report (section 2). The case entries for 2026-08-10 and 2026-09-09 were added in a scratch copy only; the repository offers the case of 2026-07-04 |
| Effect evaluation | Pending (insufficient evidence) | The owner's twelve short-window results were reproduced independently: the same origins used the blend, 8 windows improved and 4 worsened; the numbers agree exactly when the reference is built the owner's way, and differ a little with the tool's own convention (section 3). Three days cannot show skill; the exploratory run of the validation tool answers `insufficient_evidence` (3 independent days, the proposed rule asks for 10) |
| Multi-day validation tool | Met (tool and tests); verdict waits for data | `tools/fengyun_validation`: causal per-origin registry view, matched comparison with three baselines, block bootstrap by day, a decision rule with its hash, three possible answers. 121 tests; deliberate-breakage checks in `docs/FENGYUN_VALIDATION_TEST_RESULTS.md` (33 of 33 of the tool's own; an independent set of 12: 11 caught at first, the twelfth exposed an untested condition, a test was added and it is caught too). The rule is a **proposed default, not frozen or approved** |
| Interface layer: configurable data root, records, explicit pending states, gate report, owner verification, plan usage | Met | `server/fengyun.py`, `test_fengyun_gate.py` (35 tests); also run on the real registries |
| Registry of the research package read and checked by the gate (schema, content hash, processor, variable, units, station, file hashes) | Met | `test_fengyun_integration.py::RegistryTests` with synthetic tampering; accepted three real registries |
| A plan that chose `fengyun_blend` carries its trace into the review, source usage, graph and report | Met | Synthetic traces (`PlanLayerTests`, `GraphTests`, `PlanGraphTests`), the fallback path on a real calculation without data, and the used path on real samples |
| Sample availability | Assumed | Creation time plus 30 minutes, stated as an assumption everywhere; there is no receipt log |

## Stage 6: site and source map

| Requirement | Status | Evidence |
|---|---|---|
| Attributed base map with Praslin and Mahé and the observation sites | Partly | An offline **schematic frame** (graticule, scale, objects, no coastline) is the default. OpenStreetMap tiles, with attribution, are loaded by the browser only when the user switches them on. **The tile view was not opened in the browser pane**; tile arithmetic is tested (`test_v6_map.cjs`) |
| Amitié at about -4.321022, 55.693361 | Met | `test_sites.py::RegistryTests`; the same coordinates are in the research runtime |
| Additional coordinates verified against their source | Partly | Anse Boileau and the Praslin point are **approximate**, read from public web pages for the locality or island, and labelled so; no site or sensor coordinates were available |
| Stations, research-reference facilities and authorised customer facilities kept apart | Met | `kind`; customer category shown as pending external authorization (`test_sites.py::ApiTests`) |
| Selecting an object shows its identity, equipment configuration, source coverage and associated plans | Met | `test_sites.py::ApiTests`; Browser |
| Facility and plan consistency preserved when switching views | Met | Switching objects never changes the current plan (stated in the panel); `current_plan_linked` |
| Fengyun footprint and times after positioning validation, marked provisional | Partly | Drawn as provisional once a gate report exists, now also from a verified registry (`test_sites.py::test_the_footprint_appears_only_with_a_gate_report_...`, `test_fengyun_integration.py`); with the three real registries the footprint was drawn in the browser (provisional); positioning is not owner-verified |
| Attribution, source and date retained | Met | Attribution link when tiles are on; external references carry URL and read date |
| Each displayed object selected, linked records belong to that object | Met | `test_sites.py::test_a_station_without_plans_or_equipment_has_none_of_the_facilitys_records`, `::test_another_identity_sees_the_objects_but_none_of_the_plans` |
| Keyboard access | Met | Objects are focusable buttons; Enter selects (Browser); list alternative |
| English and Chinese labels | Met | Browser (both languages) |
| Narrow-screen use | Met | Browser at 375 px: no horizontal overflow on any of the five pages |

## Stage 7: integrated acceptance

| Requirement | Status | Evidence |
|---|---|---|
| V3 baseline regressions preserved | Met | The 108 tests of the first V3 release still pass inside the full suite; Node groups of V3 still pass |
| Tests for the concrete behaviours above | Met | Counts in `UPGRADE2_TEST_RESULTS.md`; mutation checks listed there |
| Three-layer review, findings, evidence, readiness | Met | see stage 1 |
| Knowledge-graph queries, retrieval, tool calls, source/version references | Met | see stage 3 |
| Configuration versions, same-condition comparison, old-record compatibility | Met / Partly | see stage 2 |
| Authorised record recovery after restart, cross-owner isolation | Met | `test_identities.py`, `test_backup_restore.py` |
| Map identity, source linkage, verified/pending pixel states | Met | `test_sites.py` |
| Source usage and fallback with and without Fengyun files | Partly | `source_usage` in the plan record and report shows actual usage from the snapshot; Fengyun shows `used` (samples listed), `fallback` (reason listed), `pending` or `available_not_used` (`test_fengyun_integration.py`, `test_energy_readiness.py`). With the three real sample sets the `used` state, the sample list and the drawn footprint were checked on a real calculation and in the browser (`REAL_FENGYUN_DATA_CHECK.md`) |
| English and Chinese reports with review evidence and graph/source references | Met | Reports carry review evidence, attached files, readiness, configuration, source usage, the knowledge-graph version and the assistant answers with their citations in both languages (`test_energy_readiness.py::WalkthroughTests`, `test_knowledge.py::AnswerReportTests`, `test_attachments.py::ReportAndGraphTests`) |
| Installation and normal workflow on a second supported computer | **Not tested** | Only this computer was used |
| Timeout, failure and recovery handling | Met | calculation queue and timeout (`test_energy_queue.py`), restore failures (`test_backup_restore.py`), solver-limited and infeasible plans |
| No whole-page horizontal overflow at the agreed narrow viewport | Met | Browser at 375 px |
| Deliverables: archive, setup, change summary, matrix, logs, remaining issues | Met | `README.md`, `UPGRADE2_*.md`, `TEST_RESULTS/` |
