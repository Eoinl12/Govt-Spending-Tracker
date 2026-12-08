from datetime import date

import pandas as pd
import pytest

from govspend.cso import chain_link
from govspend.tracker import (
    classify_stage,
    clean_department,
    clean_location,
    parse_cost_range,
    parse_quarter,
    parse_year,
    to_date,
)


@pytest.mark.parametrize(
    "raw,lo,hi,status",
    [
        ("€20m-€50m", 20, 50, "band"),
        ("€500m-€1 billion", 500, 1000, "band"),
        ("€500m-€1billion", 500, 1000, "band"),
        ("€1 billion+", 1000, None, "open_ended"),
        ("€1 billion +", 1000, None, "open_ended"),
        ("€0m-€20m", 0, 20, "band"),
        ("Under €20m", 0, 20, "band"),
        ("Less than €20m", 0, 20, "band"),
        ("€32.4m", 32.4, 32.4, "exact"),
        ("€300-€500m", 300, 500, "band"),
    ],
)
def test_cost_ranges(raw, lo, hi, status):
    out = parse_cost_range(raw)
    assert (out["cost_min_eur_m"], out["cost_max_eur_m"], out["cost_status"]) == (lo, hi, status)


@pytest.mark.parametrize(
    "raw,status",
    [
        ("Commercially Sensitive", "commercially_sensitive"),
        ("Subject to Appraisal", "subject_to_appraisal"),
        (None, "missing"),
        (float("nan"), "missing"),
        ("https://www.gov.ie/en/some-page/", "unparsed"),
        ("Creative Arts: Grants and Funding - Previous Schemes", "unparsed"),
    ],
)
def test_cost_non_numeric_is_never_zero(raw, status):
    out = parse_cost_range(raw)
    assert out["cost_status"] == status
    assert out["cost_min_eur_m"] is None


def test_year_and_quarter():
    assert parse_year(2026) == (2026, False)
    assert parse_year(2026.0) == (2026, False)
    assert parse_year("2033+") == (2033, True)
    assert parse_year("Post 2030") == (2030, True)
    assert parse_year("Subject to Appraisal") == (None, False)
    assert parse_quarter("Q3 (TBC)") == 3
    assert parse_quarter("TBC") is None


def test_dates_resolve_to_quarter_edges():
    assert to_date(2026, 3, end=False) == date(2026, 7, 1)
    assert to_date(2026, 3, end=True) == date(2026, 9, 30)
    assert to_date(2026, None, end=False) == date(2026, 1, 1)
    assert to_date(2026, None, end=True) == date(2026, 12, 31)
    assert to_date(None, 2, end=True) is None


@pytest.mark.parametrize(
    "raw,label",
    [
        ("4. Implementation", "Implementation"),
        ("5. Post Completion Review and Benefits Realisation", "Completed / review"),
        ("2. Pre- Tender - Project Design. Planning and Procurement Strategy", "Appraisal & design"),
        ("3. Post – Tender - Final Business Case", "Tender / final business case"),
        ("AG 3", "Tender / final business case"),
        ("AG1", "Appraisal & design"),
        ("2. Preliminary Business Case", "Appraisal & design"),
        ("On Site", "Implementation"),
        (None, "Not stated"),
    ],
)
def test_stage(raw, label):
    assert classify_stage(raw) == label


def test_location():
    assert clean_location("Dublin ") == ("Dublin", "county")
    assert clean_location("National") == (None, "national")
    assert clean_location("Multi-County") == (None, "multi_county")
    assert clean_location("Midlands") == (None, "other")


def test_department_inference_only_where_safe():
    assert clean_department("Carlow County Council", "Transport") == ("Department of Transport", True)
    assert clean_department("Department of Health", "Health") == ("Department of Health", False)
    assert clean_department("Office of Public Works", "Other Sectors") == ("Office of Public Works", False)
    assert clean_department(
        "Department of Culture, Communications and Sport (Sport Ireland as Sponsoring Agency)", "x"
    ) == ("Department of Culture, Communications and Sport", False)


def test_chain_link_rebases_old_series():
    months = pd.date_range("2020-01-01", periods=30, freq="MS")
    new_full = pd.Series([100 + i for i in range(30)], index=months, dtype=float)
    old = new_full * 0.8  # same shape, different base
    new = new_full.iloc[12:]
    series, diag = chain_link(old, new)
    assert diag["max_overlap_error_pct"] < 1e-9
    assert series.index.is_unique and series.index.is_monotonic_increasing
    assert series.iloc[0] == pytest.approx(100.0)  # old month 0 restated on new base
    assert len(series) == 30


def test_chain_link_refuses_thin_overlap():
    months = pd.date_range("2020-01-01", periods=6, freq="MS")
    s = pd.Series(range(6), index=months, dtype=float)
    with pytest.raises(ValueError):
        chain_link(s, s)
