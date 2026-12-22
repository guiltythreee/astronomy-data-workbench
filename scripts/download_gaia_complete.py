"""Count-verified, keyset-paginated Gaia DR3 bright-source acquisition.

Run from any directory with Python 3.9+:
    python scripts/download_gaia_complete.py --out data-output/gaia_dr3.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from download_gaia import (
    DEFAULT_G_LIMIT,
    MIN_ROWS,
    REQUIRED_COLUMNS,
    TAP_BASE,
    DownloadError,
    _log,
    build_query,
    check_csv,
    sha256_of,
    uws_download,
)


def count_query(g_limit: float) -> str:
    return (
        "SELECT COUNT(*) AS expected_sources "
        "FROM gaiadr3.gaia_source AS g "
        f"WHERE g.phot_g_mean_mag < {g_limit:g}"
    )


def page_query(g_limit: float, page_size: int, last_source_id: int | None,
               minimal: bool = False) -> str:
    """Build a bounded, deterministic page using Gaia's monotonically increasing source_id."""
    if not 1 <= page_size <= 10_000:
        raise ValueError("page_size must be between 1 and 10000")
    query = build_query(g_limit, minimal=minimal)
    query = query.replace("SELECT ", f"SELECT TOP {page_size} ", 1)
    if last_source_id is not None:
        query += f" AND g.source_id > {last_source_id}"
    return query + " ORDER BY g.source_id"


def download_complete(out: Path, *, g_limit: float = DEFAULT_G_LIMIT,
                      min_rows: int = MIN_ROWS, page_size: int = 5_000,
                      minimal: bool = False, tap_url: str = TAP_BASE,
                      poll_seconds: float = 5.0) -> dict[str, object]:
    if not 1 <= page_size <= 10_000:
        raise DownloadError("page_size must be between 1 and 10000")
    out.parent.mkdir(parents=True, exist_ok=True)
    count_file = out.with_name(out.name + ".count.tmp")
    assembled = out.with_name(out.name + ".assembled.part")
    page_files: list[Path] = []
    try:
        uws_download(count_query(g_limit), count_file, tap_base=tap_url,
                    poll_seconds=poll_seconds)
        with count_file.open(newline="", encoding="utf-8") as handle:
            counts = list(csv.DictReader(handle))
        if len(counts) != 1:
            raise DownloadError("count query did not return exactly one row")
        expected = int(next(iter(counts[0].values())))
        if expected < min_rows:
            raise DownloadError(
                f"archive count is only {expected:,}, below the required minimum {min_rows:,}"
            )
        _log(f"Expected Gaia sources: {expected:,}; page size: {page_size:,}")

        total = 0
        last_id: int | None = None
        page_number = 0
        fields: list[str] | None = None
        with assembled.open("x", newline="", encoding="utf-8") as target:
            writer = None
            while total < expected:
                page_number += 1
                page_file = out.with_name(f"{out.name}.page-{page_number:05d}.tmp")
                page_files.append(page_file)
                query = page_query(g_limit, page_size, last_id, minimal)
                uws_download(query, page_file, tap_base=tap_url,
                            poll_seconds=poll_seconds)
                with page_file.open(newline="", encoding="utf-8") as source:
                    reader = csv.DictReader(source)
                    current_fields = reader.fieldnames or []
                    if not current_fields:
                        raise DownloadError(f"page {page_number} has no CSV header")
                    if fields is None:
                        fields = current_fields
                        missing = [name for name in REQUIRED_COLUMNS if name not in fields]
                        if missing:
                            raise DownloadError(f"missing required columns: {missing}")
                        writer = csv.DictWriter(target, fieldnames=fields, lineterminator="\n")
                        writer.writeheader()
                    elif current_fields != fields:
                        raise DownloadError(f"CSV schema changed on page {page_number}")

                    page_rows = 0
                    for row in reader:
                        try:
                            source_id = int(row["source_id"])
                        except (KeyError, TypeError, ValueError) as exc:
                            raise DownloadError(f"invalid source_id on page {page_number}") from exc
                        if last_id is not None and source_id <= last_id:
                            raise DownloadError("source_id values are not strictly increasing")
                        last_id = source_id
                        writer.writerow(row)
                        page_rows += 1

                if page_rows == 0:
                    raise DownloadError(
                        f"empty page after {total:,} of {expected:,} expected rows"
                    )
                total += page_rows
                _log(f"Page {page_number}: {page_rows:,}; total {total:,}/{expected:,}")
                if total > expected:
                    raise DownloadError(
                        "joined result exceeds Gaia source count; cross-match produced duplicate source rows"
                    )

        if total != expected:
            raise DownloadError(f"retrieved {total:,} rows; expected {expected:,}")
        summary = check_csv(assembled, min_rows=min_rows)
        assembled.replace(out)
        return {
            **summary,
            "expected_sources": expected,
            "pages": page_number,
            "page_size": page_size,
        }
    finally:
        count_file.unlink(missing_ok=True)
        assembled.unlink(missing_ok=True)
        for page_file in page_files:
            page_file.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("gaia_dr3_g8.csv"))
    parser.add_argument("--g-limit", type=float, default=DEFAULT_G_LIMIT)
    parser.add_argument("--min-rows", type=int, default=MIN_ROWS)
    parser.add_argument("--page-size", type=int, default=5_000)
    parser.add_argument("--minimal", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--poll-seconds", type=float, default=5.0)
    parser.add_argument("--tap-url", default=TAP_BASE)
    args = parser.parse_args(argv)

    if not (0 < args.g_limit < float("inf")):
        parser.error("--g-limit must be a finite positive number")
    if args.min_rows < 1:
        parser.error("--min-rows must be positive")
    if not 1 <= args.page_size <= 10_000:
        parser.error("--page-size must be between 1 and 10000")
    provenance_path = args.out.with_suffix(args.out.suffix + ".provenance.json")
    if not args.force and (args.out.exists() or provenance_path.exists()):
        print("Refusing to overwrite existing output; pass --force explicitly.", file=sys.stderr)
        return 2

    try:
        summary = download_complete(
            args.out, g_limit=args.g_limit, min_rows=args.min_rows,
            page_size=args.page_size, minimal=args.minimal,
            tap_url=args.tap_url, poll_seconds=args.poll_seconds,
        )
    except (DownloadError, OSError, ValueError) as exc:
        print(f"Download failed: {exc}", file=sys.stderr)
        return 1

    query_template = page_query(args.g_limit, args.page_size, None, args.minimal)
    provenance = {
        "service": args.tap_url,
        "table": "gaiadr3.gaia_source LEFT JOIN gaiadr3.hipparcos2_best_neighbour",
        "count_query": count_query(args.g_limit),
        "page_query_template": query_template,
        "retrieved_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "file": args.out.name,
        "size_bytes": args.out.stat().st_size,
        "sha256": sha256_of(args.out),
        "frame_epoch": "ICRS, epoch J2016.0",
        **summary,
        "licence_status": "unverified: check the Gaia archive terms before redistributing",
    }
    provenance_path.write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    print(f"\nComplete: {summary['rows']:,} rows in {summary['pages']} pages")
    print(f"SHA-256: {provenance['sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
