# Roadmap

| Phase | Deliverable | Status |
|---|---|---|
| 0 | repository foundation, CI, docs, synthetic fixture | done |
| 1 | BSC TSV inspection, validation, manifest, audit bundle | done; real BSC export validated |
| 1b | Hipparcos-2 TSV schema and validator | implemented; real I/311/hip2 export validated (117,955 accepted), see `docs/real-data-validation.md` |
| 2 | BSC-Hipparcos-Gaia cross-matching | partial, UNVERIFIED (BSC–Hipparcos-2 internal comparison and a Gaia–Hipparcos-2 identifier run; external truth-set calibration remains open) |
| 3 | Coordinate Accuracy Lab | partial (reference suites plus a 300-case SOFA stage comparison, see `docs/coordinate-accuracy.md`; light deflection, diurnal aberration, topocentric parallax and real-data validation still open) |
| 4 | Identity Explorer (local web UI) | partial (synthetic records only) |
| 5 | release automation | not started |

Phase 2 remains **UNVERIFIED** until the matching pipeline is calibrated against Gaia or another
external truth set and its uncertainty thresholds are validated. The internal agreement between
identifier and positional methods is a consistency check, not ground truth.
