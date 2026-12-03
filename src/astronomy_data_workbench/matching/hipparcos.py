"""Load Hipparcos-2 (I/311/hip2) validator output and the HIP-HD table for cross-matching.

Conventions, taken from the repository docs and the VizieR column descriptions and NOT otherwise
verified here:
- positions are ICRS at epoch J1991.25; the validator keeps degrees in `RArad` / `DErad`;
- proper motions are mas/yr and `pmRA` is assumed to be mu_alpha* (already times cos dec). The
  VizieR header does not say so; a real BSC match is the check (a wrong assumption shows up as
  proper-motion conflicts that grow with declination);
- the per-axis position error is the larger of `e_RArad` and `e_DErad` (mas), the conservative
  reading; `e_RArad` is assumed to be the error on RA*cos(dec).

Only rows the validator ACCEPTED are loaded; anything else is refused, never skipped silently.
"""

from __future__ import annotations

import json
from pathlib import Path

from astronomy_data_workbench.errors import SchemaError, SourceError
from astronomy_data_workbench.matching.io import _read_bytes
from astronomy_data_workbench.matching.models import ACCEPTED, Catalogue, CatalogueEntry
from astronomy_data_workbench.provenance import sha256_bytes

HIP2_ASSUMPTIONS = (
    "Hipparcos-2 pmRA taken as mu_alpha* (includes cos dec) and e_RArad as error on RA*cos(dec); "
    "per-axis position error = max(e_RArad, e_DErad)"
)


def load_hip_hd_tsv(path: Path) -> dict[int, str]:
    """HIP -> HD from a VizieR I/239 export with columns HIP and HD. Blank HD rows are omitted."""
    raw = _read_bytes(path)
    mapping: dict[int, str] = {}
    header: list[str] | None = None
    for number, line in enumerate(raw.decode("utf-8").splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        cells = [c.strip() for c in line.split("\t")]
        if header is None:
            header = cells
            if header[:2] != ["HIP", "HD"]:
                raise SchemaError(f"{path}: expected header 'HIP<TAB>HD', got {header!r}")
            continue
        if not cells[0] or set(cells[0]) <= {"-"}:
            continue  # units row or dashes row
        try:
            hip = int(cells[0])
        except ValueError as exc:
            raise SchemaError(f"{path}:{number}: HIP {cells[0]!r} is not an integer") from exc
        if hip in mapping:
            raise SchemaError(f"{path}:{number}: duplicate HIP {hip}")
        if len(cells) > 1 and cells[1]:
            if not cells[1].isdigit():
                raise SchemaError(f"{path}:{number}: HD {cells[1]!r} is not an integer")
            mapping[hip] = cells[1]
    if header is None:
        raise SchemaError(f"{path}: no header row found")
    return mapping


def _float(raw: dict[str, str], key: str, where: str) -> float:
    try:
        return float(raw[key])
    except (KeyError, ValueError) as exc:
        raise SchemaError(f"{where}: missing or non-numeric {key}") from exc


def load_hip2_validated_jsonl(
    path: Path, *, hd_by_hip: dict[int, str] | None = None
) -> Catalogue:
    """Load rows of `adw validate hip2-tsv --jsonl` output as a matching catalogue."""
    raw_bytes = _read_bytes(path)
    entries: list[CatalogueEntry] = []
    for number, line in enumerate(raw_bytes.decode("utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        where = f"{path}:{number}"
        try:
            row = json.loads(line)
            rec, raw, outcome = row["record"], row["raw"], row["outcome"]
            pos, ast, phot = rec["position"], rec["astrometry"], rec["photometry"]
            hip = int(rec["HIP"])
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise SourceError(f"{where}: not a Hipparcos-2 validator output row ({exc})") from exc
        if outcome != ACCEPTED:
            raise SchemaError(f"{where}: outcome is {outcome!r}; only accepted rows may be matched")
        if pos.get("frame") != "ICRS" or pos.get("epoch_jyear") != 1991.25:
            raise SchemaError(
                f"{where}: expected ICRS / J1991.25, got {pos.get('frame')!r} / "
                f"{pos.get('epoch_jyear')!r}"
            )
        pos_err = max(_float(raw, "e_RArad", where), _float(raw, "e_DErad", where))
        pm_err = max(_float(raw, "e_pmRA", where), _float(raw, "e_pmDE", where))
        identifiers = {"HIP": str(hip)}
        if hd_by_hip and hip in hd_by_hip:
            identifiers["HD"] = hd_by_hip[hip]
        entries.append(
            CatalogueEntry(
                catalogue="HIP2",
                entry_id=f"HIP {hip}",
                ra_deg=float(pos["ra_deg"]),
                dec_deg=float(pos["dec_deg"]),
                epoch=1991.25,
                frame="ICRS",
                pos_err_mas=pos_err,
                pm_ra_cosdec_mas_yr=float(ast["pmRA"]),
                pm_dec_mas_yr=float(ast["pmDE"]),
                pm_err_mas_yr=pm_err,
                parallax_mas=float(ast["Plx"]),
                parallax_err_mas=float(ast["e_Plx"]),
                mag=float(phot["Hpmag"]),
                passband="Hipparcos Hp",
                identifiers=identifiers,
            )
        )
    provenance = {
        "origin": "hip2-validator-accepted",
        "file_name": path.name,
        "size_bytes": len(raw_bytes),
        "sha256": sha256_bytes(raw_bytes),
        "assumption": HIP2_ASSUMPTIONS,
        "hd_identifiers": "from I/239 HIP-HD table" if hd_by_hip else "none supplied",
    }
    return Catalogue("HIP2", tuple(entries), synthetic=False, provenance=provenance)
