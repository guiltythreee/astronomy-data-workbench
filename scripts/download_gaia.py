"""Download Gaia DR3 bright stars, with Hipparcos-2 cross-identifiers, from the ESA Gaia archive.

Standalone: needs only Python 3.9+ (standard library). The built-in client is tried first; if it
fails, `astroquery` is used when installed. Pick one with --method builtin or --method astroquery.

    python download_gaia.py --out gaia_dr3_g8.csv

It runs an asynchronous ADQL query (the archive limits synchronous queries to a few thousand rows),
waits for it, downloads the CSV and then CHECKS the result. An empty or tiny file is an error, never
a silent success: an earlier VizieR export without a position constraint came back as 0 rows.
Alongside the CSV it writes `<out>.provenance.json` (query, service, date, row count, SHA-256).

Gaia DR3 positions are ICRS at epoch J2016.0; proper motions are mas/yr (pmra includes cos dec).
Check the Gaia archive's terms of use before redistributing the data.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

TAP_BASE = "https://gea.esac.esa.int/tap-server/tap"
REQUIRED_COLUMNS = ("source_id", "ra", "dec", "parallax", "pmra", "pmdec", "phot_g_mean_mag", "hip")
DEFAULT_G_LIMIT = 8.0
MIN_ROWS = 10_000  # G < 8 holds tens of thousands of stars; far fewer means the query went wrong
TERMINAL_PHASES = {"COMPLETED", "ERROR", "ABORTED"}


class DownloadError(Exception):
    """A download or validation problem, with a message meant for the person running the script."""


def build_query(g_limit: float = DEFAULT_G_LIMIT, *, minimal: bool = False) -> str:
    """ADQL for Gaia DR3 sources brighter than `g_limit`, left-joined to the Hipparcos-2 best neighbour.

    `minimal` drops the optional cross-match quality columns in case the archive renamed them.
    """
    optional = "" if minimal else (
        ",\n       h.angular_distance AS hip_angular_distance_arcsec,"
        "\n       h.number_of_neighbours AS hip_n_neighbours,"
        "\n       h.xm_flag AS hip_xm_flag"
    )
    return (
        "SELECT g.source_id, g.ra, g.dec, g.ra_error, g.dec_error,\n"
        "       g.parallax, g.parallax_error, g.pmra, g.pmra_error, g.pmdec, g.pmdec_error,\n"
        "       g.phot_g_mean_mag, g.bp_rp, g.radial_velocity, g.ruwe, g.astrometric_params_solved,\n"
        f"       h.original_ext_source_id AS hip{optional}\n"
        "FROM gaiadr3.gaia_source AS g\n"
        "LEFT OUTER JOIN gaiadr3.hipparcos2_best_neighbour AS h ON g.source_id = h.source_id\n"
        f"WHERE g.phot_g_mean_mag < {g_limit:g}"
    )


# ---------------------------------------------------------------- built-in TAP/UWS client


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Return the 303 itself: its Location header is the job URL."""

    def redirect_request(self, *args: object, **kwargs: object) -> None:  # type: ignore[override]
        return None


def _log(message: str) -> None:
    print(message, flush=True)


def _read(opener: urllib.request.OpenerDirector, url: str, timeout: float = 120.0) -> str:
    with opener.open(url, timeout=timeout) as response:
        return str(response.read().decode("utf-8", "replace")).strip()


def uws_download(
    query: str,
    out: Path,
    *,
    tap_base: str = TAP_BASE,
    poll_seconds: float = 5.0,
    max_wait_seconds: float = 3600.0,
) -> None:
    """Run `query` as an asynchronous TAP job and save the CSV result to `out`."""
    # A trailing slash in --tap-url is harmless; keep the generated endpoints canonical.
    tap_base = tap_base.rstrip("/")
    part = out.with_suffix(out.suffix + ".part")
    if part.exists():
        raise DownloadError(
            f"temporary download file {part} already exists; inspect or remove it before retrying"
        )

    opener = urllib.request.build_opener(_NoRedirect)
    form = urllib.parse.urlencode(
        {"REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "csv", "PHASE": "RUN", "QUERY": query}
    ).encode("utf-8")
    request = urllib.request.Request(f"{tap_base}/async", data=form, method="POST")
    job_url = ""
    try:
        with opener.open(request, timeout=120) as response:
            job_url = response.headers.get("Location", "") or ""
            if not job_url:  # some servers answer 200 with the job description
                root = ET.fromstring(response.read())
                job_id = next((e.text for e in root.iter() if e.tag.endswith("jobId")), None)
                job_url = f"{tap_base}/async/{job_id}" if job_id else ""
    except urllib.error.HTTPError as exc:
        if exc.code in (301, 302, 303, 307, 308):
            job_url = exc.headers.get("Location", "") or ""
        else:
            raise DownloadError(
                f"the archive rejected the query (HTTP {exc.code}): "
                f"{exc.read().decode('utf-8', 'replace')[:500]}"
            ) from exc
    if not job_url:
        raise DownloadError("the archive did not return a job address")
    job_url = urllib.parse.urljoin(tap_base + "/", job_url)
    _log(f"job submitted: {job_url}")

    started = time.monotonic()
    phase = ""
    while phase not in TERMINAL_PHASES:
        if time.monotonic() - started > max_wait_seconds:
            raise DownloadError(f"gave up after {max_wait_seconds:.0f} s; job still {phase or 'unknown'}")
        phase = _read(opener, f"{job_url}/phase").upper()
        if phase == "PENDING":  # created but not started
            run_request = urllib.request.Request(
                f"{job_url}/phase", data=b"PHASE=RUN", method="POST"
            )
            try:
                opener.open(run_request, timeout=60).close()
            except urllib.error.HTTPError as exc:
                # With redirects disabled, urllib exposes a normal UWS 303 as HTTPError.
                if exc.code not in (301, 302, 303, 307, 308):
                    raise
        if phase not in TERMINAL_PHASES:
            _log(f"  job {phase.lower() or 'waiting'} ({time.monotonic() - started:.0f} s)")
            time.sleep(poll_seconds)
    if phase != "COMPLETED":
        detail = ""
        try:
            detail = _read(opener, f"{job_url}/error")
        except (urllib.error.URLError, OSError):
            pass
        raise DownloadError(f"the archive job ended as {phase}: {detail[:800] or 'no detail given'}")

    _log("job finished; downloading the result")
    try:
        with opener.open(f"{job_url}/results/result", timeout=300) as response, part.open("xb") as fh:
            total = 0
            while chunk := response.read(1 << 20):
                fh.write(chunk)
                total += len(chunk)
                _log(f"  {total / 1e6:.1f} MB")
        part.replace(out)
    except Exception:
        part.unlink(missing_ok=True)
        raise


# ---------------------------------------------------------------- optional astroquery path


def astroquery_download(query: str, out: Path) -> None:
    try:
        from astroquery.gaia import Gaia
    except ImportError as exc:
        raise DownloadError("astroquery is not installed (pip install astroquery)") from exc
    Gaia.ROW_LIMIT = -1  # the default silently truncates results
    _log("running the query through astroquery (this can take a minute or two)")
    job = Gaia.launch_job_async(query, dump_to_file=False)
    job.get_results().write(str(out), format="ascii.csv", overwrite=True)


# ---------------------------------------------------------------- checking the result


def check_csv(path: Path, *, min_rows: int = MIN_ROWS) -> dict[str, object]:
    """Read the finished CSV and refuse anything that looks wrong. Returns a summary."""
    try:
        with path.open(newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            header = [h.strip().lower() for h in (reader.fieldnames or [])]
            missing = [c for c in REQUIRED_COLUMNS if c not in header]
            if missing:
                raise DownloadError(
                    f"{path.name} lacks expected columns {missing}; it has {header[:12]}"
                )
            rows = with_hip = with_pm = 0
            for row in reader:
                rows += 1
                values = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
                with_hip += bool(values.get("hip"))
                with_pm += bool(values.get("pmra"))
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise DownloadError(f"cannot read {path.name} as CSV: {exc}") from exc
    if rows < min_rows:
        raise DownloadError(
            f"only {rows} row(s) came back (expected tens of thousands for G < 8). "
            "The query probably did not do what it should; nothing was kept."
        )
    if with_hip == 0:
        raise DownloadError("no row has a Hipparcos identifier; the cross-match join returned nothing")
    return {"rows": rows, "rows_with_hip": with_hip, "rows_with_proper_motion": with_pm}


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("gaia_dr3_g8.csv"))
    ap.add_argument("--g-limit", type=float, default=DEFAULT_G_LIMIT, help="keep G below this (default 8)")
    ap.add_argument("--method", choices=("auto", "builtin", "astroquery"), default="auto")
    ap.add_argument("--minimal", action="store_true", help="skip optional cross-match quality columns")
    ap.add_argument("--min-rows", type=int, default=MIN_ROWS, help="fail if fewer rows come back")
    ap.add_argument("--force", action="store_true", help="overwrite an existing output file")
    ap.add_argument("--poll-seconds", type=float, default=5.0, help=argparse.SUPPRESS)
    ap.add_argument("--tap-url", default=TAP_BASE, help="TAP service address (default: ESA Gaia archive)")
    args = ap.parse_args(argv)

    provenance_path = args.out.with_suffix(args.out.suffix + ".provenance.json")
    rejected_path = args.out.with_suffix(args.out.suffix + ".rejected")
    part_path = args.out.with_suffix(args.out.suffix + ".part")
    if part_path.exists():
        print(
            f"Temporary download file {part_path} already exists. Inspect or remove it manually; "
            "--force will not discard an unfinished download.",
            file=sys.stderr,
        )
        return 2
    existing = [path for path in (args.out, provenance_path, rejected_path) if path.exists()]
    if existing and not args.force:
        print(
            "Refusing to overwrite existing output artefact(s): "
            + ", ".join(str(path) for path in existing)
            + ". Inspect them or use --force explicitly.",
            file=sys.stderr,
        )
        return 2
    if args.min_rows < 1:
        ap.error("--min-rows must be at least 1")
    if not (args.g_limit > 0 and args.g_limit < float("inf")):
        ap.error("--g-limit must be a finite positive magnitude")
    query = build_query(args.g_limit, minimal=args.minimal)
    _log("ADQL query:\n" + query + "\n")

    order = {"builtin": ["builtin"], "astroquery": ["astroquery"], "auto": ["builtin", "astroquery"]}
    errors: list[str] = []
    used = ""
    for method in order[args.method]:
        try:
            if method == "builtin":
                uws_download(query, args.out, tap_base=args.tap_url, poll_seconds=args.poll_seconds)
            else:
                astroquery_download(query, args.out)
            used = method
            break
        except (DownloadError, urllib.error.URLError, OSError) as exc:
            errors.append(f"{method}: {exc}")
            _log(f"{method} method failed: {exc}")
    if not used:
        print("\nDownload failed.\n  " + "\n  ".join(errors), file=sys.stderr)
        print("If you are behind a proxy or firewall, check the HTTPS_PROXY environment variable. "
              "If the error names a column or table, retry with --minimal.", file=sys.stderr)
        return 1

    try:
        summary = check_csv(args.out, min_rows=args.min_rows)
    except DownloadError as exc:
        bad = rejected_path
        if bad.exists() and not args.force:
            print(
                f"Rejected result left at {args.out}: {bad} already exists; "
                "use --force only after preserving the existing rejected file.",
                file=sys.stderr,
            )
            return 1
        args.out.replace(bad)
        print(f"\nRejected: {exc}\n(the file was moved to {bad})", file=sys.stderr)
        return 1

    provenance = {
        "service": args.tap_url if used == "builtin" else "astroquery default (ESA Gaia archive)",
        "table": "gaiadr3.gaia_source LEFT JOIN gaiadr3.hipparcos2_best_neighbour",
        "query": query,
        "method": used,
        "retrieved_utc": datetime.now(timezone.utc).isoformat(  # noqa: UP017
            timespec="seconds"
        ),
        "file": args.out.name,
        "size_bytes": args.out.stat().st_size,
        "sha256": sha256_of(args.out),
        "frame_epoch": "ICRS, epoch J2016.0",
        **summary,
        "licence_status": "unverified: check the Gaia archive terms before redistributing",
    }
    prov_path = provenance_path
    prov_path.write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    print(f"\nOK: {summary['rows']} rows ({summary['rows_with_hip']} with a Hipparcos id) -> {args.out}")
    print(f"sha256 {provenance['sha256']}\nprovenance written to {prov_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
