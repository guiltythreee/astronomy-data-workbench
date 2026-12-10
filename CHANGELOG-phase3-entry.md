## Unreleased: Coordinate Accuracy Laboratory (Phase 3, partial)

Added (`coordinates/`):
- conventions.py: explicit BSC proper-motion unit conversion (no second cos dec).
- propagation.py: independent rigorous and linear epoch propagation.
- horizontal.py: sidereal time, precession, equatorial to horizontal (Meeus).
- apparent.py: nutation, annual aberration, apparent-place pipeline (Meeus).
- refraction.py: Saemundsson and Bennett refraction as a separate effect.
- reference.py / lab.py: 25 checks with stated tolerances; JSON report with content checksum.
- sofa_reference.py: seven reproducible stage-by-stage comparisons with IAU SOFA routines via pyerfa.

Assumptions in this release:
- Compared against Astropy and SOFA/pyerfa; the SOFA suite samples 300 fixed-seed cases per stage.
- UT1-UTC is an explicit fixed input in the SOFA comparison; polar motion is not modelled.
- The GMST, obliquity and precession gates account for published differences between IAU 1976
  and IAU 2006 models. See docs/coordinate-accuracy.md for residuals and limitations.

Not included: topocentric parallax, light deflection and diurnal aberration in ADW's own pipeline,
or real-catalogue astrometric validation.
