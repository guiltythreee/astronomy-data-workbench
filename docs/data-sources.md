# Data sources

| Source | Role | Status in ADW |
|---|---|---|
| Bright Star Catalogue (BSC), CDS V/50 | first ingestion target | Phase 1: VizieR TSV export |
| Hipparcos, I/239 | astrometry cross-check (ICRS, J1991.25) | Phase 2 |
| Gaia DR3 | high-precision astrometry (ICRS, J2016.0; G is not V) | Phase 2: standalone ESA TAP downloader + CSV loader; real-data validation pending |

## Licensing

Raw catalogue files are not committed. Record `--licence-status` for each export; the default
is `unverified`. A mirror's licence does not establish the original source's licence. The Gaia
downloader writes `licence_status: unverified` into its provenance sidecar; verify the archive's
current terms before redistribution.

## BSC format notes

- The CDS fixed-width record (197 bytes) is a different format from a VizieR TSV export. Byte
  offsets must not be applied to the TSV.
- Expected TSV columns: HR, Name, HD, RAJ2000, DEJ2000, Vmag, pmRA, pmDE, Parallax, RadVel.
  Confirm headers and null markers on your real file with `adw inspect`.
- The catalogue has 9,110 rows including 14 non-stellar entries; not every row is a star.

## Gaia DR3 TAP downloader

Run the standalone helper from the repository root:

```bash
python scripts/download_gaia.py --out gaia_dr3_g8.csv
```

It submits an asynchronous ADQL job to the ESA Gaia Archive TAP/UWS service. The default query
selects `gaiadr3.gaia_source` rows with `phot_g_mean_mag < 8` and left-joins
`gaiadr3.hipparcos2_best_neighbour` on `source_id`. The join uses the Gaia catalogue's own
Hipparcos-2 association, not a new positional match. The returned fields include the Gaia source
identifier, ICRS coordinates and coordinate errors, parallax and proper-motion values, G magnitude,
BP-RP, radial velocity, RUWE, astrometric-parameter flag, HIP identifier and available association
metadata. The optional quality columns can be omitted with `--minimal` if the archive schema
rejects them.

The default client uses Python's standard library; `astroquery` is optional. The CSV is checked for
the expected header, at least 10,000 rows by default, and at least one Hipparcos identifier. A
`.provenance.json` sidecar stores the exact query, retrieval timestamp, service/client, output
size, row count, SHA-256 and the reference epoch (ICRS, J2016.0). The licence status is not asserted
by the script and remains `unverified`.

The downloader's UWS tests use a local mock server. **No real archive download or real-catalogue
cross-match calibration is claimed yet.** Preserve downloaded data locally and review the data
provider's current terms before redistribution.

## Gaia DR3 TAP CSV

The ADW matching loader accepts the ESA Archive query aliases `source_id`, `ra`, `dec`,
`parallax`, `pmra`, `pmdec`, `phot_g_mean_mag`, `bp_rp`, `radial_velocity`, and `hip`.
Positions are ICRS at J2016.0; `pmra` is interpreted as mu_alpha* (includes cos(dec)). Add
`ra_error` and `dec_error` to the query to preserve the Gaia positional uncertainties in mas.
If omitted, an explicit fallback must be supplied to the loader and is recorded as an assumption.
A synthetic fixture test does not count as real-catalogue validation.

## Gaia DR3 redistribution terms (checked 2026-12-27)

ESA states that Gaia data are distributed under CC BY-NC 3.0 IGO
(https://www.cosmos.esa.int/web/gaia-users/license): non-commercial sharing with credit. The
Identity Explorer prints the credit on pages built from Gaia data. Commercial use is governed by
ESA's archive terms and has not been assessed. Hipparcos-2 redistribution terms are still unverified.

## Published explorer

`.github/workflows/publish-explorer.yml` publishes the explorer with GitHub Pages. The project owner
confirmed on 2026-12-27 that it is non-commercial and is published with credit to Gaia and
Hipparcos. The Hipparcos-2 redistribution terms have still not been checked against an official
statement.
