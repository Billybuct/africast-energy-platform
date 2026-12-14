# Fengyun short-term blend: multi-day validation

> **Note - the evaluation window overlaps held-out test days of the model protocol (july_test, august_test); they were not used to fit the model, but they are not fresh for this repository either.**
> 
> - `july_test` (held_out_test): overlap 2026-07-01T06:00:00+00:00 to 2026-07-30T12:00:00+00:00, 30 day(s)
> - `august_test` (held_out_test): overlap 2026-08-02T06:00:00+00:00 to 2026-08-28T12:00:00+00:00, 27 day(s)

## Verdict

**`insufficient_evidence`** - there is not enough evidence for either answer

- evidence requirement 'independent_days' not met: 0 independent day(s) with a usable reference value; the rule requires 10
- evidence requirement 'origin_count' not met: 0 origin(s) where the candidate actually used samples; the rule requires 20
- evidence requirement 'primary_pairs' not met: 0 paired observation(s) in leads 1-6; the rule requires 120
- evidence requirement 'secondary_pairs' not met: 0 paired observation(s) in leads 1-48; the rule requires 200

| check | passed | detail |
|---|---|---|
| independent_days | no | 0 independent day(s) with a usable reference value; the rule requires 10 |
| origin_count | no | 0 origin(s) where the candidate actually used samples; the rule requires 20 |
| primary_pairs | no | 0 paired observation(s) in leads 1-6; the rule requires 120 |
| secondary_pairs | no | 0 paired observation(s) in leads 1-48; the rule requires 200 |

## What was run

- mode: **real** (real data)
- data set: real observation and GFS archive
- window: 2026-07-01T00:00:00+00:00 to 2026-09-30T23:00:00+00:00, origins every 3 h
- origins: 246 evaluated of 246 selected
- code digest of this tool: `d27e01072ee0c591bc0f36ab9dd9fa9bd98bfa062d58dfbd4523e718c4e3fc19`
- recipe reported by the runtime: `fy-clear-blend-v1`
- command: `python tools/fengyun_validation/run_validation.py real --start 2026-07-01T00:00:00Z --end 2026-09-30T23:00:00Z --out docs/fengyun-validation-examples/real-baseline --quiet`
- trained baseline periods: checked against the training manifest (`training_manifest.json`, SHA256 `7608d1a32a21d3f482c5f34cbe566578bc6f97b71b8a49a7e0e610f6c4ed9959`); 57 day(s) of the window overlap a recorded period

## Decision rule (frozen with the hash below; awaits the project lead)

- rule file: `decision_rule.json`, SHA256 `b4d1775ab44e5342c7d0d3c15b9c72fe273dff108504f94e3530c1750c2ca09a`
- registered on 2026-11-04, status: proposed_default_pending_project_lead_approval
- primary: paired MAE difference of **pv_power_kw**, leads 1-6, against **nwp_corrected**; the 95 % interval must lie entirely below zero
- secondary: leads 1-48 must not get worse than 0.0 pv_power_kw on average
- evidence floor: at least 10 independent days, 20 origins where the candidate was used, 120 and 200 paired observations
- interval: block bootstrap by day, 2000 resamples, seed 20261104
- status of this rule: it is a **proposal**. It was amended during development, it must be frozen again before the first real Fengyun verdict, and the project lead has to approve it.

> This file is frozen with the hash that every result records, so a result can be traced to exactly this rule. It was NOT written before any number existed. It was amended during development: the reference floors in windows.minimum_reference were added after the first real baseline numbers showed that night hours, where every method is trivially right, were dominating the 48-hour window; and this statement itself was corrected afterwards, because the earlier wording claimed the rule had been written before any number was computed, which was not true. It has to be frozen again, unchanged, before the first real Fengyun verdict; after that freeze any change is a new rule with a new hash and a new registration.

Amendments recorded in the rule file:

- 2026-11-04: first version: primary and secondary windows, evidence floors, bootstrap settings, origin selection, fallback handling
- 2026-11-04: added windows.minimum_reference (pv_power_kw 0.5, radiation_w_m2 10.0) after a real baseline run showed night hours with exactly zero error being counted in every lead
- 2026-11-04: statement corrected: the rule was not written before any number was computed, and the text now says what actually happened

## Inputs and their SHA256

| input | SHA256 |
|---|---|
| gfs (310 file(s)) | `1c2c25ce4a1b350e7ef44b7d51031aad918bbeba9b7f94d3e31c50b625c917bd` |
| legacy (1 file(s)) | `74f024e66bceaa26d511456b9410b1392b4ffe4296207ce4c9380021fb8824bf` |
| models (1 file(s)) | `24abfe45c1abbbce45d638a870dc939441b5096b54c2b6292b5ff928dc64a600` |
| observations (6 file(s)) | `e1795e15125b9984f1a039959ccfa1628b5bec8de177da80b8aae92552f7c754` |
| research (8 file(s)) | `6eedd3357fce2ec2199c7b7d0770946778ab46ef9a0fb30546178e4548247383` |
| satellite (6 file(s)) | `5900a975ded55dcee823bd53b27e99279bdea7360052030d19d2f04af4f9ac12` |

The complete list, file by file, is in `result.json` under `inputs`.

## Data actually used

- origins where the candidate used satellite samples: 0
- origins that fell back: 246
- fallback reasons: missing_registry: 246
- independent days: 79 in leads 1-6, 79 in leads 1-48, 0 with the candidate used
- samples visible in the per-origin view, mean: 0.00; samples the recipe actually used, mean: 0.00
- mean blend weight at lead 1: 0.0000
- hours filled because a baseline had no value: nwp_corrected: 0, nwp_raw: 0, smart_persistence: 0

## PV power error per lead

Mean absolute error in kW, per forecast lead, over the pairs kept by the rule: the reference value must be at least 0.5 kW. Leads with no usable pair are omitted from the table and are listed in `per_lead_mae.csv`.

| lead (h) | pairs | nwp_corrected | nwp_raw | smart_persistence | fengyun_blend |
|---|---|---|---|---|---|
| 1 | 237 | 41.941 | 48.826 | 28.022 | 41.941 |
| 2 | 237 | 42.368 | 38.126 | 29.717 | 42.368 |
| 3 | 158 | 42.362 | 50.182 | 43.882 | 42.362 |
| 4 | 158 | 40.449 | 43.153 | 41.795 | 40.449 |
| 5 | 158 | 40.742 | 28.358 | 32.107 | 40.742 |
| 6 | 79 | 41.309 | 44.494 | 45.130 | 41.309 |
| 7 | 79 | 30.840 | 28.935 | 28.921 | 30.840 |
| 8 | 79 | 39.728 | 11.893 | 13.295 | 39.728 |
| 9 | 1 | 26.301 | 7.602 | 61.032 | 26.301 |
| 10 | 1 | 2.907 | 1.123 | 32.093 | 2.907 |
| 11 | 1 | 40.127 | 11.345 | 1.983 | 40.127 |
| 15 | 11 | 49.779 | 2.466 | 2.864 | 49.779 |
| 16 | 57 | 45.176 | 21.880 | 26.067 | 45.176 |
| 17 | 78 | 44.937 | 46.053 | 47.594 | 44.937 |
| 18 | 89 | 44.099 | 53.805 | 50.684 | 44.099 |
| 19 | 135 | 46.023 | 44.015 | 45.586 | 46.023 |
| 20 | 156 | 47.387 | 53.538 | 53.582 | 47.387 |
| 21 | 167 | 46.349 | 56.946 | 53.646 | 46.349 |
| 22 | 213 | 48.431 | 50.162 | 46.236 | 48.431 |
| 23 | 234 | 45.737 | 51.335 | 45.479 | 45.737 |
| 24 | 235 | 42.983 | 53.109 | 46.692 | 42.983 |
| 25 | 236 | 41.781 | 47.932 | 45.541 | 41.781 |
| 26 | 236 | 42.750 | 38.959 | 38.651 | 42.750 |
| 27 | 158 | 42.695 | 49.209 | 52.112 | 42.695 |
| 28 | 158 | 40.231 | 42.616 | 47.557 | 40.231 |
| 29 | 158 | 40.667 | 29.283 | 33.227 | 40.667 |
| 30 | 79 | 37.813 | 38.791 | 46.659 | 37.813 |
| 31 | 79 | 28.824 | 25.529 | 32.864 | 28.824 |
| 32 | 79 | 38.951 | 12.275 | 14.428 | 38.951 |
| 33 | 1 | 22.024 | 3.865 | 55.838 | 22.024 |
| 34 | 1 | 7.937 | 3.435 | 26.268 | 7.937 |
| 35 | 1 | 26.502 | 2.880 | 10.126 | 26.502 |
| 39 | 10 | 50.194 | 3.458 | 3.187 | 50.194 |
| 40 | 55 | 45.867 | 20.918 | 25.161 | 45.867 |
| 41 | 75 | 46.156 | 47.093 | 47.839 | 46.156 |
| 42 | 85 | 44.346 | 53.743 | 51.666 | 44.346 |
| 43 | 130 | 44.778 | 43.252 | 51.484 | 44.778 |
| 44 | 150 | 46.315 | 53.803 | 60.204 | 46.315 |
| 45 | 161 | 44.368 | 55.633 | 61.239 | 44.368 |
| 46 | 206 | 47.391 | 51.067 | 54.693 | 47.391 |
| 47 | 225 | 45.790 | 52.249 | 53.511 | 45.790 |
| 48 | 226 | 43.201 | 54.137 | 51.721 | 43.201 |

![MAE by lead](plots/mae_by_lead_pv_power_kw.png)

## Radiation error per lead

Mean absolute error in W/m2, per forecast lead, over the pairs kept by the rule: the reference value must be at least 10.0 W/m2. Leads with no usable pair are omitted from the table and are listed in `per_lead_mae.csv`.

| lead (h) | pairs | nwp_corrected | nwp_raw | smart_persistence | fengyun_blend |
|---|---|---|---|---|---|
| 1 | 237 | 146.550 | 162.779 | 99.249 | 146.550 |
| 2 | 236 | 141.552 | 127.317 | 105.641 | 141.552 |
| 3 | 158 | 150.759 | 167.714 | 157.544 | 150.759 |
| 4 | 158 | 140.700 | 144.764 | 147.651 | 140.700 |
| 5 | 157 | 129.792 | 93.100 | 112.502 | 129.792 |
| 6 | 79 | 140.672 | 147.735 | 155.536 | 140.672 |
| 7 | 79 | 97.586 | 93.488 | 95.179 | 97.586 |
| 8 | 78 | 110.347 | 35.018 | 41.246 | 110.347 |
| 9 | 1 | 106.864 | 37.118 | 234.655 | 106.864 |
| 10 | 1 | 7.146 | 7.497 | 119.083 | 7.146 |
| 11 | 1 | 142.066 | 39.549 | 6.613 | 142.066 |
| 15 | 9 | 140.909 | 9.510 | 10.624 | 140.909 |
| 16 | 57 | 132.124 | 67.891 | 80.794 | 132.124 |
| 17 | 78 | 140.907 | 145.187 | 152.310 | 140.907 |
| 18 | 87 | 142.850 | 179.295 | 172.070 | 142.850 |
| 19 | 135 | 151.997 | 145.344 | 152.229 | 151.997 |
| 20 | 156 | 161.502 | 176.783 | 181.619 | 161.502 |
| 21 | 165 | 161.050 | 192.974 | 186.830 | 161.050 |
| 22 | 213 | 167.175 | 169.291 | 160.151 | 167.175 |
| 23 | 234 | 158.441 | 171.034 | 156.872 | 158.441 |
| 24 | 235 | 150.092 | 177.908 | 161.693 | 150.092 |
| 25 | 236 | 147.314 | 161.816 | 158.541 | 147.314 |
| 26 | 235 | 143.877 | 130.888 | 135.855 | 143.877 |
| 27 | 158 | 153.037 | 167.486 | 185.367 | 153.037 |
| 28 | 158 | 141.225 | 144.893 | 165.407 | 141.225 |
| 29 | 157 | 130.521 | 97.121 | 115.102 | 130.521 |
| 30 | 79 | 130.508 | 130.536 | 160.514 | 130.508 |
| 31 | 79 | 92.931 | 83.243 | 108.124 | 92.931 |
| 32 | 78 | 108.961 | 36.655 | 44.094 | 108.961 |
| 33 | 1 | 93.383 | 25.730 | 217.757 | 93.383 |
| 34 | 1 | 24.631 | 8.245 | 98.973 | 24.631 |
| 35 | 1 | 94.357 | 10.950 | 36.562 | 94.357 |
| 39 | 8 | 144.742 | 13.260 | 12.156 | 144.742 |
| 40 | 55 | 134.661 | 64.819 | 78.591 | 134.661 |
| 41 | 75 | 145.047 | 148.583 | 153.600 | 145.047 |
| 42 | 83 | 143.691 | 178.226 | 175.520 | 143.691 |
| 43 | 130 | 147.306 | 141.750 | 174.599 | 147.306 |
| 44 | 150 | 157.184 | 177.426 | 203.961 | 157.184 |
| 45 | 159 | 154.569 | 187.091 | 214.501 | 154.569 |
| 46 | 206 | 162.797 | 170.961 | 190.862 | 162.797 |
| 47 | 225 | 158.019 | 173.884 | 186.057 | 158.019 |
| 48 | 226 | 151.081 | 181.004 | 178.892 | 151.081 |

![MAE by lead](plots/mae_by_lead_radiation_w_m2.png)

## Paired differences

Candidate minus baseline, on the same origins and the same hours; negative means the candidate is better. Origins where the candidate fell back are excluded here (see the sensitivity analysis in `result.json`).

| baseline | window | pairs | days | MAE candidate | MAE baseline | difference | interval | skill score |
|---|---|---|---|---|---|---|---|---|
| nwp_corrected | 1-6 h | 0 | 0 | not available | not available | not available | [not available, not available] | not available |
| nwp_corrected | 1-48 h | 0 | 0 | not available | not available | not available | [not available, not available] | not available |
| nwp_raw | 1-6 h | 0 | 0 | not available | not available | not available | [not available, not available] | not available |
| nwp_raw | 1-48 h | 0 | 0 | not available | not available | not available | [not available, not available] | not available |
| smart_persistence | 1-6 h | 0 | 0 | not available | not available | not available | [not available, not available] | not available |
| smart_persistence | 1-48 h | 0 | 0 | not available | not available | not available | [not available, not available] | not available |

### Fallback sensitivity

The same test with the origins where the candidate fell back kept in as an exactly zero difference. If the two rows disagree, the verdict depends on how many origins fell back, which is worth knowing.

| basis | window | pairs | difference | interval |
|---|---|---|---|---|
| candidate used only | 1-6 h | 0 | not available | [not available, not available] |
| fallbacks counted as zero | 1-6 h | 1027 | +0.000 | [0.000, 0.000] |
| candidate used only, 1-48 h | 1-48 h | 0 | not available | [not available, not available] |
| fallbacks counted as zero, 1-48 h | 1-48 h | 5072 | +0.000 | [0.000, 0.000] |

![paired difference](plots/paired_difference_intervals.png)

_Daily paired-difference plot omitted because this run contains no eligible paired days._

## What this result does and does not say

- The numbers come from real station observations and the real GFS archive.
- No satellite sample was available, so this is a **baseline pipeline on real data** only. It proves the data handling, not the blend.
- Because every origin fell back, the candidate column in the tables above is **identical to `nwp_corrected` by construction**. It is not a measurement of the blend, and the errors of the other baselines say nothing about the blend either - they describe the baselines only.
- Sample availability is an assumption (product creation plus thirty minutes), not a receipt log; the causality check is only as good as that assumption.
- The verdict is the output of one frozen rule on one data set. It is not a proof and it is not transferable to other sites.

## Notes

- Weather-run availability is an assumption (initialisation plus six hours), not a delivery log.
- Satellite availability is an assumption (product creation plus thirty minutes), not a receipt log.
- MODEL PROTOCOL: the evaluation window overlaps held-out test days of the model protocol (july_test, august_test); they were not used to fit the model, but they are not fresh for this repository either
- The candidate never used a satellite sample in this run, so nothing here says anything about the blend; only the baselines were exercised.

