"""Gaia downloader logic against a LOCAL mock of the TAP/UWS protocol (the real archive is not used)."""

import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "download_gaia.py"
spec = importlib.util.spec_from_file_location("download_gaia", SCRIPT)
assert spec and spec.loader
gaia = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gaia)

HEADER = "source_id,ra,dec,parallax,pmra,pmdec,phot_g_mean_mag,hip\n"


def csv_text(n, with_hip=True):
    rows = [f"{i},1.0,2.0,3.0,4.0,5.0,7.5,{i if with_hip else ''}\n" for i in range(1, n + 1)]
    return HEADER + "".join(rows)


class MockArchive:
    """Implements just enough of an asynchronous TAP service: POST /async -> 303 -> phase -> result."""

    def __init__(self, body, phases=("EXECUTING", "COMPLETED"), reject=False, error_text="boom"):
        self.body, self.phases, self.reject, self.error_text = body, list(phases), reject, error_text
        self.posted = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, code, text, headers=None):
                data = text.encode()
                self.send_response(code)
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(length).decode()
                outer.posted.append(body)
                if outer.reject:
                    return self._send(400, "bad ADQL")
                if self.path.endswith("/phase"):
                    return self._send(303, "", {"Location": self.path})
                self._send(303, "", {"Location": "/tap/async/job1"})

            def do_GET(self):
                if self.path.endswith("/phase"):
                    phase = outer.phases.pop(0) if len(outer.phases) > 1 else outer.phases[0]
                    return self._send(200, phase)
                if self.path.endswith("/results/result"):
                    return self._send(200, outer.body)
                if self.path.endswith("/error"):
                    return self._send(200, outer.error_text)
                self._send(404, "")

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.server.server_port}/tap"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()


@pytest.fixture
def archive_factory():
    made = []

    def make(*a, **k):
        m = MockArchive(*a, **k)
        made.append(m)
        return m

    yield make
    for m in made:
        m.close()


def test_query_has_the_pieces_that_matter():
    q = gaia.build_query(8.0)
    assert "gaiadr3.gaia_source" in q and "hipparcos2_best_neighbour" in q
    assert "LEFT OUTER JOIN" in q and "phot_g_mean_mag < 8" in q
    assert "original_ext_source_id AS hip" in q
    assert "h.angular_distance AS hip_angular_distance_arcsec" in q
    assert "h.number_of_neighbours AS hip_n_neighbours" in q
    assert "h.xm_flag AS hip_xm_flag" in q
    assert "number_of_mates" not in q  # not a Gaia DR3 Hipparcos-2 best-neighbour column
    minimal = gaia.build_query(9.5, minimal=True)
    assert "hip_xm_flag" not in minimal and "phot_g_mean_mag < 9.5" in minimal


def test_builtin_client_runs_the_job_and_saves_the_csv(archive_factory, tmp_path):
    arch = archive_factory(csv_text(5))
    out = tmp_path / "g.csv"
    gaia.uws_download("SELECT 1", out, tap_base=arch.base, poll_seconds=0)
    assert out.read_text() == csv_text(5)
    assert "PHASE=RUN" in arch.posted[0] and "LANG=ADQL" in arch.posted[0]
    assert not (tmp_path / "g.csv.part").exists()


def test_pending_job_is_started_even_when_run_returns_303(archive_factory, tmp_path):
    arch = archive_factory(csv_text(5), phases=("PENDING", "EXECUTING", "COMPLETED"))
    out = tmp_path / "pending.csv"
    gaia.uws_download("SELECT 1", out, tap_base=arch.base, poll_seconds=0)
    assert out.read_text() == csv_text(5)
    assert any("PHASE=RUN" in body for body in arch.posted)


def test_a_failed_job_reports_the_archive_error(archive_factory, tmp_path):
    arch = archive_factory("", phases=("ERROR",), error_text="column not found: foo")
    with pytest.raises(gaia.DownloadError, match="column not found: foo"):
        gaia.uws_download("SELECT 1", tmp_path / "g.csv", tap_base=arch.base, poll_seconds=0)


def test_a_rejected_query_is_reported(archive_factory, tmp_path):
    arch = archive_factory("", reject=True)
    with pytest.raises(gaia.DownloadError, match="HTTP 400"):
        gaia.uws_download("nonsense", tmp_path / "g.csv", tap_base=arch.base, poll_seconds=0)


def test_a_failed_stream_removes_partial_download_file(archive_factory, tmp_path):
    arch = archive_factory(csv_text(5))

    class BrokenResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size=-1):
            raise OSError("connection dropped")

    original = gaia.urllib.request.OpenerDirector.open

    def broken_open(opener, url, *args, **kwargs):
        if isinstance(url, str) and url.endswith("/results/result"):
            return BrokenResponse()
        return original(opener, url, *args, **kwargs)

    gaia.urllib.request.OpenerDirector.open = broken_open
    try:
        with pytest.raises(OSError, match="connection dropped"):
            gaia.uws_download(
                "SELECT 1", tmp_path / "broken.csv", tap_base=arch.base, poll_seconds=0
            )
    finally:
        gaia.urllib.request.OpenerDirector.open = original
    assert not (tmp_path / "broken.csv.part").exists()


def test_an_empty_or_tiny_result_is_refused(tmp_path):
    f = tmp_path / "g.csv"
    f.write_text(HEADER)  # exactly the failure seen with the VizieR export: header only
    with pytest.raises(gaia.DownloadError, match="only 0 row"):
        gaia.check_csv(f)
    f.write_text(csv_text(50))
    with pytest.raises(gaia.DownloadError, match="only 50 row"):
        gaia.check_csv(f)


def test_missing_columns_and_missing_hip_are_refused(tmp_path):
    f = tmp_path / "g.csv"
    f.write_text("source_id,ra\n1,2\n")
    with pytest.raises(gaia.DownloadError, match="lacks expected columns"):
        gaia.check_csv(f, min_rows=1)
    f.write_text(csv_text(20, with_hip=False))
    with pytest.raises(gaia.DownloadError, match="no row has a Hipparcos"):
        gaia.check_csv(f, min_rows=1)


def test_a_good_result_is_summarised(tmp_path):
    f = tmp_path / "g.csv"
    f.write_text(csv_text(30))
    assert gaia.check_csv(f, min_rows=10) == {
        "rows": 30, "rows_with_hip": 30, "rows_with_proper_motion": 30,
    }  # fmt: skip


def test_main_end_to_end_writes_provenance_and_rejects_bad_results(archive_factory, tmp_path):
    url = ["--tap-url", archive_factory(csv_text(40)).base, "--poll-seconds", "0"]
    ok = tmp_path / "ok.csv"
    assert gaia.main(["--out", str(ok), "--method", "builtin", "--min-rows", "10", *url]) == 0
    prov = json.loads((tmp_path / "ok.csv.provenance.json").read_text())
    assert prov["rows"] == 40 and len(prov["sha256"]) == 64 and "J2016.0" in prov["frame_epoch"]
    assert gaia.main(["--out", str(ok), "--method", "builtin", *url]) == 2  # refuses to overwrite

    url = ["--tap-url", archive_factory(HEADER).base, "--poll-seconds", "0"]
    bad = tmp_path / "bad.csv"
    assert gaia.main(["--out", str(bad), "--method", "builtin", *url]) == 1
    assert not bad.exists() and (tmp_path / "bad.csv.rejected").exists()
