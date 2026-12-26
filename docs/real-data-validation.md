# Real-data validation record

Evidence from running ADW 0.1.4 (feature/hipparcos-2-validator plus later commits) on real VizieR
exports retrieved on 2026-12-03. Raw files are **not** committed (licence status: unverified;
see `docs/data-sources.md`). Re-run with the commands below on files with the same checksums.

| Source | Export | SHA-256 | Result |
|---|---|---|---|
| Hipparcos-2, I/311/hip2 | `hip2.tsv` | `5f53d77101f241e0b70f6c04fc5c793c60463ab5de7090e612d0071a1cb97384` | 117,955 rows: 117,955 accepted, 0 review, 0 rejected; `PARALLAX_NEGATIVE`=3,974 (info) |
| BSC, V/50 | `bsc5.tsv` | `a3f910b8b72ffc04df81ed9d63d5e3260fda37e2734c5fcbea178bfa9cc4043b` | 9,110 rows: 9,096 accepted, 0 review, 14 rejected (no RA, Dec or Vmag: the 14 non-stellar entries); `PARALLAX_NEGATIVE`=164 |
| Hipparcos main, I/239 (HIP, HD only) | `hip_main_hd.tsv` | `5eba777b3ed1609ab75e600d469aaf33d6362bef52c304f3dc7d9a13f8b73a45` | retrieved; not yet validated or used |
| Gaia DR3, I/355 | `gaia_dr3_bright.tsv`, `gaia_dr3_hip.tsv` | see below | **unusable: header only, 0 data rows** (VizieR returned an empty 2-arcmin cone at the north pole) |

```
adw validate hip2-tsv hip2.tsv --jsonl hip2-validated.jsonl   # JSONL sha256: 4e9fc498105c87bca793f5b5ed60c51b5c3f7f4fc5a3a812fc9d9b22f57b5e71
adw export bsc-tsv bsc5.tsv --out bsc-out                     # content checksum 284a1acc93d157232dcea06c97675f1751fc353a6cd032e904e5f78e0dd8f33a
```

The retrieved Hipparcos-2 export matches the 117,955-accepted-record result of the 20 November 2026
checkpoint. The checkpoint's 256-test figure does not match this branch's test count; that is a
separate open question.

## Not yet established

- Hipparcos-2 has no `adw export` audit bundle; only the `--jsonl` row results exist.
- `adw inspect` reports `probable_schema: unknown` for a Hipparcos-2 file because it only knows BSC.
- Gaia has no `adw validate` profile; see the 2026-12-27 cross-match below for the first real-data use.

## BSC -> Hipparcos-2 cross-match on real data (2026-12-03)

Inputs: the BSC and Hipparcos-2 files above, plus `hip_main_hd.tsv` (HIP-HD table, I/239). Matching
used `adw` code at this commit via `match_by_identifier` (HD link) and `match_catalogues`
(positional), both with default `MatchConfig`. Assumptions (BSC publishes no errors):
BSC position error 1000 mas per axis, BSC proper-motion error 5 mas/yr. Hipparcos-2 `pmRA` is read
as mu_alpha* (see `matching/hipparcos.py`). Status of the outcome: **checked against an independent
method only, not against Gaia and not against an external truth set.**

| | Identifier (HD) | Positional |
|---|---|---|
| Accepted | 7,160 | 7,069 |
| Review | 1,835 | 1,953 |
| Unmatched | 101 | 74 |
| Rejected | 0 | 0 |

Agreement of the two independent methods over 9,096 BSC stars:

- 8,963 pick the same Hipparcos star; 3 pick different stars (HR 6952/6953 and HR 8603, close
  doubles, all routed to review); 56 only positional has a match, 29 only the identifier has,
  45 neither.
- **7,040 stars are accepted by both with the same star, and no star is accepted by both with
  different stars.**
- The one-sided cases are mostly multiple systems (e.g. HR 230 and HR 231 both lie on HIP 3885):
  BSC lists components separately where Hipparcos has one entry. These need manual review.

Findings about the assumptions:

- Proper-motion differences (Hipparcos-2 minus BSC) show no trend with declination (median about
  0 in every 30-degree band), which supports reading Hipparcos-2 `pmRA` as mu_alpha*.
- Position separations: median 622 mas, 90th percentile 1,670 mas, 99th 3,391 mas. 1000 mas per
  axis is conservative for the BSC.
- Review counts depend strongly on the **assumed** BSC proper-motion error: `PM_INCONSISTENT` is
  1,336 at 5 mas/yr, 205 at 10 and 40 at 15 (identifier method). The typical BSC-Hipparcos
  proper-motion difference is 3-13 mas/yr (50th-90th percentile), so 5 mas/yr is too small. The
  default has NOT been changed: choosing it is a calibration decision to make deliberately.
- `PARALLAX_INCONSISTENT` (489) is unaffected: 3,289 BSC stars carry a parallax with no stated
  error, so the 5 mas fallback applies (marked as an assumption in each result).
- 101 BSC stars have an HD number that is absent from Hipparcos-2 (`ID_NOT_FOUND`).

Calibration thresholds, colour comparison, Gaia validation and a manual-review workflow are still
open (see `docs/roadmap.md`).

## Gaia DR3 -> Hipparcos-2 identifier cross-match on real data (2026-12-27)

Run on GitHub Actions: https://github.com/guiltythreee/astronomy-data-workbench/actions/runs/51996384926 (workflow on branch `verify/gaia-hip2-crossmatch`).
Inputs: the `gaia-dr3-validated` artifact of run 51015859267 (G < 8, 62,723 rows) and I/311/hip2
fetched from the CfA VizieR mirror (CDS VizieR was unavailable). Command:
`adw crossmatch run-ids gaia_dr3.csv hip2.jsonl --link HIP`, common epoch J1991.25, default config.

- Hipparcos-2 validation: 117,955 rows, all accepted (same counts as 2026-12-03).
- 41,318 Gaia rows carry a HIP number: **40,422 accepted, 896 review, 0 rejected**.
- 21,405 Gaia rows have no HIP number (`ID_MISSING`), so this method leaves them unmatched.
- Review flags: `EPOCH_UNCORRECTED`=476, `MAG_INCONSISTENT`=417, `PM_INCONSISTENT`=9,
  `PARALLAX_INCONSISTENT`=4 (a row can carry more than one).

Limits: the HIP link comes from the archive's own `hipparcos2_best_neighbour` table, so this is a
consistency check of that table against measurements, not an external truth set. Thresholds are
still uncalibrated and the status stays **UNVERIFIED**. The positional method has not been run on
Gaia data.
