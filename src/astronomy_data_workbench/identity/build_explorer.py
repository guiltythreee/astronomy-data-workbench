"""Build a single-file local explorer page from a records JSON file.

Usage: python -m astronomy_data_workbench.identity.build_explorer [records.json | bundle-dir] [out.html]
Default input is the bundled SYNTHETIC fixture. Opening the output needs no server.
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from importlib.resources import files
from pathlib import Path
from typing import Any

from astronomy_data_workbench.errors import SourceError
from astronomy_data_workbench.identity.from_bundle import DEFAULT_LIMIT, load_bundle

CSV_COLUMNS = (
    "key", "name", "hip", "gaia_dr3", "ra_deg", "dec_deg", "epoch", "pm_ra_cosdec_mas_yr",
    "pm_dec_mas_yr", "parallax_mas", "magnitude", "decision", "flags",
)


def _js(o: object) -> str:
    # "</" is escaped so embedded data can never close the script element.
    return json.dumps(o, ensure_ascii=False).replace("</", "<\\/")


def _write_csv(records: list[dict[str, Any]], path: Path) -> None:
    """Every record as one spreadsheet file, same columns as the page's batch download."""
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(CSV_COLUMNS)
        for r in records:
            ids, pos, astro = r["identifiers"], r["position"], r["astrometry"]
            writer.writerow([
                r["key"], r["name"], ids.get("HIP"), ids.get("Gaia DR3"),
                pos["ra_deg"], pos["dec_deg"], pos["epoch"],
                astro["pm_ra_cosdec_mas_yr"], astro["pm_dec_mas_yr"], astro["parallax_mas"],
                r["photometry"]["magnitude"], r["validation"]["state"], " ".join(r["quality_flags"]),
            ])


def _write_batches(data: dict[str, Any], out_path: Path, size: int) -> dict[str, Any]:
    """Split records into script files beside the page (scripts load from disk; fetch cannot)."""
    records = data["records"]
    folder = out_path.with_name(f"{out_path.stem}_batches")
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("batch-*.js"):
        old.unlink()
    _write_csv(records, folder / "stars-all.csv")
    index: list[list[object]] = []
    count = 0
    for start in range(0, len(records), size):
        count += 1
        chunk = records[start : start + size]
        (folder / f"batch-{count:03d}.js").write_text(
            f"ADW_BATCH({count},{_js(chunk)});\n", encoding="utf-8"
        )
        index += [[r["key"], r["name"], count] for r in chunk]
    (folder / "index.js").write_text(f"ADW_INDEX({_js(index)});\n", encoding="utf-8")
    batches = {"dir": folder.name, "count": count, "size": size, "total": len(records)}
    return {**data, "records": [], "batches": batches}


def build(
    records_path: Path | None,
    out_path: Path,
    *,
    limit: int | None = None,
    batch_size: int | None = None,
) -> None:
    """Build the page from a records JSON file, a cross-match bundle directory, or the fixture."""
    is_bundle = records_path is not None and records_path.is_dir()
    if batch_size is not None:
        if batch_size < 1:
            raise SourceError("batch size must be 1 or more")
        if not is_bundle or limit is not None:
            raise SourceError("--batch-size needs a bundle directory and cannot use --limit")
    if records_path is not None and records_path.is_dir():
        if batch_size is None:
            data = load_bundle(records_path, limit=DEFAULT_LIMIT if limit is None else limit)
        else:
            data = load_bundle(records_path, limit=None)
        raw = json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")
        source_name = f"cross-match bundle {records_path.name} ({data['content_checksum']})"
    elif records_path is None:
        resource = files(__package__).joinpath("synthetic_stars.json")
        raw = resource.read_bytes()
        source_name = "bundled synthetic fixture"
    else:
        raw = records_path.read_bytes()
        source_name = records_path.name
    data = json.loads(raw)
    meta = {
        "source": f"{source_name} (synthetic)" if data.get("synthetic") else source_name,
        "input_sha256": hashlib.sha256(raw).hexdigest(),
        "schema": "adw-identity-records/0 (draft)",
    }
    html = files(__package__).joinpath("explorer_template.html").read_text(encoding="utf-8")
    if batch_size is not None:
        data = _write_batches(data, out_path, batch_size)
    html = html.replace("/*DATA*/null", _js(data)).replace("/*META*/null", _js(meta))
    out_path.write_text(html, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    args = (sys.argv[1:] if argv is None else argv)
    src = Path(args[0]) if args else None
    out = Path(args[1]) if len(args) > 1 else Path("identity-explorer.html")
    build(src, out)
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
