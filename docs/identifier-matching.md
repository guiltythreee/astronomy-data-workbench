# Identifier-based matching (module 03)

> **VALIDATION STATUS: SYNTHETIC ONLY.** This path has deterministic unit tests but has not been
> run against real Hipparcos, BSC or Gaia catalogue exports.

The identifier matcher is a separate evidence path from epoch-corrected positional matching.
It compares exact shared identifiers stored in `CatalogueEntry.identifiers`; it does not infer
identity from sky position, magnitude, names, or fuzzy string similarity.

## Supported namespaces

| Input keys | Canonical namespace | Normalisation |
|---|---|---|
| `HIP` | `HIP` | optional HIP prefix; numeric value |
| `HD` | `HD` | optional HD prefix; numeric value |
| `HR` | `HR` | optional HR prefix; numeric value |
| `Gaia`, `Gaia DR3`, `GAIA_DR3`, `source_id`, `gaia_source_id` | `GAIA_DR3` | numeric source identifier |

Whitespace and namespace case are normalised. Leading zeroes are removed only for numeric
catalogue identifiers. Unknown namespaces and malformed values are ignored, not guessed.

## Decisions

- `unique_candidate`: one reference row shares at least one exact identifier, and no other
  primary row claims that reference row.
- `review`: multiple reference rows share an identifier, or multiple primary rows claim the
  same reference row. All candidates and the namespaces supporting each candidate are retained.
- `unmatched`: no shared supported identifier exists.

A unique exact identifier is a candidate, not proof of astrophysical identity. Identifier
collisions, catalogue transcription errors, component-vs-system distinctions, and historical
cross-identification errors remain possible. This path does not automatically promote results
to the positional matcher’s `accepted` state.

## API

```python
from astronomy_data_workbench.matching.identifiers import match_by_identifier

results = match_by_identifier(primary_catalogue, reference_catalogue)
for result in results:
    print(result.primary_id, result.status, result.candidates, result.reasons)
```

The default namespaces are HIP, HD, HR and Gaia DR3 source ID. Pass `namespaces=(...)` to
restrict matching. Current tests use invented fixtures; real-data validation remains a separate
release gate.
