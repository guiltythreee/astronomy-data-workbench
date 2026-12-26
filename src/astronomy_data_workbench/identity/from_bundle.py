"""Turn a cross-match bundle into Identity Explorer records.

Every record needing a person (review, rejected) is always included. Accepted and unmatched
records are limited to the brightest ones, because a full catalogue would make the single HTML
page too large for a browser. What was left out is counted and shown on the page.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from astronomy_data_workbench.errors import SourceError
from astronomy_data_workbench.matching.io import verify_bundle

DEFAULT_LIMIT = 2000
# Shown on the page whenever the matching catalogue is used.
_CREDITS = {
    "GAIA_DR3": (
        "This work has made use of data from the European Space Agency (ESA) mission Gaia "
        "(https://www.cosmos.esa.int/gaia), processed by the Gaia Data Processing and Analysis "
        "Consortium (DPAC, https://www.cosmos.esa.int/web/gaia/dpac/consortium). Funding for the "
        "DPAC has been provided by national institutions, in particular the institutions "
        "participating in the Gaia Multilateral Agreement. Gaia data: CC BY-NC 3.0 IGO."
    ),
    "HIP2": (
        "Hipparcos, the New Reduction: van Leeuwen (2007), A&A 474, 653; "
        "obtained through VizieR (CDS), catalogue I/311."
    ),
}
_ID_LABELS = {"GAIA_DR3": "Gaia DR3", "HIP": "HIP", "HD": "HD", "HR": "HR", "Name": "Name"}


def _rows(path: Path) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def _record(row: dict[str, Any]) -> dict[str, Any]:
    q = row["query"]
    ids = {_ID_LABELS.get(k, k): v for k, v in q.get("identifiers", {}).items()}
    hip = ids.get("HIP")
    name = ids.get("Name") or (f"HIP {hip}" if hip else str(q["id"]))
    return {
        "key": q["id"],
        "name": name,
        "kind": f"{q['catalogue']} record",
        "synthetic": q["synthetic"],
        "source_row": None,
        "identifiers": ids,
        "position": {
            "ra_deg": q["ra_deg"], "dec_deg": q["dec_deg"], "frame": q["frame"],
            "equinox": None, "epoch": q["epoch"], "uncertainty": f"{q['pos_err_mas']:g} mas",
        },
        "astrometry": {
            "pm_ra_cosdec_mas_yr": q["pm_ra_cosdec_mas_yr"],
            "pm_dec_mas_yr": q["pm_dec_mas_yr"],
            "pm_convention": "mu_alpha* (includes cos dec)",
            "parallax_mas": q["parallax_mas"],
            "parallax_err_mas": q["parallax_err_mas"],
            "radial_velocity_km_s": q["radial_velocity_km_s"],
        },
        "photometry": {"magnitude": q["mag"], "passband": q["passband"]},
        "quality_flags": row["reasons"],
        "validation": {
            "state": row["decision"],
            "issues": [{"code": f"NOTE {i}", "message": note}
                       for i, note in enumerate(row["notes"] + row["assumptions"], start=1)],
        },
        "matches": [
            {
                "catalogue": c["candidate"]["catalogue"],
                "candidate_id": c["candidate"]["id"],
                "confidence": c["relative_confidence"],
                "state": f"candidate {c['rank']} of {row['candidate_count']}",
                "evidence": c["evidence"],
            }
            for c in row["candidates"]
        ],
    }


def _brightness(row: dict[str, Any]) -> tuple[bool, float, str]:
    mag = row["query"]["mag"]
    return (mag is None, mag if mag is not None else 0.0, str(row["query"]["id"]))


def load_bundle(bundle_dir: Path, *, limit: int | None = DEFAULT_LIMIT) -> dict[str, Any]:
    """Read a verified bundle. Refuses one whose files no longer match their checksums."""
    if limit is not None and limit < 0:
        raise SourceError("limit must be 0 or more")
    audit, problems = verify_bundle(bundle_dir)
    if problems:
        raise SourceError(f"bundle {bundle_dir} failed verification: {'; '.join(problems)}")
    must_see = [r for name in ("review", "rejected") for r in _rows(bundle_dir / f"{name}.jsonl")]
    others = [r for name in ("accepted", "unmatched") for r in _rows(bundle_dir / f"{name}.jsonl")]
    others.sort(key=_brightness)
    if limit is None:  # everything, brightest first, for batched pages
        shown = sorted(must_see + others, key=_brightness)
    else:
        shown = sorted(must_see, key=_brightness) + others[:limit]
    total = audit["totals"]["total"]
    inputs = audit["inputs"]
    synthetic = bool(inputs["primary"]["synthetic"] or inputs["reference"]["synthetic"])
    if limit is None:
        coverage = f"All {total} records, brightest first."
    else:
        coverage = (
            f"Showing {len(shown)} of {total} records: all {len(must_see)} needing review and the "
            f"brightest {len(shown) - len(must_see)} of the rest."
        )
    return {
        "synthetic": synthetic,
        "note": (
            f"{inputs['primary']['name']} matched against {inputs['reference']['name']}. "
            f"{coverage}"
        ),
        "content_checksum": audit["content_checksum"],
        "credits": [
            _CREDITS[side["name"]] for side in inputs.values() if side["name"] in _CREDITS
        ],
        "records": [_record(r) for r in shown],
    }
