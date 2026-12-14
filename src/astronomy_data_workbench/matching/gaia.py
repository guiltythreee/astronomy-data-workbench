"""Load Gaia DR3 rows exported from the ESA Gaia Archive TAP query.

Expected CSV columns are the aliases used by the ADW Gaia TAP query:
source_id, ra, dec, parallax, pmra, pmdec, phot_g_mean_mag, bp_rp,
radial_velocity, hip. The query may also include ra_error and dec_error (mas).

Gaia DR3 positions are ICRS at epoch J2016.0. Gaia pmra is mu_alpha* (includes cos(dec)).
No positional uncertainty is invented: if ra_error/dec_error are absent, the caller must
supply an explicit conservative position_error_mas assumption.
"""

from __future__ import annotations

import csv
import math
import re
from pathlib import Path
from typing import Any

from astronomy_data_workbench.errors import SchemaError, SourceError
from astronomy_data_workbench.matching.io import _read_bytes
from astronomy_data_workbench.matching.models import Catalogue, CatalogueEntry
from astronomy_data_workbench.provenance import sha256_bytes

CATALOGUE_NAME = "GAIA_DR3"
SOURCE_NAME = "Gaia DR3, ESA Gaia Archive TAP"
EPOCH_JYEAR = 2016.0
FRAME = "ICRS"
REQUIRED_COLUMNS = (
    "source_id", "ra", "dec", "parallax", "pmra", "pmdec",
    "phot_g_mean_mag", "bp_rp", "radial_velocity", "hip",
)
OPTIONAL_ERROR_COLUMNS = ("ra_error", "dec_error")
HIP_PATTERN = re.compile(r"^(?:HIP\s*)?(\d+)$", re.IGNORECASE)
NULLS = {"", "null", "none", "nan", "na", "--"}


def _cell(row: dict[str, str | None], key: str) -> str:
    value = row.get(key)
    return "" if value is None else value.strip()


def _optional_float(row: dict[str, str | None], key: str, where: str) -> float | None:
    raw = _cell(row, key)
    if raw.lower() in NULLS:
        return None
    try:
        value = float(raw)
    except ValueError as exc:
        raise SchemaError(f"{where}: {key} {raw!r} is not numeric") from exc
    if not math.isfinite(value):
        raise SchemaError(f"{where}: {key} must be finite or null")
    return value


def _required_float(row: dict[str, str | None], key: str, where: str) -> float:
    value = _optional_float(row, key, where)
    if value is None:
        raise SchemaError(f"{where}: required Gaia field {key} is null or missing")
    return value


def _position_error(
    row: dict[str, str | None],
    columns: set[str],
    fallback_mas: float | None,
    where: str,
) -> tuple[float, str]:
    if set(OPTIONAL_ERROR_COLUMNS) <= columns:
        ra_error = _optional_float(row, "ra_error", where)
        dec_error = _optional_float(row, "dec_error", where)
        if ra_error is not None and dec_error is not None:
            if ra_error <= 0.0 or dec_error <= 0.0:
                raise SchemaError(f"{where}: Gaia ra_error and dec_error must be positive")
            return max(ra_error, dec_error), "max(ra_error, dec_error) from Gaia DR3 (mas)"
        if fallback_mas is None:
            raise SchemaError(
                f"{where}: ra_error/dec_error are null; supply position_error_mas explicitly"
            )
    if fallback_mas is None:
        raise SchemaError(
            f"{where}: TAP CSV has no ra_error/dec_error; supply position_error_mas explicitly "
            "or include both columns in the TAP query"
        )
    return fallback_mas, f"caller-supplied fallback position error {fallback_mas:g} mas"


def _hip_identifier(value: str, where: str) -> str | None:
    raw = value.strip()
    if raw.lower() in NULLS:
        return None
    match = HIP_PATTERN.fullmatch(raw)
    if not match:
        raise SchemaError(f"{where}: HIP cross-identifier {raw!r} is not a numeric HIP id")
    return str(int(match.group(1)))


def load_gaia_dr3_csv(
    path: Path,
    *,
    position_error_mas: float | None = None,
    synthetic: bool = False,
) -> Catalogue:
    """Load an ESA Gaia Archive TAP CSV into a typed GAIA_DR3 matching catalogue.

    The positional error is taken from max(ra_error, dec_error), when those columns are present.
    The user's current minimal TAP query omits them, so in that case an explicit positive
    position_error_mas is mandatory and is recorded in provenance. Optional measurements
    (parallax, proper motion pair, BP-RP colour, radial velocity and HIP link) remain null when
    Gaia reports them as null. A one-sided proper-motion pair is rejected by CatalogueEntry.
    """
    if position_error_mas is not None and (
        not math.isfinite(position_error_mas) or position_error_mas <= 0.0
    ):
        raise SchemaError("position_error_mas must be a finite positive value")

    try:
        raw_bytes = _read_bytes(path)
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise SourceError(f"{path}: Gaia TAP CSV is not UTF-8") from exc

    reader = csv.DictReader(text.splitlines())
    if reader.fieldnames is None:
        raise SchemaError(f"{path}: Gaia TAP CSV has no header")
    columns = [name.strip() for name in reader.fieldnames]
    if len(columns) != len(set(columns)):
        raise SchemaError(f"{path}: duplicate Gaia CSV column names")
    missing = set(REQUIRED_COLUMNS) - set(columns)
    if missing:
        raise SchemaError(
            f"{path}: missing Gaia TAP columns {sorted(missing)}; expected at least "
            f"{list(REQUIRED_COLUMNS)!r}"
        )
    reader.fieldnames = columns

    entries: list[CatalogueEntry] = []
    seen: set[str] = set()
    assumptions: set[str] = set()
    for number, raw_row in enumerate(reader, start=2):
        if None in raw_row:
            raise SchemaError(f"{path}:{number}: row has more cells than the CSV header")
        row: dict[str, str | None] = {
            str(key).strip(): value for key, value in raw_row.items() if key is not None
        }
        where = f"{path}:{number}"
        source_id_raw = _cell(row, "source_id")
        if not source_id_raw.isdigit():
            raise SchemaError(f"{where}: source_id {source_id_raw!r} is not an integer")
        source_id = str(int(source_id_raw))
        if source_id in seen:
            raise SchemaError(f"{where}: duplicate Gaia source_id {source_id}")
        seen.add(source_id)

        pos_error, pos_assumption = _position_error(row, set(columns), position_error_mas, where)
        assumptions.add(pos_assumption)
        hip = _hip_identifier(_cell(row, "hip"), where)
        identifiers = {"GAIA_DR3": source_id}
        if hip is not None:
            identifiers["HIP"] = hip

        entries.append(CatalogueEntry(
            catalogue=CATALOGUE_NAME,
            entry_id=f"Gaia DR3 {source_id}",
            ra_deg=_required_float(row, "ra", where),
            dec_deg=_required_float(row, "dec", where),
            epoch=EPOCH_JYEAR,
            frame=FRAME,
            pos_err_mas=pos_error,
            pm_ra_cosdec_mas_yr=_optional_float(row, "pmra", where),
            pm_dec_mas_yr=_optional_float(row, "pmdec", where),
            parallax_mas=_optional_float(row, "parallax", where),
            radial_velocity_km_s=_optional_float(row, "radial_velocity", where),
            mag=_required_float(row, "phot_g_mean_mag", where),
            passband="Gaia G",
            identifiers=identifiers,
            synthetic=synthetic,
            colour_bp_rp=_optional_float(row, "bp_rp", where),
        ))

    provenance: dict[str, Any] = {
        "origin": "gaia-dr3-esa-tap-csv",
        "source_name": SOURCE_NAME,
        "file_name": path.name,
        "size_bytes": len(raw_bytes),
        "sha256": sha256_bytes(raw_bytes),
        "epoch_jyear": EPOCH_JYEAR,
        "frame": FRAME,
        "proper_motion_convention": "pmra is mu_alpha* (includes cos(dec))",
        "position_error": sorted(assumptions),
        "synthetic_fixture": synthetic,
    }
    return Catalogue(CATALOGUE_NAME, tuple(entries), synthetic=synthetic, provenance=provenance)
