"""`adw crossmatch run-ids` on SYNTHETIC catalogue files (UNVERIFIED)."""

import json

from astronomy_data_workbench.cli import main
from astronomy_data_workbench.matching.io import catalogue_to_dict
from astronomy_data_workbench.matching.models import Catalogue, CatalogueEntry


def write_catalogue(path, name, entries):
    cat = Catalogue(name, tuple(entries), synthetic=True)
    path.write_text(json.dumps(catalogue_to_dict(cat)), encoding="utf-8")


def entry(cat, eid, **ids):
    return CatalogueEntry(cat, eid, 10.0, 20.0, 2000.0, 50.0, identifiers=ids, synthetic=True)


def test_run_ids_writes_bundle_and_reports_counts(tmp_path, capsys):
    write_catalogue(tmp_path / "p.json", "P", [entry("P", "q1", HD="5"), entry("P", "q2", HD="9")])
    write_catalogue(tmp_path / "r.json", "R", [entry("R", "r1", HD="5")])
    out = tmp_path / "out"
    code = main(["crossmatch", "run-ids", str(tmp_path / "p.json"), str(tmp_path / "r.json"),
                 "--out", str(out), "--link", "HD"])
    text = capsys.readouterr().out
    assert code == 0
    assert "UNVERIFIED" in text
    assert "accepted: 1" in text and "unmatched: 1" in text
    assert out.exists()


def test_run_ids_rejects_bad_link(tmp_path, capsys):
    write_catalogue(tmp_path / "p.json", "P", [entry("P", "q1", HD="5")])
    write_catalogue(tmp_path / "r.json", "R", [entry("R", "r1", HD="5")])
    code = main(["crossmatch", "run-ids", str(tmp_path / "p.json"), str(tmp_path / "r.json"),
                 "--out", str(tmp_path / "o"), "--link", "HD:"])
    assert code == 2
    assert "invalid --link" in capsys.readouterr().err


def test_bundle_audit_names_the_identifier_algorithm(tmp_path):
    write_catalogue(tmp_path / "p.json", "P", [entry("P", "q1", HD="5")])
    write_catalogue(tmp_path / "r.json", "R", [entry("R", "r1", HD="5")])
    out = tmp_path / "out"
    main(["crossmatch", "run-ids", str(tmp_path / "p.json"), str(tmp_path / "r.json"),
          "--out", str(out), "--link", "HD"])  # fmt: skip
    audit = json.loads((out / "crossmatch-audit.json").read_text(encoding="utf-8"))
    assert audit["algorithm"] == "identifier/1"
    assert "identifier/1" in (out / "report.md").read_text(encoding="utf-8")
