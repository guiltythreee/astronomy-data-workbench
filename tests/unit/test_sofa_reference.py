"""SOFA stage comparison: it passes on the real pipeline and fails on a broken one."""

import numpy as np
import pytest

from astronomy_data_workbench.coordinates import apparent, sofa_reference
from astronomy_data_workbench.coordinates.sofa_reference import run_sofa_suite


def test_suite_passes_with_expected_checks():
    results = run_sofa_suite()
    assert len(results) == 7
    assert all(r.passed for r in results), [r.quantity for r in results if not r.passed]
    assert {r.quantity.split(" vs ")[0] for r in results} >= {"GMST", "nutation delta_psi"}


def test_suite_is_deterministic():
    first = [(r.quantity, r.residual) for r in run_sofa_suite()]
    assert first == [(r.quantity, r.residual) for r in run_sofa_suite()]


def test_obliquity_difference_matches_the_documented_iau_constants():
    r = next(x for x in run_sofa_suite() if x.quantity.startswith("mean obliquity"))
    assert r.residual < 0.001  # arcsec left after removing 84381.448 - 84381.406 and the rate


@pytest.mark.parametrize(
    ("name", "wrong", "quantity"),
    [
        ("nutation_arcsec", lambda jd: (0.5, 0.0), "nutation delta_psi"),  # constant dpsi
        ("mean_obliquity_deg", lambda jd: 23.4393 + 0.01, "mean obliquity"),  # 36 arcsec off
    ],
)
def test_suite_detects_a_broken_stage(monkeypatch, name, wrong, quantity):
    monkeypatch.setattr(sofa_reference, name, wrong)
    results = {r.quantity: r for r in run_sofa_suite()}
    failed = [r for q, r in results.items() if q.startswith(quantity)]
    assert failed and not failed[0].passed


def test_suite_detects_a_broken_apparent_place(monkeypatch):
    def shifted(ra, dec, jd):
        ra2, dec2 = apparent.apparent_place(ra, dec, jd)
        return ra2, dec2 + 5.0 / 3600.0  # 5 arcsec error

    monkeypatch.setattr(sofa_reference, "apparent_place", shifted)
    r = next(x for x in run_sofa_suite() if x.quantity.startswith("apparent place"))
    assert not r.passed and r.residual > 4.0


def test_random_stars_are_uniform_and_reproducible():
    a = sofa_reference._random_stars(np.random.default_rng(1), 1000)
    b = sofa_reference._random_stars(np.random.default_rng(1), 1000)
    assert np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1])
    assert abs(float(np.mean(np.sin(np.radians(a[1]))))) < 0.1  # uniform in sin(dec)
