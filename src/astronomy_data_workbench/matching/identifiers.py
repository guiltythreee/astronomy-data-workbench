"""Exact catalogue-identifier matching (HIP/HD/HR/Gaia IDs).

This is a separate evidence path from positional cross-matching. It performs no fuzzy
normalisation: only documented namespace aliases and whitespace/case normalisation are applied.
A unique exact identifier is a candidate, not proof of astrophysical identity.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable

from astronomy_data_workbench.matching.models import Catalogue, CatalogueEntry

# Canonicalise spelling only. Values remain strings to preserve non-numeric identifiers.
_NAMESPACE_ALIASES = {
    "HIP": "HIP",
    "HD": "HD",
    "HR": "HR",
    "GAIA": "GAIA_DR3",
    "GAIA DR3": "GAIA_DR3",
    "GAIA_DR3": "GAIA_DR3",
    "SOURCE_ID": "GAIA_DR3",
    "GAIA_SOURCE_ID": "GAIA_DR3",
}
_NUMERIC_NAMESPACES = {"HIP", "HD", "HR", "GAIA_DR3"}
_PREFIX = re.compile(r"^(HIP|HD|HR)\s*[-:#]?\s*", re.IGNORECASE)


@dataclass(frozen=True)
class IdentifierCandidate:
    reference_id: str
    namespaces: tuple[str, ...]


@dataclass(frozen=True)
class IdentifierMatch:
    primary_id: str
    status: str  # unique_candidate | review | unmatched
    candidates: tuple[IdentifierCandidate, ...]
    reasons: tuple[str, ...]


def _canonical_namespace(namespace: str) -> str | None:
    return _NAMESPACE_ALIASES.get(namespace.strip().upper())


def _canonical_value(namespace: str, value: str) -> str | None:
    raw = value.strip()
    if not raw:
        return None
    if namespace in {"HIP", "HD", "HR"}:
        raw = _PREFIX.sub("", raw).strip()
        if not raw or not raw.isdigit():
            return None
        return str(int(raw))  # remove insignificant leading zeroes
    if namespace == "GAIA_DR3":
        if not raw.isdigit():
            return None
        return str(int(raw))
    return raw.casefold()


def _entry_identifiers(entry: CatalogueEntry, allowed: set[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for raw_namespace, raw_value in entry.identifiers.items():
        namespace = _canonical_namespace(raw_namespace)
        if namespace is None or namespace not in allowed:
            continue
        value = _canonical_value(namespace, raw_value)
        if value is None:
            continue
        # Multiple contradictory values in one namespace are not silently resolved.
        if namespace in result and result[namespace] != value:
            result.pop(namespace)
            continue
        result[namespace] = value
    return result


def match_by_identifier(
    primary: Catalogue,
    reference: Catalogue,
    *,
    namespaces: Iterable[str] = ("HD", "HIP", "HR", "GAIA_DR3"),
) -> tuple[IdentifierMatch, ...]:
    """Return exact shared-ID candidates, preserving all collisions on both sides.

    The output is deterministic. A pair is marked unique_candidate only when exactly one
    reference row matches and that reference row is claimed by exactly one primary row.
    Everything many-to-one or one-to-many is sent to review. No positional fallback occurs.
    """
    allowed = {
        canonical for item in namespaces
        if (canonical := _canonical_namespace(item)) is not None
    }
    if not allowed:
        raise ValueError("at least one supported identifier namespace is required")

    primary_ids = [_entry_identifiers(entry, allowed) for entry in primary.entries]
    reference_ids = [_entry_identifiers(entry, allowed) for entry in reference.entries]

    index: dict[tuple[str, str], list[int]] = defaultdict(list)
    for ref_i, identifiers in enumerate(reference_ids):
        for namespace, value in identifiers.items():
            index[(namespace, value)].append(ref_i)

    candidates_by_primary: list[dict[int, set[str]]] = []
    reverse_claims: dict[int, set[int]] = defaultdict(set)
    for primary_i, identifiers in enumerate(primary_ids):
        found: dict[int, set[str]] = defaultdict(set)
        for namespace, value in identifiers.items():
            for ref_i in index.get((namespace, value), []):
                found[ref_i].add(namespace)
        candidates_by_primary.append(found)
        for ref_i in found:
            reverse_claims[ref_i].add(primary_i)

    output: list[IdentifierMatch] = []
    for primary_i, entry in enumerate(primary.entries):
        found = candidates_by_primary[primary_i]
        candidates = tuple(
            IdentifierCandidate(
                reference_id=reference.entries[ref_i].entry_id,
                namespaces=tuple(sorted(shared)),
            )
            for ref_i, shared in sorted(
                found.items(),
                key=lambda item: reference.entries[item[0]].entry_id,
            )
        )
        reasons: list[str] = []
        if not candidates:
            status = "unmatched"
            reasons.append("NO_SHARED_IDENTIFIER")
        else:
            if len(candidates) > 1:
                reasons.append("MULTIPLE_REFERENCE_ROWS_SHARE_IDENTIFIER")
            if any(len(reverse_claims[ref_i]) > 1 for ref_i in found):
                reasons.append("REFERENCE_ROW_CLAIMED_BY_MULTIPLE_PRIMARY_ROWS")
            status = "unique_candidate" if not reasons else "review"
        output.append(IdentifierMatch(entry.entry_id, status, candidates, tuple(reasons)))
    return tuple(output)
