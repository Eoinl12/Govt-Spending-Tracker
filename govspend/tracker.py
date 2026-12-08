"""Download and clean the gov.ie Investment Projects and Programmes Tracker.

gov.ie has replaced the old tracker with the "NDP Construction Pipeline" (2026) and
keeps the 2025 Capital Tracker online. Both are loaded into one `projects` table,
tagged by `tracker_version`; the Pipeline is the latest.
"""
from __future__ import annotations

import re
from datetime import date

import pandas as pd

from . import provenance
from .config import GOV_IE_COLLECTION_URL, LATEST_TRACKER, TRACKER_VERSIONS

PUBLISHER = "Department of Public Expenditure, Infrastructure, Public Service Reform and Digitalisation"

# --------------------------------------------------------------------------- fetch


def discover_links() -> dict[str, str]:
    """Scrape the gov.ie collection page for the spreadsheet links (their URLs
    contain content hashes, so they can't be hard-coded)."""
    html = provenance.http_get(GOV_IE_COLLECTION_URL).text
    links = sorted(set(re.findall(r"https://assets\.gov\.ie/[^\"'\s<>]*\.xls[xm]?", html)))
    found = {}
    for dataset_id, meta in TRACKER_VERSIONS.items():
        match = [u for u in links if meta["filename_hint"] in u]
        if not match:
            raise RuntimeError(
                f"No link containing {meta['filename_hint']!r} on {GOV_IE_COLLECTION_URL}; "
                f"links found: {links}"
            )
        found[dataset_id] = match[0]
    return found


def fetch_all() -> dict:
    out = {}
    for dataset_id, url in discover_links().items():
        meta = TRACKER_VERSIONS[dataset_id]
        out[dataset_id] = provenance.fetch(
            dataset_id,
            url,
            title=f"Investment Projects and Programmes Tracker - {meta['label']}",
            publisher=PUBLISHER,
            landing_page=GOV_IE_COLLECTION_URL,
            data_as_of=meta["data_as_of"],
            licence="Public sector information (gov.ie)",
        )
    return out


# --------------------------------------------------------------------------- cleaners

_NUM = r"(\d+(?:\.\d+)?)"
_TOKEN = re.compile(rf"€?\s*{_NUM}\s*(billion|bn|m)?", re.I)
_UNIT_MULT = {"m": 1.0, "billion": 1000.0, "bn": 1000.0}


def parse_cost_range(raw) -> dict:
    """'€20m-€50m' -> min 20, max 50 (EUR millions). Returns status describing what
    the source actually said, so unpriced rows aren't silently treated as zero."""
    empty = dict(cost_min_eur_m=None, cost_max_eur_m=None, cost_status="missing")
    if raw is None or (isinstance(raw, float) and pd.isna(raw)) or not str(raw).strip():
        return empty
    text = re.sub(r"\s+", " ", str(raw)).strip()
    low = text.lower()
    if "commercially sensitive" in low:
        return {**empty, "cost_status": "commercially_sensitive"}
    if "subject to appraisal" in low:
        return {**empty, "cost_status": "subject_to_appraisal"}
    if low.startswith("http"):
        return {**empty, "cost_status": "unparsed"}

    tokens = [(float(n), (u or "").lower()) for n, u in _TOKEN.findall(text)]
    if not tokens:
        return {**empty, "cost_status": "unparsed"}
    # '€300-€500m': a bare number inherits the unit of the next token.
    resolved, next_unit = [], ""
    for n, u in reversed(tokens):
        next_unit = u or next_unit
        resolved.append(n * _UNIT_MULT.get(u or next_unit or "m", 1.0))
    values = list(reversed(resolved))

    if re.search(r"under|less than|up to|below", low):
        lo, hi, status = 0.0, values[0], "band"
    elif "+" in text or re.search(r"over|more than|above", low):
        lo, hi, status = values[0], None, "open_ended"
    elif len(values) >= 2:
        lo, hi, status = values[0], values[1], "band"
    else:
        lo, hi, status = values[0], values[0], "exact"
    return dict(cost_min_eur_m=lo, cost_max_eur_m=hi, cost_status=status)


_YEAR = re.compile(r"\b(19\d{2}|20\d{2})\b")
_QUARTER = re.compile(r"\bQ([1-4])\b", re.I)


def parse_year(raw) -> tuple[int | None, bool]:
    """-> (year, approximate). Anything other than a bare year (e.g. '2033+',
    'Post 2030', '2026 (TBC)') is flagged approximate."""
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return None, False
    if isinstance(raw, (int, float)):
        return int(raw), False
    text = str(raw).strip()
    m = _YEAR.search(text)
    if not m:
        return None, False
    return int(m.group(1)), text != m.group(1) and text != f"{m.group(1)}.0"


def parse_quarter(raw) -> int | None:
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return None
    m = _QUARTER.search(str(raw))
    return int(m.group(1)) if m else None


def to_date(year: int | None, quarter: int | None, *, end: bool) -> date | None:
    """Start dates resolve to the first day of the quarter (or 1 Jan if only a year
    is given); end dates to the last day of the quarter (or 31 Dec)."""
    if year is None:
        return None
    if end:
        q = quarter or 4
        month = q * 3
        last = {3: 31, 6: 30, 9: 30, 12: 31}[month]
        return date(year, month, last)
    q = quarter or 1
    return date(year, (q - 1) * 3 + 1, 1)


_STAGE_RULES = [
    ("Completed / review", r"review|complet|post completion"),
    ("Implementation", r"implementation|construction stage|on site"),
    ("Appraisal & design", r"pre-? ?tender"),
    ("Tender / final business case", r"final business case|\bag ?3\b|approval gate 3|post.{0,3}tender|tender stage|contract stage"),
    ("Appraisal & design", r"strategic|business case|\bag ?[12]\b|approval gate [12]|design|planning|procurement|project brief|rescop|preliminary"),
    ("Phased / multiple stages", r"phased|programme|portfolio"),
]


def classify_stage(raw) -> str:
    if raw is None or (isinstance(raw, float) and pd.isna(raw)) or not str(raw).strip():
        return "Not stated"
    low = re.sub(r"\s+", " ", str(raw)).lower()
    for label, pattern in _STAGE_RULES:
        if re.search(pattern, low):
            return label
    return "Unclassified"


COUNTIES = {
    "Carlow", "Cavan", "Clare", "Cork", "Donegal", "Dublin", "Galway", "Kerry", "Kildare",
    "Kilkenny", "Laois", "Leitrim", "Limerick", "Longford", "Louth", "Mayo", "Meath",
    "Monaghan", "Offaly", "Roscommon", "Sligo", "Tipperary", "Waterford", "Westmeath",
    "Wexford", "Wicklow",
}
REGIONS = {"Eastern and Midland", "Southern", "Northern and Western", "National"}


def clean_location(raw) -> tuple[str | None, str]:
    """-> (county or None, location_type). Non-county values ('National',
    'Multi-County', 'Midlands') are kept in `location` but get no county."""
    if raw is None or (isinstance(raw, float) and pd.isna(raw)) or not str(raw).strip():
        return None, "unknown"
    text = re.sub(r"\s+", " ", str(raw)).strip()
    if text.title() in COUNTIES:
        return text.title(), "county"
    if text.lower() == "national":
        return None, "national"
    if text.lower().startswith("multi"):
        return None, "multi_county"
    return None, "other"


DEPT_ALIASES = {
    "Department of Chidlren, Equality, Disability, Integration & Youth": "Department of Children, Equality, Disability, Integration and Youth",
    "Department of Agriculture, Food and the Marine": "Department of Agriculture, Food and the Marine",
    "Department of Justice, Home Affairs & Migration": "Department of Justice, Home Affairs and Migration",
    "Department of Justice": "Department of Justice",
}
# Sheets whose non-department bodies (councils, agencies) report up to one department.
SHEET_DEFAULT_DEPT = {
    "Transport": "Department of Transport",
    "Justice": "Department of Justice, Home Affairs and Migration",
    "Uisce Éireann": "Department of Housing, Local Government and Heritage",
}


def clean_department(body, sheet: str | None = None) -> tuple[str | None, bool]:
    """-> (department, inferred). `inferred` is True when the department comes from
    the sheet rather than the row (e.g. a county council on the Transport sheet)."""
    if body is None or (isinstance(body, float) and pd.isna(body)):
        return None, False
    text = re.sub(r"\s+", " ", str(body)).strip()
    text = re.sub(r"\s*\(.*?\)\s*$", "", text)  # drop '(Sport Ireland as Sponsoring Agency)'
    text = DEPT_ALIASES.get(text.replace("  ", " "), text)
    if text.startswith("Department of"):
        return text, False
    if sheet in SHEET_DEFAULT_DEPT:
        return SHEET_DEFAULT_DEPT[sheet], True
    return text, False  # a non-department body with no safe parent: keep as-is


def _squash(s) -> str:
    return re.sub(r"\s+", " ", str(s)).strip().lower()


def _blank(v) -> bool:
    return v is None or (isinstance(v, float) and pd.isna(v))


def _text(v) -> str | None:
    return None if _blank(v) or not str(v).strip() else re.sub(r"[ \t]+", " ", str(v)).strip()


_PROGRAMME_NAME = re.compile(
    r"programme|\bplan\b|\bfund\b|\bscheme|initiative|\bgrants?\b|allocation|\bvarious\b|framework", re.I
)


def infer_kind(name: str) -> str:
    """The Pipeline mixes projects and programmes in one list with no flag; this is a
    name-based guess, recorded as such in `kind_source`."""
    return "programme" if _PROGRAMME_NAME.search(name or "") else "project"


def name_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


# --------------------------------------------------------------------------- parsers

CANON_PIPELINE = {
    "name of project": "name",
    "county": "location",
    "region": "region",
    "procurement commencement date year": "proc_year",
    "procurement commencement date quarter": "proc_q",
    "construction commencement date year": "start_year",
    "construction commencement date quarter": "start_q",
    "construction completion date year": "end_year",
    "construction completion date quarter": "end_q",
    "current stage of project lifecycle": "stage_raw",
    "next decision gate": "next_gate",
    "project cost range (€m)": "cost_raw",
    "type of investment": "type_of_investment",
    "primary national strategic outcome": "strategic_outcome",
}


def _canon_columns(columns, mapping: dict[str, str], prefixes: dict[str, str]) -> dict:
    out = {}
    for i, c in enumerate(columns):
        s = _squash(c)
        if s in mapping:
            out[i] = mapping[s]
        else:
            for pre, target in prefixes.items():
                if s.startswith(pre):
                    out[i] = target
                    break
    return out


def _sheet_frame(raw: pd.DataFrame, mapping, prefixes) -> pd.DataFrame:
    hdr = next(i for i in range(min(12, len(raw))) if raw.iloc[i].astype(str).str.contains(r"Name of (?:Project|Programme)", case=False).any())
    cols = _canon_columns(raw.iloc[hdr].tolist(), mapping, prefixes)
    body = raw.iloc[hdr + 1 :].copy()
    body["source_row"] = body.index + 1  # 1-based Excel row
    body = body.rename(columns=cols)[[*cols.values(), "source_row"]]
    return body[body["name"].notna() & body["name"].astype(str).str.strip().ne("")]


def _finish(df: pd.DataFrame, dataset_id: str, source_url: str) -> pd.DataFrame:
    meta = TRACKER_VERSIONS[dataset_id]
    rows = []
    for r in df.to_dict("records"):
        cost = parse_cost_range(r.get("cost_raw"))
        lo, hi = cost["cost_min_eur_m"], cost["cost_max_eur_m"]
        # Open-ended top band ('€1 billion+'): the midpoint is unknown, so use the
        # lower bound rather than invent an upper limit.
        mid = None if lo is None else (lo if hi is None else (lo + hi) / 2)
        sy, s_approx = parse_year(r.get("start_year"))
        ey, e_approx = parse_year(r.get("end_year"))
        py, p_approx = parse_year(r.get("proc_year"))
        sq, eq, pq = (parse_quarter(r.get(k)) for k in ("start_q", "end_q", "proc_q"))
        county, loc_type = clean_location(r.get("location"))
        if loc_type == "unknown" and _text(r.get("region")) == "National":
            loc_type = "national"
        dept, inferred = clean_department(r.get("body"), r.get("sheet"))
        region = _text(r.get("region"))
        kind = r.get("kind") or infer_kind(str(r["name"]))
        start_d, end_d = to_date(sy, sq, end=False), to_date(ey, eq, end=True)
        rows.append(
            {
                "project_id": f"{dataset_id}:{r.get('reference') or 'row' + str(r['source_row'])}"
                + ("" if r.get("reference") else f":{_squash(r.get('sheet', ''))}"),
                "tracker_version": meta["label"],
                "dataset_id": dataset_id,
                "is_latest_version": dataset_id == LATEST_TRACKER,
                "reference": _text(r.get("reference")),
                "kind": kind,
                "kind_source": "source" if r.get("kind") else "name_heuristic",
                "name": _text(r["name"]),
                "name_key": name_key(str(r["name"])),
                "department": dept,
                "department_inferred": inferred,
                "delivery_body": _text(r.get("body")),
                "sector": _text(r.get("sector")),
                "type_of_investment": _text(r.get("type_of_investment")),
                "strategic_outcome": _text(r.get("strategic_outcome")),
                "location": _text(r.get("location")),
                "county": county,
                "location_type": loc_type,
                "region": region if region in REGIONS else None,
                "description": _text(r.get("description")),
                "status_note": _text(r.get("status_note")),
                "cost_range_raw": _text(r.get("cost_raw")),
                **cost,
                "cost_mid_eur_m": mid,
                "stage_raw": _text(r.get("stage_raw")),
                "stage": classify_stage(r.get("stage_raw")),
                "next_gate": _text(r.get("next_gate")),
                "procurement_start_date": to_date(py, pq, end=False),
                "start_date": start_d,
                "completion_date": end_d,
                "start_year": sy,
                "completion_year": ey,
                "dates_approximate": bool(s_approx or e_approx or p_approx),
                "dates_inconsistent": bool(start_d and end_d and end_d < start_d),
                "source_url": source_url,
                "source_sheet": r.get("sheet"),
                "source_row": r["source_row"],
            }
        )
    out = pd.DataFrame(rows)
    for c in ("procurement_start_date", "start_date", "completion_date"):
        out[c] = pd.to_datetime(out[c])
    return out


def parse_pipeline(path, source_url: str) -> pd.DataFrame:
    xl = pd.ExcelFile(path)
    frames = []
    for sheet in xl.sheet_names:
        if sheet.strip().lower() == "intro":
            continue
        raw = xl.parse(sheet, header=None)
        f = _sheet_frame(
            raw,
            CANON_PIPELINE,
            {"department / body": "body", "brief description": "description"},
        )
        f["sheet"] = sheet
        f["sector"] = sheet.strip()
        frames.append(f)
    return _finish(pd.concat(frames, ignore_index=True), "ndp_construction_pipeline_2026", source_url)


CANON_CAPITAL = {
    "project reference": "reference",
    "name of project": "name",
    "department/body responsible for delivering project": "body",
    "brief description of project": "description",
    "location": "location",
    "region": "region",
    "type of investment": "type_of_investment",
    "primary national strategic outcome": "strategic_outcome",
    "brief description of current status of project": "status_note",
    "construction commencement date (year)*": "start_year",
    "construction completion date (year)*": "end_year",
    "current stage of project lifecycle": "stage_raw",
    "next decision gate": "next_gate",
    "project cost range (€m)": "cost_raw",
}


CANON_CAPITAL_PROGRAMMES = {
    "programme reference": "reference",
    "name of programme": "name",
    "department/body responsible for delivering programme": "body",
    "brief description of programme": "description",
    "region": "region",
    "type of investment": "type_of_investment",
    "primary national strategic outcome": "strategic_outcome",
    "brief description of current status of programme": "status_note",
    "programme completion date": "end_year",
    "programme cost range (€m)": "cost_raw",
}


def parse_capital_tracker(path, source_url: str) -> pd.DataFrame:
    raw = pd.read_excel(path, sheet_name="Database - Projects", header=None)
    f = _sheet_frame(raw, CANON_CAPITAL, {})
    f["sheet"] = "Database - Projects"
    f["sector"] = f["type_of_investment"]  # the 2025 tracker's only sector-like field
    f = f[f["reference"].notna()].assign(kind="project")

    prog = pd.read_excel(path, sheet_name="Database - Programmes", header=None)
    g = _sheet_frame(prog, CANON_CAPITAL_PROGRAMMES, {})
    g["sheet"] = "Database - Programmes"
    g["sector"] = g["type_of_investment"]
    g = g[g["reference"].notna()].assign(kind="programme")
    return _finish(pd.concat([f, g], ignore_index=True), "capital_tracker_2025", source_url)


def load_projects() -> pd.DataFrame:
    """Parse the latest downloaded copy of each tracker file into one table."""
    parts = []
    for dataset_id, parser in (
        ("ndp_construction_pipeline_2026", parse_pipeline),
        ("capital_tracker_2025", parse_capital_tracker),
    ):
        entry = provenance.latest_entry(dataset_id)
        parts.append(parser(provenance.latest_path(dataset_id), entry["source_url"]))
    return pd.concat(parts, ignore_index=True)
