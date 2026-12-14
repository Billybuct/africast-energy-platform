# Fengyun short-term blend: multi-day validation

> **SYNTHETIC DATA - produced by a generator with a known truth, says nothing about the real atmosphere**

## Verdict

**`supported`** - the short-term blend is supported by this data


| check | passed | detail |
|---|---|---|
| independent_days | yes | 40 independent day(s) with a usable reference value; the rule requires 10 |
| origin_count | yes | 120 origin(s) where the candidate actually used samples; the rule requires 20 |
| primary_pairs | yes | 570 paired observation(s) in leads 1-6; the rule requires 120 |
| secondary_pairs | yes | 2913 paired observation(s) in leads 1-48; the rule requires 200 |
| primary_interval_below_zero | yes | paired MAE difference in leads 1-6 against nwp_corrected is -1.091 pv_power_kw, 95 % interval [-1.346, -0.8527]; the interval must lie entirely below zero |
| secondary_window_not_worse | yes | paired MAE difference in leads 1-48 is -0.2135 pv_power_kw (allowed at most 0); interval [-0.2635, -0.166] |

## What was run

- mode: **synthetic** (synthetic generator)
- data set: synthetic clear-sky-index series (known truth)
- window: 2027-01-11T00:00:00+00:00 to 2027-02-19T23:00:00+00:00, origins every 3 h
- origins: 120 evaluated of 120 selected
- code digest of this tool: `d27e01072ee0c591bc0f36ab9dd9fa9bd98bfa062d58dfbd4523e718c4e3fc19`
- recipe reported by the runtime: `fy-clear-blend-v1`
- command: `python tools/fengyun_validation/run_validation.py synthetic --days 40 --out docs/fengyun-validation-examples/synthetic-demonstration --quiet`
- trained baseline periods: checked against the training manifest (`training_manifest.json`, SHA256 `7608d1a32a21d3f482c5f34cbe566578bc6f97b71b8a49a7e0e610f6c4ed9959`); 0 day(s) of the window overlap a recorded period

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
| corrector/linear_recalibration | `a=0.488417697315;b=0.062113454391` |
| legacy/data_model.py | `66552fee83ae22f0aba503e48495b3f3490bbd0fa00b5a1809cbe538483cad68` |
| research/data_contract.py | `ca055d0963a6603cc088c6677bb9ac6643ee066968989e180087cf22572b46ab` |
| research/energy_adapter.py | `02bc38e8efa41a221ee513a6f21de19ffb0bb7f21c3716e79b88befebb01979c` |
| research/features.py | `c80ecf01be88e1c68b6311e1131acb5ace403b5664a0d0aa7725c622f72f7a1b` |
| research/fengyun_data.py | `0a05965890f41ee5eed443f374090cf866232fa455ae55e4a17e6b9baaa0417f` |
| research/fengyun_forecast.py | `1c4b37eeb4a1edc3cc0b9349f79e41fa1c96e84c342feeec66f2c465c92b79ca` |
| research/forecast_archive_manifest.json | `94cfd63f53a7ca96cbb94140f1c3d29f61625c460884707d23b3f38adf90181a` |
| research/outputs/training_manifest.json | `7608d1a32a21d3f482c5f34cbe566578bc6f97b71b8a49a7e0e610f6c4ed9959` |
| research/run_energy.py | `fd9ec544e1dffcaa8d57ce9ad0fb1ffc80b523306b26a75ebe315d62b3bb3afc` |
| synthetic/generator_parameters | `68e5f1613d6f3648b165c1b88ccd66c4201676d9af2e2fc7fac64538c225025a` |
| synthetic/observations | `2a93ad33b92642ecef18cb7447ed889563b033638972ad16e55f98a0e9751660` |
| synthetic/registry | `637094e2fe878901625081619219b5eb493225aa816c96189e94572a6cf939c5` |
| synthetic/truth_index_series | `19b0da5a6f59950c145aa9e4a4e7f51f6f7d5a6abde294ba312ed64fac34998a` |

The complete list, file by file, is in `result.json` under `inputs`.

## Data actually used

- origins where the candidate used satellite samples: 120
- origins that fell back: 0
- independent days: 40 in leads 1-6, 40 in leads 1-48, 40 with the candidate used
- samples visible in the per-origin view, mean: 1384; samples the recipe actually used, mean: 3.00
- mean blend weight at lead 1: 0.1386
- hours filled because a baseline had no value: nwp_corrected: 0, nwp_raw: 0, smart_persistence: 0

## PV power error per lead

Mean absolute error in kW, per forecast lead, over the pairs kept by the rule: the reference value must be at least 0.5 kW. Leads with no usable pair are omitted from the table and are listed in `per_lead_mae.csv`.

| lead (h) | pairs | nwp_corrected | nwp_raw | smart_persistence | fengyun_blend |
|---|---|---|---|---|---|
| 1 | 120 | 21.436 | 40.717 | 6.892 | 18.778 |
| 2 | 120 | 18.113 | 35.090 | 9.143 | 16.853 |
| 3 | 105 | 17.840 | 35.063 | 8.949 | 17.027 |
| 4 | 80 | 20.435 | 40.918 | 11.609 | 19.913 |
| 5 | 80 | 14.856 | 29.479 | 10.345 | 14.633 |
| 6 | 65 | 11.701 | 22.730 | 8.795 | 11.597 |
| 7 | 40 | 13.234 | 27.738 | 10.434 | 13.234 |
| 8 | 40 | 6.245 | 13.299 | 4.921 | 6.245 |
| 9 | 25 | 0.795 | 0.306 | 0.109 | 0.795 |
| 15 | 21 | 1.441 | 0.645 | 0.228 | 1.441 |
| 16 | 40 | 6.874 | 14.680 | 7.044 | 6.874 |
| 17 | 40 | 13.427 | 29.613 | 15.911 | 13.427 |
| 18 | 61 | 12.906 | 30.852 | 13.918 | 12.906 |
| 19 | 80 | 15.623 | 36.936 | 16.726 | 15.623 |
| 20 | 80 | 19.701 | 46.676 | 21.935 | 19.701 |
| 21 | 101 | 19.267 | 46.770 | 21.409 | 19.267 |
| 22 | 120 | 19.765 | 46.907 | 21.979 | 19.765 |
| 23 | 120 | 20.817 | 50.325 | 24.427 | 20.817 |
| 24 | 120 | 21.916 | 54.121 | 26.286 | 21.916 |
| 25 | 120 | 21.811 | 51.689 | 25.210 | 21.811 |
| 26 | 120 | 18.365 | 44.760 | 22.205 | 18.365 |
| 27 | 105 | 18.027 | 44.134 | 21.646 | 18.027 |
| 28 | 80 | 20.530 | 47.937 | 24.574 | 20.530 |
| 29 | 80 | 14.560 | 35.270 | 17.036 | 14.560 |
| 30 | 65 | 11.295 | 27.573 | 14.256 | 11.295 |
| 31 | 40 | 13.009 | 29.025 | 16.315 | 13.009 |
| 32 | 40 | 6.072 | 12.916 | 7.956 | 6.072 |
| 33 | 25 | 0.795 | 0.316 | 0.180 | 0.795 |
| 39 | 20 | 1.381 | 0.612 | 0.242 | 1.381 |
| 40 | 40 | 7.035 | 13.420 | 7.094 | 7.035 |
| 41 | 40 | 13.881 | 28.926 | 15.463 | 13.881 |
| 42 | 60 | 13.816 | 29.543 | 15.293 | 13.816 |
| 43 | 80 | 15.998 | 32.165 | 17.281 | 15.998 |
| 44 | 80 | 20.399 | 46.296 | 23.253 | 20.399 |
| 45 | 100 | 20.388 | 42.341 | 21.736 | 20.388 |
| 46 | 120 | 20.403 | 42.882 | 21.206 | 20.403 |
| 47 | 120 | 21.774 | 50.618 | 23.128 | 21.774 |
| 48 | 120 | 23.109 | 49.231 | 24.079 | 23.109 |

![MAE by lead](plots/mae_by_lead_pv_power_kw.png)

## Radiation error per lead

Mean absolute error in W/m2, per forecast lead, over the pairs kept by the rule: the reference value must be at least 10.0 W/m2. Leads with no usable pair are omitted from the table and are listed in `per_lead_mae.csv`.

| lead (h) | pairs | nwp_corrected | nwp_raw | smart_persistence | fengyun_blend |
|---|---|---|---|---|---|
| 1 | 120 | 84.334 | 162.722 | 27.071 | 74.038 |
| 2 | 120 | 71.312 | 140.924 | 35.821 | 66.440 |
| 3 | 80 | 90.890 | 183.376 | 45.649 | 86.801 |
| 4 | 80 | 80.676 | 163.650 | 45.605 | 78.653 |
| 5 | 80 | 58.713 | 118.837 | 40.793 | 57.847 |
| 6 | 40 | 72.544 | 147.298 | 55.545 | 71.916 |
| 7 | 40 | 51.997 | 111.370 | 40.770 | 51.997 |
| 8 | 40 | 24.664 | 54.220 | 19.435 | 24.664 |
| 16 | 40 | 26.718 | 57.471 | 27.444 | 26.718 |
| 17 | 40 | 51.901 | 113.152 | 61.540 | 51.901 |
| 18 | 40 | 73.203 | 179.076 | 81.950 | 73.203 |
| 19 | 80 | 60.937 | 143.047 | 65.288 | 60.937 |
| 20 | 80 | 76.807 | 181.372 | 85.754 | 76.807 |
| 21 | 80 | 93.527 | 229.535 | 105.686 | 93.527 |
| 22 | 120 | 77.674 | 184.392 | 86.302 | 77.674 |
| 23 | 120 | 81.643 | 197.107 | 95.793 | 81.643 |
| 24 | 120 | 85.749 | 212.509 | 102.955 | 85.749 |
| 25 | 120 | 85.828 | 203.879 | 99.253 | 85.828 |
| 26 | 120 | 72.358 | 177.083 | 87.628 | 72.358 |
| 27 | 80 | 92.022 | 229.226 | 111.707 | 92.022 |
| 28 | 80 | 81.164 | 191.507 | 96.993 | 81.164 |
| 29 | 80 | 57.680 | 140.829 | 67.366 | 57.680 |
| 30 | 40 | 70.194 | 178.457 | 90.755 | 70.194 |
| 31 | 40 | 51.177 | 115.932 | 64.320 | 51.177 |
| 32 | 40 | 24.044 | 53.082 | 31.651 | 24.044 |
| 40 | 40 | 27.312 | 56.081 | 27.651 | 27.312 |
| 41 | 40 | 53.607 | 115.746 | 59.725 | 53.607 |
| 42 | 40 | 77.415 | 174.479 | 88.240 | 77.415 |
| 43 | 80 | 62.401 | 129.008 | 67.619 | 62.401 |
| 44 | 80 | 79.477 | 183.203 | 90.740 | 79.477 |
| 45 | 80 | 98.095 | 207.825 | 106.172 | 98.095 |
| 46 | 120 | 80.195 | 170.445 | 83.465 | 80.195 |
| 47 | 120 | 85.334 | 199.824 | 90.663 | 85.334 |
| 48 | 120 | 90.350 | 193.815 | 94.325 | 90.350 |

![MAE by lead](plots/mae_by_lead_radiation_w_m2.png)

## Paired differences

Candidate minus baseline, on the same origins and the same hours; negative means the candidate is better. Origins where the candidate fell back are excluded here (see the sensitivity analysis in `result.json`).

| baseline | window | pairs | days | MAE candidate | MAE baseline | difference | interval | skill score |
|---|---|---|---|---|---|---|---|---|
| nwp_corrected | 1-6 h | 570 | 40 | 16.809 | 17.900 | -1.091 | [-1.346, -0.853] | 0.0609 |
| nwp_corrected | 1-48 h | 2913 | 40 | 17.095 | 17.308 | -0.213 | [-0.263, -0.166] | 0.0123 |
| nwp_raw | 1-6 h | 570 | 40 | 16.809 | 34.891 | -18.082 | [-24.294, -11.513] | 0.5182 |
| nwp_raw | 1-48 h | 2913 | 40 | 17.095 | 38.530 | -21.435 | [-25.317, -17.812] | 0.5563 |
| smart_persistence | 1-6 h | 570 | 40 | 16.809 | 9.108 | +7.701 | [4.891, 10.875] | -0.8454 |
| smart_persistence | 1-48 h | 2913 | 40 | 17.095 | 17.234 | -0.139 | [-3.062, 2.713] | 0.0081 |

### Fallback sensitivity

The same test with the origins where the candidate fell back kept in as an exactly zero difference. If the two rows disagree, the verdict depends on how many origins fell back, which is worth knowing.

| basis | window | pairs | difference | interval |
|---|---|---|---|---|
| candidate used only | 1-6 h | 570 | -1.091 | [-1.346, -0.853] |
| fallbacks counted as zero | 1-6 h | 570 | -1.091 | [-1.346, -0.853] |
| candidate used only, 1-48 h | 1-48 h | 2913 | -0.213 | [-0.263, -0.166] |
| fallbacks counted as zero, 1-48 h | 1-48 h | 2913 | -0.213 | [-0.263, -0.166] |

![paired difference](plots/paired_difference_intervals.png)

![difference per day](plots/paired_difference_by_day.png)

## What this result does and does not say

- Every number above comes from the synthetic generator, not from Fengyun and not from Praslin. It shows that the pipeline can reach the correct verdict when it is known in advance; it says nothing about the real skill of the blend.
- Sample availability is an assumption (product creation plus thirty minutes), not a receipt log; the causality check is only as good as that assumption.
- The verdict is the output of one frozen rule on one data set. It is not a proof and it is not transferable to other sites.

## Notes

- Every number in a synthetic run comes from a generator, not from the sky over Praslin.
- The locally corrected baseline is a linear recalibration fitted on the synthetic pre-period, because the trained model of the research runtime learned real climatology and cannot be applied to a generated series.
- Generator settings: {'start': '2027-01-01T00:00:00Z', 'days': 40, 'training_days': 10, 'seed': 7, 'kt_mean': 0.62, 'kt_sd': 0.12, 'kt_phi': 0.93, 'nwp_bias': 0.1, 'nwp_noise': 0.35, 'sample_noise': 0.02, 'sample_bias': 0.0, 'observation_noise': 0.01, 'missing_truth_fraction': 0.0, 'sample_interval_minutes': 15}.
- MODEL PROTOCOL: the evaluation window does not overlap any period recorded in the training manifest

