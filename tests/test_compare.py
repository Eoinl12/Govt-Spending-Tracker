import numpy as np
import pandas as pd
import pytest

from govspend import compare
from govspend.config import LATEST_TRACKER
from govspend.cso import read_labour
from govspend.tracker import infer_kind, name_key


def _row(dataset_id, pid, name, dept="Department of Transport", county="Cork", body=None, **kw):
    base = dict(
        dataset_id=dataset_id, project_id=pid, name=name, name_key=name_key(name), department=dept,
        county=county, delivery_body=body or dept, cost_status="band", cost_range_raw="€20m-€50m",
        cost_min_eur_m=20.0, cost_max_eur_m=50.0, cost_mid_eur_m=35.0, source_url="u", source_sheet="s", source_row=1,
    )
    return {**base, **kw}


def _match(old_rows, new_rows):
    df = pd.DataFrame([*old_rows, *new_rows])
    return compare.match_versions(df)


def test_exact_and_phase_mismatch():
    old = [_row(compare.OLD_VERSION, "o1", "Tralee Northern Relief Road")]
    new = [_row(LATEST_TRACKER, "n1", "Tralee Northern Relief Road, Phase B")]
    m = _match(old, new)
    assert m["match_method"].tolist() == ["candidate"]  # a phase is not the whole road
    assert not m["usable"].any()


def test_renamed_department_still_matches():
    old = [_row(compare.OLD_VERSION, "o1", "National Museum of Ireland (Natural History)",
                dept="Department of Tourism, Culture, Arts, Gaeltacht, Sport and Media", county="Dublin")]
    new = [_row(LATEST_TRACKER, "n1", "National Museum of Ireland (Natural History Museum)",
                dept="Department of Culture, Communications and Sport", county="Dublin")]
    assert _match(old, new)["match_method"].tolist() == ["fuzzy_high"]


def test_different_department_never_high_confidence():
    old = [_row(compare.OLD_VERSION, "o1", "Sports Capital Programme", dept="Department of Culture, Communications and Sport", county=None)]
    new = [_row(LATEST_TRACKER, "n1", "Capital Works Programme", dept="Office of Public Works", county=None)]
    m = _match(old, new)
    assert not m["usable"].any() if len(m) else True


def test_different_county_blocks_match():
    old = [_row(compare.OLD_VERSION, "o1", "Water Treatment Plant Upgrade", county="Cork")]
    new = [_row(LATEST_TRACKER, "n1", "Water Treatment Plant Upgrades", county="Mayo")]
    assert _match(old, new).empty  # similar name, different county: not even a candidate


def test_one_to_one_assignment():
    old = [_row(compare.OLD_VERSION, "o1", "Galway City Ring Road", county="Galway")]
    new = [_row(LATEST_TRACKER, "n1", "N6 Galway City Ring Road", county="Galway"),
           _row(LATEST_TRACKER, "n2", "Galway City Ring Road Phase 2", county="Galway")]
    m = _match(old, new)
    assert m["old_project_id"].is_unique and m["new_project_id"].is_unique


def _pi():
    months = pd.date_range("2024-01-01", "2026-12-01", freq="MS")
    rows = []
    for s in ("materials", "labour", "cpi"):
        rows += [{"series": s, "month": m, "index_2021_100": 100 * (1.002 ** i)} for i, m in enumerate(months)]
    return pd.DataFrame(rows)


def test_growth_certain_uses_best_case_interval():
    old = _row(compare.OLD_VERSION, "o1", "A", cost_range_raw="€20m-€50m", cost_min_eur_m=20, cost_max_eur_m=50, cost_mid_eur_m=35)
    new_big = _row(LATEST_TRACKER, "n1", "A", cost_range_raw="€100m-€200m", cost_min_eur_m=100, cost_max_eur_m=200, cost_mid_eur_m=150)
    new_same = _row(LATEST_TRACKER, "n2", "B", cost_range_raw="€20m-€50m")
    old2 = _row(compare.OLD_VERSION, "o2", "B")
    projects = pd.DataFrame([old, old2, new_big, new_same])
    matches = pd.DataFrame([
        dict(new_project_id="n1", old_project_id="o1", new_name="A", old_name="A", match_score=100.0, match_method="exact_name", usable=True, same_department=True, same_county=True, manual_basis=None),
        dict(new_project_id="n2", old_project_id="o2", new_name="B", old_name="B", match_score=100.0, match_method="exact_name", usable=True, same_department=True, same_county=True, manual_basis=None),
    ])
    out = compare.compare_costs(projects, matches, _pi()).set_index("new_project_id")
    assert out.loc["n1", "growth_certain_materials"]       # 100/50 - 1 = +100% even at best
    assert not out.loc["n2", "growth_certain_materials"]   # same band: best case is -60%
    assert out.loc["n2", "change_min_pct"] == pytest.approx(-60.0)


def test_open_ended_and_undisclosed_are_not_comparable():
    old = _row(compare.OLD_VERSION, "o1", "A", cost_status="open_ended", cost_max_eur_m=np.nan)
    new = _row(LATEST_TRACKER, "n1", "A", cost_status="commercially_sensitive", cost_min_eur_m=np.nan, cost_max_eur_m=np.nan, cost_mid_eur_m=np.nan)
    matches = pd.DataFrame([dict(new_project_id="n1", old_project_id="o1", new_name="A", old_name="A", match_score=100.0,
                                 match_method="exact_name", usable=True, same_department=True, same_county=True, manual_basis=None)])
    out = compare.compare_costs(pd.DataFrame([old, new]), matches, _pi())
    assert not out["comparable"].iloc[0] and not out["growth_certain_materials"].iloc[0]


def test_labour_quarter_expands_to_months(tmp_path):
    csv = tmp_path / "e.csv"
    pd.DataFrame({
        "STATISTIC": ["x"] * 2, "Statistic Label": ["Average Hourly Total Labour Costs"] * 2,
        "TLIST(Q1)": ["20261", "20262"], "Quarter": ["2026Q1", "2026Q2"],
        "C1": ["-", "-"], "Economic Sector NACE Rev 2": ["Construction (F)"] * 2,
        "C2": ["-", "-"], "Type of Employee": ["All employees"] * 2, "UNIT": ["Euro"] * 2, "VALUE": [30.0, 31.5],
    }).to_csv(csv, index=False)
    s = read_labour(csv)
    assert len(s) == 6
    assert s[pd.Timestamp("2026-03-01")] == 30.0 and s[pd.Timestamp("2026-04-01")] == 31.5


def test_kind_heuristic():
    assert infer_kind("National Retrofit Plan") == "programme"
    assert infer_kind("Sports Capital Programme") == "programme"
    assert infer_kind("N6 Galway City Ring Road") == "project"
