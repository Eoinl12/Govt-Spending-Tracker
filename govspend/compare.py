"""Match projects across tracker versions and compare their costs.

The 2026 Pipeline has no project IDs, so rows are matched to the 2025 Capital Tracker
by name (rapidfuzz), constrained by department/body, county and phase labels. Each
match records its score and method. Precision beats recall here: a wrong match would
produce a wrong cost comparison, so only exact / high-confidence / manually confirmed
matches feed comparisons and weaker ones are kept as `candidate` for review.

Costs are bands, so the growth between versions is an interval, not a number:
  change_min_pct  new band's lower bound vs old band's upper bound (most favourable)
  change_max_pct  new band's upper bound vs old band's lower bound (least favourable)
`growth_certain_<s>` is True only if even change_min_pct exceeds the inflation
between the two snapshots on deflator s - the transparent test that a later risk
indicator can link to. Open-ended or undisclosed costs are never comparable.
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd
from rapidfuzz import fuzz, process

from .config import LATEST_TRACKER, ROOT, TRACKER_VERSIONS
from .inflation import SERIES, lookup, series_of

OLD_VERSION = "capital_tracker_2025"
HIGH, MEDIUM = 88, 75


# Machinery-of-government changes between the 2025 and 2026 versions: old name -> the
# department(s) that took over its functions. A match is department-consistent if the
# new department equals the old one or is a successor of it.
_CCS = "Department of Culture, Communications and Sport"
_RCDG = "Department of Rural and Community Development and the Gaeltacht"
DEPT_SUCCESSORS = {
    "Department of Tourism, Culture, Arts, Gaeltacht, Sport and Media": {_CCS, _RCDG},
    "Department of Environment, Climate and Communications": {"Department of Climate, Energy and Environment", _CCS},
    "Department of Children, Equality, Disability, Integration and Youth": {
        "Department of Children, Disability and Equality", "Department of Education"},
    "Department of Justice": {"Department of Justice, Home Affairs and Migration"},
    "Department of Public Expenditure and Reform": {
        "Department of Public Expenditure, Infrastructure, Public Service Reform and Digitalisation"},
}

MANUAL_MATCHES = ROOT / "data" / "reference" / "manual_matches.csv"
_PHASE = re.compile(r"phase\s*([a-z0-9]+)", re.I)


def _phases(name: str) -> frozenset:
    return frozenset(m.lower() for m in _PHASE.findall(name or ""))


def _candidate_scores(new: pd.DataFrame, old: pd.DataFrame) -> np.ndarray:
    base = process.cdist(new["name_key"], old["name_key"], scorer=fuzz.token_sort_ratio, workers=-1).astype(float)
    same_dept = new["department"].to_numpy()[:, None] == old["department"].to_numpy()[None, :]
    nc, oc = new["county"].to_numpy()[:, None], old["county"].to_numpy()[None, :]
    both = pd.notna(nc) & pd.notna(oc)
    same_county = both & (nc == oc)
    differ = both & (nc != oc)
    return np.clip(base + 3 * same_dept + 3 * same_county - 15 * differ, 0, 100)


def match_versions(projects: pd.DataFrame) -> pd.DataFrame:
    """Tiers: exact_name and fuzzy_high are `usable` in cost comparisons; `candidate`
    rows are plausible but unverified and are kept only for human review.
    manual_confirmed rows come from data/reference/manual_matches.csv."""
    new = projects[projects["dataset_id"] == LATEST_TRACKER].reset_index(drop=True)
    old = projects[projects["dataset_id"] == OLD_VERSION].reset_index(drop=True)
    score = _candidate_scores(new, old)
    exact = new["name_key"].to_numpy()[:, None] == old["name_key"].to_numpy()[None, :]

    def agrees(i, j):
        dept = new.at[i, "department"] == old.at[j, "department"] or new.at[i, "department"] in DEPT_SUCCESSORS.get(
            old.at[j, "department"], ()
        )
        body = pd.notna(new.at[i, "delivery_body"]) and new.at[i, "delivery_body"] == old.at[j, "delivery_body"]
        nc, oc = new.at[i, "county"], old.at[j, "county"]
        return (dept or body), (pd.isna(nc) or pd.isna(oc) or nc == oc)

    manual = pd.read_csv(MANUAL_MATCHES) if MANUAL_MATCHES.exists() else pd.DataFrame(columns=["new_name", "old_name", "decision", "basis"])
    forced = {}
    for r in manual[manual["decision"] == "confirm"].itertuples():
        ni, oj = new.index[new["name"] == r.new_name], old.index[old["name"] == r.old_name]
        if len(ni) == 1 and len(oj) == 1:
            forced[(ni[0], oj[0])] = r.basis
    rejected = {(r.new_name, r.old_name) for r in manual[manual["decision"] == "reject"].itertuples()}

    tiers = {}
    for i, j in zip(*np.where((score >= MEDIUM) | exact)):
        if (new.at[i, "name"], old.at[j, "name"]) in rejected:
            continue
        dept_ok, county_ok = agrees(i, j)
        phase_ok = _phases(new.at[i, "name"]) == _phases(old.at[j, "name"])
        if exact[i, j] and phase_ok:
            tiers[(i, j)] = (0, "exact_name")
        elif score[i, j] >= HIGH and dept_ok and county_ok and phase_ok:
            tiers[(i, j)] = (1, "fuzzy_high")
        elif county_ok:
            tiers[(i, j)] = (2, "candidate")
    for key in forced:
        tiers[key] = (-1, "manual_confirmed")

    used_new, used_old, out = set(), set(), []
    for (i, j), (rank, method) in sorted(tiers.items(), key=lambda kv: (kv[1][0], -score[kv[0]])):
        if i in used_new or j in used_old:
            continue
        used_new.add(i), used_old.add(j)
        dept_ok, county_ok = agrees(i, j)
        out.append(
            {
                "new_project_id": new.at[i, "project_id"],
                "old_project_id": old.at[j, "project_id"],
                "new_name": new.at[i, "name"],
                "old_name": old.at[j, "name"],
                "match_score": float(score[i, j]),
                "match_method": method,
                "usable": method != "candidate",
                "same_department": bool(dept_ok),
                "same_county": bool(county_ok and pd.notna(new.at[i, "county"]) and pd.notna(old.at[j, "county"])),
                "manual_basis": forced.get((i, j)),
            }
        )
    return pd.DataFrame(out)


def compare_costs(projects: pd.DataFrame, matches: pd.DataFrame, price_index: pd.DataFrame) -> pd.DataFrame:
    cols = ["project_id", "name", "department", "county", "cost_range_raw", "cost_status",
            "cost_min_eur_m", "cost_max_eur_m", "cost_mid_eur_m", "source_url", "source_sheet", "source_row"]
    p = projects[cols]
    df = (
        matches[matches["usable"]].drop(columns=["new_name", "old_name"])
        .merge(p.add_prefix("new_"), on="new_project_id")
        .merge(p.add_prefix("old_"), on="old_project_id")
    )

    priced = {"band", "exact"}
    df["comparable"] = df["new_cost_status"].isin(priced) & df["old_cost_status"].isin(priced)
    ok = df["comparable"]
    for c in ("min", "max", "mid"):
        df[f"_n{c}"] = df[f"new_cost_{c}_eur_m"].where(ok)
        df[f"_o{c}"] = df[f"old_cost_{c}_eur_m"].where(ok)
    df["change_mid_pct"] = (df["_nmid"] / df["_omid"] - 1) * 100
    with np.errstate(divide="ignore", invalid="ignore"):
        df["change_min_pct"] = (df["_nmin"] / df["_omax"] - 1) * 100
        df["change_max_pct"] = (df["_nmax"] / df["_omin"].replace(0, np.nan) - 1) * 100
    df["band_changed"] = ok & (df["new_cost_range_raw"].fillna("") != df["old_cost_range_raw"].fillna(""))
    df = df.drop(columns=[c for c in df.columns if c.startswith(("_n", "_o")) and c[2:] in ("min", "max", "mid")])

    old_m = pd.Timestamp(TRACKER_VERSIONS[OLD_VERSION]["snapshot_month"])
    new_m = pd.Timestamp(TRACKER_VERSIONS[LATEST_TRACKER]["snapshot_month"])
    df["snapshot_gap_months"] = (new_m.year - old_m.year) * 12 + new_m.month - old_m.month
    for s in SERIES:
        idx = series_of(price_index, s)
        infl = (idx.loc[new_m] / idx.loc[old_m] - 1) * 100
        df[f"inflation_between_snapshots_pct_{s}"] = infl
        df[f"growth_certain_{s}"] = df["comparable"] & (df["change_min_pct"] > infl)
        df[f"real_change_mid_pct_{s}"] = ((1 + df["change_mid_pct"] / 100) / (1 + infl / 100) - 1) * 100
    return df
