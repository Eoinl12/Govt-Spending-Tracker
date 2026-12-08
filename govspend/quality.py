"""Data-quality report: one row per (tracker version, check), so gaps in the source
are visible next to the numbers that depend on them."""
from __future__ import annotations

import pandas as pd


def build_quality_report(projects: pd.DataFrame, matches: pd.DataFrame) -> pd.DataFrame:
    checks = {
        "No disclosed cost (commercially sensitive / subject to appraisal / blank)":
            projects["cost_status"].isin(["commercially_sensitive", "subject_to_appraisal", "missing"]),
        "Cost cell could not be parsed (source error)": projects["cost_status"] == "unparsed",
        "Open-ended top cost band (counted at lower bound)": projects["cost_status"] == "open_ended",
        "No start date": projects["start_date"].isna(),
        "No completion date": projects["completion_date"].isna(),
        "Date given only approximately (e.g. '2033+', 'Post 2030')": projects["dates_approximate"],
        "Completion before start (source inconsistency)": projects["dates_inconsistent"],
        "No county (national / multi-county / blank)": projects["county"].isna(),
        "Department inferred from sheet": projects["department_inferred"],
        "Stage not stated or unclassifiable": projects["stage"].isin(["Not stated", "Unclassified"]),
        "Kind (project vs programme) guessed from name": projects["kind_source"] == "name_heuristic",
        "Possible duplicate (same name within this version)": projects.duplicated(["dataset_id", "name_key"], keep=False),
    }
    rows = []
    for (version, dataset_id), g in projects.groupby(["tracker_version", "dataset_id"]):
        for label, mask in checks.items():
            n = int(mask.loc[g.index].sum())
            rows.append({"tracker_version": version, "dataset_id": dataset_id, "check": label, "rows": n, "share_pct": 100 * n / len(g)})
    if len(matches):
        latest = projects[projects["is_latest_version"]]
        for method, n in matches["match_method"].value_counts().items():
            rows.append({"tracker_version": latest["tracker_version"].iloc[0], "dataset_id": latest["dataset_id"].iloc[0],
                         "check": f"Matched to 2025 tracker ({method})", "rows": int(n), "share_pct": 100 * n / len(latest)})
        n = len(latest) - int(matches["usable"].sum())
        rows.append({"tracker_version": latest["tracker_version"].iloc[0], "dataset_id": latest["dataset_id"].iloc[0],
                     "check": "No usable match in the 2025 tracker", "rows": n, "share_pct": 100 * n / len(latest)})
    return pd.DataFrame(rows)
