#!/usr/bin/env python3
"""Parse College Athletics Money FBS EADA table into team_id-keyed CSV."""

from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from cfb_paths import REPO_ROOT

# College Athletics Money slug → ESPN team_id (FBS, FY 2024–25 EADA expenses)
SLUG_TEAM_ID: dict[str, str] = {
    "ohio-state-university-main-campus": "194",
    "the-university-of-tennessee-knoxville": "2633",
    "the-university-of-texas-at-austin": "251",
    "university-of-notre-dame": "87",
    "university-of-oklahoma-norman-campus": "201",
    "university-of-southern-california": "30",
    "pennsylvania-state-university-main-campus": "213",
    "university-of-miami": "2390",
    "the-university-of-alabama": "333",
    "texas-a-and-m-university-college-station": "245",
    "university-of-georgia": "61",
    "university-of-michigan-ann-arbor": "130",
    "louisiana-state-university-and-agricultural-and-mechanical-college": "99",
    "university-of-south-carolina-columbia": "2579",
    "university-of-florida": "57",
    "university-of-nebraska-lincoln": "158",
    "auburn-university": "2",
    "stanford-university": "24",
    "florida-state-university": "52",
    "university-of-arkansas": "8",
    "university-of-kentucky": "96",
    "clemson-university": "228",
    "university-of-missouri-columbia": "142",
    "university-of-north-carolina-at-chapel-hill": "153",
    "duke-university": "150",
    "university-of-wisconsin-madison": "275",
    "university-of-washington-seattle-campus": "264",
    "university-of-illinois-urbana-champaign": "356",
    "university-of-california-los-angeles": "26",
    "university-of-california-berkeley": "25",
    "rutgers-university-new-brunswick": "164",
    "university-of-mississippi": "145",
    "university-of-oregon": "2483",
    "university-of-colorado-boulder": "38",
    "michigan-state-university": "127",
    "university-of-kansas": "2305",
    "indiana-university-bloomington": "84",
    "mississippi-state-university": "344",
    "texas-christian-university": "2628",
    "university-of-louisville": "97",
    "oklahoma-state-university-main-campus": "197",
    "university-of-pittsburgh-pittsburgh-campus": "221",
    "university-of-iowa": "2294",
    "university-of-virginia-main-campus": "258",
    "southern-methodist-university": "2567",
    "arizona-state-university-campus-immersion": "9",
    "virginia-polytechnic-institute-and-state-university": "259",
    "university-of-minnesota-twin-cities": "135",
    "vanderbilt-university": "238",
    "baylor-university": "239",
    "boston-college": "103",
    "georgia-institute-of-technology-main-campus": "59",
    "brigham-young-university": "252",
    "purdue-university-main-campus": "2509",
    "university-of-arizona": "12",
    "northwestern-university": "77",
    "north-carolina-state-university-at-raleigh": "152",
    "university-of-maryland-college-park": "120",
    "texas-tech-university": "2641",
    "university-of-south-florida": "58",
    "university-of-cincinnati-main-campus": "2132",
    "university-of-utah": "254",
    "west-virginia-university": "277",
    "wake-forest-university": "154",
    "syracuse-university": "183",
    "iowa-state-university": "66",
    "university-of-central-florida": "2116",
    "kansas-state-university": "2306",
    "oregon-state-university": "204",
    "university-of-houston": "248",
    "university-of-connecticut": "41",
    "san-diego-state-university": "21",
    "university-of-nevada-las-vegas": "2439",
    "temple-university": "218",
    "rice-university": "242",
    "boise-state-university": "68",
    "washington-state-university": "265",
    "tulane-university-of-louisiana": "2655",
    "university-of-memphis": "235",
    "east-carolina-university": "151",
    "california-state-university-fresno": "278",
    "liberty-university": "2335",
    "university-of-tulsa": "202",
    "university-of-north-texas": "249",
    "university-of-massachusetts-amherst": "113",
    "university-of-new-mexico-main-campus": "167",
    "colorado-state-university-fort-collins": "36",
    "university-of-north-carolina-at-charlotte": "2429",
    "university-of-hawaii-at-manoa": "62",
    "old-dominion-university": "295",
    "university-of-nevada-reno": "2440",
    "texas-state-university": "326",
    "university-of-wyoming": "2751",
    "university-at-buffalo": "2084",
    "the-university-of-texas-at-san-antonio": "2636",
    "florida-atlantic-university": "2226",
    "utah-state-university": "328",
    "marshall-university": "276",
    "coastal-carolina-university": "324",
    "appalachian-state-university": "2026",
    "western-michigan-university": "2711",
    "university-of-louisiana-at-lafayette": "309",
    "san-jose-state-university": "23",
    "miami-university-oxford": "193",
    "university-of-alabama-at-birmingham": "5",
    "middle-tennessee-state-university": "2393",
    "georgia-state-university": "2247",
    "troy-university": "2653",
    "university-of-toledo": "2649",
    "eastern-michigan-university": "2199",
    "central-michigan-university": "2117",
    "georgia-southern-university": "290",
    "kent-state-university-at-kent": "2309",
    "new-mexico-state-university-main-campus": "166",
    "bowling-green-state-university-main-campus": "189",
    "jacksonville-state-university": "55",
    "northern-illinois-university": "2459",
    "louisiana-tech-university": "2348",
    "arkansas-state-university": "2032",
    "university-of-akron-main-campus": "2006",
    "ohio-university-main-campus": "195",
    "university-of-south-alabama": "6",
    "the-university-of-texas-at-el-paso": "2638",
    "sam-houston-state-university": "2534",
    "university-of-southern-mississippi": "2572",
    "western-kentucky-university": "98",
    "ball-state-university": "2050",
    "university-of-louisiana-at-monroe": "2433",
}

DEFAULT_SOURCE_MD = REPO_ROOT / "data" / "sources" / "eada_fbs_fy2025_leaderboard.md"
SLUG_JSON = REPO_ROOT / "data" / "eada_slug_team_id.json"
OUT_CSV = REPO_ROOT / "data" / "athletics_department_expenses_eada_fy2025.csv"


def parse_leaderboard_markdown(path: Path) -> list[tuple[str, str, str, int]]:
    rows: list[tuple[str, str, str, int]] = []
    pat = re.compile(
        r"\|\s*\d+\s*\|\s*\[([^\]]+)\]\(/schools/([^/)]+)/\)\s*\|\s*\$([\d,]+)\s*\|"
    )
    for line in path.read_text(encoding="utf-8").splitlines():
        m = pat.match(line.strip())
        if not m:
            continue
        institution, slug, amt = m.groups()
        rows.append((institution, slug, slug, int(amt.replace(",", ""))))
    return rows


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        default=DEFAULT_SOURCE_MD,
        help="Markdown table export (College Athletics Money)",
    )
    args = parser.parse_args()
    if not args.source.is_file():
        raise SystemExit(f"Missing source markdown: {args.source}")

    parsed = parse_leaderboard_markdown(args.source)
    if len(parsed) != 128:
        raise SystemExit(f"Expected 128 FBS rows, got {len(parsed)}")

    SLUG_JSON.write_text(
        json.dumps(
            {
                "description": "College Athletics Money URL slug → ESPN team_id",
                "fiscal_year_label": "2024-25",
                "source": "https://collegeathleticsmoney.com/leaderboards/fbs-total-expenses/",
                "slug_to_team_id": SLUG_TEAM_ID,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    missing = [s for _, s, _, _ in parsed if s not in SLUG_TEAM_ID]
    if missing:
        raise SystemExit(f"Unmapped slugs ({len(missing)}): {missing[:5]}...")

    teams = {t["team_id"]: t["team_name"] for t in json.loads((REPO_ROOT / "data/teams.json").read_text())}
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", newline="", encoding="utf-8") as handle:
        w = csv.DictWriter(
            handle,
            fieldnames=[
                "team_id",
                "team_name",
                "institution",
                "slug",
                "expenses_usd",
                "fiscal_year_label",
                "source",
            ],
        )
        w.writeheader()
        for institution, slug, _, usd in parsed:
            tid = SLUG_TEAM_ID[slug]
            w.writerow(
                {
                    "team_id": tid,
                    "team_name": teams.get(tid, ""),
                    "institution": institution,
                    "slug": slug,
                    "expenses_usd": usd,
                    "fiscal_year_label": "2024-25",
                    "source": "EADA via collegeathleticsmoney.com",
                }
            )
    print(f"Wrote {len(parsed)} rows to {OUT_CSV}")


if __name__ == "__main__":
    main()