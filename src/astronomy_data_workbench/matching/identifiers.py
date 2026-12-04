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


@dataclass(frozen=True)
class IdentifierLink:
    """Compare `primary_key` in the query catalogue with `reference_key` in the reference."""

    primary_key: str
    reference_key: str

    def __post_init__(self) -> None:
        if not self.primary_key.strip() or not self.reference_key.strip():
            raise SchemaError("identifier link keys must be non-empty")

    @property
    def label(self) -> str:
        if self.primary_key == self.reference_key:
            return self.primary_key
        return f"{self.primary_key}->{self.reference_key}"


def normalise_identifier(value: str) -> str | None:
    """Canonical form for comparison: trimmed, upper-case, leading zeros removed from numbers.

    '00123' and '123' are the same HD number; 'A1' stays 'A1'. Blank values give None.
    """
    text = " ".join(value.split()).upper()
    if not text:
        return None
    if text.isdigit():
        return str(int(text))
    return text


def _lookup(entry: CatalogueEntry, key: str) -> str | None:
    raw = entry.identifiers.get(key)
    return None if raw is None else normalise_identifier(str(raw))


def _build_index(
    reference: Catalogue, links: tuple[IdentifierLink, ...]
) -> dict[tuple[str, str], list[int]]:
    index: dict[tuple[str, str], list[int]] = {}
    for position, entry in enumerate(reference.entries):
        for key in {link.reference_key for link in links}:
            value = _lookup(entry, key)
            if value is not None:
                index.setdefault((key, value), []).append(position)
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
    index = _build_index(reference, link_list)
    ref_pos = [propagate_entry(e, epoch, cfg) for e in reference.entries]

    # claims[ref position] -> (query id, link labels) that point at it
    found: list[dict[int, list[str]]] = []
    unresolved: list[list[str]] = []
    claims: dict[int, set[str]] = {}
    for query in primary.entries:
        hits: dict[int, list[str]] = {}
        missing_values: list[str] = []
        for link in link_list:
            value = _lookup(query, link.primary_key)
            if value is None:
                continue
            positions = index.get((link.reference_key, value), [])
            if not positions:
                missing_values.append(f"{link.primary_key} {value}")
            for p in positions:
                hits.setdefault(p, []).append(link.label)
                claims.setdefault(p, set()).add(query.entry_id)
        found.append(hits)
        unresolved.append(missing_values)

    results = [
        _decide(q_entry, found[i], unresolved[i], link_list, ref_pos, claims, epoch, cfg)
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
) -> MatchResult:
    q = propagate_entry(query, epoch, cfg)
    assumptions = list(q.assumptions)
    has_any_id = any(_lookup(query, link.primary_key) is not None for link in links)

    if not hits:
        reason = ID_NOT_FOUND if has_any_id else ID_MISSING
        note = (
            "identifiers " + ", ".join(not_found) + " were not found in the reference catalogue"
            if has_any_id
            else "query has none of the linked identifiers: " + ", ".join(link.label for link in links)
        )
        return MatchResult(query, UNMATCHED, [NO_CANDIDATES, reason], [], notes=[note],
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
    elif len(ids_used) < len(
        [link for link in links if _lookup(query, link.primary_key) is not None]
    ):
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
