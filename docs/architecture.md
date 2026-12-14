# Architecture

ADW is a pipeline; each stage has one job and passes explicit typed data on.

`source discovery / local file -> retrieval or import -> manifest (SHA-256) -> inspection -> raw table -> validation -> export + audit`

The current standalone Gaia DR3 acquisition path is `scripts/download_gaia.py`: it submits an
asynchronous query to ESA TAP/UWS and writes a local CSV plus a provenance sidecar. It does not
replace the package's source-specific ingestion or provenance pipeline, and it is not yet exposed
as an `adw` subcommand. BSC and Hipparcos-2 acquisition still uses user-supplied local exports.

| Package | Responsibility |
|---|---|
| `provenance/` | SourceManifest, SHA-256 |
| `inspection/` | describe a file (encoding, delimiter, header, null-marker candidates) |
| `sources/bsc/` | TSV reader, strict scalar parsers, typed `BscRecord` |
| `schemas/` | expected columns, frame/epoch/units conventions |
| `validation/` | issues, config, row-level classification |
| `export/` | audit bundle writer and verifier |
| `matching/` | BSC/Hipparcos loaders, Gaia DR3 TAP CSV loader, epoch-corrected positional matcher, identifier matcher, audit bundle |
| `cli.py` | `adw inspect / validate / export / audit / modules / coords-lab / explorer / crossmatch` |

Also present, none validated on real catalogues: `matching/` (Phase 2, partial, UNVERIFIED, `adw crossmatch`),
`coordinates/` (Phase 3, partial) and `identity/` (Phase 4, partial, synthetic
records only). See `docs/modules.md` for the current status of each.
ADW is independent of Star Map; Star Map consumes only reviewed, versioned outputs.
