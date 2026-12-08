"""CSO price and cost series used to deflate project costs.

Three deflators are kept separate (and never blended, since any weighting would be
my invention): the user picks one.

  materials  Wholesale Price Index for Building and Construction Materials
             WPM28 (base 2015) chain-linked to WPM39 (base 2021), monthly.
  labour     Average Hourly Total Labour Costs, Construction (NACE F), all
             employees. EHQ03, quarterly; each quarter's value is applied to its
             three months.
  cpi        Consumer Price Index, all items. CPM20, monthly.

All are normalised to mean(2021) = 100 so they plot on one scale. None is a tender
price index, so each is a proxy for construction cost inflation, not a measure of it.
"""
from __future__ import annotations

import pandas as pd

from . import provenance
from .config import CSO_API, CSO_PXSTAT_PAGE

TABLES = {
    "cso_wpm28": ("WPM28", "Wholesale Price Index (Excl VAT) for Building and Construction Materials (Base 2015=100)", "Series: all materials aggregate."),
    "cso_wpm39": ("WPM39", "Wholesale Price Index (Excl VAT) for Building and Construction Materials (Base 2021=100)", "Series: all materials aggregate."),
    "cso_ehq03": ("EHQ03", "Average Earnings, Hours Worked, Employment and Labour Costs", "Series: Average Hourly Total Labour Costs, Construction (F), all employees."),
    "cso_cpm20": ("CPM20", "Consumer Price Index (Base Month December 2023 = 100)", "Series: All Items, base Dec 2023."),
}

SERIES_LABELS = {
    "materials": "Construction materials prices (CSO WPM)",
    "labour": "Construction labour costs (CSO EHQ03)",
    "cpi": "Consumer prices (CSO CPM20)",
}


def fetch_all() -> None:
    for dataset_id, (table, title, note) in TABLES.items():
        provenance.fetch(
            dataset_id,
            CSO_API.format(table=table),
            title=f"CSO {table} - {title}",
            publisher="Central Statistics Office (CSO)",
            landing_page=CSO_PXSTAT_PAGE.format(table=table),
            filename=f"{table}.csv",
            licence="CC BY 4.0",
            notes=f"PxStat REST API, CSV. {note}",
        )


def _col(df: pd.DataFrame, prefix: str) -> str:
    return next(c for c in df.columns if c.lower().startswith(prefix.lower()))


def read_materials(path) -> pd.Series:
    df = pd.read_csv(path)
    mat = _col(df, "type of material")
    df = df[df["UNIT"].str.startswith("Base") & (df[mat] == "Materials")]
    df = df.assign(month=pd.to_datetime(df[_col(df, "TLIST")].astype(str), format="%Y%m"))
    return _unique_series(df, "month", path)


def read_cpi(path) -> pd.Series:
    df = pd.read_csv(path)
    group = _col(df, "commodity group")
    df = df[df["UNIT"].str.contains("December 2023") & (df[group].str.lower() == "all items")]
    df = df[df["VALUE"].notna()]
    df = df.assign(month=pd.to_datetime(df[_col(df, "TLIST")].astype(str), format="%Y%m"))
    return _unique_series(df, "month", path)


def read_labour(path) -> pd.Series:
    """Quarterly -> monthly: each month takes its quarter's value."""
    df = pd.read_csv(path)
    sector = _col(df, "economic sector")
    emp = _col(df, "type of employee")
    df = df[
        (df["Statistic Label"] == "Average Hourly Total Labour Costs")
        & df[sector].str.startswith("Construction")
        & (df[emp] == "All employees")
        & df["VALUE"].notna()
    ]
    q = df[_col(df, "TLIST")].astype(str)  # e.g. 20262
    df = df.assign(qstart=pd.to_datetime(q.str[:4] + "-" + ((q.str[4].astype(int) - 1) * 3 + 1).astype(str).str.zfill(2) + "-01"))
    quarterly = _unique_series(df, "qstart", path)
    rows = {m: v for qs, v in quarterly.items() for m in pd.date_range(qs, periods=3, freq="MS")}
    return pd.Series(rows).sort_index()


def _unique_series(df: pd.DataFrame, key: str, path) -> pd.Series:
    if df[key].duplicated().any():
        raise ValueError(f"{path}: more than one series left for the same period")
    return df.set_index(key)["VALUE"].astype(float).sort_index()


def chain_link(old: pd.Series, new: pd.Series) -> tuple[pd.Series, dict]:
    """Rebase `old` onto `new`'s base using the mean ratio over the overlap, then
    splice. Returns the continuous series and diagnostics for the overlap fit."""
    overlap = old.index.intersection(new.index)
    if len(overlap) < 12:
        raise ValueError(f"Only {len(overlap)} overlapping months; cannot chain-link safely")
    ratio = new.loc[overlap] / old.loc[overlap]
    factor = float(ratio.mean())
    rebased = old * factor
    resid = (rebased.loc[overlap] / new.loc[overlap] - 1).abs()
    spliced = pd.concat([rebased[rebased.index < new.index.min()], new]).sort_index()
    return spliced, {
        "overlap_months": len(overlap),
        "overlap_from": overlap.min().date().isoformat(),
        "overlap_to": overlap.max().date().isoformat(),
        "rebase_factor": factor,
        "max_overlap_error_pct": float(resid.max() * 100),
    }


def _normalise(s: pd.Series) -> pd.Series:
    base = s[s.index.year == 2021].mean()
    if pd.isna(base):
        raise ValueError("Series has no 2021 data to normalise on")
    return s / base * 100


def build_price_index() -> tuple[pd.DataFrame, dict]:
    old = read_materials(provenance.latest_path("cso_wpm28"))
    new = read_materials(provenance.latest_path("cso_wpm39"))
    materials, diag = chain_link(old, new)
    series = {
        "materials": (materials, ["WPM28 (rebased)" if m < new.index.min() else "WPM39" for m in materials.index]),
        "labour": (read_labour(provenance.latest_path("cso_ehq03")), None),
        "cpi": (read_cpi(provenance.latest_path("cso_cpm20")), None),
    }
    source = {"labour": "EHQ03", "cpi": "CPM20"}
    frames = []
    for name, (s, src) in series.items():
        s = s[s.index >= "2015-01-01"]
        frames.append(
            pd.DataFrame(
                {
                    "series": name,
                    "month": s.index,
                    "index_2021_100": _normalise(s).values,
                    "source_table": src[-len(s):] if src else source[name],
                }
            )
        )
    out = pd.concat(frames, ignore_index=True)
    diag["coverage"] = {n: (g["month"].min().strftime("%Y-%m"), g["month"].max().strftime("%Y-%m")) for n, g in out.groupby("series")}
    return out, diag
