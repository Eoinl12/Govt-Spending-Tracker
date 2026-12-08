"""Paths and constants shared across the pipeline."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
DB_PATH = ROOT / "data" / "govspend.duckdb"
MANIFEST_PATH = RAW_DIR / "MANIFEST.json"

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 govspend-research/0.1"
)

GOV_IE_COLLECTION_URL = (
    "https://www.gov.ie/en/department-of-public-expenditure-infrastructure-"
    "public-service-reform-and-digitalisation/collections/"
    "myprojectireland-interactive-map-and-tracker/"
)

# Each tracker file -> (dataset_id, version label, price-base month).
# The price-base month is the month we ASSUME the stated costs are priced in.
# Neither file states a price base, so this is the snapshot date:
#   - Capital Tracker: sheet header says "snapshot in time as of end-2024".
#   - Construction Pipeline: legend is framed around "post Q2 2026".
TRACKER_VERSIONS = {
    "ndp_construction_pipeline_2026": {
        "label": "2026 NDP Construction Pipeline",
        "filename_hint": "Construction_Pipeline",
        "snapshot_month": "2026-06-01",
        "data_as_of": "Departmental returns; legend framed around Q2 2026. "
        "Collection page last updated 22 Oct 2026.",
    },
    "capital_tracker_2025": {
        "label": "2025 Capital Tracker (end-2024 snapshot)",
        "filename_hint": "Capital_Tracker",
        "snapshot_month": "2024-12-01",
        "data_as_of": "Snapshot as of end-2024, gathered from Departments in Q1 2025 "
        "(per sheet header).",
    },
}
LATEST_TRACKER = "ndp_construction_pipeline_2026"

CSO_API = "https://ws.cso.ie/public/api.restful/PxStat.Data.Cube_API.ReadDataset/{table}/CSV/1.0/en"
CSO_PXSTAT_PAGE = "https://data.cso.ie/table/{table}"
