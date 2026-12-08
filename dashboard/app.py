"""Irish public investment tracker - Phase 1 dashboard.

    streamlit run dashboard/app.py
"""
import sys
from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from govspend.config import DB_PATH, LATEST_TRACKER, TRACKER_VERSIONS  # noqa: E402
from govspend.cso import SERIES_LABELS  # noqa: E402

BLUE = "#2a78d6"  # categorical slot 1 of the reference palette: single-series charts
BLUE_RAMP = ["#d6e6f8", "#8fb9ec", "#2a78d6", "#154a8a"]

st.set_page_config(page_title="Irish public investment tracker", page_icon="📊", layout="wide")


DEMO_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "demo" / "govspend.duckdb"
USING_DEMO = not Path(DB_PATH).exists() and DEMO_DB_PATH.exists()


@st.cache_data(show_spinner=False)
def load():
    db_path = DEMO_DB_PATH if USING_DEMO else Path(DB_PATH)
    if not db_path.exists():
        st.error("Database not found. Run `python scripts/build_phase1.py` first.")
        st.stop()
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        return (
            con.execute("select * from projects").df(),
            con.execute("select * from county_centroids").df(),
            con.execute("select * from datasets order by dataset_id, retrieved_at").df(),
            con.execute("select * from price_index order by month").df(),
            con.execute("select * from project_matches").df(),
            con.execute("select * from version_comparison").df(),
            con.execute("select * from data_quality").df(),
        )
    finally:
        con.close()


projects, centroids, datasets, price_index, matches, comparison, quality = load()
latest_by_series = price_index.groupby("series")["month"].max()
version_labels = {v["label"]: k for k, v in TRACKER_VERSIONS.items()}

# ------------------------------------------------------------------ sidebar
st.sidebar.header("Filters")
version = st.sidebar.selectbox(
    "Tracker version",
    list(version_labels),
    index=list(version_labels.values()).index(LATEST_TRACKER),
    help="The 2026 Pipeline replaced the Capital Tracker; the 2025 version is kept for comparison.",
)
df = projects[projects["dataset_id"] == version_labels[version]]


def multi(label, col):
    options = sorted(df[col].dropna().unique())
    return st.sidebar.multiselect(label, options)


sel_dept, sel_sector = multi("Department / body", "department"), multi("Sector", "sector")
sel_stage, sel_county = multi("Stage", "stage"), multi("County", "county")
query = st.sidebar.text_input("Search name or description")
sel_kind = st.sidebar.multiselect(
    "Projects / programmes", ["project", "programme"], default=["project", "programme"],
    help="Programmes are umbrella funding lines (e.g. National Retrofit Plan). The 2025 tracker labels them; "
    "for the 2026 Pipeline this is guessed from the name.",
)
only_costed = st.sidebar.checkbox("Only projects with a disclosed cost", value=False)

st.sidebar.header("Cost measure")
basis = st.sidebar.radio(
    "Band value",
    ["Midpoint of band", "Lower bound of band"],
    help="The tracker publishes cost bands (e.g. €50m-€100m), not exact figures. "
    "Top-band projects ('€1 billion+') count at their lower bound under either choice.",
)
deflator_options = {"As published (no adjustment)": None, **{v: k for k, v in SERIES_LABELS.items()}}
deflator_label = st.sidebar.selectbox(
    "Restate costs in latest prices using",
    list(deflator_options),
    help="Each is a proxy for construction cost inflation, not a measure of it. Costs are assumed to be priced "
    "at the tracker's snapshot month, which the source does not state. Pick one; they are never blended.",
)
deflator = deflator_options[deflator_label]
base_col = "cost_mid_eur_m" if basis.startswith("Midpoint") else "cost_min_eur_m"
cost_col = "est_cost_eur_m"
change_col = f"price_change_since_start_pct_{deflator or 'materials'}"
projects = projects.assign(
    est_cost_eur_m=projects[base_col] * (projects[f"inflation_factor_{deflator}"] if deflator else 1.0)
)
df = projects[projects["dataset_id"] == version_labels[version]]

if sel_kind:
    df = df[df["kind"].isin(sel_kind)]
for col, sel in (("department", sel_dept), ("sector", sel_sector), ("stage", sel_stage), ("county", sel_county)):
    if sel:
        df = df[df[col].isin(sel)]
if query:
    hay = (df["name"].fillna("") + " " + df["description"].fillna("")).str.lower()
    df = df[hay.str.contains(query.lower(), regex=False)]
if only_costed:
    df = df[df[cost_col].notna()]

# ------------------------------------------------------------------ header
st.title("Irish public investment tracker")
if USING_DEMO:
    st.info(
        "Demo snapshot: public data downloaded on 26 Oct 2026. "
        "Run `python scripts/build_phase1.py` locally for the latest figures."
    )
st.caption(
    f"Source: gov.ie Investment Projects and Programmes Tracker / NDP Construction Pipeline · "
    f"{version}. Costs are published as **bands**, so every total below is an estimate."
)

total = df[cost_col].sum()
undisclosed = df["cost_status"].isin(["commercially_sensitive", "subject_to_appraisal", "missing", "unparsed"])
c1, c2, c3, c4 = st.columns(4)
c1.metric("Projects shown", f"{len(df):,}")
c2.metric("Estimated cost", f"€{total / 1000:,.1f}bn" if total >= 1000 else f"€{total:,.0f}m")
c3.metric("No disclosed cost", f"{undisclosed.sum():,}", f"{undisclosed.mean():.0%} of shown" if len(df) else None, delta_color="off", delta_arrow="off")
c4.metric("Open-ended top band", f"{(df['cost_status'] == 'open_ended').sum():,}", "counted at lower bound", delta_color="off", delta_arrow="off")

# ------------------------------------------------------------------ totals
def bar(group_col: str, title: str):
    agg = (
        df.groupby(group_col, dropna=False)
        .agg(total=(cost_col, "sum"), projects=("project_id", "count"))
        .reset_index()
        .sort_values("total")
    )
    agg[group_col] = agg[group_col].fillna("(none)")
    # Axis labels are shortened; the full name stays in the hover.
    agg["label"] = agg[group_col].str.replace(r"^Department of (the )?", "", regex=True).str.slice(0, 34)
    agg.loc[agg[group_col].str.len().sub(len("Department of ")).gt(34) & agg[group_col].str.startswith("Department of"), "label"] += "…"
    fig = px.bar(
        agg, x="total", y="label", orientation="h", custom_data=["projects", group_col],
        labels={"total": "€ million (estimate)", "label": ""},
    )
    fig.update_traces(
        marker_color=BLUE,
        hovertemplate="<b>%{customdata[1]}</b><br>€%{x:,.0f}m · %{customdata[0]} projects<extra></extra>",
    )
    fig.update_layout(
        title=title, height=max(260, 34 * len(agg) + 90), margin=dict(l=0, r=10, t=50, b=10),
        bargap=0.35, xaxis=dict(showgrid=True, gridcolor="rgba(128,128,128,.2)"),
        yaxis=dict(tickfont=dict(size=11)),
    )
    return fig


left, right = st.columns(2)
with left:
    st.plotly_chart(bar("department", "Total by department / delivery body"), width="stretch")
with right:
    st.plotly_chart(bar("sector", "Total by sector"), width="stretch")
st.caption(
    "Departments are taken from the source; where a council or agency delivers a project on the "
    "Transport, Justice or Uisce Éireann sheet, its parent department is inferred from the sheet "
    "(flag: `department_inferred`)."
)

# ------------------------------------------------------------------ map
st.subheader("By county")
county_df = df[df["location_type"] == "county"].groupby("county").agg(
    total=(cost_col, "sum"), projects=("project_id", "count")
).reset_index().merge(centroids, on="county")
unmapped = df[df["location_type"] != "county"]
if len(county_df):
    fig = px.scatter_map(
        county_df, lat="lat", lon="lon", size="total", color="total", color_continuous_scale=BLUE_RAMP,
        size_max=45, zoom=5.3, center=dict(lat=53.4, lon=-7.9), hover_name="county",
        hover_data={"total": ":,.0f", "projects": True, "lat": False, "lon": False},
        labels={"total": "€m (estimate)"}, map_style="open-street-map",
    )
    fig.update_layout(height=520, margin=dict(l=0, r=0, t=0, b=0))
    st.plotly_chart(fig, width="stretch")
st.caption(
    "The tracker has no project coordinates, only a county, so bubbles sit at approximate county "
    f"centres. Not mapped: {len(unmapped)} national / multi-county / unlocated projects "
    f"(€{unmapped[cost_col].sum():,.0f}m)."
)

# ------------------------------------------------------------------ table
st.subheader("Projects")
table = df.assign(
    cost_range=df["cost_range_raw"].fillna("-"),
    source=df["source_url"],
)[
    ["name", "department", "sector", "county", "cost_range", cost_col, "stage", "start_date",
     "completion_date", change_col, "dates_approximate", "source", "source_sheet", "source_row"]
].sort_values(cost_col, ascending=False, na_position="last")
st.dataframe(
    table,
    width="stretch",
    hide_index=True,
    height=520,
    column_config={
        "name": st.column_config.TextColumn("Project", width="large"),
        "department": "Department / body",
        "cost_range": "Published cost range",
        cost_col: st.column_config.NumberColumn("Est. cost (€m)", format="%,.0f"),
        "start_date": st.column_config.DateColumn("Start", format="MMM YYYY"),
        "completion_date": st.column_config.DateColumn("Completion", format="MMM YYYY"),
        change_col: st.column_config.NumberColumn(
            "Price change since start", format="%.1f%%",
            help="Movement of the selected CSO series from the project's start month to its latest month. "
            "Blank if the project has not started.",
        ),
        "dates_approximate": st.column_config.CheckboxColumn("Dates approx."),
        "source": st.column_config.LinkColumn("Source file", display_text="download"),
        "source_sheet": "Sheet",
        "source_row": "Row",
    },
)
st.download_button("Download filtered table (CSV)", table.to_csv(index=False).encode(), "projects_filtered.csv", "text/csv")

# ------------------------------------------------------------------ version comparison
st.subheader("Cost changes between tracker versions")
st.info("**Risk indicators, not findings of wrongdoing.** Cost bands are wide, so growth between versions is shown "
        "as a range. A project is marked only when growth beats inflation even in the most favourable reading.")
infl_series = deflator or "materials"
usable = comparison.copy()
n_matched, n_comp = len(usable), int(usable["comparable"].sum())
flag_col = f"growth_certain_{infl_series}"
n_flag = int(usable[flag_col].sum())
infl = usable[f"inflation_between_snapshots_pct_{infl_series}"].iloc[0] if len(usable) else float("nan")
k1, k2, k3 = st.columns(3)
k1.metric("Matched across versions", f"{n_matched}", f"of {int(projects['is_latest_version'].sum())} in the 2026 Pipeline", delta_color="off", delta_arrow="off")
k2.metric("Comparable (both costs banded)", f"{n_comp}", "others are open-ended or undisclosed", delta_color="off", delta_arrow="off")
k3.metric("Growth beats inflation, best case", f"{n_flag}", f"inflation Dec 2024 to Jun 2026: {infl:.1f}%", delta_color="off", delta_arrow="off")
cmp_table = usable.assign(
    best_case_change=usable["change_min_pct"], worst_case_change=usable["change_max_pct"],
    inflation=usable[f"inflation_between_snapshots_pct_{infl_series}"], beats_inflation=usable[flag_col],
)[["new_name", "new_department", "old_cost_range_raw", "new_cost_range_raw", "best_case_change", "worst_case_change",
   "inflation", "beats_inflation", "comparable", "match_method", "match_score", "old_source_url", "new_source_url"]]
st.dataframe(
    cmp_table.sort_values(["comparable", "worst_case_change"], ascending=False), hide_index=True, width="stretch",
    column_config={
        "new_name": "Project (2026 name)", "new_department": "Department / body",
        "old_cost_range_raw": "2025 band", "new_cost_range_raw": "2026 band",
        "best_case_change": st.column_config.NumberColumn("Change, best case", format="%.0f%%", help="New band minimum vs old band maximum"),
        "worst_case_change": st.column_config.NumberColumn("Change, worst case", format="%.0f%%", help="New band maximum vs old band minimum"),
        "inflation": st.column_config.NumberColumn("Inflation between snapshots", format="%.1f%%"),
        "beats_inflation": st.column_config.CheckboxColumn("Beats inflation, even best case"),
        "match_score": st.column_config.NumberColumn("Match score", format="%.0f"),
        "old_source_url": st.column_config.LinkColumn("2025 file", display_text="download"),
        "new_source_url": st.column_config.LinkColumn("2026 file", display_text="download"),
    },
)
cands = matches[~matches["usable"]]
with st.expander(f"{len(cands)} possible matches held back for review (not used above)"):
    st.caption("Plausible but unverified: names are similar but the department, scope or phase differs. Confirm or reject "
               "by adding a row to data/reference/manual_matches.csv.")
    st.dataframe(cands[["new_name", "old_name", "match_score", "same_department", "same_county"]], hide_index=True, width="stretch")

# ------------------------------------------------------------------ data quality
with st.expander("Data quality report"):
    st.caption("Gaps and oddities in the source files, counted per tracker version. Anything built on these fields inherits them.")
    st.dataframe(
        quality.pivot_table(index="check", columns="tracker_version", values="rows", aggfunc="sum").fillna(0).astype(int),
        width="stretch",
    )

# ------------------------------------------------------------------ provenance
with st.expander("Data sources and method"):
    st.dataframe(
        datasets[["dataset_id", "title", "source_url", "retrieved_at", "data_as_of", "sha256"]],
        hide_index=True, width="stretch",
        column_config={"source_url": st.column_config.LinkColumn("Source URL")},
    )
    coverage = latest_by_series.dt.strftime("%b %Y").to_dict()
    st.markdown(
        f"""
- **Cost bands, not amounts.** Midpoint = (low+high)/2. "€1 billion+" has no upper bound, so it
  counts at €1bn. "Commercially sensitive" and "Subject to appraisal" projects have no cost and
  are left blank, never zero, so totals understate the true programme.
- **Inflation adjustment.** Three CSO series, chosen one at a time and never blended: construction
  materials prices (WPM28 chain-linked to WPM39; latest {coverage["materials"]}), construction labour
  costs (EHQ03, quarterly; latest {coverage["labour"]}) and consumer prices (CPM20; latest {coverage["cpi"]}).
  None is a tender price index. Costs are assumed to be priced at each tracker's snapshot month
  (Pipeline: Jun 2026; Capital Tracker: Dec 2024), because neither file states a price base.
- **Cross-version matching.** Projects are matched by name, department/body, county and phase.
  Only exact, high-confidence and manually confirmed matches are used; the rest are held for review.
- **Dates.** Year-only starts resolve to 1 Jan and year-only completions to 31 Dec. Values such as
  "2033+" or "Post 2030" are flagged approximate.
- **Mixed taxonomies.** The two tracker versions classify sectors and stages differently; stages are
  grouped into a common set by keyword, with the raw text kept in the database.
"""
    )
