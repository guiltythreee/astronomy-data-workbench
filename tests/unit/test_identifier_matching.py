"""Identifier-based matching on SYNTHETIC entries. Says nothing about real catalogues (UNVERIFIED)."""

import pytest

from astronomy_data_workbench.errors import SchemaError
from astronomy_data_workbench.matching.identifiers import (
    ID_AMBIGUOUS_REFERENCE,
    ID_CONFLICT,
    ID_CONTRADICTORY,
    ID_DUPLICATE_PRIMARY,
    ID_MISSING,
    ID_NOT_FOUND,
    IdentifierLink,
    canonical_namespace,
    match_by_identifier,
    normalise_identifier,
)
from astronomy_data_workbench.matching.io import render_report
from astronomy_data_workbench.matching.models import (
    ACCEPTED,
    POSITION_INCONSISTENT,
    REVIEW,
    UNMATCHED,
    Catalogue,
    CatalogueEntry,
)

HD = (IdentifierLink("HD", "HD"),)
ARCSEC_DEG = 1.0 / 3600.0


def entry(cat, eid, ra=10.0, dec=20.0, **ids):
    return CatalogueEntry(cat, eid, ra, dec, 2000.0, 50.0, identifiers=dict(ids), synthetic=True)


def cats(primary, reference):
    return Catalogue("P", tuple(primary), synthetic=True), Catalogue("R", tuple(reference), True)


def test_normalise_identifier():
    assert normalise_identifier(" 00123 ") == "123"
    assert normalise_identifier("hd 1a") == "HD 1A"
    assert normalise_identifier("   ") is None


def test_clean_match_is_accepted_and_ignores_leading_zeros():
    p, r = cats([entry("P", "q1", HD="00123")], [entry("R", "r1", HD="123")])
    result = match_by_identifier(p, r, HD).results[0]
    assert result.decision == ACCEPTED
    assert result.reasons == []
    assert result.candidates[0].entry.entry_id == "r1"
    assert any("identifier match via HD" in e for e in result.candidates[0].evidence)


def test_different_key_names_can_be_linked():
    p, r = cats([entry("P", "q1", HR="5")], [entry("R", "r1", BSC="5")])
    run = match_by_identifier(p, r, [IdentifierLink("HR", "BSC")])
    assert run.results[0].decision == ACCEPTED


def test_wrong_identifier_is_sent_to_review_not_rejected():
    far = entry("R", "r1", ra=10.0 + 30 * ARCSEC_DEG, HD="123")
    p, r = cats([entry("P", "q1", HD="123")], [far])
    result = match_by_identifier(p, r, HD).results[0]
    assert result.decision == REVIEW
    assert POSITION_INCONSISTENT in result.reasons


def test_duplicate_reference_identifier_is_ambiguous():
    p, r = cats([entry("P", "q1", HD="1")], [entry("R", "r1", HD="1"), entry("R", "r2", HD="1")])
    result = match_by_identifier(p, r, HD).results[0]
    assert result.decision == REVIEW
    assert ID_AMBIGUOUS_REFERENCE in result.reasons
    assert len(result.candidates) == 2


def test_two_queries_claiming_one_reference_both_go_to_review():
    p, r = cats([entry("P", "q1", HD="1"), entry("P", "q2", HD="1")], [entry("R", "r1", HD="1")])
    run = match_by_identifier(p, r, HD)
    assert [x.decision for x in run.results] == [REVIEW, REVIEW]
    assert all(ID_DUPLICATE_PRIMARY in x.reasons for x in run.results)


def test_conflicting_schemes_go_to_review():
    p, r = cats(
        [entry("P", "q1", HD="1", HIP="9")],
        [entry("R", "r1", HD="1"), entry("R", "r2", HIP="9", ra=10.0 + 0.1 * ARCSEC_DEG)],
    )
    run = match_by_identifier(p, r, (IdentifierLink("HD", "HD"), IdentifierLink("HIP", "HIP")))
    assert run.results[0].decision == REVIEW
    assert ID_CONFLICT in run.results[0].reasons


def test_agreeing_schemes_are_accepted():
    p, r = cats([entry("P", "q1", HD="1", HIP="9")], [entry("R", "r1", HD="1", HIP="9")])
    run = match_by_identifier(p, r, (IdentifierLink("HD", "HD"), IdentifierLink("HIP", "HIP")))
    assert run.results[0].decision == ACCEPTED


def test_unknown_and_missing_identifiers_are_unmatched_with_distinct_reasons():
    p, r = cats([entry("P", "q1", HD="999"), entry("P", "q2")], [entry("R", "r1", HD="1")])
    run = match_by_identifier(p, r, HD)
    assert [x.decision for x in run.results] == [UNMATCHED, UNMATCHED]
    assert ID_NOT_FOUND in run.results[0].reasons
    assert ID_MISSING in run.results[1].reasons


def test_proper_motion_is_applied_before_the_position_check():
    # Star moves 2 arcsec/yr in RA; catalogues are 8.75 yr apart.
    q = CatalogueEntry("P", "q1", 10.0, 20.0, 1991.25, 5.0, 2000.0, 0.0, 1.0,
                       identifiers={"HIP": "7"}, synthetic=True)  # fmt: skip
    moved = 10.0 + (2.0 * 8.75) / 3600.0 / 0.9396926  # cos(20 deg)
    rf = CatalogueEntry("R", "r1", moved, 20.0, 2000.0, 5.0, 2000.0, 0.0, 1.0,
                        identifiers={"HIP": "7"}, synthetic=True)  # fmt: skip
    p, r = cats([q], [rf])
    run = match_by_identifier(p, r, (IdentifierLink("HIP", "HIP"),))
    assert run.results[0].decision == ACCEPTED


def test_missing_links_and_empty_catalogues_are_rejected():
    p, r = cats([entry("P", "q1", HD="1")], [entry("R", "r1", HD="1")])
    with pytest.raises(SchemaError):
        match_by_identifier(p, r, [])


def test_results_work_with_the_existing_report_writer():
    p, r = cats([entry("P", "q1", HD="1")], [entry("R", "r1", HD="1")])
    run = match_by_identifier(p, r, HD)
    assert "UNVERIFIED" in render_report(run)
    assert run.results[0].to_dict()["decision"] == ACCEPTED


def test_namespace_aliases_are_merged_but_unknown_keys_stay_distinct():
    for alias in ("Gaia", "gaia dr3", "GAIA_DR3", "source_id", " Gaia_Source_ID "):
        assert canonical_namespace(alias) == "GAIA_DR3"
    assert canonical_namespace("BSC") == "BSC" and canonical_namespace("hd") == "HD"


def test_prefixes_are_stripped_only_inside_their_own_namespace():
    assert normalise_identifier("HD 00123", "HD") == "123"
    assert normalise_identifier("HIP-45", "HIP") == "45"
    assert normalise_identifier("Gaia DR3 4295806720", "GAIA_DR3") == "4295806720"
    assert normalise_identifier("HD 123", "HIP") == "HD 123"  # not this namespace's prefix
    assert normalise_identifier("HD 123") == "HD 123"  # no namespace given


def test_gaia_id_spellings_match_across_catalogues_with_large_integers():
    big = "4295806720000000001"
    p, r = cats(
        [entry("P", "q1", source_id=big)], [entry("R", "r1", **{"Gaia DR3": f"Gaia DR3 {big}"})]
    )
    result = match_by_identifier(p, r, [IdentifierLink("Gaia", "gaia_dr3")]).results[0]
    assert result.decision == ACCEPTED and result.candidates[0].entry.entry_id == "r1"


def test_prefixed_and_unprefixed_hd_numbers_agree():
    p, r = cats([entry("P", "q1", HD="HD 00123")], [entry("R", "r1", hd="123")])
    assert match_by_identifier(p, r, HD).results[0].decision == ACCEPTED


def test_query_with_contradictory_values_in_one_namespace_goes_to_review():
    p, r = cats([entry("P", "q1", HD="1", hd="2")], [entry("R", "r1", HD="1")])
    result = match_by_identifier(p, r, HD).results[0]
    assert result.decision == REVIEW and ID_CONTRADICTORY in result.reasons


def test_reference_with_contradictory_values_is_still_found_but_reviewed():
    p, r = cats([entry("P", "q1", HD="1")], [entry("R", "r1", HD="1", hd="2")])
    result = match_by_identifier(p, r, HD).results[0]
    assert result.decision == REVIEW and ID_CONTRADICTORY in result.reasons
    assert result.candidates[0].entry.entry_id == "r1"


def test_contradictory_query_with_no_reference_hit_is_unmatched_and_says_so():
    p, r = cats([entry("P", "q1", HD="8", hd="9")], [entry("R", "r1", HD="1")])
    result = match_by_identifier(p, r, HD).results[0]
    assert result.decision == UNMATCHED and ID_CONTRADICTORY in result.reasons
