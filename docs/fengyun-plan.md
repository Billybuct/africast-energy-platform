# Fengyun implementation plan

Execution follows the approved stage 4–5 scope in this isolated copy, using the executing-plans and test-driven-development workflows.

## Task 1 — Data registry

- [x] Add failing focused tests in `tests/test_fengyun.py` for actual raw ingestion, quality/timestamp checks and registry tamper detection.
- [x] Implement `research/energy-model/fengyun_data.py` with `ingest(data_root)`, `load_registry(data_root)` and a CLI. Retain source hashes and use atomic registry replacement.
- [x] Run the focused tests and ingest the downloaded files.

## Task 2 — Causal candidate forecast

- [x] Add failing tests for `blend_irradiance(baseline, target_clear, origin, registry)` including future, stale, missing, night and invalid samples.
- [x] Implement `fengyun_forecast.py`. Fixed constants, explicit source trace and per-lead weights use the design formula.
- [x] Extend `forecast_pv` with an optional diagnostics argument, preserving its two-value return and existing callers.

## Task 3 — Runtime integration

- [x] Extend method validation in runtime and service, introduce one experimental case in `fengyun_cases.json`, and expose its candidate method in the existing selector.
- [x] Bind registry and sample provenance into each saved candidate packet. Keep existing-method packets compatible.
- [x] Add API persistence/isolation and missing-input tests. Show source status in reports and the existing source detail area.

## Task 4 — Evidence and handoff

- [x] Run all original regressions plus the new tests and eight Node groups.
- [x] Run actual baseline/candidate API calculations at identical conditions and a legacy-origin fallback case. Save results and limited-sample forecast comparisons in `artifacts/fengyun-results`.
- [x] Review changes, fix identified issues and produce English integration instructions and a changed-file manifest. Clearly record missing multi-day evaluation and installation coverage.

## Evidence boundary

Initial implementation and smoke-test tasks above are complete. Multi-date validation, full24h reference coverage, measured availability and second-computer installation remain pending. The matched closed-loop comparison uses a complete12h window after the24h attempt identified four missing reference bins.
