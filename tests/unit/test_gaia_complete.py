"""Tests for complete count-verified Gaia paging without network access."""
import csv
import importlib.util
import re
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "download_gaia_complete.py"
sys.path.insert(0, str(SCRIPT.parent))
spec = importlib.util.spec_from_file_location("download_gaia_complete", SCRIPT)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_page_query_is_bounded_and_keyset_ordered():
    query = module.page_query(8.0, 2500, 12345)
    assert "SELECT TOP 2500" in query
    assert "g.source_id > 12345" in query
    assert query.endswith("ORDER BY g.source_id")


def test_complete_download_continues_until_independent_count_matches(tmp_path, monkeypatch):
    rows = [
        {"source_id": str(i), "ra": "1", "dec": "2", "parallax": "3",
         "pmra": "4", "pmdec": "5", "phot_g_mean_mag": "7.5", "hip": str(i)}
        for i in range(1, 6)
    ]
    fields = list(rows[0])

    def fake_uws(query, out, **kwargs):
        if "COUNT(*)" in query:
            out.write_text("expected_sources\\n5\\n", encoding="utf-8")
            return
        match = re.search(r"g\\.source_id > (\\d+)", query)
        last = int(match.group(1)) if match else 0
        batch = [row for row in rows if int(row["source_id"]) > last][:2]
        with out.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(batch)

    monkeypatch.setattr(module, "uws_download", fake_uws)
    out = tmp_path / "gaia.csv"
    result = module.download_complete(out, min_rows=1, page_size=2)
    assert result["rows"] == 5
    assert result["expected_sources"] == 5
    assert result["pages"] == 3
    with out.open(newline="", encoding="utf-8") as handle:
        assert len(list(csv.DictReader(handle))) == 5
