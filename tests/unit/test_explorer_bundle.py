import json

import pytest

from astronomy_data_workbench.cli import main
from astronomy_data_workbench.errors import SourceError
from astronomy_data_workbench.identity.from_bundle import load_bundle


@pytest.fixture
def bundle(tmp_path):
    out = tmp_path / "bundle"
    assert main(["crossmatch", "demo", "--out", str(out)]) == 0
    return out


def test_every_review_record_is_kept_when_others_are_limited(bundle):
    data = load_bundle(bundle, limit=1)
    states = [r["validation"]["state"] for r in data["records"]]
    assert states.count("review") == 10 and states.count("rejected") == 1
    assert states.count("accepted") + states.count("unmatched") == 1
    assert "Showing 12 of 16" in data["note"]
    assert data["synthetic"] is True


def test_matches_and_reasons_are_carried_over(bundle):
    record = next(r for r in load_bundle(bundle)["records"] if r["key"] == "NOPM-P")
    assert "EPOCH_UNCORRECTED" in record["quality_flags"]
    assert record["matches"][0]["candidate_id"] == "NOPM-R"
    assert record["matches"][0]["evidence"]


def test_tampered_bundle_is_refused(bundle):
    with (bundle / "review.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({}) + "\n")
    with pytest.raises(SourceError, match="failed verification"):
        load_bundle(bundle)


def test_cli_builds_a_page_from_a_bundle(bundle, tmp_path):
    page = tmp_path / "page.html"
    assert main(["explorer", str(bundle), "--out", str(page)]) == 0
    html = page.read_text(encoding="utf-8")
    assert "NOPM-P" in html and "cross-match bundle" in html


def test_real_catalogue_names_are_credited(bundle, monkeypatch):
    import astronomy_data_workbench.identity.from_bundle as module

    monkeypatch.setitem(module._CREDITS, "SYN-PRIMARY", "credit for the primary")
    assert load_bundle(bundle)["credits"] == ["credit for the primary"]


def test_batches_cover_every_record_exactly_once(bundle, tmp_path):
    page = tmp_path / "all.html"
    assert main(["explorer", str(bundle), "--out", str(page), "--batch-size", "5"]) == 0
    folder = tmp_path / "all_batches"
    keys = []
    for path in sorted(folder.glob("batch-*.js")):
        body = path.read_text(encoding="utf-8").strip()
        rows = json.loads(body[body.index(",") + 1 : -2])
        keys += [row["key"] for row in rows]
    assert len(list(folder.glob("batch-*.js"))) == 4
    assert len(keys) == len(set(keys)) == 16
    rows = (folder / "stars-all.csv").read_text(encoding="utf-8").splitlines()
    assert rows[0].startswith("key,name,hip") and len(rows) == 17
    assert (folder / "index.js").read_text(encoding="utf-8").startswith("ADW_INDEX(")


def test_batch_size_is_rejected_without_a_bundle(tmp_path):
    out = str(tmp_path / "x.html")
    assert main(["explorer", "--out", out, "--batch-size", "5"]) == 2
