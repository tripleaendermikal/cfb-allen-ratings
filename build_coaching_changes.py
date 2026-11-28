#!/usr/bin/env python3
"""Build data/coaching_changes.json from data/coaching_changes_seed.csv and data/teams.json."""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
SEED_PATH = REPO_ROOT / "data" / "coaching_changes_seed.csv"
TEAMS_PATH = REPO_ROOT / "data" / "teams.json"
OUTPUT_PATH = REPO_ROOT / "data" / "coaching_changes.json"

VALID_DEPARTURE = {
    "fired",
    "dismissed",
    "contract_violation",
    "resigned",
    "retired",
    "hired_away",
    "mutual",
    "other",
}
VALID_INITIATOR = {"voluntary", "involuntary", ""}
VALID_HIRE = {"external", "promoted", "interim_promoted", ""}
VALID_CONFIDENCE = {"high", "medium", "low", ""}

# Tracker short name -> substring match on team_name in teams.json
SCHOOL_ALIASES: dict[str, str] = {
    "air force": "air force",
    "akron": "akron",
    "alabama": "alabama crimson",
    "app state": "app state",
    "appalachian state": "app state",
    "arizona": "arizona wildcats",
    "arizona state": "arizona state",
    "arkansas": "arkansas razorbacks",
    "arkansas state": "arkansas state",
    "army": "army black",
    "auburn": "auburn tigers",
    "ball state": "ball state",
    "baylor": "baylor bears",
    "boise state": "boise state",
    "boston college": "boston college",
    "bowling green": "bowling green",
    "buffalo": "buffalo bulls",
    "byu": "byu cougars",
    "cal": "california golden",
    "california": "california golden",
    "central michigan": "central michigan",
    "charlotte": "charlotte 49ers",
    "cincinnati": "cincinnati bearcats",
    "clemson": "clemson tigers",
    "coastal carolina": "coastal carolina",
    "colorado": "colorado buffaloes",
    "colorado state": "colorado state",
    "connecticut": "uconn huskies",
    "uconn": "uconn huskies",
    "massachusetts": "massachusetts minutemen",
    "duke": "duke blue",
    "east carolina": "east carolina",
    "eastern michigan": "eastern michigan",
    "fiu": "florida international",
    "florida international": "florida international",
    "fau": "florida atlantic",
    "florida atlantic": "florida atlantic",
    "florida": "florida gators",
    "florida state": "florida state",
    "fresno state": "fresno state",
    "georgia southern": "georgia southern",
    "georgia state": "georgia state",
    "georgia tech": "georgia tech",
    "hawaii": "hawai",
    "houston": "houston cougars",
    "illinois": "illinois fighting",
    "indiana": "indiana hoosiers",
    "iowa": "iowa hawkeyes",
    "iowa state": "iowa state",
    "jacksonville state": "jacksonville state",
    "james madison": "james madison",
    "kansas": "kansas jayhawks",
    "kansas state": "kansas state",
    "kennesaw state": "kennesaw state",
    "kent state": "kent state",
    "kentucky": "kentucky wildcats",
    "lsu": "lsu tigers",
    "louisiana": "louisiana ragin",
    "louisiana tech": "louisiana tech",
    "louisiana-monroe": "ul monroe",
    "ul monroe": "ul monroe",
    "louisville": "louisville cardinals",
    "marshall": "marshall thundering",
    "maryland": "maryland terrapins",
    "memphis": "memphis tigers",
    "miami": "miami hurricanes",
    "michigan": "michigan wolverines",
    "michigan state": "michigan state",
    "middle tennessee": "middle tennessee",
    "minnesota": "minnesota golden",
    "mississippi state": "mississippi state",
    "missouri": "missouri tigers",
    "missouri state": "missouri state",
    "navy": "navy midshipmen",
    "nebraska": "nebraska cornhuskers",
    "nevada": "nevada wolf",
    "new mexico": "new mexico lobos",
    "new mexico state": "new mexico state",
    "north carolina": "north carolina tar",
    "north texas": "north texas",
    "northern illinois": "northern illinois",
    "northwestern": "northwestern wildcats",
    "notre dame": "notre dame",
    "ohio": "ohio bobcats",
    "ohio state": "ohio state",
    "oklahoma": "oklahoma sooners",
    "oklahoma state": "oklahoma state",
    "old dominion": "old dominion",
    "ole miss": "ole miss",
    "oregon": "oregon ducks",
    "oregon state": "oregon state",
    "penn state": "penn state",
    "pittsburgh": "pittsburgh panthers",
    "purdue": "purdue boilermakers",
    "rice": "rice owls",
    "rutgers": "rutgers scarlet",
    "sam houston": "sam houston",
    "san diego state": "san diego state",
    "san jose state": "san jose state",
    "smu": "smu mustangs",
    "south alabama": "south alabama",
    "south carolina": "south carolina",
    "south florida": "south florida",
    "southern miss": "southern miss",
    "stanford": "stanford cardinal",
    "syracuse": "syracuse orange",
    "tcu": "tcu horned",
    "temple": "temple owls",
    "tennessee": "tennessee volunteers",
    "texas": "texas longhorns",
    "texas a&m": "texas a&m",
    "texas state": "texas state",
    "texas tech": "texas tech",
    "toledo": "toledo rockets",
    "troy": "troy trojans",
    "tulane": "tulane green",
    "tulsa": "tulsa golden",
    "uab": "uab blazers",
    "ucf": "ucf knights",
    "ucla": "ucla bruins",
    "umass": "massachusetts minutemen",
    "unlv": "unlv rebels",
    "usc": "usc trojans",
    "utah": "utah utes",
    "utah state": "utah state",
    "utep": "utep miners",
    "utsa": "utsa roadrunners",
    "vanderbilt": "vanderbilt commodores",
    "virginia": "virginia cavaliers",
    "virginia tech": "virginia tech",
    "wake forest": "wake forest",
    "washington": "washington huskies",
    "washington state": "washington state",
    "western michigan": "western michigan",
    "west virginia": "west virginia",
    "wisconsin": "wisconsin badgers",
    "wyoming": "wyoming cowboys",
    "liberty": "liberty flames",
}


def norm(s: str) -> str:
    return (s or "").strip().casefold().replace("\u2019", "'").replace("\u00e9", "e")


def load_team_index() -> list[dict]:
    teams = json.loads(TEAMS_PATH.read_text(encoding="utf-8"))
    if not isinstance(teams, list):
        raise ValueError("teams.json must be a list")
    return teams


def resolve_team(school_alias: str, teams: list[dict]) -> dict:
    key = norm(school_alias)
    needle = SCHOOL_ALIASES.get(key, key)
    matches = [t for t in teams if needle in norm(t["team_name"])]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        # prefer exact mascot when ambiguous (e.g. louisiana vs louisiana tech)
        for t in matches:
            if norm(t["team_name"]).startswith(needle):
                return t
        raise ValueError(f"Ambiguous school '{school_alias}': {[m['team_name'] for m in matches]}")
    raise ValueError(f"Unresolved school alias: {school_alias!r}")


def initiator_from_row(reported: str, explicit: str) -> str | None:
    if explicit:
        return explicit if explicit != "" else None
    if reported in ("fired", "dismissed", "contract_violation"):
        return "voluntary"
    if reported in ("resigned", "retired", "hired_away"):
        return "involuntary"
    if reported == "other":
        return explicit if explicit else "involuntary"
    if reported == "mutual":
        return "voluntary"
    return None


def build() -> dict:
    teams = load_team_index()
    changes: list[dict] = []
    sources_seen: set[str] = set()

    with SEED_PATH.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        required = {
            "carousel_cycle",
            "school_alias",
            "outgoing_coach",
            "incoming_coach",
            "announcement_date",
            "departure_reported",
            "departure_initiator",
            "confidence",
            "incoming_hire_type",
            "destination_school",
            "notes",
            "sources",
        }
        if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
            missing = required - set(reader.fieldnames or [])
            raise ValueError(f"Seed CSV missing columns: {missing}")

        for row in reader:
            reported = row["departure_reported"].strip()
            if reported not in VALID_DEPARTURE:
                raise ValueError(f"Invalid departure_reported: {reported!r}")
            explicit_init = row["departure_initiator"].strip()
            initiator = initiator_from_row(reported, explicit_init)
            team = resolve_team(row["school_alias"].strip(), teams)
            src = row["sources"].strip()
            if src:
                sources_seen.update(u.strip() for u in src.split("|") if u.strip())

            hire_type = row["incoming_hire_type"].strip() or "external"
            conf = row["confidence"].strip() or "high"
            dest = row["destination_school"].strip() or None
            notes = row["notes"].strip() or None

            changes.append(
                {
                    "carousel_cycle": int(row["carousel_cycle"]),
                    "team_id": team["team_id"],
                    "team_name": team["team_name"],
                    "conference": team.get("conference", ""),
                    "outgoing_coach": row["outgoing_coach"].strip(),
                    "incoming_coach": row["incoming_coach"].strip(),
                    "announcement_date": row["announcement_date"].strip(),
                    "departure_reported": reported,
                    "departure_initiator": initiator,
                    "confidence": conf,
                    "incoming_hire_type": hire_type,
                    "destination_school": dest,
                    "sources": [u.strip() for u in src.split("|") if u.strip()],
                    "notes": notes,
                }
            )

    changes.sort(key=lambda r: (r["announcement_date"], r["team_name"]))

    payload = {
        "metadata": {
            "description": "FBS head coaching changes from the end of the 2021 season through the 2025-26 offseason (incoming coaches for seasons 2022-2026).",
            "window_start": "2021-09-01",
            "window_end": "2026-01-15",
            "departure_initiator_definitions": {
                "voluntary": "School initiated the change (fired, dismissed, or similar).",
                "involuntary": "Coach initiated the change (resigned, retired, or left for another job).",
            },
            "classification_rules": [
                "Default labels follow Sporting News / ESPN reporting.",
                "hired_away and retired are involuntary (coach-initiated).",
                "fired, dismissed, and contract_violation are voluntary (school-initiated).",
                "Death or medical: departure_reported other, departure_initiator involuntary.",
            ],
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "sources": sorted(sources_seen),
        },
        "changes": changes,
    }
    return payload


def main() -> None:
    payload = build()
    OUTPUT_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(payload['changes'])} changes to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()