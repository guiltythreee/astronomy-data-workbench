# Astronomy Data Workbench (ADW)

A standalone, local-first Python tool that inspects, validates and audits astronomical
catalogue files **before** any application (such as Star Map) consumes them.

> Parsing a file successfully is not the same as the data being scientifically right.
> ADW records where data came from, checks it, explains every problem row, and never
> modifies the source file.

**Status:** foundation + BSC and Hipparcos-2 TSV ingestion/validation, with partial Coordinate
Accuracy Laboratory and Star Identity Explorer implementations. Cross-matching is partly built
and **UNVERIFIED**: a real BSC–Hipparcos-2 internal method comparison exists, but Gaia and external
truth-set validation remain open; see `docs/crossmatching.md`.

## The five modules

| # | Module | Status |
|---|---|---|
| 01 | Catalogue Acquisition Manager | partial (local-file manifest + Gaia DR3 TAP downloader) |
| 02 | Star Catalogue Validator | available (BSC and Hipparcos-2 TSV) |
| 03 | Astronomical Cross-Matching Workbench | partial: positional + exact identifier paths, **UNVERIFIED** |
| 04 | Coordinate Accuracy Laboratory | partial (reference suites + SOFA stage comparison + CLI) |
| 05 | Star Identity Explorer | partial (local HTML + synthetic fixture) |

Details: `docs/modules.md`, or run `adw modules`.

## Install

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

Requires Python 3.12+, NumPy, Astropy and pyerfa for the coordinate laboratory. Install with `pip install -e ".[dev]"`.

The standalone Gaia downloader in `scripts/download_gaia.py` needs Python 3.9+ and uses the standard
library by default; `astroquery` is an optional alternative client.

## Download data without a local installation

Run **Actions → Download Gaia DR3 catalogue → Run workflow** in GitHub, then download the `gaia-dr3-validated` artifact from the completed run. The ZIP contains the Gaia CSV and its provenance JSON. See [`docs/github-actions-data-download.md`](docs/github-actions-data-download.md) for instructions and limitations. This workflow currently downloads Gaia DR3 only; BSC and Hipparcos-2 acquisition remain manual.

## Use

```bash
adw inspect my_bsc_export.tsv                       # what is in this file?
adw validate bsc-tsv my_bsc_export.tsv              # BSC validation
adw validate hip2-tsv my_hipparcos2_export.tsv      # Hipparcos-2 validation
python scripts/download_gaia.py --out gaia_dr3_g8.csv  # Gaia DR3 bright-star query (G < 8)
# The downloader includes g.ra_error and g.dec_error for measured positional errors.
adw crossmatch run-ids gaia_dr3_g8.csv hip2-validated.jsonl --link HIP --out gaia-hip-out
adw export bsc-tsv my_bsc_export.tsv --out adw-out  # write the audit bundle
adw audit adw-out --source my_bsc_export.tsv        # re-verify checksums
adw modules                                         # list the modules and their status
adw coords-lab --out coords-report.json             # coordinate reference suites (NumPy/Astropy/SOFA)
adw explorer --out identity-explorer.html           # local explorer (bundled records are synthetic)
adw explorer gaia-hip-out --out identity-explorer.html   # explore a real cross-match bundle
adw explorer gaia-hip-out --batch-size 5000 --out all.html  # every record, in batches (keep all_batches/ beside it)
adw crossmatch demo --out demo-out                  # UNVERIFIED: synthetic cross-match scenarios
```

Try it now on the synthetic fixture (invented values, not real catalogue data):

```bash
adw validate bsc-tsv tests/fixtures/bsc_synthetic.tsv
```

### What `export` writes

| File | Content |
|---|---|
| `accepted.jsonl` | rows that passed every check, with normalized values **and** the raw cells |
| `review.jsonl` | parseable but suspicious rows, with reasons |
| `rejected.jsonl` | unusable rows, with reasons and source line numbers |
| `issues.csv` | one line per issue |
| `report.md` | human-readable summary |
| `audit.json` | input SHA-256, versions, config, counts, issue codes, output checksums |

Outputs contain no timestamps (only `audit.json` does), so the same input, config and version
always give byte-identical outputs and the same `content_checksum`.

## Data and licensing policy

- Catalogue data is **never** committed or redistributed here until the original source licence and
  redistribution terms are verified. `.gitignore` blocks `*.tsv` except the synthetic fixture,
  and ignores the default Gaia DR3 download and its sidecars.
- ADW's MIT licence covers the code only. The downloader records the Gaia dataset licence status as
  `unverified`; check the archive's current terms before redistributing any downloaded data.

### Hipparcos-2 validation (I/311/hip2)

```bash
adw inspect my_hipparcos2_export.tsv
adw validate hip2-tsv my_hipparcos2_export.tsv
adw validate hip2-tsv my_hipparcos2_export.tsv --jsonl hip2-validated.jsonl
```

The Hipparcos-2 validator requires `HIP`, `RArad`, and `DErad`; it recognizes the 16-column
export profile documented in `docs/validation-policy.md`. Positions are ICRS at epoch J1991.25;
`RArad` and `DErad` are degrees despite the `RArad` field name. Parallax is signed and negative
measurements are informational, not failures. Large proper motions are retained without an
arbitrary upper limit. Real-data validation of the I/311/hip2 export (117,955 rows, all accepted) is recorded in
`docs/real-data-validation.md`.

### Gaia DR3 acquisition

```bash
python scripts/download_gaia.py --out gaia_dr3_g8.csv
python scripts/download_gaia.py --help
```

The standalone Python 3.9+ downloader submits an asynchronous ADQL query to the ESA Gaia Archive
TAP/UWS service. By default it selects Gaia DR3 sources with `phot_g_mean_mag < 8` and left-joins
`gaiadr3.hipparcos2_best_neighbour` to retain the archive's HIP association and match metadata.
The built-in standard-library UWS client runs first; use `--method astroquery` to select the
optional `astroquery` client, or `--method auto` (the default) to try it after a built-in-client
failure. `--minimal` omits optional cross-match quality columns if the archive schema does not
expose them.

The CSV includes Gaia positional uncertainties (`ra_error`, `dec_error`) and the columns used by
the ADW Gaia loader. The downloader checks the result schema, row count (10,000 minimum by default)
and presence of at least one HIP identifier. It refuses to overwrite existing outputs unless
`--force` is supplied. A sibling `.provenance.json` records the ADQL query, service, retrieval
time, row count, file size, SHA-256, reference frame/epoch and the explicitly unverified licence
status. Failed validation moves the result to a `.rejected` sidecar; unfinished `.part` files are
not silently replaced.

The downloader is covered by local mock-UWS tests, and a live ESA archive download has run through
GitHub Actions. A first identifier cross-match on that real data is recorded in
`docs/real-data-validation.md`; external truth-set validation is still open. See
`docs/data-sources.md` for the source tables and query scope.

### Gaia DR3 TAP CSV loading

`adw crossmatch` accepts the ESA Gaia Archive TAP CSV produced by the downloader. The loader
records Gaia DR3 positions as ICRS at J2016.0, preserves `source_id`, the optional HIP cross-ID,
Gaia G magnitude, BP-RP colour, parallax, proper motion and radial velocity. Include `g.ra_error`
and `g.dec_error` in the TAP `SELECT` list to carry the catalogue's per-coordinate uncertainties.
If those columns are absent, the loader refuses to invent an uncertainty; provide an explicit
`--gaia-position-error-mas` fallback. The CSV loader has synthetic-row tests and one real-data run
(`docs/real-data-validation.md`); cross-match calibration remains open.

## Key conventions (BSC)

- Positions: FK5, equinox J2000, epoch J2000.0.
- `pmRA` is already mu_alpha* (includes cos dec); it is never multiplied by cos dec again.
- arcsec/yr and arcsec become mas/yr and mas by an explicit ×1000 only.
- Missing or malformed values are flagged, never silently turned into defaults.

See `docs/` for the full policy. The identifier matcher (HIP/HD/HR/Gaia DR3, with a positional check) is documented in `docs/identifier-matching.md` and runs as `adw crossmatch run-ids`.

## Single-file tool builds

Five single-file Python archives are generated by `python build_single_file_tools.py` into `dist/`:

- `01-catalogue-acquisition-manager.pyz` — local-file provenance manifest and SHA-256.
- `02-star-catalogue-validator.pyz` — BSC TSV validator.
- `03-astronomical-cross-matching-workbench.pyz` — epoch-corrected positional matching; **UNVERIFIED** until independently calibrated.
- `04-coordinate-accuracy-laboratory.pyz` — coordinate reference suites and JSON report.
- `05-star-identity-explorer.pyz` — local HTML explorer (bundled sample data is synthetic).

Run an archive with `python path/to/tool.pyz --help` where supported. The coordinate laboratory requires the declared NumPy, Astropy and pyerfa dependencies in the Python environment. The five archives include the ADW Python package source but do not vendor third-party dependencies.

These are one-file launchable bundles, not a claim that every planned capability is complete. Gaia DR3 now has a standalone TAP acquisition script; automated acquisition for BSC and Hipparcos-2 remains unimplemented. Cross-matching has not been validated against a real Gaia download or an external truth set.
