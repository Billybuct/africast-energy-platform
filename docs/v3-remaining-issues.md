# Remaining issues and limits

Written for the V3 release (backend 1.3.0). Nothing here was hidden to make a result look better.

## A. Scope limits (by design)

1. **Historical reference mode only.** The weather comes from archived files for six reference days
   (4 and 19 July, 3 and 10 August, 9 and 13 September 2026). The facility is a research reference
   (360 kWp PV, 1,100 kWh battery, 2 x 200 kW diesel, 60 kW critical load). There is no real site data and the
   software never operates equipment.
2. **Two kinds of cost.** The cost of a 48-hour plan is a forecast-driven estimate. The cost in the historical
   replay is a 24-hour simulation. They must not be compared with each other.
3. **Fengyun FY-4B SSR is not used.** The numerical sample has not been received. Every plan reports
   `fengyun_used: false` and the interface shows the source as "sample verification pending".

## B. What the evidence does and does not show

1. The learned forecast models (HGB, LightGBM) were trained on 255 pairs (29 target days of May 2026) and
   validated on 129 pairs (15 days of June). July and August are holdout windows that were already used during development.
2. In the frozen forecast evaluation, **34 of 60** improvement intervals include zero, 25 are above zero and 1 is below.
   At the 48-hour lead, 6 of 12 intervals include zero. At the 1-hour lead the point estimates of the learned models are below persistence (negative improvement), mostly with intervals that include zero.
   The interface states the position of every interval; an improvement is only supported where the interval is above zero.
3. In the six-day replay the simplest forecast (persistence) has the lowest simulated cost (7.39% below the rule
   baseline; LightGBM 3.17%). All four forecast methods beat the rule baseline, so the saving is shown for optimisation
   against a rule, not for forecast quality. The comparison baselines "optimisation without forecast" and
   "perfect foresight" named in the case design were not run.
4. "Unserved energy 0" and "critical-load reserve 2.61 h at minimum SOC" follow from the simulator and the 35% planning
   floor. The simulator fixes unserved energy at 0 and raises an error instead of recording a shortfall; the reserve is
   (minimum SOC - 20%) x 1,100 kWh x 0.95 / 60 kW with the minimum SOC at its 35% floor. They are not independent measurements.
5. Observation coverage: for July, August and September 33%, 38% and 41% of the minute values of GHI are missing.
   No complete 48-hour window exists, so the replay uses 24-hour windows. The availability delays (forecast +6 h,
   satellite +2 h) are assumptions, not receipt logs.

## C. Functional limits

1. **Missing inputs** are reported as a count of forecast hours that used the clear-sky fallback. The snapshot does not
   record which hours, so no interval can be shown.
2. **Diesel** power is aggregated over both units. Only generation windows are reported, never single-unit starts.
3. **Sessions.** Plans, conversations and selections belong to the browser session (cookie, 8 hours). After a server restart
   or when the session expires, earlier plans cannot be opened and a new calculation is needed. There is no account-level history.
   The candidate list of the five-method comparison is not restored after a reload; the adopted plan and its rationale are.
4. The notice line at the top of the page keeps the language it was written in when the language is switched (inherited from V2).
5. The older dispatch charts (overview, power, SOC, equipment) shrink on narrow screens. The overlay charts and the two
   evidence charts scroll horizontally instead. No page has horizontal page overflow at 375 px.
6. The lead-time evidence filter is applied in the browser because the error chart needs all lead times; the backend also
   supports it (`lead_hours`).
7. Selections are append-only and the interface shows the latest one. There is no "withdraw selection" action.

## D. Operation

1. One calculation runs at a time per server process. A second request that arrives meanwhile waits for its turn
   (up to 120 seconds, then it is answered with "busy"). Each plan starts its own process. On the test machine a warm plan took roughly 10 to 15 seconds and the five-method
   comparison roughly one to one and a half minutes.
2. The first calculation after a fresh installation can be slower; the timeout is 90 seconds. In one earlier test the very first
   calculation reported "busy or unavailable" and the retry succeeded. The cause was not proven.
3. Estimated costs vary by a few dollars between runs of the same case (658.65 and 661.15 USD were both observed) because the
   solver is time limited. Do not assert exact cost values.
4. The shared-access gateway, the tunnel script and the Docker files are unchanged from V2 and were not tested in this release.

## E. Not tested

- A second physical machine, Linux and Docker. (The release was verified from a fresh extraction with a fresh virtual
  environment on the development machine only.)
- Browsers other than the Chromium-based browser pane used for the checks, screen readers, printing of the report beyond HTML rendering.
- Paid language-model calls. The assistant works without a key; with a key it was only tested against a mocked provider.
- The Chromium suite in `AfriCast_Product_MVP/tests/browser/` was written against a contract mock; it was not re-run for this release.
- The later stages of the handoff roadmap (portable release on a second machine, authorised site pilot).

## F. Documents

`HANDOFF.md` is the original specification and still names V2 as the delivered baseline. The delivered state is described in
`README.md`, `V3_CHANGE_SUMMARY.md` and `V3_ACCEPTANCE_MATRIX.md`.
