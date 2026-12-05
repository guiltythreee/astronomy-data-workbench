# Identifier-based matching (module 03)

> **VALIDATION STATUS: UNVERIFIED.** Tested on synthetic data and run once on real BSC and
> Hipparcos-2 exports (`docs/real-data-validation.md`), where it agreed with the positional matcher
> on 98.5% of stars. Never validated against Gaia or an external truth set.

Two records that share a catalogue identifier *claim* to be the same object. That is evidence, not
proof: cross-identification tables contain errors, one identifier can map to several records, and
components of a multiple system share identifiers. So every identifier match is also checked against
the epoch-corrected positions, proper motions, parallaxes and magnitudes, and uncertain ones go to
manual review. Identifiers never override the measurements and positions never silently override
identifiers.

```bash
adw crossmatch run-ids PRIMARY REFERENCE --out out --link HD
adw crossmatch run-ids PRIMARY REFERENCE --out out --link HR:BSC --link HIP
```

`--link KEY` compares the same key in both catalogues; `--link A:B` compares `A` in the query
catalogue with `B` in the reference. The output is the same bundle as `adw crossmatch run`.

## Normalisation

| Input keys | Canonical namespace |
|---|---|
| `HIP`, `HD`, `HR` | the same |
| `Gaia`, `Gaia DR3`, `GAIA_DR3`, `source_id`, `gaia_source_id` | `GAIA_DR3` |
| any other key | upper-cased key, compared only with itself |

Values are trimmed and upper-cased. Leading zeros are removed from numbers (`00123` = `123`), and the
namespace's own prefix is dropped (`HD 123`, `HD-123` = `123`). Nothing fuzzier is done; a value that
is not a plain number (for example a component letter) is compared as written.

## Decisions

- `accepted`: exactly one reference record, found consistently by every identifier the query
  carries, claimed by no other query record, with no contradictory values, and consistent in
  position, proper motion, parallax and magnitude.
- `review`, with every candidate kept, when any of these hold:

| Reason | Meaning |
|---|---|
| `ID_AMBIGUOUS_REFERENCE` | one identifier maps to several reference records |
| `ID_CONFLICT` | different identifier schemes point at different records |
| `ID_DUPLICATE_PRIMARY` | several query records claim one reference record |
| `ID_CONTRADICTORY` | a record gives two different values in one namespace |
| `POSITION_INCONSISTENT` and the other measurement flags | the identifier link may be wrong |

- `unmatched`: the query's identifiers are absent from the reference (`ID_NOT_FOUND`) or the query
  has none of the linked identifiers (`ID_MISSING`).
- Nothing is auto-rejected on an identifier mismatch. A person decides, with
  `adw crossmatch review-template` and `review-apply`.
