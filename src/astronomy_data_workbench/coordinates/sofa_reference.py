"""Stage-by-stage comparison with the SOFA routines (via `pyerfa`) over many random cases.

The older suites check a handful of fixed cases against Astropy. This one samples hundreds of random
stars, dates and sites (fixed seed, so reproducible) and compares each stage of the independent
Meeus-based pipeline with the corresponding IAU 2000/2006 SOFA routine.

Tolerances were first fixed from the models' documented accuracy before looking at results. Three
failed (GMST, obliquity, precession). Investigation showed they are the documented difference between
the IAU 1976 models this pipeline implements and the IAU 2006 models SOFA implements, which the first
tolerances had forgotten: obliquity at J2000 differs by 84381.448 - 84381.406 arcsec, the precession
rate by 0.29965 arcsec per century. Those three are therefore gated against an envelope derived from
those published constants (see `docs/coordinate-accuracy.md`), and the raw residual is kept in the
note. The nutation, apparent-place and alt-az checks kept their original tolerances.
"""

from __future__ import annotations

import math
import warnings

import erfa
import numpy as np

from .apparent import apparent_place, mean_obliquity_deg, nutation_arcsec, radec_to_altaz_apparent
from .horizontal import gmst_deg, precess_j2000_to_date
from .reference import Residual, angular_sep_mas

SEED = 20261210
N_CASES = 300
J2000_JD = 2451545.0
ASEC = 3600.0

# IAU 1976 -> IAU 2006 model differences (published constants), t in Julian centuries from J2000:
OBLIQUITY_J2000_DIFF = 84381.448 - 84381.406  # arcsec, IAU 1976 minus IAU 2006
OBLIQUITY_RATE_DIFF = -46.8150 - (-46.836769)  # arcsec per century (Laskar/Meeus minus P03)
PRECESSION_RATE_DIFF = 0.29965  # arcsec per century (IAU 2000 correction to the precession rate)
GMST_RATE_DIFF = 0.28  # arcsec per century (the same correction projected on sidereal time)
FRAME_BIAS = 0.03  # arcsec allowance: ICRS/J2000 frame bias (<= 0.023) plus margin
TOL_OBLIQUITY_EXCESS = 0.005  # arcsec left after removing the documented offset
# Tolerances (arcsec) fixed from documented model accuracy before measurement:
TOL_DPSI = 0.5  # 4-term nutation series: "about 0.5 arcsec" in longitude (Meeus ch. 22)
TOL_DEPS = 0.1  # ... and "about 0.1 arcsec" in obliquity
TOL_APPARENT = 1.0  # nutation error + omitted light deflection, on the sky
TOL_ALTAZ = 1.5  # apparent place + omitted diurnal aberration (<= 0.32 arcsec), on the sky


def _stats(values: np.ndarray) -> str:
    return (
        f"n={len(values)}, max={values.max():.4f}, p95={np.percentile(values, 95):.4f}, "
        f"rms={math.sqrt(float(np.mean(values**2))):.4f}"
    )


def _gate(case: str, quantity: str, values: np.ndarray, tol: float, unit: str, note: str) -> Residual:
    worst = float(values.max())
    return Residual(case, quantity, worst, unit, tol, worst < tol, f"{_stats(values)}; {note}")


def _gate_envelope(
    case: str, quantity: str, values: np.ndarray, t: np.ndarray, rate: float, note: str
) -> Residual:
    """Gate on residual / (FRAME_BIAS + rate*|t|): documented model difference, <= 1 passes."""
    allowed = FRAME_BIAS + rate * np.abs(t)
    ratio = values / allowed
    worst = float(ratio.max())
    detail = (f"raw residual {_stats(values)} arcsec; allowed = {FRAME_BIAS} + {rate}*|t| arcsec "
              f"(t in centuries from J2000); {note}")
    return Residual(case, quantity, worst, "x allowed envelope", 1.0, worst < 1.0, detail)


def _random_stars(rng: np.random.Generator, n: int) -> tuple[np.ndarray, np.ndarray]:
    ra = rng.uniform(0.0, 360.0, n)
    dec = np.degrees(np.arcsin(rng.uniform(-1.0, 1.0, n)))  # uniform on the sphere
    return ra, dec


def _wrap_arcsec(delta_deg: np.ndarray) -> np.ndarray:
    return np.asarray(np.abs((delta_deg + 180.0) % 360.0 - 180.0) * ASEC, dtype=np.float64)


def run_sofa_suite() -> list[Residual]:
    rng = np.random.default_rng(SEED)
    out: list[Residual] = []
    n = N_CASES

    # Dates 1980-2060 as Julian dates; TT and UT1 differ by a fixed 69 s on both sides.
    jd_tt = rng.uniform(J2000_JD - 20.0 * 365.25, J2000_JD + 60.0 * 365.25, n)
    jd_ut1 = jd_tt - 69.0 / 86400.0
    zeros = np.zeros(n)

    gmst_sofa = np.degrees(erfa.gmst06(jd_ut1, zeros, jd_tt, zeros))
    gmst_mine = np.array([gmst_deg(float(j)) for j in jd_ut1])
    t_cent = (jd_tt - J2000_JD) / 36525.0
    out.append(_gate_envelope("1980-2060", "GMST vs SOFA gmst06", _wrap_arcsec(gmst_mine - gmst_sofa),
                              t_cent, GMST_RATE_DIFF,
                              "IAU 1982 vs IAU 2006 sidereal time; angle on the sky = 15 x time error"))

    obl_sofa = np.degrees(erfa.obl06(jd_tt, zeros))
    obl_mine = np.array([mean_obliquity_deg(float(j)) for j in jd_tt])
    expected = OBLIQUITY_J2000_DIFF + OBLIQUITY_RATE_DIFF * t_cent
    excess = np.abs((obl_mine - obl_sofa) * ASEC - expected)
    out.append(_gate("1980-2060", "mean obliquity vs SOFA obl06, documented offset removed", excess,
                     TOL_OBLIQUITY_EXCESS, "arcsec",
                     f"removed {OBLIQUITY_J2000_DIFF:.3f} arcsec + {OBLIQUITY_RATE_DIFF:.4f} arcsec/cy; "
                     f"raw residual max {np.abs((obl_mine - obl_sofa) * ASEC).max():.4f}"))

    dpsi_sofa, deps_sofa = erfa.nut06a(jd_tt, zeros)
    nut_mine = np.array([nutation_arcsec(float(j)) for j in jd_tt])
    d_psi = np.abs(nut_mine[:, 0] - np.degrees(dpsi_sofa) * ASEC)
    d_eps = np.abs(nut_mine[:, 1] - np.degrees(deps_sofa) * ASEC)
    out.append(_gate("1980-2060", "nutation delta_psi vs SOFA nut06a", d_psi, TOL_DPSI, "arcsec",
                     "4-term series; SOFA nut06a is the full IAU 2000A model"))
    out.append(_gate("1980-2060", "nutation delta_epsilon vs SOFA nut06a", d_eps, TOL_DEPS, "arcsec",
                     "4-term series; SOFA nut06a is the full IAU 2000A model"))

    ra, dec = _random_stars(rng, n)
    unit = np.array([erfa.s2c(math.radians(a), math.radians(d)) for a, d in zip(ra, dec, strict=True)])
    rot = erfa.pmat06(jd_tt, zeros)  # GCRS -> mean equator and equinox of date (includes frame bias)
    prec_sep = np.empty(n)
    for i in range(n):
        lon, lat = erfa.c2s(rot[i] @ unit[i])
        mine = precess_j2000_to_date(float(ra[i]), float(dec[i]), float(jd_tt[i]))
        prec_sep[i] = angular_sep_mas(mine[0], mine[1], math.degrees(lon), math.degrees(lat)) / 1000.0
    out.append(_gate_envelope("random stars, 1980-2060", "precession J2000->date vs SOFA pmat06",
                              prec_sep, t_cent, PRECESSION_RATE_DIFF,
                              "IAU 1976 vs IAU 2006 precession; on-sky separation; SOFA includes frame bias"))

    zero = np.zeros(n)
    ri, di, eo = erfa.atci13(np.radians(ra), np.radians(dec), zero, zero, zero, zero, jd_tt, zero)
    sofa_ra = np.degrees((ri - eo) % (2.0 * math.pi))
    sofa_dec = np.degrees(di)
    app_sep = np.empty(n)
    for i in range(n):
        mine = apparent_place(float(ra[i]), float(dec[i]), float(jd_tt[i]))
        app_sep[i] = angular_sep_mas(mine[0], mine[1], float(sofa_ra[i]), float(sofa_dec[i])) / 1000.0
    out.append(_gate("random stars, 1980-2060", "apparent place of date vs SOFA atci13", app_sep,
                     TOL_APPARENT, "arcsec",
                     "on-sky; SOFA includes full nutation and Sun light deflection, mine does not"))

    out.append(_altaz_chain(rng))
    return out


def _altaz_chain(rng: np.random.Generator) -> Residual:
    """Full chain to observed azimuth/altitude with refraction OFF, against SOFA atco13."""
    n = N_CASES
    jd_utc = rng.uniform(2451544.5 + 0.0, 2451544.5 + 26.9 * 365.25, n)  # 2000 to late 2026
    ra, dec = _random_stars(rng, n)
    lat = np.degrees(np.arcsin(rng.uniform(-0.9, 0.9, n)))  # up to about +-64 degrees
    lon = rng.uniform(-180.0, 180.0, n)
    zero = np.zeros(n)
    with warnings.catch_warnings():
        warnings.simplefilter("error", erfa.ErfaWarning)  # a "dubious year" must not pass silently
        az, zd, _, _, _, _ = erfa.atco13(
            np.radians(ra), np.radians(dec), zero, zero, zero, zero, jd_utc, zero, zero,
            np.radians(lon), np.radians(lat), zero, zero, zero, zero, zero, zero, np.full(n, 0.55),
        )  # pressure 0 -> no refraction
    sep = np.empty(n)
    for i in range(n):
        alt_m, az_m = radec_to_altaz_apparent(
            float(ra[i]), float(dec[i]), float(jd_utc[i]), float(lat[i]), float(lon[i]), 0.0
        )
        sep[i] = angular_sep_mas(az_m, alt_m, math.degrees(az[i]), 90.0 - math.degrees(zd[i])) / 1000.0
    return _gate("random stars, sites, 2000-2026", "apparent az/alt vs SOFA atco13 (no refraction)",
                 sep, TOL_ALTAZ, "arcsec",
                 "on-sky; UT1-UTC=0 on both sides; mine omits diurnal aberration and light deflection")
