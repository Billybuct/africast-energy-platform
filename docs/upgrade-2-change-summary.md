# Upgrade 2: change summary

Baseline: the first V3 release (backend 1.3.0). This release: backend **1.4.0**. Calculations, constraints, frozen
models and research data are unchanged. The requirement-to-test matrix is `UPGRADE2_ACCEPTANCE_MATRIX.md`.

## Implemented

**Stage 1, review process.** Every saved plan now carries derived review items in three layers: 12 automatic items, 13 with a Fengyun trace,
(input availability, validity interval, missing data, parameter source, facility applicability, power balance, state-of-charge
limits and evolution, water completion, terminal energy, reserve, solver quality) and six site items (equipment, fuel,
critical load, temporary load, maintenance, water requirement) that exist only as operator evidence (value and unit where
applicable, time with UTC offset, person or document, reference, note). Limitations can be accepted with a rationale; an
acceptance is bound to the item's values and lapses when they change. Readiness (`ready`, `incomplete`, `blocked`) is derived
and explained. Nothing is stored except the operator's records. The handover report shows all of it in English and Chinese.

**Stage 2, configuration and records.** Named identities for the gateway keep the owner of records stable across sign-ins and
restarts. Each plan records the configuration it was calculated with (identity, version, file hash, parameters). A comparison
endpoint states whether two plans share their conditions. Backups carry checksums and can be restored with verification. The
migration, retention and recovery procedure is in `V3_OPERATIONS.md`.

**Attached files.** A site evidence record can carry files (pdf, png, jpg, txt, csv, up to 5 MB each, 20 per plan). The server checks the
name, the type and that the content matches it, stores the bytes with their SHA256 inside the database, serves them only to their owner and
only as downloads, and lists them in the handover report. A file never changes the state of a review item.

**Stage 3, knowledge graph and tools.** A queryable graph of facility, equipment, constraints, data sources, observation
windows, model version, review rules, indicators, documentation gaps and, per plan, the plan, its configuration, indicators,
review items, evidence, acceptances, people and report. Every fact names its source, version and hash. Five read-only
assistant tools return structured values with citations and unresolved items. Answers carry an expandable trace, an honest
description of how they were produced and the versions they were written against. A language-model answer must have called the
knowledge tools its question needs, otherwise the fixed-template answer is returned; its trace lists only the model's own calls. A replaced
evidence record or acceptance gets an end date in the graph, and the handover report lists the recorded answers with their citations.

**Stage 6, map.** A site and source map with three objects, each with an explicit position status, its own equipment
configuration, source coverage and related plans, and a pending state for the Fengyun footprint.

**Stage 7, applicable tests.** The test counts are in `UPGRADE2_TEST_RESULTS.md`.

## Fengyun interface and integration (stages 4 and 5)

`server/fengyun.py` proposes the data contract for the Fengyun sample: configurable data root (`AFRICAST_FENGYUN_ROOT`),
inventory of raw files with SHA256 and an immutability check, the positioning / valid-value / time-alignment gate with
explicit states, owner verification bound to the report fingerprint, and per-plan source usage. It was written without a
sample and assumes no product variable name. The project owner's patch (ingest of the research package, recipe `fy-clear-blend-v1`, method
`fengyun_blend`, experimental case `amitie_fy_07_04_noon`) is merged unchanged and connected: the gate reads and verifies the registry,
plans that chose the method carry a trace into a review item (`fengyun_inputs`), source usage (`used` / `fallback`), the knowledge graph
(`uses_sample`, `fell_back_from`, registry pixel and samples, refreshed when the registry file changes) and the report. The earlier
gate tests moved to `test_fengyun_gate.py`.

After the real samples arrived (three dates, 49 files) they were verified and used by plans through every layer, the owner's
short-window results were reproduced, and a multi-day validation tool was added (`tools/fengyun_validation`, with its own tests and
a decision rule that is a proposed default, not approved). See `REAL_FENGYUN_DATA_CHECK.md` and `FENGYUN_VALIDATION_GUIDE.md`.

## Files

| Area | New | Changed |
|---|---|---|
| Review | `server/energy_review.py`, `energy_review_text.py`, `energy_readiness.py`, `energy_attachments.py` | `energy.py`, `energy_api.py`, `energy_report.py` |
| Identity and records | `server/identities.py`, `energy_config.py` | `access.py`, `backup.py` |
| Knowledge | `server/knowledge.py`, `knowledge_facts.py`, `knowledge_plan.py`, `knowledge_tools.py`, `energy_modes.py` | `energy_assistant.py` |
| Fengyun proposal, map | `server/fengyun.py`, `sites.py` | |
| Interface | `static/energy-review.js`, `energy-knowledge.js`, `energy-map.js`, `energy-extra.css` | `energy.html`, `energy.js`, `energy-workspace.js` |
| Tests | `test_attachments.py`, `test_energy_review.py`, `test_energy_readiness.py`, `test_identities.py`, `test_energy_config.py`, `test_backup_restore.py`, `test_knowledge.py`, `test_fengyun_gate.py`, `test_fengyun.py`, `test_fengyun_integration.py`, `test_sites.py`, `test_v5_frontend.cjs`, `test_v6_map.cjs` | |
| Documents | `UPGRADE2_*.md`, `V3_OPERATIONS.md`, `V3_API_CONTRACT.md` sections 8 to 10 | `README.md` |

New API: `POST /api/energy/attachments`, `GET /api/energy/attachments/{id}`, `POST /api/energy/site-evidence`, `POST /api/energy/acceptances`, `GET /api/energy/comparison`,
`GET /api/energy/knowledge/{graph,entity,search,sources}`, `GET /api/energy/sites`, `GET /api/energy/sites/object`,
`GET /api/energy/fengyun/status`, `POST /api/energy/fengyun/verification`. New plan fields: `review_items`,
`review_summary`, `review_readiness`, `review_evidence`, `review_acceptances`, `review_source`, `configuration`,
`review_attachments`, `source_usage`, `fengyun_usage`, `graph_version`. Details: `V3_API_CONTRACT.md` sections 8 to 13.

The gateway accepts a body of up to 7 MB for the upload path only. New data files: `data/knowledge.sqlite3` (rebuilt from its sources) and `data/fengyun.sqlite3`; the tables `energy_evidence`,
`energy_acceptances`, `energy_plan_configs`, `energy_attachments` and the column `energy_messages.context` are created in place. New gateway setting:
`AFRICAST_IDENTITIES_FILE`. New optional settings: `AFRICAST_FENGYUN_ROOT`, `AFRICAST_MAP_TILES=off`.
