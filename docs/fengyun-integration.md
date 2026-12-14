# Fengyun stage 4–5 integration handoff

> **Historical integration record.** The original release verifier and package manifest are not included in this source snapshot. Current Fengyun download, configuration and verification commands are in `04_数据与验证说明/风云数据获取与配置/风云数据获取与配置说明.md`.

Development date is 4 November 2026. This working copy is based on the final V3 release, backend 1.3.0. The source release is retained separately. Use the changed-file manifest when merging into your concurrent development.

## Implemented scope

The app can ingest real FY-4B AGRI L2 SSR files, locate the Amitie nominal pixel with the official 105°E/4 km LUT, reject unusable data and persist source provenance. The optional method `fengyun_blend` changes irradiance before the existing PV conversion and optimization pipeline. Saved plans, reports, local assistant source explanations and source cards identify actual usage or fallback.

The six original cases and trained model weights are preserved. One experimental case, `amitie_fy_07_04_noon`, starts at 12:00 Seychelles time on 4 July 2026. It is outside the original six-case research evaluation. Original-method performance charts retain their original evidence.

## Data location and setup

Use the documented Python 3.12 environment and existing requirements. The dependencies already include h5py, pandas, numpy and pvlib. This iteration was tested with the existing research environment on the project owner's computer. Clean installation and a second computer remain unverified.

Set the data root in the PowerShell session used to ingest and launch.

```powershell
$env:AFRICAST_FENGYUN_ROOT='E:\competition\ZFwork\AfriCast_Data\fengyun\FY4B_AGRI_SSR'
```

On another computer, change the absolute path. Preserve this directory layout.

```text
FY4B_AGRI_SSR/
  raw/2026/07/04/*.NC
  auxiliary/FY4B-_DISK_1050E_GEO_NOM_LUT_20240227000000_4000M_V0001.raw
  docs/
  orders/
  processed/forecast_registry.json
```

The raw samples and official LUT are external data assets. They are outside this application working copy. Copy those assets separately or obtain the corresponding official files. No signed download credentials are required by the application.

Run from the application package root after environment setup.

```powershell
.\.venv\Scripts\python.exe '.\research\energy-model\fengyun_data.py' --data-root $env:AFRICAST_FENGYUN_ROOT
.\.venv\Scripts\python.exe launch.py --port 8002
```

In Operating conditions, choose `2026-07-04 12:00 · FY experiment` and `Fengyun short-term blend (experimental)`. Calculate, then inspect Data and models. The five current samples supply the latest three eligible good pixels for this origin.

## Registry and provenance contract

`fengyun_data.ingest(data_root, output=None)` creates `processed/forecast_registry.json` through atomic replacement. The envelope uses schema `africast.fengyun.registry.v1`, a canonical content SHA256 and a content object. The processor is `fy4b-ssr-amitie-v1`.

The content records the station, nominal row/column and coordinate, distance, variable SSI, units W/m², LUT hash, processing version, availability assumption and samples. Each sample records its original filename, root-relative path, SHA256, actual scan start/end, product creation time, assumed availability, null historical receipt time, SSI, DQF and quality status.

The supported LUT is pinned to SHA256 `59372f53a55bb7925008ed922c4b40f8ac72146e253e922af599560fdec51182`. The loader verifies registry content and the referenced original file hashes before use. These checks provide local data-integrity evidence, without an external authenticity signature.

`fengyun_data.load_registry(data_root, registry_path=None)` returns validated content with `registry_sha256`. `AFRICAST_FENGYUN_ROOT` controls the root. The fallback path is the sibling `AfriCast_Data/fengyun/FY4B_AGRI_SSR` directory.

## Forecast recipe and causal availability

Recipe `fy-clear-blend-v1` is an experimental fixed engineering rule. At the origin, require daytime, at least three distinct quality-3 samples, valid SSI, an actual scan end within two hours, and an assumed availability no later than the origin. The three selected samples must span at least 25 minutes. The current availability assumption is product creation plus 30 minutes. Historical receipt latency has not been measured.

For each selected sample, divide SSI by Haurwitz clear-sky irradiance at the scan midpoint. Use their median ratio clipped to 0–1.5. Multiply by each target hour's existing clear-sky irradiance to form a persistence candidate. Blend it with locally corrected GFS for lead hours 1–6 using the following weight.

```text
weight = 0.5 * exp(-lead_hours / 2) * exp(-latest_sample_age_hours)
candidate_GHI = (1 - weight) * corrected_GFS + weight * persistence_GHI
```

Hours 7–48 retain the original forecast. These constants are untrained and have no established multi-day skill. The default method remains `nwp_corrected`. The method intentionally falls back at nighttime origins and therefore does not provide a midnight cloud forecast from the current small sample.

Missing/invalid registries, invalid originals, insufficient eligible samples and nighttime origins preserve corrected-GFS numerical output and expose an explicit fallback reason. Meteorological fallback is distinct from numerical solver failure.

`forecast_pv(..., method, diagnostics=None)` retains its original two-value return. For the candidate, diagnostics contains `fengyun`. The runtime binds this trace to `packet.source.fengyun`, sets `fengyun_used` from actual eligibility and records relevant code hashes. The trace includes used file records, recipe, registry fingerprint, pixel, weights, intervals and baseline/candidate irradiance. The existing input fingerprint incorporates the source snapshot.

## Verification

```powershell
Push-Location .
..\.venv\Scripts\python.exe -m unittest discover -s tests -q
Pop-Location
.\.venv\Scripts\python.exe verify_fengyun.py
.\.venv\Scripts\python.exe run_fengyun_replay.py
```

The unit-test commands run from the app directory. The supplied `verify_fengyun.py` handles its own import paths and exercises the real API/session flow, reports, positive usage, historical-origin fallback and missing-registry fallback. It intentionally requires the downloaded external data.

The original `verify_package.py` and package manifest describe the immutable original V3 package. Modified files and the additional case require a regenerated release manifest/verifier when the final team package is assembled. Use the new verification artifacts for this development copy.

Initial verification recorded 118 Python tests passing and all eight original Node test groups passing. A real browser calculation was exercised using the added selector and case. Raw-input/registry integrity, bad timestamps, units, quality, source mutation, selected coverage, future exclusion, stale data, nighttime fallback, API validation, owner isolation and bilingual assistant provenance have focused tests.

## Initial results and remaining work

One origin's first six hours have observation-driven PV-reference MAE of about 34.28 kW for the baseline and 32.56 kW for the candidate. This reference is calculated using station radiation and the shared PV model. It is not measured facility production. The 48h comparison excludes hours with incomplete reference values or derived nighttime zeros.

A matched 12h closed-loop simulation produced zero unserved energy and zero constraint violations for both methods. Both had cost approximately USD259.87 and fuel194.57 L. The available sample did not change simulated operating cost in this window. Solver-limited replans occurred twice in each run and remain recorded.

The attempted 24h replay stopped on missing observation-driven PV in four 15-minute bins ending at 06:45, 07:00, 07:15 and 07:30 Seychelles time on 5 July. The 12h window ends at midnight and avoids those missing bins. Nighttime reference zeros are astronomically derived and counted in replay evidence. Full24h validation remains pending reference-data investigation.

Forecast-conditioned planned objectives differ between the methods, but do not establish realized savings. Their solver optimality intervals overlap in the initial run. Preserve solver gaps and use realized replay results for operating-effect claims.

Next work requires additional daytime sequences across multiple dates, verified observation coverage, a frozen evaluation set, latency sensitivity and spatial representativeness checks. Refining or training a satellite-feature forecasting model should use separate training/validation/holdout data. The current LUT is nominal navigation, and exact per-pixel acquisition time is unavailable. Revisit forecast behavior as evidence grows and retain negative results.

Recorded integration evidence is under `artifacts/fengyun-results`. Integrate the provenance fields into the team's knowledge graph, review mechanisms and map through the recorded station, pixel, time, source hash and plan identity.
