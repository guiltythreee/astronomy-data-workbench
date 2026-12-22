# Downloading Gaia DR3 through GitHub Actions

This workflow lets a repository maintainer request a Gaia DR3 catalogue download without
installing Python or running ADW locally.

## Run the workflow

1. Open the ADW repository on GitHub.
2. Select **Actions**.
3. Select **Download Gaia DR3 catalogue** in the workflow list.
4. Select **Run workflow**.
5. Keep the defaults for the first attempt:
   - `g_limit`: `8` (select sources with Gaia G magnitude below 8).
   - `min_rows`: `10000` (reject unexpectedly small results).
   - `minimal`: leave unchecked.
6. Start the workflow and wait for the run to finish.
7. Open the successful run and download the `gaia-dr3-validated` artifact.

The ZIP contains:

- `gaia_dr3.csv` — the catalogue query result.
- `gaia_dr3.csv.provenance.json` — the exact ADQL query, retrieval time, source service, row count, file size, SHA-256 checksum, reference frame/epoch and licence-status note.

The artifact is retained by GitHub for 14 days. Download it before it expires and keep the CSV and
provenance sidecar together. The workflow does not commit catalogue data to the repository.

## If the first run fails

- If the archive rejects one of the optional Hipparcos cross-match quality columns, run it again
  with `minimal` checked. This removes those optional columns; it does not remove the HIP identifier.
- If the row-count check fails, inspect the workflow log before changing `min_rows`. Do not lower
  the safety threshold just to make a failed or unexpectedly small result appear successful.
- If the job times out or the ESA service is unavailable, retry later. The downloader uses an
  asynchronous TAP/UWS job and reports archive errors in the run log.
- A successful workflow run means the downloader checks passed; it is not an independent scientific
  validation of Gaia astrometry or of cross-match accuracy.

## Important scope limits

This workflow currently automates **Gaia DR3 only**, using `scripts/download_gaia_complete.py`. It first queries the expected Gaia source count, then
retrieves deterministic `source_id` pages (5,000 rows by default) and checks that the assembled
row count exactly matches the independent count before accepting the CSV. It does not yet acquire the Bright Star Catalogue (BSC) or
Hipparcos-2 exports. Those still need a separate acquisition workflow and their existing ADW
validation steps.

Gaia DR3 positions are ICRS at epoch J2016.0. Gaia G magnitude is not Johnson V magnitude.
Proper-motion `pmra` is mu-alpha-star (includes cos(declination)) and is in milliarcseconds per year.
Do not mix these values with BSC or Hipparcos measurements without explicit frame, epoch, unit and
passband handling.

The downloader records the Gaia data licence status as `unverified`. Check the current ESA Gaia
Archive terms before redistribution or republishing the downloaded catalogue.

## Related implementation

- Workflow: `.github/workflows/download-gaia.yml`
- Paginated downloader: `scripts/download_gaia_complete.py`\n- Low-level TAP/UWS client and CSV checks: `scripts/download_gaia.py`
- Source and schema notes: `docs/data-sources.md`
- Cross-match limitations: `docs/crossmatching.md`