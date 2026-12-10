"""Gaia DR3 TAP CSV loader tests using synthetic rows only."""

import csv
import json
from argparse import Namespace

import pytest

from astronomy_data_workbench.errors import SchemaError
from astronomy_data_workbench.matching.cli import _load
from astronomy_data_workbench.matching.gaia import load_gaia_dr3_csv
from astronomy_data_workbench.matching.io import catalogue_from_dict, catalogue_to_dict


HEADER = [
    "source_id", "ra", "dec", "parallax", "pmra", "pmdec", "phot_g_mean_mag",
    "bp_rp", "radial_velocity", "hip", "ra_error", "dec_error",
]


def write_csv(path, rows, header=HEADER):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)
    return path


def row(**overrides):
    values = {
        "source_id": "1234567890123456789",
        "ra": "120.5",
        "dec": "-22.25",
        "parallax": "12.4",
        "pmra": "-31.2",
        "pmdec": "8.5",
        "phot_g_mean_mag": "6.7",
        "bp_rp": "0.82",
        "radial_velocity": "24.1",
        "hip": "HIP 456",
        "ra_error": "0.15",
        "dec_error": "0.21",
    }
    values.update(overrides)
    return [values[key] for key in HEADER]


def test_gaia_tap_row_maps_epoch_astrometry_colour_and_hip(tmp_path):
    path = write_csv(tmp_path / "gaia.csv", [row()])
    catalogue = load_gaia_dr3_csv(path, synthetic=True)
    entry = catalogue.entries[0]

    assert catalogue.name == "GAIA_DR3" and catalogue.synthetic
    assert entry.entry_id == "Gaia DR3 1234567890123456789"
    assert (entry.ra_deg, entry.dec_deg, entry.epoch, entry.frame) == (
        120.5, -22.25, 2016.0, "ICRS"
    )
    assert entry.pos_err_mas == 0.21
    assert (entry.pm_ra_cosdec_mas_yr, entry.pm_dec_mas_yr) == (-31.2, 8.5)
    assert entry.parallax_mas == 12.4 and entry.radial_velocity_km_s == 24.1
    assert entry.mag == 6.7 and entry.passband == "Gaia G"
    assert entry.colour_bp_rp == 0.82
    assert entry.identifiers == {
        "GAIA_DR3": "1234567890123456789",
        "HIP": "456",
    }
    assert catalogue.provenance["epoch_jyear"] == 2016.0
    assert catalogue.provenance["sha256"]


def test_gaia_colour_survives_catalogue_json_round_trip(tmp_path):
    catalogue = load_gaia_dr3_csv(
        write_csv(tmp_path / "gaia.csv", [row()]), synthetic=True
    )
    restored = catalogue_from_dict(catalogue_to_dict(catalogue), {})
    assert restored.entries[0].colour_bp_rp == 0.82
    assert restored.entries[0].identifiers["HIP"] == "456"


def test_current_query_needs_explicit_position_error_without_error_columns(tmp_path):
    header = HEADER[:-2]
    values = row()[:-2]
    path = write_csv(tmp_path / "minimal.csv", [values], header=header)
    with pytest.raises(SchemaError, match="position_error_mas"):
        load_gaia_dr3_csv(path)
    catalogue = load_gaia_dr3_csv(path, position_error_mas=0.5)
    assert catalogue.entries[0].pos_err_mas == 0.5
    assert "caller-supplied fallback" in catalogue.provenance["position_error"][0]


def test_null_optional_measurements_are_preserved_as_absent(tmp_path):
    path = write_csv(tmp_path / "nulls.csv", [row(
        parallax="", pmra="", pmdec="", bp_rp="", radial_velocity="", hip=""
    )])
    entry = load_gaia_dr3_csv(path).entries[0]
    assert entry.parallax_mas is None
    assert not entry.has_proper_motion
    assert entry.colour_bp_rp is None and entry.radial_velocity_km_s is None
    assert "HIP" not in entry.identifiers


@pytest.mark.parametrize("bad_row,fragment", [
    (row(source_id="not-an-id"), "source_id"),
    (row(hip="HD 456"), "HIP cross-identifier"),
    (row(ra="NaN"), "required Gaia field ra"),
    (row(ra_error="0", dec_error="0.2"), "must be positive"),
])
def test_invalid_gaia_values_are_rejected(tmp_path, bad_row, fragment):
    path = write_csv(tmp_path / "bad.csv", [bad_row])
    with pytest.raises(SchemaError, match=fragment):
        load_gaia_dr3_csv(path)


def test_duplicate_source_ids_are_rejected(tmp_path):
    path = write_csv(tmp_path / "duplicate.csv", [row(), row(ra="121")])
    with pytest.raises(SchemaError, match="duplicate Gaia source_id"):
        load_gaia_dr3_csv(path)


def test_wrong_header_is_rejected(tmp_path):
    path = write_csv(tmp_path / "wrong.csv", [row()], header=["id", *HEADER[1:]])
    with pytest.raises(SchemaError, match="missing Gaia TAP columns"):
        load_gaia_dr3_csv(path)



def test_cli_routes_hipparcos2_validator_jsonl_to_hip2_loader(tmp_path):
    row_data = {
        "outcome": "accepted",
        "raw": {"e_RArad": "0.3", "e_DErad": "0.4", "e_pmRA": "0.2", "e_pmDE": "0.3"},
        "record": {
            "HIP": 456,
            "position": {"ra_deg": 120.5, "dec_deg": -22.25, "frame": "ICRS",
                         "epoch_jyear": 1991.25},
            "astrometry": {"Plx": 12.4, "e_Plx": 0.5, "pmRA": -31.2, "pmDE": 8.5},
            "photometry": {"Hpmag": 6.7},
        },
    }
    path = tmp_path / "hip2-validated.jsonl"
    path.write_text(json.dumps(row_data) + "\\n", encoding="utf-8")
    args = Namespace(
        gaia_position_error_mas=None,
        bsc_position_error_mas=None,
        bsc_pm_error_mas_yr=None,
    )
    catalogue = _load(path, args)
    assert catalogue.name == "HIP2"
    assert catalogue.entries[0].identifiers["HIP"] == "456"

def test_one_sided_proper_motion_is_rejected_by_entry_model(tmp_path):
    path = write_csv(tmp_path / "pm.csv", [row(pmdec="")])
    with pytest.raises(SchemaError, match="both proper-motion components"):
        load_gaia_dr3_csv(path)
