# Coordinate Accuracy Laboratory (Tool 04)

**Status: partially built (Phase 3).** The lab checks epoch propagation, frames, horizontal coordinates,
apparent place, nutation and refraction. It now includes a stage-by-stage comparison with IAU SOFA
routines through pyerfa. Topocentric parallax, solar-system bodies and several apparent-place effects
remain outside the ADW pipeline.

The lab compares ADW's independent implementations against published examples, Astropy and SOFA.
It records numerical residuals with stated tolerances. A tolerance bounds disagreement between
models; it is not a claim of observational accuracy.

## Run it

    adw coords-lab --out coords-lab-report.json

Exit code 0 means no gated check failed; 1 means at least one did. The JSON report records every
check (residual, unit, tolerance, pass/fail and note), the Python/Astropy/pyerfa/liberfa/NumPy
versions, and a `content_sha256` over everything except the run timestamp.

## Conventions the lab enforces

- BSC proper motion arrives in arcsec/yr. RA motion is already mu_alpha* (includes cos dec).
  Conversion to mas/yr is x1000 only; cos dec is never applied again.
- Any other RA motion must declare whether it includes cos dec. There is no default.
- FK5 (J2000) and ICRS are different frames and are never treated as the same.
- Refraction is a separate effect and is never folded into geometric altitude.
- UT1-UTC is an explicit input. It is never guessed.

## Suites and checks (32 total)

| Suite | Checks | Reference / scope |
|---|---:|---|
| propagation_and_frames | 6 | Rigorous space-motion propagation vs Astropy; linear propagation is informational and intentionally demonstrates high-PM error; FK5(J2000)-ICRS frame offset sanity check. |
| horizontal_mean_place | 7 | GMST and horizontal coordinates vs Meeus published examples; mean-place pipeline vs Astropy with deliberately loose tolerance for omitted effects. |
| apparent_place | 8 | Nutation vs Meeus example and apparent-place altitude/azimuth vs Astropy. |
| refraction | 4 | Horizon and zenith refraction, Saemundsson/Bennett round trip, and 40 sky positions vs Astropy. |
| sofa_stage_comparison | 7 | 300 fixed-seed random cases per stage, compared with SOFA routines via pyerfa: GMST/gmst06, obliquity/obl06, nutation/nut06a, precession/pmat06, apparent place/atci13 and apparent az-alt/atco13. |

The SOFA comparison spans dates 1980-2060 for the stage checks and 2000-2026 for the azimuth/altitude
chain, staying inside SOFA's leap-second table. The detailed residuals and model-difference analysis
are recorded in `docs/coordinate-accuracy.md`.

## Interpreting the SOFA comparison

The first gates for GMST, mean obliquity and precession were too tight and failed. ADW's pipeline
uses IAU 1976 models (via Meeus), while the SOFA comparison uses IAU 2006. The measured differences
follow published model offsets and rates, so these three checks now use documented envelopes rather
than treating the model differences as arithmetic bugs. The raw residuals remain in the report.

The remaining SOFA checks use tolerances based on the documented accuracy of the Meeus approximations.
The report's passing status means the tested implementations agree within those model-specific gates.
It does not establish that either pipeline matches observed star positions.

## Known limits

- The test stars are realistic inputs, not authoritative catalogue measurements. Most residuals
  compare two calculations on the same input.
- The SOFA suite uses a fixed UT1-UTC offset and no polar motion.
- The ADW apparent-place pipeline omits solar light deflection and diurnal aberration; these effects
  contribute to the apparent-place and alt/az residuals.
- Topocentric parallax (important for the Moon and planets), solar-system bodies and near-horizon
  refraction under varying weather are not fully validated.
- No result here validates catalogue positions or the BSC parser; those require separate real-data
  validation.
