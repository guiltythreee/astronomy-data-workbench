"""Manual-review workflow on a SYNTHETIC bundle (UNVERIFIED)."""

import json

import pytest

from astronomy_data_workbench.cli import main
from astronomy_data_workbench.errors import SchemaError, SourceError
from astronomy_data_workbench.matching.identifiers import IdentifierLink, match_by_identifier
from astronomy_data_workbench.matching.io import write_bundle
from astronomy_data_workbench.matching.models import Catalogue, CatalogueEntry
from astronomy_data_workbench.matching.review import apply_decisions, build_review_template


def entry(cat, eid, ra=10.0, **ids):
    return CatalogueEntry(cat, eid, ra, 20.0, 2000.0, 50.0, identifiers=ids, synthetic=True)


@pytest.fixture
def bundle(tmp_path):
    primary = Catalogue(
        "P",
        (
            entry("P", "clean", HD="1"),  # accepted
            entry("P", "ambiguous", HD="2"),  # two reference records share HD 2 -> review
            entry("P", "lost", HD="99"),  # not in reference -> unmatched
            entry("P", "compA", HD="3"),  # two query records claim one reference -> review
            entry("P", "compB", HD="3"),
        ),
        synthetic=True,
    )
    reference = Catalogue(
        "R",
        (
            entry("R", "r-clean", HD="1"),
            entry("R", "r-amb1", HD="2"),
            entry("R", "r-amb2", HD="2"),
            entry("R", "r-multi", HD="3"),
        ),
        synthetic=True,
    )
    run = match_by_identifier(primary, reference, [IdentifierLink("HD", "HD")])
    write_bundle(tmp_path / "bundle", run)
    return tmp_path / "bundle"


def write_decisions(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


def good(qid, action="accept", entry_id=None, **extra):
    return {"query_id": qid, "action": action, "entry_id": entry_id, "reviewer": "pj",
            "note": "checked", **extra}  # fmt: skip


def test_template_lists_only_review_and_unmatched_items(bundle):
    items = build_review_template(bundle)
    assert [i["query_id"] for i in items] == ["ambiguous", "compA", "compB", "lost"]
    amb = items[0]
    assert {c["entry_id"] for c in amb["candidates"]} == {"r-amb1", "r-amb2"}
    assert amb["action"] is None and amb["reviewer"] is None


def test_untouched_template_leaves_everything_unresolved(bundle, tmp_path):
    items = build_review_template(bundle)
    d = write_decisions(tmp_path / "d.jsonl", items)
    audit = apply_decisions(bundle, d, tmp_path / "out")
    assert audit["counts"] == {"auto_accepted": 1, "unresolved": 4}


def test_decisions_are_applied_with_audit_trail(bundle, tmp_path):
    d = write_decisions(tmp_path / "d.jsonl", [
        good("ambiguous", "accept", "r-amb2"), good("lost", "no_match"),
        good("compA", "accept", "r-multi"), good("compB", "accept", "r-multi"),
    ])  # fmt: skip
    audit = apply_decisions(bundle, d, tmp_path / "out")
    assert audit["counts"] == {"auto_accepted": 1, "reviewed_accepted": 3, "reviewed_no_match": 1}
    assert audit["shared_reference_warnings"] == {"r-multi": ["compA", "compB"]}
    rows = {
        json.loads(line)["query_id"]: json.loads(line)
        for line in (tmp_path / "out" / "resolved.jsonl").read_text().splitlines()
    }
    assert rows["ambiguous"]["entry_id"] == "r-amb2" and rows["ambiguous"]["reviewer"] == "pj"
    assert rows["clean"]["status"] == "auto_accepted"
    assert len(audit["decisions_sha256"]) == 64 and len(audit["bundle_audit_sha256"]) == 64


@pytest.mark.parametrize(
    "bad",
    [
        good("nobody", "no_match"),  # not in the queue
        good("clean", "no_match"),  # already auto-accepted: not reviewable
        good("ambiguous", "accept", "r-clean"),  # not one of its candidates
        good("ambiguous", "accept", None),  # accept without an entry
        good("lost", "accept", "r-clean"),  # unmatched has no candidates
        good("lost", "no_match", "r-clean"),  # no_match must not name an entry
        good("lost", "maybe"),  # unknown action
        {**good("lost", "no_match"), "note": " "},  # note required
        {**good("lost", "no_match"), "reviewer": None},  # reviewer required
    ],
)
def test_invalid_decisions_stop_the_run(bundle, tmp_path, bad):
    with pytest.raises(SchemaError):
        apply_decisions(bundle, write_decisions(tmp_path / "d.jsonl", [bad]), tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_two_decisions_for_one_item_are_refused(bundle, tmp_path):
    d = write_decisions(tmp_path / "d.jsonl", [good("lost", "no_match"), good("lost", "no_match")])
    with pytest.raises(SchemaError):
        apply_decisions(bundle, d, tmp_path / "out")


def test_non_empty_output_directory_is_refused(bundle, tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "x").write_text("x")
    d = write_decisions(tmp_path / "d.jsonl", [])
    with pytest.raises(SourceError):
        apply_decisions(bundle, d, tmp_path / "out")


def test_cli_round_trip(bundle, tmp_path, capsys):
    tpl = tmp_path / "t.jsonl"
    assert main(["crossmatch", "review-template", str(bundle), "--out", str(tpl)]) == 0
    rows = [json.loads(line) for line in tpl.read_text().splitlines()]
    for r in rows:
        if r["query_id"] == "lost":
            r.update(action="no_match", reviewer="pj", note="checked by hand")
    write_decisions(tpl, rows)
    assert main(["crossmatch", "review-apply", str(bundle), str(tpl), "--out",
                 str(tmp_path / "out")]) == 0  # fmt: skip
    text = capsys.readouterr().out
    assert "reviewed_no_match: 1" in text and "unresolved: 3" in text
