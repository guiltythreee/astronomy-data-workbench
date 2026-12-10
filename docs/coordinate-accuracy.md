# Coordinate accuracy record

Measured by `adw coords-lab` (lab 0.2.0) against SOFA routines via `pyerfa` 2.0.1.5 (liberfa 2.0.1),
Astropy 8.0.3, on 300 random cases per check with a fixed seed (`SEED` in
`coordinates/sofa_reference.py`), so the numbers reproduce. This compares **the Meeus-based
pipeline with the IAU 2000/2006 reference implementation**. It does not compare either with
observations: agreement with SOFA shows the arithmetic and models are implemented as intended, not
that a star is where the catalogue says.

## Results (stage by stage)

| Stage | Worst | 95th pct | RMS | Gate |
|---|---|---|---|---|
| GMST vs `gmst06` | 0.152 arcsec | 0.141 | 0.077 | within 0.81 of the documented envelope |
| Mean obliquity vs `obl06`, documented offset removed | 0.0002 arcsec | 0.0002 | 0.0001 | 0.005 arcsec |
| Nutation delta_psi vs `nut06a` | 0.299 arcsec | 0.232 | 0.123 | 0.5 arcsec |
| Nutation delta_epsilon vs `nut06a` | 0.079 arcsec | 0.052 | 0.027 | 0.1 arcsec |
| Precession J2000 to date vs `pmat06` | 0.176 arcsec | 0.147 | 0.077 | within 0.84 of the documented envelope |
| Apparent place of date vs `atci13` | 0.434 arcsec | 0.257 | 0.131 | 1.0 arcsec |
| Apparent az/alt vs `atco13`, refraction off | 0.401 arcsec | 0.339 | 0.231 | 1.5 arcsec |

Dates are 1980 to 2060 (stage checks) and 2000 to 2026 (az/alt chain, to stay inside SOFA's
leap-second table). Residuals are on-sky separations unless the stage is a scalar quantity.

## What the three "envelope" checks mean

The first gates for GMST, obliquity and precession were too tight and **failed**. The pipeline uses
IAU 1976 models (via Meeus); SOFA uses IAU 2006. The differences are published constants, and the
measured residuals follow them:

- Obliquity: 84381.448 vs 84381.406 arcsec at J2000 (0.042 arcsec) plus a rate difference of
  0.0218 arcsec/century. Predicted and measured agree to 0.2 mas (for example 0.0549 measured against
  0.0551 predicted at 2060).
- Precession: the IAU 2000 correction to the precession rate is 0.29965 arcsec/century. The measured
  on-sky difference grows at that rate (0.177 arcsec at 2060 against 0.180 expected), plus the
  roughly 0.02 arcsec ICRS frame bias.
- GMST: the same correction projected onto sidereal time (about 0.28 arcsec/century). The signed
  residual drifts linearly, crossing zero near 1998.

These checks now gate on an envelope built from those constants. This was a deliberate change after
investigation, not a loosened threshold: the changed gates are justified by independent constants,
and the obliquity check removes the offset exactly and still passes at 0.2 mas.

## What this means for use

For a star chart: the pipeline agrees with SOFA to better than 0.5 arcsec on apparent place and
alt/az for 2000 to 2026 (rms about 0.13 and 0.23 arcsec). Precession error grows about 0.3 arcsec per
century away from J2000. That is far below what a phone sky view can show, but it is not
sub-milliarcsecond astrometry.

## Not covered yet

- **Light deflection** by the Sun and **diurnal aberration** are omitted by the pipeline (the alt/az
  residual above includes them, at up to about 0.3 arcsec).
- **Topocentric parallax** and any solar-system bodies.
- **Near-horizon refraction** accuracy and weather dependence (refraction is only compared with
  Astropy's model, itself approximate).
- **Polar motion and real UT1-UTC.** The SOFA comparison uses UT1-UTC = 0 and no polar motion.
- **Real-catalogue astrometry**: nothing here uses catalogue positions or observations.
