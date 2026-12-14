# Fengyun validation tool: test results

Written 4 November 2026, revised the same day after an independent review of the tests. Environment:
Windows 11, Python 3.12.10 (numpy 2.5.2, pandas 3.0.5, pvlib 0.16.1), Node.js 22.17.0, one computer.
Nothing was run on a second computer, Linux or Docker. **No real Fengyun validation has been run**:
there is no real multi-day satellite registry on this machine.

## 1. Commands and counts

```powershell
$py = 'python'   # a Python 3.12 environment with the project's requirements

# the validation tool's own tests
cd <repository root>\tools
& $py -m unittest discover -s fengyun_validation/tests -t .

# the product's tests, unchanged
cd <repository root>\AfriCast_Product_MVP
& $py -m unittest discover -s tests
node tests\test_energy_ui.cjs   # and the other nine test_*.cjs files

# the deliberate-breakage check (edits files, runs tests, restores files)
cd <repository root>\tools
& $py fengyun_validation/mutation_check.py
```

| Suite | Result |
|---|---|
| Validation tool | **121 tests passed**, 0 failed (about 55 s) |
| Product Python suite | **462 tests passed**, 0 failed, 1 skipped (unchanged, about 55-85 s) |
| Product Node groups | **10 of 10 passed** |
| Mutation checks | **33 of 33 mutations caught** (about 3.5 min) |

Tests per file: `test_config` 10, `test_registry` 17, `test_metrics` 20, `test_verdict` 12,
`test_png` 5, `test_synthetic` 12, `test_pipeline` 13, `test_report` 8, `test_statistics` 4,
`test_protocol` 13, `test_end_to_end` 6.

## 2. Mutation checks

For each mutation one line of the tool is changed on purpose (a removed check, an off-by-one, a
swapped sign, a clipped percentile, a dropped condition), the tests that should notice are run, and
the file is restored byte for byte; the runner verifies the SHA256 of every restored file and stops if
a file was not restored. `mutation_check.py` lists all 33 and writes the JSON summary to the temporary
folder.

| Area | Mutations | Caught | Survivors |
|---|---|---|---|
| Registry and causality | 4 | 4 | none |
| Verdict (including the headline sentences) | 5 | 5 | none |
| Statistics (signs, windows, floors, bootstrap) | 9 | 9 | none |
| Pipeline (trace check, daytime origins, fallback counting, primary block, protocol overlap) | 5 | 5 | none |
| Decision rule loader | 2 | 2 | none |
| Synthetic generator | 2 | 2 | none |
| Report writer | 2 | 2 | none |
| Forecast plumbing and PV conversion | 2 | 2 | none |
| Plot writer | 1 | 1 | none |

**What an independent review showed.** The first version of this table reported 26 of 26 caught, and
that number was **not** evidence that the tests were complete: the mutations had been written by the
same person who wrote the tests. An independent review then ran five mutations of its own, chosen
without seeing the test suite, and **all five survived**:

1. `pipeline.statistics()` computing `short_primary` with the fallback origins left in;
2. the upper bound of the bootstrap interval clipped to the maximum resample instead of the 97.5 %
   point;
3. the bootstrap never drawing the last day;
4. `window_mae` averaging signed errors instead of absolute errors;
5. `verdict.headline('supported')` returning the "not supported" sentence.

Each of them would have changed a published number or a verdict without breaking a test. Tests were
added for all five (`tests/test_statistics.py`, new cases in `test_metrics` and `test_verdict`) and all
five are now part of the runner, which is why the table says 32. A third party can still find a gap:
the honest claim is only that these 32 specific behaviours are covered by a test, not that the suite
is complete. The lesson is recorded here rather than hidden.

## 3. Example runs committed with this release

Both are in `docs/fengyun-validation-examples/` and both carry their own `report.md`,
`result.json`, CSVs and plots.

### Synthetic demonstration (labelled synthetic everywhere)

```powershell
& $py tools\fengyun_validation\run_validation.py synthetic --days 40 `
    --out docs\fengyun-validation-examples\synthetic-demonstration
```

Verdict `supported`. 120 origins, 120 with the candidate used, 0 fallbacks, 40 independent days,
570 paired observations in leads 1-6. Paired PV-power MAE difference against `nwp_corrected`:
**-1.091 kW, 95 % interval [-1.346, -0.853]**; 1-48 h window -0.213 kW [-0.263, -0.166]. Skill score
in the short window 0.061. The numbers come from the generator; they say nothing about Fengyun or
Praslin.

In that synthetic run the candidate did use samples at every origin, so its column is a real result of
the pipeline: it beats the registered baseline (`nwp_corrected`, 17.9 kW) and is well behind
`smart_persistence` (9.1 kW) in leads 1-6. The report shows all four columns side by side. Whether the
registered comparison against `nwp_corrected` is the right one is a question for the project lead, not
something this tool decides.

The same generator settings that make the samples useless (`--scenario noisy_samples`) give
`not_supported`, and three days with the shipped rule give `insufficient_evidence`; both are covered
by `tests/test_end_to_end.py`.

### Baseline pipeline on real data

```powershell
& $py tools\fengyun_validation\run_validation.py real `
    --start 2026-07-01T00:00:00Z --end 2026-09-30T23:00:00Z `
    --out docs\fengyun-validation-examples\real-baseline
```

Verdict `insufficient_evidence`, and it must be: this run was made without a registry (the real samples are not
part of the repository), so the candidate fell back at all 246 origins (`missing_registry`) and 0 days have a candidate. What the run
does prove is that the real observations, the real GFS archive and the trained model go through the
pipeline: 79 days carry a usable daytime reference.

**This run says nothing about the blend.** Because every origin fell back, the candidate column equals
`nwp_corrected` by construction, and the report says so in as many words. The only statement that can
be made from these numbers is about the baselines. On real July-September data the locally corrected
GFS has a larger error at lead 1 than smart persistence: **41.9 kW against 28.0 kW**. Leads 1 to 6,
PV power, mean absolute error in kW: `nwp_corrected` 41.9, 42.4, 42.4, 40.4, 40.7, 41.3;
`nwp_raw` 48.8, 38.1, 50.2, 43.2, 28.4, 44.5; `smart_persistence` 28.0, 29.7, 43.9, 41.8, 32.1, 45.1.
These are descriptions of baselines, not skill claims: they depend on which hours survive the
reference floor at each lead, and the lead-by-lead counts are in the tables.

The window was moved from May-June to July-September because the earlier window overlapped the days
the trained baseline was fitted (2026-05-03 to 2026-05-31) and selected (2026-06-01 to 2026-06-15) on.
The new window is clear of both, and the report carries a note that it still overlaps the July and
August test days of the model protocol (30 and 27 days). Only September is clear of every period the
manifest records. The tool now reads `outputs/training_manifest.json` on every run and prints such an
overlap at the top of the report and in `result.json` under `protocol_overlap`.

## 4. Reproducibility

Two runs of the same command into different directories give byte-identical `result.json`, CSVs and
PNG files; only the recorded command line in `report.md` differs, because it contains the output path.
No wall-clock timestamp is written anywhere in the outputs. `tests/test_end_to_end.py` compares every
written file of two runs byte for byte.

## 5. Defects found while building this (all fixed)

Found by an independent review of the tests after the first release of the tool:

- the primary block could have been computed with fallback origins left in, and nothing would have
  noticed - it would have moved the published difference and the verdict;
- the bootstrap interval could have been clipped to the maximum resample, or have stopped drawing the
  last day, and no test would have failed;
- `window_mae` could have averaged signed errors;
- the "supported" headline could have printed the "not supported" sentence;
- the evaluation window was not compared with the trained model's periods at all, so a run on days
  the baseline was fitted on would have looked like an independent test.

Found while building:

- The decision rule's window `[1, 6]` was first used as if it were the *list* of leads `1` and `6`, so
  the short-window comparison contained two leads instead of six. Found by checking why 12 days
  produced 72 pairs instead of 216.
- Night hours were counted in the statistics, so a third of the 48-hour pairs had zero error for every
  method and the differences were diluted. Found by looking at a real run where several leads read
  exactly `0.000`. Fixed with a reference floor, which is now part of the rule - and that is the reason
  the rule carries an amendment history instead of a claim that it was written before any number.
- The synthetic generator mapped 15-minute sample starts onto an hourly index, so only one sample per
  hour was generated instead of four. Found by a test asserting the sample count.
- The `--sample-noise` default silently overrode the chosen scenario. Found by comparing two runs.
- The first version of the causality test proved nothing: the forged sample was rejected earlier by the
  structural check, so the causality branch was never reached. The check order and the test were
  rewritten.
- A real run without a registry crashed twice: `NaN` is not valid JSON, and the bar chart could not
  draw a missing difference.
- The mutation runner failed to restore files with CRLF line endings; it now works on bytes and
  verifies the SHA256 after every restore.
- The committed `result.json` carried an absolute path of the machine that produced it; the manifest
  path is now recorded relative to the repository.

## 6. What is not verified

- **The real skill of the blend.** No real multi-day registry exists here and no real Fengyun
  validation has been run. That is the whole point of the tool and it needs the project lead's data.
- **Availability times.** They are assumptions (product creation + 30 minutes; weather initialisation
  + 6 hours). There is no receipt log, so the causality check is exactly as good as those numbers.
- The trained `nwp_corrected` model was used as delivered; it was not retrained or tuned.
- The registry loader against a real data root: it was exercised through the frozen loader's own code
  path with generated registries, and with the reason `missing_registry`. The first real run must be
  watched.
- A second computer, Linux, Docker, another Python version.
- The verdict of the shipped rule on real data. The rule is still a proposal: it was amended during
  development, it is frozen with the hash printed in every result, and it has to be frozen again
  unchanged, with the project lead's approval, before the first real Fengyun verdict.
