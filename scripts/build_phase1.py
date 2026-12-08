"""Phase 1 pipeline: download -> clean -> inflation-adjust -> DuckDB.

    python scripts/build_phase1.py            # download fresh copies, then build
    python scripts/build_phase1.py --no-fetch # rebuild from the latest raw files
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from govspend import compare, cso, db, provenance, quality, tracker  # noqa: E402
from govspend.inflation import add_inflation_columns  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-fetch", action="store_true", help="skip downloads; use latest raw files")
    args = ap.parse_args()

    if not args.no_fetch:
        print("Downloading tracker spreadsheets from gov.ie ...")
        tracker.fetch_all()
        print("Downloading CSO price index tables ...")
        cso.fetch_all()

    projects = tracker.load_projects()
    price_index, diag = cso.build_price_index()
    projects = add_inflation_columns(projects, price_index)
    matches = compare.match_versions(projects)
    comparison = compare.compare_costs(projects, matches, price_index)
    report = quality.build_quality_report(projects, matches)
    db.write_phase1(projects, price_index, provenance.manifest(), matches, comparison, report)

    print("\nProjects loaded:")
    print(projects.groupby(["tracker_version", "kind"]).size().to_string())
    print(f"\nCross-version matches: {len(matches)}")
    print(matches["match_method"].value_counts().to_string())
    print("Chain-link diagnostics:", diag)


if __name__ == "__main__":
    main()
