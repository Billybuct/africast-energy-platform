# Real Fengyun data check

Date of the check: 4 November 2026. Scope: the three real FY-4B AGRI L2 SSR sample packages supplied by the project owner
(2026-07-04, 2026-08-10, 2026-09-09; 49 original NC files in total) loaded into this repository's system. Everything below was
run on one Windows computer. Human verification of the samples and of the map geometry is **still pending**.

## 1. What was received and how it was checked

| Date | Package size | NC files | Missing nominal slots | SHA256 of the ZIP equals the published value |
|---|---|---|---|---|
| 2026-07-04 | 1 600 498 868 bytes | 15 | 07:15 and 08:15 UTC | yes |
| 2026-08-10 | 1 862 381 051 bytes | 17 | none | yes |
| 2026-09-09 | 1 832 200 321 bytes | 17 | none | yes |

- The published SHA256 values come from the same publisher as the files, so they prove that the download is intact, not who made it.
- ZIP paths were checked for traversal before extraction (none). The packaged `verify_dataset.py` is byte-identical in all three
  packages; it was read before it was run (it checks the manifest, the registry hash, every file hash and the pixel value of every
  sample, and it neither writes files nor uses the network). It passed in all three packages.
- Our own Fengyun gate (`server/fengyun.py`) was run independently on each date. It accepted all registries: 15, 17 and 17 samples,
  the nominal pixel (row 1485, column 245) at 2.26 km from the Amitié station, every sample inside the nominal pixel with a valid
  target value, the look-up table SHA256 equal to the pinned `59372f53…51182`. The gate report state is `reported` with **no pass
  mark**, geometry provisional, availability assumed (product creation plus 30 minutes, no receipt log).

## 2. Real samples used by a plan, through every layer of the system

A plan with method `fengyun_blend` was calculated for 12:00 Seychelles time (08:00 UTC) on each date. For these runs the case list
was extended **in a scratch copy only** (see section 5).

| Date | Samples used by the recipe | Review item `fengyun_inputs` | Source usage | Knowledge graph | Report |
|---|---|---|---|---|---|
| 2026-07-04 | scans starting 06:30, 06:45, 07:00 UTC | unverified, experimental, assumed availability | used | uses_source, 3 x uses_sample, the pixel and sample entities | "Used" |
| 2026-08-10 | scans starting 06:30, 06:45, 07:00 UTC | same | used | same | "Used" |
| 2026-09-09 | scans starting 06:30, 06:45, 07:00 UTC | same | used | same | "Used" |

This is the first time the path in which real samples are used was exercised end to end; before this check it had been tested only
with synthetic registries. The recorded planning objective differed slightly from the baseline (for 2026-09-09: USD 679.73 against
USD 686.02 over 48 hours). That is a planned value for one origin, not a measured saving.

## 3. The owner's short-window results, reproduced independently

For every date the owner reports six-hour PV-reference errors at rolling origins (07:00 to 12:00 UTC). They were recomputed with the
validation tool of this repository, not with the owner's scripts. Difference "blend minus baseline" in kW over the first six hours,
with the tool's own reference convention (hourly mean observations, see below):

| Origin (UTC) | 2026-07-04 | 2026-08-10 | 2026-09-09 |
|---|---|---|---|
| 07:00 | fallback | fallback | fallback |
| 08:00 | -1.723 | +0.311 | +0.794 |
| 09:00 | -1.722 | +0.187 | +0.799 |
| 10:00 | -1.330 | -0.521 | -0.874 |
| 11:00 | -0.952 | -0.029 | -2.758 |
| 12:00 | fallback | fallback | fallback |

- Which origins used the blend and which fell back is identical to the owner's tables on all three dates.
- Of the 12 windows in which the blend was used, 8 improved and 4 worsened, as the owner states.
- The windows overlap within a day and there are only three days, so this is not evidence of skill.

**Why the absolute numbers differed slightly, and what was found.** With the tool's convention the baseline errors differed from the
owner's by 0.04 to 0.8 kW (2.9 kW at one origin), and the blend effect differed by 0.13 kW at one origin (2026-08-10, 08:00 UTC).
The cause was traced to two differences in how the **reference** (observation-driven modelled PV) is built:

1. The owner's reference is computed from **15-minute** observations and averaged to hours afterwards (`verify_fengyun.py`). The
   tool converts **hourly-mean** observations to quarter hours with the same clear-sky distribution it applies to the forecasts and
   then averages. The PV model is not linear (inverter limit, temperature), so the two references differ a little; where a forecast
   lies on different sides of the reference, the difference between two methods changes too.
2. At dusk origins (12:00 UTC) the owner's six-hour mean includes the hours after sunset, whose reference is a derived zero and
   whose forecast is zero, so those hours contribute an error of zero. The tool leaves pairs below a reference floor out of its
   statistics, so its mean covers fewer hours.

Check: with the owner's convention (15-minute reference and all six hours) the tool's own forecasts reproduce the owner's numbers
exactly, for all 18 origins on the three dates (difference 0.0 kW). So the two implementations agree; they use different but
defensible reference conventions. Which convention the registered decision rule should use is left to the project owner. This
check was made with a one-off script and is not part of the repository's tests.

## 4. Exploratory run of the validation tool on all 49 samples

Window 2026-07-04 to 2026-09-09, origins every 3 hours, rule `decision_rule.json` (status: proposed default, pending the owner's
approval, not yet frozen for a real verdict).

- Verdict: **`insufficient_evidence`**. 188 origins were evaluated, the blend used samples at 3 of them, 185 fell back
  (`insufficient_eligible_samples`). Independent days with the blend: 3 (rule: 10). Paired observations in leads 1-6: 15 (rule: 120).
- Paired PV-power MAE difference against `nwp_corrected` in leads 1-6: **-0.204 kW, 95 % interval [-1.977, +1.049]**; leads 1-48:
  -0.049 kW [-0.494, +0.250]. Both intervals contain zero.
- This run is exploratory. It must not be quoted as a verdict, because the rule is not frozen and three days cannot meet it.
- The outputs are committed in `docs/fengyun-validation-examples/real-fengyun-exploratory/`.

## 5. Further checks made after the first version of this document

- **The owner's own verifier.** `verify_fengyun.py` of the research package was run unchanged against the real 2026-07-04 package,
  in a scratch copy of the repository so that the owner's committed result files stayed untouched. It finished with exit code 0
  (every assertion held: three real samples used, all available before the origin, hours 7 to 48 identical to the baseline,
  reports in both languages, the two fallbacks). Its forecast comparison file is byte-identical to the owner's committed one; the
  only difference in its summary is the registry hash, because the owner's committed run used an earlier, smaller registry.
- **The real plan in the browser pane.** On a scratch server with the 2026-07-04 package as data root, the case
  `amitie_fy_07_04_noon` and the method `fengyun_blend` were chosen on the page and calculated with the page's own button. The page
  showed, in both languages, the source card with the three sample names and "skill unvalidated", the review item with the used
  samples, the graph nodes, the report line "Used", and for the first time a **provisional footprint on the map** (the earlier
  checks showed "no sample"). The console had no errors.
- **A defect found by that check and fixed.** With the real sample names on the source card, the *Data & models* page was 19 px
  wider than a 375 px screen, because a long name without spaces widened the grid column. The rule `.source-grid>*{min-width:0}`
  and `overflow-wrap:anywhere` for the card text fixed it (all five pages 375 of 375); a Node test guards the rule and the cache
  version of the static files is now `20261104-v7`.
- **A test gap found and closed.** One of twelve independent deliberate breakages had survived: the second condition of the trace
  check (a used sample whose observation ends after the origin). It was not redundant for the function itself, only for the whole
  pipeline; a test and a mutation were added and it is now caught.

## 6. Not covered by this check, and what it needs

- **Case list update, 4 November 2026.** The delivered case list now includes `amitie_fy_07_04_noon`,
  `amitie_fy_08_10_noon` and `amitie_fy_09_09_noon`, each at 12:00 Seychelles time. The API accepts the case-name
  format and the service still checks that the requested case is registered. Sections 2 and 5 describe the earlier
  scratch-copy checks. Configure the consolidated 49-sample data root to use all three dates in one application.
  The project owner's local follow-up exercised all three cases through the public API using that data root.
  Each plan used three samples from its own date, retained their graph relations and filenames in both report languages,
  and kept the Fengyun input review unverified. Night-origin and missing-registry fallbacks were also checked.
  The application test suite ran 464 tests successfully, with one external-data test skipped, using the existing Python 3.12 environment.
- The reference convention (15-minute or hourly observations, night hours kept or left out) is not decided; see section 3.
- Receipt times of the samples are unknown; availability is an assumption.
- Skill over several days and independent days: three days are not enough; the registered rule asks for ten.
- Positioning and map geometry are provisional until the owner verifies them.
