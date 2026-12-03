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
- No Gaia data has been validated. Cross-matching on real data has not been run.
