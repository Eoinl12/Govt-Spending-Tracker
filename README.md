# Ireland Government Spending Tracker

[![tests](https://github.com/Eoinl12/Govt-Spending-Tracker/actions/workflows/tests.yml/badge.svg)](https://github.com/Eoinl12/Govt-Spending-Tracker/actions/workflows/tests.yml) [![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://eoinl12-govt-spending-tracker-dashboardapp-3uymyp.streamlit.app/)

**[▶ Try the live demo](https://eoinl12-govt-spending-tracker-dashboardapp-3uymyp.streamlit.app/)**

A data pipeline and dashboard that tracks Ireland's public investment projects, puts their costs in today's money, and flags projects whose cost grew faster than inflation between two versions of the government's own tracker.

**Python · DuckDB · pandas · Streamlit · Plotly · RapidFuzz · pytest**

> **Status: work in progress.** Phase 1 (data pipeline, inflation adjustment, cross-version matching, dashboard) works end to end. Phase 2 (more risk indicators) is next. See [Roadmap](#roadmap).

![Dashboard overview](docs/screenshots/overview.png)

## What it does
- **Pulls the official data** straight from gov.ie (the NDP Construction Pipeline and the older Capital Tracker) and the CSO's PxStat API (construction materials, construction labour costs and CPI).
- **Cleans messy government spreadsheets** into one projects table: cost bands like "€300–€500m" or "€1 billion+" become min / mid / max values, and departments, sectors, stages and counties are normalised.
- **Adjusts for inflation** with three separate deflators (materials, labour, CPI), chain-linked across CSO base-year changes.
- **Matches the same project across tracker versions,** even when it's renamed, using exact matches, fuzzy matching with department, county and phase checks, and a small file of manually verified renames.
- **Flags cost growth that beats inflation,** but only when it's certain: bands give a range, so a project is flagged only if even the most favourable reading still beats inflation.
- **Dashboard** with filters by department, sector, stage and county, totals, a county map, a searchable project table with CSV export, and the cost-change view.

![Cost changes between tracker versions](docs/screenshots/cost-changes.png)

On the October 2026 data: **343** projects and programmes in the 2026 pipeline (about **€48.7bn** estimated), with **52** cross-version matches between the 2025 and 2026 trackers.

## Built to be trustworthy
- **Provenance on everything.** Every raw download is kept and logged in a manifest with its source URL, retrieval time, size and SHA-256. Every project row points back to its source file, sheet and row.
- **Honest about gaps.** Undisclosed costs stay null, never zero. Open-ended top bands are counted at their lower bound and labelled as such. A `data_quality` table counts the gaps and oddities in each tracker version.
- **Weak matches are never used.** Similar-name pairs that don't pass the checks are kept as `candidate`s for review, not counted.
- **Risk indicators, not accusations.** Flags show where costs grew; they're never presented as findings of waste or wrongdoing.
- **Tested:** 40 pytest tests cover band parsing, cleaning, matching and cost comparison.

## Live demo
**[eoinl12-govt-spending-tracker-dashboardapp-3uymyp.streamlit.app](https://eoinl12-govt-spending-tracker-dashboardapp-3uymyp.streamlit.app/)** (it may take ~30 seconds to wake up if nobody has opened it recently).

The demo runs on a snapshot of the public data from 26 Oct 2026 (`data/demo/`), so it works without downloading anything. To deploy your own, use [Streamlit Community Cloud](https://share.streamlit.io): main file `dashboard/app.py`.

## Run it
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/build_phase1.py             # download + clean + load data/govspend.duckdb
.venv/bin/streamlit run dashboard/app.py
.venv/bin/python -m pytest tests
```
`scripts/build_phase1.py --no-fetch` rebuilds from the raw files you already have. Without a local build, the dashboard falls back to the demo snapshot.

## Data sources
| dataset_id | Source |
|---|---|
| `ndp_construction_pipeline_2026` | gov.ie: NDP Construction Pipeline |
| `capital_tracker_2025` | gov.ie: Capital Tracker, end-2024 snapshot (kept for version comparison) |
| `cso_wpm28`, `cso_wpm39` | CSO PxStat: Wholesale Price Index for building and construction materials |
| `cso_ehq03` | CSO PxStat: average hourly labour costs, construction |
| `cso_cpm20` | CSO PxStat: Consumer Price Index, all items |

All public sector information. Raw files land in `data/raw/<dataset_id>/<date>_<file>`, and older downloads are never overwritten, so tracker versions can be compared over time.

## Method notes
- Costs are published as **bands**, so every total is an estimate (midpoint by default; min and max are available in the dashboard).
- Neither tracker states a price base, so costs are assumed to be priced at each tracker's snapshot month. Deflators are applied one at a time, never blended.
- The trackers have no coordinates, so the map places projects at approximate county centres.

## Layout
```
govspend/      pipeline: download + provenance, tracker cleaning, CSO indices, inflation, matching, quality checks, DuckDB
dashboard/     Streamlit app
scripts/       build_phase1.py (end-to-end build)
tests/         pytest suite
data/reference manual_matches.csv (verified renames, with the basis for each)
```

## Roadmap
- [x] Download and provenance layer (manifest, hashes, dated raw files)
- [x] Clean both tracker versions into one projects table
- [x] Three inflation deflators, chain-linked across CSO base changes
- [x] Cross-version project matching (exact, fuzzy with guards, manual confirms)
- [x] Cost growth vs inflation, flagged only when certain
- [x] Streamlit dashboard + data-quality report
- [ ] Risk indicators: repeated slippage, projects that vanish between versions, stage regressions
- [ ] Hosted demo
- [ ] Scheduled refresh when gov.ie publishes a new tracker version

All flags are labelled **risk indicators, not findings of wrongdoing.**

---
Built by **Eoin Lawless**. MIT licensed.
