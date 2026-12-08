"""DuckDB storage. Tables are rebuilt from the raw files on each build, so the
database is always reproducible from data/raw + MANIFEST.json."""
from __future__ import annotations

import duckdb
import pandas as pd

from .config import DB_PATH
from .geo import COUNTY_CENTROIDS


def connect(read_only: bool = False) -> duckdb.DuckDBPyConnection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(DB_PATH), read_only=read_only)


def replace_table(con: duckdb.DuckDBPyConnection, name: str, df: pd.DataFrame) -> None:
    con.register("_df", df)
    con.execute(f"CREATE OR REPLACE TABLE {name} AS SELECT * FROM _df")
    con.unregister("_df")


def write_phase1(
    projects: pd.DataFrame,
    price_index: pd.DataFrame,
    datasets: list[dict],
    matches: pd.DataFrame,
    version_comparison: pd.DataFrame,
    quality: pd.DataFrame,
) -> None:
    counties = pd.DataFrame(
        [{"county": c, "lat": lat, "lon": lon} for c, (lat, lon) in COUNTY_CENTROIDS.items()]
    )
    con = connect()
    try:
        replace_table(con, "projects", projects)
        replace_table(con, "price_index", price_index)
        replace_table(con, "county_centroids", counties)
        replace_table(con, "datasets", pd.DataFrame(datasets))
        replace_table(con, "project_matches", matches)
        replace_table(con, "version_comparison", version_comparison)
        replace_table(con, "data_quality", quality)
    finally:
        con.close()
