# Fengyun short-term blend: multi-day validation guide

Tool: `tools/fengyun_validation/`. It answers one question with one command: given a registry of
FY-4B SSR samples that covers several days, does the experimental blend `fengyun_blend` beat the
baselines in the first forecast hours, by enough evidence to say so?

The tool is ready. **The scientific question is not answered:** the real multi-day samples do not
exist on this machine yet, so no real verdict exists. Everything produced so far from generated data
is labelled synthetic in every file.

## 1. What it does

For every forecast origin (a whole UTC hour inside the evaluation window):

1. it takes the samples an operator *could* have had at that origin — a sample is visible only when
   its assumed availability (`available_time_assumed`) is not later than the origin;
2. it refuses a registry that contradicts itself (a product available before it was observed), and
   after the forecast it checks the trace of the recipe: if the recipe claims to have used a sample
   from the future, the run stops;
3. it builds four radiation forecasts from the same features, the same weather run and the same
   clear-sky series: `nwp_corrected`, `nwp_raw`, `smart_persistence` and `fengyun_blend`;
4. it converts all four, and the observed reference, through the **same** PV model, so a comparison
   is never polluted by a different converter;
5. it scores the same origins and the same hours against the observed reference (station radiation,
   and reference PV derived from observed radiation, temperature and wind);
6. it applies the decision rule, which is frozen with the hash printed in every result.

The recipe, the feature builder, the trained model and the PV model are the project's own frozen
code under `research/energy-model`; the tool only wraps them. `tests/test_pipeline.py` asserts
that the wrapper reproduces `run_energy.forecast_pv` to 1e-9.

## 2. What it needs

| Item | Notes |
|---|---|
| Python 3.12 with the project's requirements | the commands below use `python`; any 3.12 environment with `requirements.txt` installed works |
| Real station observations and the GFS archive | already in `research\energy-model\raw` |
| Trained models | `research\energy-model\outputs\models.joblib` |
| A Fengyun registry | from the project lead: ingested `forecast_registry.json` (one file or a directory), plus the data root it was ingested from |
| No network | nothing is downloaded; the tool never sends anything anywhere |

For a real run set the data root, because the registry loader re-checks every raw file hash against
it:

```powershell
$env:AFRICAST_FENGYUN_ROOT = '<path to the FY4B_AGRI_SSR data root>'
$py = 'python'   # a Python 3.12 environment with the project's requirements
```

## 3. The commands

The synthetic demonstration (proves that the pipeline can reach a verdict when the truth is known):

```powershell
cd <repository root>
& $py tools\fengyun_validation\run_validation.py synthetic --days 40 `
    --out artifacts\validation-examples\synthetic-demonstration
```

The baseline pipeline on real data (no satellite arm; proves that the data handling works on the
real observations and the real archive):

```powershell
& $py tools\fengyun_validation\run_validation.py real `
    --start 2026-07-01T00:00:00Z --end 2026-09-30T23:00:00Z `
    --out artifacts\validation-examples\real-baseline
```

The window is chosen to stay clear of the days the trained baseline was fitted and selected on (May
to mid-June). It still overlaps the July and August test days of the model protocol, and the report
says so in a note; only September is clear of every recorded period.

The real validation, once samples exist:

```powershell
& $py tools\fengyun_validation\run_validation.py real `
    --start 2026-09-01T00:00:00Z --end 2026-09-30T00:00:00Z `
    --registry <registry file or directory> --out <output directory>
```

Other switches: `--stride-hours` (hours between origins, default 3), `--day-limit` (first N days
only, for a quick look), `--config` (another rule file), `--quiet`. For the synthetic command the
skill knob is `--sample-noise`, `--sample-bias`, `--days`, `--seed` and `--scenario`
(`helpful`, `noisy_samples`, `biased_samples`, `too_few_days`, `custom`).

Exit codes: `0` the run finished (whatever the verdict), `2` the run could not start or crashed,
`3` the tool refused a registry that violates causality.

## 4. Outputs

| File | Content |
|---|---|
| `result.json` | the verdict, every check, all statistics, the rule with its hash, the SHA256 of every input, the code digest |
| `per_origin.csv` | one row per origin: did the candidate use samples, why it fell back, error of each method in both windows |
| `per_origin_lead_pv_power_kw.csv`, `per_origin_lead_radiation_w_m2.csv` | one row per origin and lead with the reference value and the error of every method |
| `per_lead_mae.csv` | mean absolute error per lead for all four methods |
| `report.md` | the readable report: verdict, checks, rule, inputs, data used, tables, plots, limitations |
| `plots/*.png` | error per lead (power and radiation), the paired difference per day, and the intervals per baseline |

No wall-clock timestamp is written anywhere, so two runs on the same inputs and the same arguments
produce byte-identical files. The recorded command line contains the output directory, so point
both runs at the same directory if you want a byte comparison of `report.md`.

## 5. The decision rule (the one thing that needs the project lead)

`tools/fengyun_validation/config/decision_rule.json` is the rule. It is loaded, hashed and printed
in every report; it cannot be changed from the command line.

**How the rule stands today.** It is frozen with the hash recorded in every result, so a result can
be traced to exactly one version of the rule. It was **not** written before any number existed: it
was **amended during development** (the reference floors for night hours were added after the first
real baseline numbers showed that night dominated the 48-hour window), and the file now carries that
amendment history and a corrected statement. **It must be frozen again, unchanged, before the first
real Fengyun verdict**, and the project lead has to approve it or send a different one. After that
freeze, any change is a new rule with a new hash and a new registration.

The default says:

- **primary:** the paired mean absolute error difference of **PV power**, leads **1 to 6**, candidate
  minus **`nwp_corrected`**, must have a **95 % interval entirely below zero**. The interval comes
  from a block bootstrap that resamples **whole days** (2000 resamples, fixed seed), because the
  hours of one day are not independent.
- **secondary:** the **1 to 48 hour** window must not get worse on average (the blend only touches
  leads 1 to 6, so this is a guard against collateral damage).
- **evidence floors:** at least **10 independent days**, at least **20 origins** where the candidate
  actually used samples, at least **120** paired observations in the short window and **200** in the
  long window. Below any floor the answer is `insufficient_evidence` — never `supported`.
- **fallbacks:** origins where the candidate fell back to the baseline are reported, excluded from
  the primary test, and put back in as an exactly zero difference in a sensitivity analysis in the
  same report.
- **night:** reference values below 0.5 kW (power) or 10 W/m2 (radiation) are left out, because at
  night every method is trivially right and counting those hours would dilute both errors.

Three words come out: `supported`, `not_supported`, `insufficient_evidence`.

## 6. What the tool checks, and what it cannot check

Checked by the tool, with a test for each: only samples available at the origin are visible; a
registry that contradicts itself is refused; a trace that names a future sample stops the run; the
comparison is paired and matched; the interval resamples days; the verdict cannot be `supported`
below the floors; a run is reproducible byte for byte; a synthetic run cannot be started as a real
one and the other way round (the registry flag is checked); and the evaluation window is compared
with `outputs/training_manifest.json`, so an overlap with the days the trained baseline was fitted
or selected on is printed at the top of the report and stored in `result.json` under
`protocol_overlap`.

Not checked, and it matters: **availability times are assumptions**, not a receipt log. The
registry records `creation + 30 minutes` as the assumed availability of every sample. If a real file
took longer to reach an operator, the tool's causality claim is still only as good as that
assumption. The same is true of the weather archive: `initialisation + 6 hours` is an assumption.

## 7. Tests and mutation checks

```powershell
cd tools
& $py -m unittest discover -s fengyun_validation/tests -t .        # 121 tests
& $py fengyun_validation/mutation_check.py                        # 33 mutations, ~3.5 minutes
```

The mutation runner edits a source file on purpose, runs the tests that should notice, and restores
the file byte for byte afterwards. The first version of the mutation list missed five real gaps that
an independent review found; those five now have tests and are part of the list. Results and the
honest caveat are in `docs/fengyun-validation-test-results.md`.

## 8. Limits worth repeating in any message that quotes a number

- A synthetic run says nothing about the real skill of the blend, and nothing about Praslin.
- A real run without a registry is a **baseline pipeline on real data**; it proves the data
  handling, not the method.
- The blend weights are fixed engineering assumptions of the frozen recipe (`0.5 x exp(-lead/2) x
  exp(-age)`), not fitted to data; the tool validates the recipe as delivered, it does not tune it.
- The trained `nwp_corrected` model was fitted on real data and is used only for real runs. A
  synthetic run uses a linear recalibration fitted on a pre-period instead, and says so in the
  report.
- One site, one satellite, one recipe. A verdict here is not transferable to another site.
- The tool reports three baselines in the same table, so a reader can see how the candidate stands
  against all of them; the registered decision only compares against `nwp_corrected`.
- A run in which the candidate fell back at every origin (no samples) has a candidate column that is
  **identical to `nwp_corrected` by construction**. That column is not a result about the blend, and
  a smaller or larger error of another baseline in such a run says nothing about the blend either.
- The evaluation window is checked against the trained baseline's `training_manifest.json`. A window
  that overlaps the days the model was fitted or selected on gets a warning at the top of the report
  and in `result.json`, because the comparison against `nwp_corrected` is not independent there.
