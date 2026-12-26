# ADW modules

ADW is one workbench made of five named modules (run `adw modules` to list them).

| # | Module | Priority | Status | Package |
|---|---|---|---|---|
| 01 | Catalogue Acquisition Manager | 1 | partial (local manifests + standalone Gaia DR3 TAP downloader) | `provenance/`, `scripts/download_gaia.py` |
| 02 | Star Catalogue Validator | 1 | available for BSC and Hipparcos-2 real exports (see `docs/real-data-validation.md`) | `sources/bsc`, `sources/hipparcos`, `schemas`, `inspection`, `validation`, `export` |
| 03 | Astronomical Cross-Matching Workbench | 2 | partial, **UNVERIFIED** (no external truth-set/Gaia validation) | `matching/` |
| 04 | Coordinate Accuracy Laboratory | 2 | partial | `coordinates/` |
| 05 | Star Identity Explorer | 3 | partial | `identity/` |

## 01 · Catalogue Acquisition Manager

Controls source discovery and retrieval, and records exactly where each file came from so every
output can be traced back to its input.

- Records source name, URL/archive ID, catalogue release and retrieval time.
- Records licence/redistribution status (default: `unverified`).
- Computes a SHA-256 checksum of the untouched source file.
- Supports local-file ingestion when automated retrieval is unavailable.
- A standalone Gaia DR3 helper submits an asynchronous ESA TAP/UWS query and writes a CSV plus
  a provenance sidecar; automated retrieval for BSC and Hipparcos-2 is not implemented.

**Status:** local-file manifest and SHA-256 are built. Gaia DR3 has a standalone downloader in
`scripts/download_gaia.py`; it is not yet a general source-acquisition framework or an `adw`
subcommand. The downloader is covered by mocked UWS tests and has retrieved real data through
GitHub Actions. Its licence status remains explicitly unverified.

## 02 · Star Catalogue Validator

Inspects a catalogue file's schema and checks every record, sorting rows into accepted, rejected
and manual-review with row-level reasons.

- Checks required columns, malformed rows, duplicate IDs and null conventions.
- Checks RA/Dec ranges and suspicious magnitudes, proper motions, parallaxes and radial velocities.
- Keeps frame, equinox, epoch, units and passband explicit.
- Never silently repairs or coerces data; raw values are kept beside normalized ones.

**Commands:** `adw inspect`, `adw validate bsc-tsv`, `adw validate hip2-tsv`, `adw export bsc-tsv`, `adw audit`.
**Status:** BSC V/50 validation was checked against a real export. Hipparcos-2 I/311/hip2 validation
was run on the real 117,955-row export: 117,955 accepted, 0 review and 0 rejected. Raw catalogue
exports are not committed; checksums and validation details are in `docs/real-data-validation.md`.

## 03 · Astronomical Cross-Matching Workbench

Links the same object across BSC, Hipparcos, Gaia and later catalogues using evidence, not just
nearest angular distance.

- Uses trusted catalogue association tables where available.
- Otherwise compares epoch-propagated positions plus magnitude, colour, parallax, proper motion,
  multiplicity and quality flags.
- Keeps candidate alternatives with confidence scores and evidence.
- Never silently accepts an uncertain pair.

**Status:** partial and **UNVERIFIED**. A Gaia DR3 ESA TAP CSV loader now maps J2016.0 ICRS
positions, proper motion, parallax, Gaia G, BP-RP colour and the HIP cross-identifier; it is tested
on synthetic rows, with one real-data identifier run. Epoch-corrected positional matching, preserved candidates,
manual-review routing and resolution, evidence records and a positionally checked identifier path
are built. A BSC-to-Hipparcos-2 comparison using an identifier route and a positional route has been
run on real exports; the methods agree on most accepted pairs, but this is internal consistency,
not external truth-set validation. A Gaia-to-Hipparcos-2 identifier run has also been recorded.
Thresholds remain uncalibrated and external validation remains open.
See `docs/crossmatching.md`, `docs/identifier-matching.md` and
`docs/real-data-validation.md`. Commands: `adw crossmatch run`, `run-ids`, `review-template`,
`review-apply`.

## 04 · Coordinate Accuracy Laboratory

Tests coordinate and astrometric transformations against independent references and reports
numerical residuals with stated tolerances.

- Frame handling (FK5 vs ICRS), epoch propagation, proper motion, parallax, radial velocity.
- Precession/nutation, equatorial-to-horizontal, topocentric vs geocentric.
- Treats atmospheric refraction as a separate effect.
- Compares with independent implementations or published reference cases.

**Command:** `adw coords-lab [--out report.json]`.
**Status:** partial implementation present. Reference suites, a SOFA (`pyerfa`) stage-by-stage
comparison over 300 random cases, and a JSON-report CLI exist; results are in
`docs/coordinate-accuracy.md`. Light deflection, diurnal aberration, topocentric parallax and
real-catalogue validation remain outstanding.

## 05 · Star Identity Explorer

A human-facing view of one object: its identifiers, measurements, provenance, match alternatives
and validation state, with uncertainty shown, not hidden.

- Shows HR / HD / HIP / Gaia IDs as separate typed identifiers.
- Shows source measurements with epochs, frames, units and passbands.
- Shows cross-match alternatives, quality flags and provenance.
- Presents validated data only; it never changes the data.

**Command:** `adw explorer [records.json] [--out identity-explorer.html]`.
**Status:** partial implementation present. A local searchable HTML explorer can be built; bundled
records are synthetic fixtures, and validated production catalogue integration is not complete.
