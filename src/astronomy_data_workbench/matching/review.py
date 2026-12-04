"""Manual-review workflow for cross-match bundles.

A person reads `review-template.jsonl`, fills in `action` (and `entry_id` for accepts), `reviewer`
and `note` for each item they resolve, and ADW applies those decisions to produce one resolved
table. Rules (a violation stops the run; nothing is silently dropped or guessed):

- a decision may only name an item that is in the bundle's review or unmatched queue;
- `accept` must name one of that item's own candidates; `no_match` takes no entry;
- every decision needs a reviewer and a note, and one item may have at most one decision;
- items without a decision stay `unresolved`; automatic accepts keep their automatic status.

Several query records resolving to one reference record is legitimate (components of a multiple
system) and is reported as a warning, not an error. Status: UNVERIFIED, like the matches.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from astronomy_data_workbench.errors import SchemaError, SourceError
from astronomy_data_workbench.provenance import sha256_bytes

TEMPLATE_NAME = "review-template.jsonl"
ACTIONS = ("accept", "no_match")
AUTO_ACCEPTED = "auto_accepted"
REVIEWED_ACCEPTED = "reviewed_accepted"
REVIEWED_NO_MATCH = "reviewed_no_match"
UNRESOLVED = "unresolved"


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    try:
        text = path.read_bytes().decode("utf-8")
    except OSError as exc:
        raise SourceError(f"cannot read {path}: {exc}") from exc
    rows = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise SchemaError(f"{path}:{number}: not valid JSON ({exc})") from exc
    return rows


def _candidate_id(candidate: dict[str, Any]) -> str:
    return str(candidate["candidate"]["id"])


def build_review_template(bundle: Path) -> list[dict[str, Any]]:
    """One line per review/unmatched item, with candidate evidence and blank decision fields."""
    items: list[dict[str, Any]] = []
    for name in ("review.jsonl", "unmatched.jsonl"):
        for row in _read_jsonl(bundle / name):
            items.append(
                {
                    "query_id": row["query"]["id"],
                    "queue": row["decision"],
                    "reasons": row["reasons"],
                    "notes": row["notes"],
                    "candidates": [
                        {
                            "entry_id": _candidate_id(c),
                            "separation_mas": c["separation_mas"],
                            "normalized_separation": c["normalized_separation"],
                            "flags": c["flags"],
                            "evidence": c["evidence"],
                        }
                        for c in row["candidates"]
                    ],
                    "action": None,  # "accept" or "no_match"
                    "entry_id": None,  # required for accept: one of the candidates above
                    "reviewer": None,
                    "note": None,
                }
            )
    items.sort(key=lambda item: item["query_id"])
    return items


def _validate_decisions(
    decisions: list[dict[str, Any]], queue: dict[str, dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    by_query: dict[str, dict[str, Any]] = {}
    for number, d in enumerate(decisions, start=1):
        where = f"decision {number}"
        if not d.get("action"):
            continue  # untouched template line: stays unresolved
        qid = d.get("query_id")
        if qid not in queue:
            raise SchemaError(f"{where}: {qid!r} is not in the review or unmatched queue")
        if qid in by_query:
            raise SchemaError(f"{where}: more than one decision for {qid}")
        if d["action"] not in ACTIONS:
            raise SchemaError(f"{where} ({qid}): action must be one of {ACTIONS}")
        for field in ("reviewer", "note"):
            if not str(d.get(field) or "").strip():
                raise SchemaError(f"{where} ({qid}): '{field}' is required")
        allowed = {_candidate_id(c) for c in queue[qid]["candidates"]}
        if d["action"] == "accept":
            if d.get("entry_id") not in allowed:
                raise SchemaError(
                    f"{where} ({qid}): entry_id {d.get('entry_id')!r} is not one of this "
                    f"item's candidates ({sorted(allowed)})"
                )
        elif d.get("entry_id"):
            raise SchemaError(f"{where} ({qid}): no_match must not name an entry_id")
        by_query[qid] = d
    return by_query


def apply_decisions(bundle: Path, decisions_path: Path, out_dir: Path) -> dict[str, Any]:
    """Resolve a bundle with human decisions; write resolved.jsonl, report and audit file."""
    if out_dir.exists() and any(out_dir.iterdir()):
        raise SourceError(f"output directory {out_dir} is not empty")
    accepted = _read_jsonl(bundle / "accepted.jsonl")
    queue_rows = _read_jsonl(bundle / "review.jsonl") + _read_jsonl(bundle / "unmatched.jsonl")
    rejected = _read_jsonl(bundle / "rejected.jsonl")
    queue = {row["query"]["id"]: row for row in queue_rows}
    decisions_bytes = decisions_path.read_bytes()
    decided = _validate_decisions(_read_jsonl(decisions_path), queue)

    resolved: list[dict[str, Any]] = []
    for row in accepted:
        resolved.append(
            {
                "query_id": row["query"]["id"],
                "status": AUTO_ACCEPTED,
                "entry_id": _candidate_id(row["candidates"][0]),
                "reasons": [],
            }
        )
    for qid, row in sorted(queue.items()):
        d = decided.get(qid)
        if d is None:
            resolved.append(
                {"query_id": qid, "status": UNRESOLVED, "entry_id": None, "reasons": row["reasons"]}
            )
            continue
        accepted_it = d["action"] == "accept"
        resolved.append(
            {
                "query_id": qid,
                "status": REVIEWED_ACCEPTED if accepted_it else REVIEWED_NO_MATCH,
                "entry_id": d["entry_id"] if accepted_it else None,
                "reasons": row["reasons"],
                "reviewer": d["reviewer"],
                "note": d["note"],
            }
        )
    for row in rejected:
        resolved.append(
            {
                "query_id": row["query"]["id"],
                "status": "rejected",
                "entry_id": None,
                "reasons": row["reasons"],
            }
        )
    resolved.sort(key=lambda r: r["query_id"])

    claimed: dict[str, list[str]] = {}
    for r in resolved:
        if r["entry_id"]:
            claimed.setdefault(r["entry_id"], []).append(r["query_id"])
    shared = {k: sorted(v) for k, v in claimed.items() if len(v) > 1}
    counts: dict[str, int] = {}
    for r in resolved:
        counts[r["status"]] = counts.get(r["status"], 0) + 1

    out_dir.mkdir(parents=True, exist_ok=True)
    body = "".join(json.dumps(r, sort_keys=True) + "\n" for r in resolved).encode("utf-8")
    (out_dir / "resolved.jsonl").write_bytes(body)
    audit = {
        "counts": counts,
        "total": len(resolved),
        "shared_reference_warnings": shared,
        "bundle_audit_sha256": sha256_bytes((bundle / "crossmatch-audit.json").read_bytes()),
        "decisions_sha256": sha256_bytes(decisions_bytes),
        "resolved_sha256": sha256_bytes(body),
        "validation_status": "UNVERIFIED",
    }
    (out_dir / "resolution-audit.json").write_text(
        json.dumps(audit, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    lines = ["# Manual review resolution (UNVERIFIED)", ""]
    lines += [f"- {status}: {n}" for status, n in sorted(counts.items())]
    lines += ["", f"Reference records claimed by more than one query record: {len(shared)}"]
    lines += [f"- {k}: {', '.join(v)}" for k, v in sorted(shared.items())[:50]]
    (out_dir / "resolution-report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return audit
