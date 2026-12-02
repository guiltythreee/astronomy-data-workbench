"""Synthetic tests for exact HIP/HD/HR/Gaia identifier matching."""

import pytest

from astronomy_data_workbench.matching.identifiers import match_by_identifier
from astronomy_data_workbench.matching.models import Catalogue, CatalogueEntry


def entry(catalogue, entry_id, identifiers):
    return CatalogueEntry(catalogue, entry_id, 12.0, 4.0, 2000.0, 20.0,
                          identifiers=identifiers, synthetic=True)


def catalogue(name, entries):
    return Catalogue(name, tuple(entries), synthetic=True)


def test_hd_bridge_matches_different_catalogue_row_ids():
    bsc = catalogue("BSC", [entry("BSC", "HR 1", {"HD": "000001", "HR": "1"})])
    hip = catalogue("HIP", [entry("HIP", "HIP 2", {"HD": "HD 1", "HIP": "2"})])
    result = match_by_identifier(bsc, hip)[0]
    assert result.status == "unique_candidate"
    assert result.candidates[0].reference_id == "HIP 2"
    assert result.candidates[0].namespaces == ("HD",)


def test_multiple_shared_namespaces_are_preserved_as_evidence():
    a = catalogue("A", [entry("A", "A1", {"HD": "12", "HR": "7"})])
    b = catalogue("B", [entry("B", "B1", {"HD": "HD 0012", "HR": "HR 7"})])
    result = match_by_identifier(a, b)[0]
    assert result.status == "unique_candidate"
    assert result.candidates[0].namespaces == ("HD", "HR")


def test_one_to_many_identifier_collision_goes_to_review():
    a = catalogue("A", [entry("A", "A1", {"HD": "12"})])
    b = catalogue("B", [entry("B", "B1", {"HD": "12"}),
                         entry("B", "B2", {"HD": "12"})])
    result = match_by_identifier(a, b)[0]
    assert result.status == "review"
    assert {c.reference_id for c in result.candidates} == {"B1", "B2"}
    assert "MULTIPLE_REFERENCE_ROWS_SHARE_IDENTIFIER" in result.reasons


def test_many_to_one_claim_goes_to_review_for_both_primary_rows():
    a = catalogue("A", [entry("A", "A1", {"HD": "12"}),
                        entry("A", "A2", {"HD": "12"})])
    b = catalogue("B", [entry("B", "B1", {"HD": "12"})])
    results = match_by_identifier(a, b)
    assert all(r.status == "review" for r in results)
    assert all("REFERENCE_ROW_CLAIMED_BY_MULTIPLE_PRIMARY_ROWS" in r.reasons for r in results)


def test_no_shared_identifier_is_unmatched_without_positional_fallback():
    a = catalogue("A", [entry("A", "A1", {"HD": "12"})])
    b = catalogue("B", [entry("B", "B1", {"HD": "13"})])
    assert match_by_identifier(a, b)[0].status == "unmatched"


def test_gaia_source_id_namespace_alias_and_large_integer():
    source_id = "5853498713190525696"
    a = catalogue("A", [entry("A", "A1", {"source_id": source_id})])
    b = catalogue("B", [entry("B", "B1", {"Gaia DR3": source_id})])
    result = match_by_identifier(a, b)[0]
    assert result.status == "unique_candidate"
    assert result.candidates[0].namespaces == ("GAIA_DR3",)


def test_unsupported_namespace_filter_is_rejected():
    a = catalogue("A", [entry("A", "A1", {"HD": "12"})])
    b = catalogue("B", [entry("B", "B1", {"HD": "12"})])
    with pytest.raises(ValueError):
        match_by_identifier(a, b, namespaces=("TYC",))
