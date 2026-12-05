"""Identifier-based cross-matching (e.g. BSC HR/HD -> Hipparcos HIP/HD) with a positional check.

An identifier link says two records *claim* to be the same object. It is evidence, not proof:
cross-identification tables contain errors, one identifier can map to several records, and two
records can carry the same identifier by mistake. So every identifier match is also checked
against the epoch-propagated positions, and anything inconsistent goes to manual review. An
identifier match is never silently accepted and never auto-rejected on position alone.

Decisions reuse the positional engine's vocabulary (ACCEPTED / REVIEW / UNMATCHED) and result
types, so reports and bundles work unchanged. Status: UNVERIFIED. Synthetic data only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from astronomy_data_workbench.errors import SchemaError
from astronomy_data_workbench.matching.engine import resolve_reference_epoch
from astronomy_data_workbench.matching.epoch import PropagatedPosition, propagate_entry
from astronomy_data_workbench.matching.geometry import separation_mas
from astronomy_data_workbench.matching.models import (
    ACCEPTED,
    BLOCKING_FLAGS,
    NO_CANDIDATES,
    POSITION_INCONSISTENT,
    REVIEW,
    UNMATCHED,
    CandidateMatch,
    Catalogue,
    CatalogueEntry,
    CrossMatchRun,
    MatchConfig,
    MatchResult,
)
from astronomy_data_workbench.matching.scoring import evaluate_pair

IDENTIFIER_ALGORITHM = "identifier/1"

ID_AMBIGUOUS_REFERENCE = "ID_AMBIGUOUS_REFERENCE"  # one identifier maps to several records
ID_CONFLICT = "ID_CONFLICT"  # different identifier schemes point at different records
ID_DUPLICATE_PRIMARY = "ID_DUPLICATE_PRIMARY"  # several query records claim one reference record
ID_NOT_FOUND = "ID_NOT_FOUND"  # query has identifiers, the reference lacks all of them
ID_MISSING = "ID_MISSING"  # query has none of the linked identifiers
ID_CONTRADICTORY = "ID_CONTRADICTORY"  # one record gives two different values in one namespace

# Spelling variants of the same catalogue namespace. Keys not listed here are still usable:
# they are only compared after trimming and upper-casing.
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
_VALUE_PREFIXES = {
    "HIP": re.compile(r"^HIP\s*[-:#]?\s*"),
    "HD": re.compile(r"^HD\s*[-:#]?\s*"),
    "HR": re.compile(r"^HR\s*[-:#]?\s*"),
    "GAIA_DR3": re.compile(r"^GAIA(\s*DR3)?\s*[-:#]?\s*"),
}


@dataclass(frozen=True)
class IdentifierLink:
    """Compare `primary_key` in the query catalogue with `reference_key` in the reference."""

    primary_key: str
    reference_key: str

    def __post_init__(self) -> None:
        if not self.primary_key.strip() or not self.reference_key.strip():
            raise SchemaError("identifier link keys must be non-empty")

    @property
    def primary_namespace(self) -> str:
        return canonical_namespace(self.primary_key)

    @property
    def reference_namespace(self) -> str:
        return canonical_namespace(self.reference_key)

    @property
    def label(self) -> str:
        if self.primary_key == self.reference_key:
            return self.primary_key
        return f"{self.primary_key}->{self.reference_key}"


def canonical_namespace(name: str) -> str:
    """Canonical namespace for an identifier key: known aliases are merged, others upper-cased."""
    key = " ".join(name.split()).upper()
    return _NAMESPACE_ALIASES.get(key, key)


def normalise_identifier(value: str, namespace: str | None = None) -> str | None:
    """Canonical form for comparison: trimmed, upper-case, leading zeros removed from numbers.

    '00123' and '123' are the same HD number; 'A1' stays 'A1'. With a known `namespace`, its own
    prefix is dropped too: 'HD 123' and 'HD-123' become '123'. Blank values give None.
    """
    text = " ".join(value.split()).upper()
    pattern = _VALUE_PREFIXES.get(namespace) if namespace else None
    if pattern is not None:
        stripped = pattern.sub("", text).strip()
        if stripped:
            text = stripped
    if not text:
        return None
    if text.isdigit():
        return str(int(text))
    return text


def _canonical_ids(entry: CatalogueEntry) -> dict[str, set[str]]:
    """Identifiers by canonical namespace. A namespace with two values is contradictory."""
    result: dict[str, set[str]] = {}
    for raw_key, raw_value in entry.identifiers.items():
        namespace = canonical_namespace(str(raw_key))
        value = normalise_identifier(str(raw_value), namespace)
        if value is not None:
            result.setdefault(namespace, set()).add(value)
    return result


def _build_index(
    reference_ids: list[dict[str, set[str]]], links: tuple[IdentifierLink, ...]
) -> dict[tuple[str, str], list[int]]:
    index: dict[tuple[str, str], list[int]] = {}
    for position, ids in enumerate(reference_ids):
        for namespace in {link.reference_namespace for link in links}:
            for value in sorted(ids.get(namespace, ())):
                index.setdefault((namespace, value), []).append(position)
    return index


def match_by_identifier(
    primary: Catalogue,
    reference: Catalogue,
    links: tuple[IdentifierLink, ...] | list[IdentifierLink],
    config: MatchConfig | None = None,
) -> CrossMatchRun:
    """Match every `primary` object to `reference` through shared identifiers.

    ACCEPTED needs exactly one reference record, found consistently by every identifier the query
    carries, claimed by no other query record, and positionally consistent after epoch correction.
    """
    cfg = config or MatchConfig()
    link_list = tuple(links)
    if not link_list:
        raise SchemaError("identifier matching needs at least one IdentifierLink")
    if not primary.entries or not reference.entries:
        raise SchemaError("both catalogues need at least one entry to be cross-matched")

    epoch = resolve_reference_epoch(primary, reference, cfg)
    q_ids = [_canonical_ids(e) for e in primary.entries]
    r_ids = [_canonical_ids(e) for e in reference.entries]
    index = _build_index(r_ids, link_list)
    ref_namespaces = {link.reference_namespace for link in link_list}
    ref_contradictory = {
        p for p, ids in enumerate(r_ids) if any(len(ids.get(ns, ())) > 1 for ns in ref_namespaces)
    }
    ref_pos = [propagate_entry(e, epoch, cfg) for e in reference.entries]

    # claims[ref position] -> (query id, link labels) that point at it
    found: list[dict[int, list[str]]] = []
    carried_labels: list[list[str]] = []
    contradictory_query: list[bool] = []
    unresolved: list[list[str]] = []
    claims: dict[int, set[str]] = {}
    for i, query in enumerate(primary.entries):
        hits: dict[int, list[str]] = {}
        missing_values: list[str] = []
        carried: list[str] = []
        contradictory = False
        for link in link_list:
            values = sorted(q_ids[i].get(link.primary_namespace, ()))
            if not values:
                continue
            carried.append(link.label)
            contradictory = contradictory or len(values) > 1
            for value in values:
                positions = index.get((link.reference_namespace, value), [])
                if not positions:
                    missing_values.append(f"{link.primary_key} {value}")
                for p in positions:
                    if link.label not in hits.setdefault(p, []):
                        hits[p].append(link.label)
                    claims.setdefault(p, set()).add(query.entry_id)
        found.append(hits)
        unresolved.append(missing_values)
        carried_labels.append(carried)
        contradictory_query.append(contradictory)

    results = [
        _decide(
            q_entry, found[i], unresolved[i], link_list, ref_pos, claims, epoch, cfg,
            carried_labels[i], contradictory_query[i], ref_contradictory,
        )
        for i, q_entry in enumerate(primary.entries)
    ]
    return CrossMatchRun(primary, reference, cfg, epoch, results, IDENTIFIER_ALGORITHM)


def _decide(
    query: CatalogueEntry,
    hits: dict[int, list[str]],
    not_found: list[str],
    links: tuple[IdentifierLink, ...],
    ref_pos: list[PropagatedPosition],
    claims: dict[int, set[str]],
    epoch: float,
    cfg: MatchConfig,
    carried: list[str],
    contradictory: bool,
    ref_contradictory: set[int],
) -> MatchResult:
    q = propagate_entry(query, epoch, cfg)
    assumptions = list(q.assumptions)
    has_any_id = bool(carried)

    if not hits:
        reason = ID_NOT_FOUND if has_any_id else ID_MISSING
        note = (
            "identifiers " + ", ".join(not_found) + " were not found in the reference catalogue"
            if has_any_id
            else "query has none of the linked identifiers: " + ", ".join(link.label for link in links)
        )
        unmatched_reasons = [NO_CANDIDATES, reason]
        if contradictory:
            unmatched_reasons.append(ID_CONTRADICTORY)
            note += "; the query also gives contradictory values within one identifier namespace"
        return MatchResult(query, UNMATCHED, unmatched_reasons, [], notes=[note],
                           assumptions=assumptions)  # fmt: skip

    reasons: list[str] = []
    notes: list[str] = []
    ordered = sorted(hits, key=lambda p: (ref_pos[p].entry.entry_id, p))

    scored = []
    for p in ordered:
        r = ref_pos[p]
        sep = separation_mas(q.vector, r.vector)
        scored.append((p, evaluate_pair(q, r, sep, cfg)))
    total = sum(ev.score for _, ev in scored)

    # Identifier-scheme disagreements.
    ids_used = {label for labels in hits.values() for label in labels}
    if len(hits) > 1:
        # Same scheme returns several records -> ambiguous; different schemes disagree -> conflict.
        per_link: dict[str, int] = {}
        for labels in hits.values():
            for label in labels:
                per_link[label] = per_link.get(label, 0) + 1
        if any(count > 1 for count in per_link.values()):
            reasons.append(ID_AMBIGUOUS_REFERENCE)
            notes.append("an identifier maps to more than one reference record")
        if len(ids_used) > 1 and not all(set(labels) == ids_used for labels in hits.values()):
            reasons.append(ID_CONFLICT)
            notes.append("different identifier schemes point at different reference records")
        if not reasons:
            reasons.append(ID_CONFLICT)
            notes.append("identifiers resolve to several different reference records")
    elif len(ids_used) < len(carried):
        notes.append(
            "some identifiers were absent from the reference; the match rests on "
            + ", ".join(sorted(ids_used))
        )

    candidates: list[CandidateMatch] = []
    for rank, (p, ev) in enumerate(
        sorted(scored, key=lambda t: (-t[1].score, ref_pos[t[0]].entry.entry_id)), start=1
    ):
        r = ref_pos[p]
        rel = ev.score / (cfg.null_weight + total)
        competing = len(claims[p])
        rev = 1.0 / competing
        flags = list(ev.flags)
        evidence = [
            f"identifier match via {', '.join(sorted(hits[p]))}",
            *ev.evidence,
            f"positional check: {ev.z:.2f} sigma after epoch correction to {epoch:g}",
        ]
        if competing > 1:
            others = sorted(claims[p] - {query.entry_id})
            evidence.append(f"also claimed by query records: {', '.join(others)}")
        measurements = dict(ev.measurements)
        measurements["rank"] = rank
        measurements["identifier_links"] = sorted(hits[p])
        candidates.append(CandidateMatch(
            rank=rank, entry=r.entry, separation_mas=ev.separation_mas,
            raw_separation_mas=ev.raw_separation_mas, sigma_mas=ev.sigma_mas,
            normalized_separation=ev.z, score=ev.score, relative_confidence=rel,
            reverse_confidence=rev, factors=ev.factors, flags=flags, evidence=evidence,
            measurements=measurements,
        ))  # fmt: skip
        assumptions.extend(a for a in ev.assumptions if a not in assumptions)

    if contradictory or any(p in ref_contradictory for p in hits):
        reasons.append(ID_CONTRADICTORY)
        notes.append("a record gives different values within one identifier namespace")
    best = candidates[0]
    if best.normalized_separation > cfg.accept_sigma:
        reasons.append(POSITION_INCONSISTENT)
        notes.append(
            f"identifier says {best.entry.entry_id} but the positions differ by "
            f"{best.normalized_separation:.1f} sigma: the identifier link may be wrong"
        )
    if any(len(claims[c_p]) > 1 for c_p in hits):
        reasons.append(ID_DUPLICATE_PRIMARY)
        notes.append("another query record claims the same reference record via identifier")
    for flag in BLOCKING_FLAGS:
        if flag in best.flags and flag not in reasons:
            reasons.append(flag)

    notes.append(f"matched by identifier (algorithm {IDENTIFIER_ALGORITHM}); UNVERIFIED")
    decision = REVIEW if reasons else ACCEPTED
    return MatchResult(query, decision, reasons, candidates, notes=notes, assumptions=assumptions)
