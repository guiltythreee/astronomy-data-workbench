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
    rows = [
        f"{i},1.0,2.0,3.0,4.0,5.0,7.5,{i if with_hip else ''}\n"
        for i in range(1, n + 1)
    ]
    return HEADER + "".join(rows)


class MockArchive:
    """Implements an asynchronous TAP service: POST /async -> 303 -> phase -> result."""

    def __init__(
        self, body, phases=("EXECUTING", "COMPLETED"), reject=False, error_text="boom"
    ):
        self.body = body
        self.phases = list(phases)
        self.reject = reject
        self.error_text = error_text
        self.posted = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, code, text, headers=None):
                data = text.encode()
                self.send_response(code)
                for key, value in (headers or {}).items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                outer.posted.append(self.rfile.read(length).decode())
                if outer.reject:
                    return self._send(400, "bad ADQL")
                self._send(303, "", {"Location": "/tap/async/job1"})

            def do_GET(self):
                if self.path.endswith("/phase"):
                    phase = (
                        outer.phases.pop(0)
                        if len(outer.phases) > 1
                        else outer.phases[0]
                    )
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
        self.server.server_close()


@pytest.fixture
def archive_factory():
    made = []

    def make(*args, **kwargs):
        mock = MockArchive(*args, **kwargs)
        made.append(mock)
        return mock

    yield make
    for mock in made:
        mock.close()


def test_query_has_the_pieces_that_matter():
    query = gaia.build_query(8.0)
    assert "gaiadr3.gaia_source" in query
    assert "hipparcos2_best_neighbour" in query
    assert "LEFT OUTER JOIN" in query
    assert "phot_g_mean_mag < 8" in query
    assert "original_ext_source_id AS hip" in query
    assert "h.angular_distance AS hip_angular_distance_arcsec" in query
    assert "h.number_of_neighbours AS hip_n_neighbours" in query
    assert "h.xm_flag AS hip_xm_flag" in query
    assert "number_of_mates" not in query
    minimal = gaia.build_query(9.5, minimal=True)
    assert "hip_xm_flag" not in minimal
    assert "phot_g_mean_mag < 9.5" in minimal


def test_builtin_client_runs_the_job_and_saves_the_csv(archive_factory, tmp_path):
    archive = archive_factory(csv_text(5))
    output = tmp_path / "g.csv"
    gaia.uws_download(
        "SELECT 1", output, tap_base=archive.base, poll_seconds=0
    )
    assert output.read_text() == csv_text(5)
    assert "PHASE=RUN" in archive.posted[0]
    assert "LANG=ADQL" in archive.posted[0]
    assert not (tmp_path / "g.csv.part").exists()


def test_a_failed_job_reports_the_archive_error(archive_factory, tmp_path):
    archive = archive_factory(
        "", phases=("ERROR",), error_text="column not found: foo"
    )
    with pytest.raises(gaia.DownloadError, match="column not found: foo"):
        gaia.uws_download(
            "SELECT 1", tmp_path / "g.csv", tap_base=archive.base, poll_seconds=0
        )


def test_a_rejected_query_is_reported(archive_factory, tmp_path):
    archive = archive_factory("", reject=True)
    with pytest.raises(gaia.DownloadError, match="HTTP 400"):
        gaia.uws_download(
            "nonsense", tmp_path / "g.csv", tap_base=archive.base, poll_seconds=0
        )


def test_an_empty_or_tiny_result_is_refused(tmp_path):
    output = tmp_path / "g.csv"
    output.write_text(HEADER)
    with pytest.raises(gaia.DownloadError, match="only 0 row"):
        gaia.check_csv(output)
    output.write_text(csv_text(50))
    with pytest.raises(gaia.DownloadError, match="only 50 row"):
        gaia.check_csv(output)


def test_missing_columns_and_missing_hip_are_refused(tmp_path):
    output = tmp_path / "g.csv"
    output.write_text("source_id,ra\n1,2\n")
    with pytest.raises(gaia.DownloadError, match="lacks expected columns"):
        gaia.check_csv(output, min_rows=1)
    output.write_text(csv_text(20, with_hip=False))
    with pytest.raises(gaia.DownloadError, match="no row has a Hipparcos"):
        gaia.check_csv(output, min_rows=1)


def test_a_good_result_is_summarised(tmp_path):
    output = tmp_path / "g.csv"
    output.write_text(csv_text(30))
    assert gaia.check_csv(output, min_rows=10) == {
        "rows": 30,
        "rows_with_hip": 30,
        "rows_with_proper_motion": 30,
    }


def test_main_end_to_end_writes_provenance_and_rejects_bad_results(
    archive_factory, tmp_path
):
    archive = archive_factory(csv_text(40))
    url = ["--tap-url", archive.base, "--poll-seconds", "0"]
    output = tmp_path / "ok.csv"
    assert gaia.main(
        ["--out", str(output), "--method", "builtin", "--min-rows", "10", *url]
    ) == 0
    provenance = json.loads(
        (tmp_path / "ok.csv.provenance.json").read_text()
    )
    assert provenance["rows"] == 40
    assert len(provenance["sha256"]) == 64
    assert "J2016.0" in provenance["frame_epoch"]
    assert gaia.main(
        ["--out", str(output), "--method", "builtin", *url]
    ) == 2

    bad_archive = archive_factory(HEADER)
    bad_url = ["--tap-url", bad_archive.base, "--poll-seconds", "0"]
    bad_output = tmp_path / "bad.csv"
    assert gaia.main(
        ["--out", str(bad_output), "--method", "builtin", *bad_url]
    ) == 1
    assert not bad_output.exists()
    assert (tmp_path / "bad.csv.rejected").exists()
