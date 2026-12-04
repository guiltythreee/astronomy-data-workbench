"""Hipparcos-2 / HIP-HD loaders on SYNTHETIC files (UNVERIFIED against real catalogues)."""

import json

import pytest

from astronomy_data_workbench.errors import SchemaError, SourceError
from astronomy_data_workbench.matching.hipparcos import load_hip2_validated_jsonl, load_hip_hd_tsv


def hip_row(hip=1, outcome="accepted", frame="ICRS", epoch=1991.25):
    return {
        "outcome": outcome,
        "raw": {"e_RArad": " 1.29", "e_DErad": " 0.66", "e_pmRA": "1.25", "e_pmDE": "0.75"},
        "record": {
            "HIP": hip,
            "position": {"ra_deg": 0.5, "dec_deg": 1.0, "frame": frame, "epoch_jyear": epoch},
            "astrometry": {"Plx": 4.5, "e_Plx": 1.3, "pmRA": -4.5, "pmDE": -1.2},
            "photometry": {"Hpmag": 9.2},
        },
    }


def write_rows(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


def test_hip_hd_table_skips_comments_units_and_blank_hd(tmp_path):
    f = tmp_path / "hd.tsv"
    f.write_text("# c\n\nHIP\tHD\n \t\n------\t------\n     1\t224700\n     2\t\n     3\t 5\n")
    assert load_hip_hd_tsv(f) == {1: "224700", 3: "5"}


def test_hip_hd_table_rejects_wrong_header_and_duplicates(tmp_path):
    bad = tmp_path / "a.tsv"
    bad.write_text("HD\tHIP\n1\t2\n")
    with pytest.raises(SchemaError):
        load_hip_hd_tsv(bad)
    dup = tmp_path / "b.tsv"
    dup.write_text("HIP\tHD\n1\t2\n1\t3\n")
    with pytest.raises(SchemaError):
        load_hip_hd_tsv(dup)


def test_hip2_rows_become_entries_with_conservative_errors_and_hd(tmp_path):
    f = write_rows(tmp_path / "h.jsonl", [hip_row(1), hip_row(2)])
    cat = load_hip2_validated_jsonl(f, hd_by_hip={1: "224700"})
    first, second = cat.entries
    assert first.entry_id == "HIP 1" and first.epoch == 1991.25
    assert first.pos_err_mas == 1.29 and first.pm_err_mas_yr == 1.25  # larger of the two axes
    assert first.identifiers == {"HIP": "1", "HD": "224700"}
    assert second.identifiers == {"HIP": "2"}
    assert not cat.synthetic and "mu_alpha*" in cat.provenance["assumption"]


def test_non_accepted_or_wrong_frame_rows_are_refused(tmp_path):
    with pytest.raises(SchemaError):
        load_hip2_validated_jsonl(write_rows(tmp_path / "a.jsonl", [hip_row(outcome="review")]))
    with pytest.raises(SchemaError):
        load_hip2_validated_jsonl(write_rows(tmp_path / "b.jsonl", [hip_row(frame="FK5")]))
    with pytest.raises(SchemaError):
        load_hip2_validated_jsonl(write_rows(tmp_path / "c.jsonl", [hip_row(epoch=2000.0)]))


def test_garbage_rows_give_a_clean_error(tmp_path):
    f = tmp_path / "g.jsonl"
    f.write_text("{not json}\n")
    with pytest.raises(SourceError):
        load_hip2_validated_jsonl(f)
