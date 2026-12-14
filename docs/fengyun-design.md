# Fengyun stage 4–5 design, 2026-11-04

The user approved proceeding with stages 4 and 5 in an isolated V3 copy. Development root is `AfriCast_Fengyun_Integration_20261104`. The supplied release remains the merge baseline.

## Scope and approach

Implement a versioned, locally ingested FY-4B SSR registry using the verified official nominal LUT. Preserve raw-file hashes, grid identity, observation times, creation time, quality and processing version. Data-root configuration is through AFRICAST_FENGYUN_ROOT. Historical availability is explicitly assumed at creation plus 30 minutes, never described as a measured delivery log.

Add `fengyun_blend`, an experimental candidate using a median clear-sky index from at least three fresh good-quality daytime satellite samples. Blend a clear-sky-persistence radiation forecast into the existing locally corrected GFS for the first six hours only. Weight is 0.5 × exp(−lead_hours/2) × exp(−latest_age_hours), with all other hours retaining the baseline. These are fixed engineering assumptions, untrained and unvalidated for skill. Do not modify existing trained weights. Compared with retraining a satellite-feature model, this supports a bounded real-data smoke test with five samples. Multi-day training and evaluation remain future work.

Only inputs whose assumed availability precedes the origin are eligible. Require scan end within two hours, quality 3, valid SSI, clear-sky radiation at scan midpoint at least 50 W/m², three distinct samples spanning at least 25 minutes, and daytime at origin. Missing, stale, future, invalid and night inputs yield explicit fallback to corrected GFS. Include a lead-by-lead weight and fallback reason, used sample hashes and a recipe version. A numerical failure is reported distinctly from a meteorological fallback.

Keep existing six cases unchanged and add one explicitly experimental case starting 2026-07-04T12:00:00+04:00, after these files can be available under the assumption. This is a smoke-test case outside the original historical comparison set. Expose it through the normal status, calculation and report entry points. Keep the default method unchanged. Existing charts of published research metrics continue to describe their original methods.

## Verification and limits

Tests cover file parsing, altered hashes, flags, timestamps, future input rejection, minimum coverage, stale/night fallback, bounded blending and baseline behavior. Run existing Python and Node regressions, actual ingestion, a successful candidate calculation and an unavailable-input calculation through the API. Compare baseline/candidate forecasts at the same origin and facility assumptions, and report optimization objectives separately from realized operation. Evaluate overlapping observation-driven PV where available, retaining degradation. Five files support a smoke test, not a general skill claim.

Merge deliverables include exact changed-file hashes, schema and recipe documentation, tests, numerical evidence and remaining issues. Raw samples stay in the shared data root, configured separately on teammates' computers.
