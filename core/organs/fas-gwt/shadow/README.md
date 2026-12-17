# Cognitive emergent lens (shadow only, no authority)
Method from the ChatGPT concept 1205-112927-add754 (verified by running, not by trust): geometric pooling of per-layer candidate distributions with
confidence weights, bounded reentry to a unique fixed point (L1 contraction .2), Shannon-based emergence classes (monopoly / noise / structured / unknown),
and an entropy controller (T, WAIT bias, inhibition of return). Collapse needs a sealed discriminator PASS and one survivor, else UNKNOWN.
Run: `python3 tests/c20_lens.py` (unit), `python3 -m shadow.replay --n 50` (benchmark, writes protocol.json before the held-out run, then result.json).

## Result v2 (Calibrator + flat baseline added; held-out, 50 paired seeds per regime, synthetic): promote = False (7 of 9 gates pass)
- Passed: monopoly share <= .8, switch lag <= 32, eligible WAIT streak <= 3, residual < 1e-6, noisy-TV lens >= flat - .05 bits (calibration fixed the earlier overconfidence), no invalid collapse, no live writes.
- FAILED: (a) noisy-TV held-out gain CI upper bound .124 > .01, so the lens still extracts a "gain" from a channel that carries no information; (b) structured paired gain CI lower bound > .02 against every baseline: vs layer0 +0.006 (CI -0.004..+0.015), i.e. no measurable benefit over the best single layer. Fitted weights collapse to [.5, .5, 0, 0].
- Structured-regime focus-vs-outcome gain is negative (-0.32), as before: steering decorrelates focus from outcome, so E_m as a predictive-information claim is NOT supported.
- Gates were frozen before the held-out run and were not edited after seeing it. The lens is NOT promoted and stays shadow-only. Data are synthetic and fitted on the same generator.
- Next: replay real receipts (ECA, GWT winner, GRID cells as layers); real GRID layers share ~0 information, so expect the lens to degrade to the best layer there.

## Result v1 (before calibration): all 8 preregistered gates passed, but the noisy-TV regime scored -2.64 bits vs flat -2.32 (overconfidence), which is why the Calibrator and the flat-baseline gate were added.
