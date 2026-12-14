# Fengyun short-term blend: multi-day validation

> **Note - the evaluation window overlaps held-out test days of the model protocol (july_test, august_test); they were not used to fit the model, but they are not fresh for this repository either.**
> 
> - `july_test` (held_out_test): overlap 2026-07-04T00:00:00+00:00 to 2026-07-30T12:00:00+00:00, 27 day(s)
> - `august_test` (held_out_test): overlap 2026-08-02T06:00:00+00:00 to 2026-08-28T12:00:00+00:00, 27 day(s)

> **EXPLORATORY RUN, NOT A VERDICT.** Three days of real samples (2026-07-04, 2026-08-10, 2026-09-09); the decision rule is a proposed default that is not frozen or approved; three days cannot meet its evidence floor. The verdict line below is the tool's answer to that, not a statement about the method.

## Verdict

**`insufficient_evidence`** - there is not enough evidence for either answer

- evidence requirement 'independent_days' not met: 3 independent day(s) with a usable reference value; the rule requires 10
- evidence requirement 'origin_count' not met: 3 origin(s) where the candidate actually used samples; the rule requires 20
- evidence requirement 'primary_pairs' not met: 15 paired observation(s) in leads 1-6; the rule requires 120
- evidence requirement 'secondary_pairs' not met: 62 paired observation(s) in leads 1-48; the rule requires 200

| check | passed | detail |
|---|---|---|
| independent_days | no | 3 independent day(s) with a usable reference value; the rule requires 10 |
| origin_count | no | 3 origin(s) where the candidate actually used samples; the rule requires 20 |
| primary_pairs | no | 15 paired observation(s) in leads 1-6; the rule requires 120 |
| secondary_pairs | no | 62 paired observation(s) in leads 1-48; the rule requires 200 |

## What was run

- mode: **real** (real data)
- data set: real observation and GFS archive
- window: 2026-07-04T00:00:00+00:00 to 2026-09-09T23:00:00+00:00, origins every 3 h
- origins: 188 evaluated of 188 selected
- code digest of this tool: `d27e01072ee0c591bc0f36ab9dd9fa9bd98bfa062d58dfbd4523e718c4e3fc19`
- recipe reported by the runtime: `fy-clear-blend-v1`
- command: `python tools/fengyun_validation/run_validation.py real --start 2026-07-04T00:00:00Z --end 2026-09-09T23:00:00Z --registry <registry directory> --data-root <FY4B_AGRI_SSR data root> --out <output directory> --quiet`
- trained baseline periods: checked against the training manifest (`training_manifest.json`, SHA256 `7608d1a32a21d3f482c5f34cbe566578bc6f97b71b8a49a7e0e610f6c4ed9959`); 54 day(s) of the window overlap a recorded period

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
| registry (3 file(s)) | `87785a3d8e6ca4b0158d5a1e124bfec03963696050257b7c8e08a30b4d79d23d` |
| research (8 file(s)) | `6eedd3357fce2ec2199c7b7d0770946778ab46ef9a0fb30546178e4548247383` |
| satellite (6 file(s)) | `5900a975ded55dcee823bd53b27e99279bdea7360052030d19d2f04af4f9ac12` |

The complete list, file by file, is in `result.json` under `inputs`.

## Data actually used

- origins where the candidate used satellite samples: 3
- origins that fell back: 185
- fallback reasons: insufficient_eligible_samples: 185
- independent days: 61 in leads 1-6, 61 in leads 1-48, 3 with the candidate used
- samples visible in the per-origin view, mean: 1403; samples the recipe actually used, mean: 3.00
- mean blend weight at lead 1: 0.1383
- hours filled because a baseline had no value: nwp_corrected: 0, nwp_raw: 0, smart_persistence: 0

## PV power error per lead

Mean absolute error in kW, per forecast lead, over the pairs kept by the rule: the reference value must be at least 0.5 kW. Leads with no usable pair are omitted from the table and are listed in `per_lead_mae.csv`.

| lead (h) | pairs | nwp_corrected | nwp_raw | smart_persistence | fengyun_blend |
|---|---|---|---|---|---|
| 1 | 182 | 43.209 | 52.388 | 27.207 | 43.200 |
| 2 | 182 | 43.580 | 41.252 | 30.799 | 43.578 |
| 3 | 121 | 42.830 | 53.456 | 43.848 | 42.832 |
| 4 | 121 | 41.185 | 45.441 | 43.361 | 41.189 |
| 5 | 121 | 42.047 | 30.552 | 33.573 | 42.031 |
| 6 | 60 | 43.595 | 47.293 | 46.280 | 43.595 |
| 7 | 60 | 33.221 | 30.726 | 30.902 | 33.221 |
| 8 | 60 | 41.046 | 12.328 | 13.120 | 41.046 |
| 15 | 7 | 54.546 | 1.086 | 2.616 | 54.546 |
| 16 | 40 | 50.168 | 24.233 | 27.982 | 50.168 |
| 17 | 60 | 48.401 | 47.495 | 51.878 | 48.401 |
| 18 | 67 | 48.219 | 57.851 | 55.269 | 48.219 |
| 19 | 100 | 48.532 | 49.293 | 50.210 | 48.532 |
| 20 | 120 | 49.113 | 56.471 | 55.350 | 49.113 |
| 21 | 127 | 47.425 | 60.821 | 55.618 | 47.425 |
| 22 | 160 | 50.043 | 54.883 | 47.559 | 50.043 |
| 23 | 180 | 47.321 | 54.659 | 47.288 | 47.321 |
| 24 | 181 | 43.986 | 55.763 | 47.213 | 43.986 |
| 25 | 181 | 42.126 | 51.088 | 46.557 | 42.126 |
| 26 | 181 | 43.573 | 41.716 | 39.106 | 43.573 |
| 27 | 121 | 42.288 | 51.797 | 52.556 | 42.288 |
| 28 | 121 | 40.535 | 44.859 | 48.644 | 40.535 |
| 29 | 121 | 42.003 | 31.520 | 33.817 | 42.003 |
| 30 | 60 | 39.105 | 40.712 | 47.596 | 39.105 |
| 31 | 60 | 29.393 | 26.574 | 32.401 | 29.393 |
| 32 | 60 | 40.334 | 12.556 | 13.847 | 40.334 |
| 39 | 6 | 55.036 | 2.175 | 2.777 | 55.036 |
| 40 | 39 | 51.134 | 21.572 | 26.999 | 51.134 |
| 41 | 58 | 47.849 | 46.882 | 50.390 | 47.849 |
| 42 | 64 | 48.071 | 57.605 | 56.684 | 48.071 |
| 43 | 97 | 47.143 | 46.490 | 53.608 | 47.143 |
| 44 | 116 | 47.364 | 55.640 | 61.248 | 47.364 |
| 45 | 123 | 45.235 | 58.715 | 64.129 | 45.235 |
| 46 | 156 | 48.433 | 53.858 | 56.815 | 48.433 |
| 47 | 174 | 46.937 | 54.641 | 54.605 | 46.937 |
| 48 | 175 | 44.375 | 56.958 | 54.009 | 44.375 |

![MAE by lead](plots/mae_by_lead_pv_power_kw.png)

## Radiation error per lead

Mean absolute error in W/m2, per forecast lead, over the pairs kept by the rule: the reference value must be at least 10.0 W/m2. Leads with no usable pair are omitted from the table and are listed in `per_lead_mae.csv`.

| lead (h) | pairs | nwp_corrected | nwp_raw | smart_persistence | fengyun_blend |
|---|---|---|---|---|---|
| 1 | 182 | 147.245 | 172.647 | 94.463 | 147.253 |
| 2 | 181 | 141.550 | 135.880 | 108.054 | 141.544 |
| 3 | 121 | 148.354 | 176.313 | 155.442 | 148.364 |
| 4 | 121 | 139.950 | 150.557 | 150.921 | 139.962 |
| 5 | 120 | 130.458 | 98.745 | 115.214 | 130.411 |
| 6 | 60 | 146.179 | 155.321 | 156.601 | 146.179 |
| 7 | 60 | 103.966 | 97.635 | 99.811 | 103.966 |
| 8 | 59 | 109.339 | 34.894 | 38.985 | 109.339 |
| 15 | 5 | 140.345 | 3.724 | 10.014 | 140.345 |
| 16 | 40 | 143.062 | 74.713 | 84.441 | 143.062 |
| 17 | 60 | 150.505 | 148.403 | 164.840 | 150.505 |
| 18 | 65 | 154.338 | 192.396 | 186.797 | 154.338 |
| 19 | 100 | 155.881 | 160.952 | 165.993 | 155.881 |
| 20 | 120 | 163.860 | 184.226 | 184.840 | 163.860 |
| 21 | 125 | 160.315 | 203.955 | 191.542 | 160.315 |
| 22 | 160 | 168.163 | 183.025 | 162.057 | 168.163 |
| 23 | 180 | 160.629 | 179.537 | 160.354 | 160.629 |
| 24 | 181 | 149.996 | 184.277 | 160.452 | 149.996 |
| 25 | 181 | 144.920 | 170.048 | 159.319 | 144.920 |
| 26 | 180 | 142.382 | 137.650 | 135.175 | 142.382 |
| 27 | 121 | 147.197 | 173.496 | 182.985 | 147.197 |
| 28 | 121 | 139.213 | 150.429 | 166.458 | 139.213 |
| 29 | 120 | 130.996 | 102.628 | 114.093 | 130.996 |
| 30 | 60 | 132.190 | 135.388 | 160.756 | 132.190 |
| 31 | 60 | 93.259 | 84.972 | 104.085 | 93.259 |
| 32 | 59 | 107.779 | 35.987 | 40.258 | 107.779 |
| 39 | 4 | 142.660 | 8.059 | 11.158 | 142.660 |
| 40 | 39 | 146.786 | 65.823 | 82.047 | 146.786 |
| 41 | 58 | 148.699 | 146.231 | 160.349 | 148.699 |
| 42 | 62 | 154.220 | 190.914 | 192.952 | 154.220 |
| 43 | 97 | 151.397 | 150.877 | 179.608 | 151.397 |
| 44 | 116 | 157.600 | 181.106 | 206.026 | 157.600 |
| 45 | 121 | 153.922 | 196.078 | 223.228 | 153.922 |
| 46 | 156 | 162.520 | 178.566 | 195.608 | 162.520 |
| 47 | 174 | 159.083 | 179.250 | 187.600 | 159.083 |
| 48 | 175 | 151.906 | 188.095 | 184.557 | 151.906 |

![MAE by lead](plots/mae_by_lead_radiation_w_m2.png)

## Paired differences

Candidate minus baseline, on the same origins and the same hours; negative means the candidate is better. Origins where the candidate fell back are excluded here (see the sensitivity analysis in `result.json`).

| baseline | window | pairs | days | MAE candidate | MAE baseline | difference | interval | skill score |
|---|---|---|---|---|---|---|---|---|
| nwp_corrected | 1-6 h | 15 | 3 | 40.057 | 40.261 | -0.204 | [-1.977, 1.049] | 0.0051 |
| nwp_corrected | 1-48 h | 62 | 3 | 38.474 | 38.523 | -0.049 | [-0.494, 0.250] | 0.0013 |
| nwp_raw | 1-6 h | 15 | 3 | 40.057 | 40.440 | -0.383 | [-10.457, 13.256] | 0.0095 |
| nwp_raw | 1-48 h | 62 | 3 | 38.474 | 40.599 | -2.125 | [-7.243, 3.807] | 0.0523 |
| smart_persistence | 1-6 h | 15 | 3 | 40.057 | 30.776 | +9.280 | [-2.795, 20.953] | -0.3015 |
| smart_persistence | 1-48 h | 62 | 3 | 38.474 | 43.356 | -4.882 | [-21.412, 6.171] | 0.1126 |

### Fallback sensitivity

The same test with the origins where the candidate fell back kept in as an exactly zero difference. If the two rows disagree, the verdict depends on how many origins fell back, which is worth knowing.

| basis | window | pairs | difference | interval |
|---|---|---|---|---|
| candidate used only | 1-6 h | 15 | -0.204 | [-1.977, 1.049] |
| fallbacks counted as zero | 1-6 h | 787 | -0.004 | [-0.036, 0.020] |
| candidate used only, 1-48 h | 1-48 h | 62 | -0.049 | [-0.494, 0.250] |
| fallbacks counted as zero, 1-48 h | 1-48 h | 3862 | -0.0007936 | [-0.007, 0.004] |

![paired difference](plots/paired_difference_intervals.png)

![difference per day](plots/paired_difference_by_day.png)

## What this result does and does not say

- The numbers come from real station observations and the real GFS archive.
- The real satellite samples were used through the registry supplied for this run; the skill statement is limited to the days present in that registry.
- Sample availability is an assumption (product creation plus thirty minutes), not a receipt log; the causality check is only as good as that assumption.
- The verdict is the output of one frozen rule on one data set. It is not a proof and it is not transferable to other sites.

## Notes

- Weather-run availability is an assumption (initialisation plus six hours), not a delivery log.
- Satellite availability is an assumption (product creation plus thirty minutes), not a receipt log.
- MODEL PROTOCOL: the evaluation window overlaps held-out test days of the model protocol (july_test, august_test); they were not used to fit the model, but they are not fresh for this repository either
- More than half of the origins fell back to the baseline; the comparison rests on the remainder.

