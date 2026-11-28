"""US state (two-letter) for FBS programs by ESPN team_id.

ESPN's teams list often uses city names in ``location``, not state. This map is
curated for analysis (campus home state as of typical alignment).
"""

from __future__ import annotations

# team_id -> USPS state abbreviation
FBS_TEAM_US_STATE: dict[str, str] = {
    "2": "AL",  # Auburn
    "5": "AL",  # UAB
    "6": "AL",  # South Alabama
    "8": "AR",  # Arkansas
    "9": "AZ",  # Arizona State
    "12": "AZ",  # Arizona
    "21": "CA",  # San Diego State
    "23": "CA",  # San José State
    "24": "CA",  # Stanford
    "25": "CA",  # California
    "26": "CA",  # UCLA
    "30": "CA",  # USC
    "36": "CO",  # Colorado State
    "38": "CO",  # Colorado
    "41": "CT",  # UConn
    "48": "DE",  # Delaware
    "52": "FL",  # Florida State
    "57": "FL",  # Florida
    "58": "FL",  # South Florida
    "61": "GA",  # Georgia
    "59": "GA",  # Georgia Tech
    "62": "HI",  # Hawai'i
    "66": "IA",  # Iowa State
    "68": "ID",  # Boise State
    "77": "IL",  # Northwestern
    "84": "IN",  # Indiana
    "87": "IN",  # Notre Dame
    "96": "KY",  # Kentucky
    "97": "KY",  # Louisville
    "98": "KY",  # Western Kentucky
    "99": "LA",  # LSU
    "103": "MA",  # Boston College
    "113": "MA",  # Massachusetts
    "120": "MD",  # Maryland
    "127": "MI",  # Michigan State
    "130": "MI",  # Michigan
    "135": "MN",  # Minnesota
    "142": "MO",  # Missouri
    "145": "MS",  # Ole Miss
    "150": "NC",  # Duke
    "151": "NC",  # East Carolina
    "152": "NC",  # NC State
    "153": "NC",  # North Carolina
    "154": "NC",  # Wake Forest
    "158": "NE",  # Nebraska
    "164": "NJ",  # Rutgers
    "166": "NM",  # New Mexico State
    "167": "NM",  # New Mexico
    "183": "NY",  # Syracuse
    "189": "OH",  # Bowling Green
    "193": "OH",  # Miami (OH)
    "194": "OH",  # Ohio State
    "195": "OH",  # Ohio
    "197": "OK",  # Oklahoma State
    "201": "OK",  # Oklahoma
    "202": "OK",  # Tulsa
    "204": "OR",  # Oregon State
    "2084": "NY",  # Buffalo
    "2116": "FL",  # UCF
    "2117": "MI",  # Central Michigan
    "213": "PA",  # Penn State
    "2132": "OH",  # Cincinnati
    "218": "PA",  # Temple
    "2199": "MI",  # Eastern Michigan
    "221": "PA",  # Pittsburgh
    "2226": "FL",  # Florida Atlantic
    "2229": "FL",  # FIU
    "2247": "GA",  # Georgia State
    "228": "SC",  # Clemson
    "2294": "IA",  # Iowa
    "2305": "KS",  # Kansas
    "2306": "KS",  # Kansas State
    "2309": "OH",  # Kent State
    "2335": "VA",  # Liberty
    "2348": "LA",  # Louisiana Tech
    "235": "TN",  # Memphis
    "238": "TN",  # Vanderbilt
    "239": "TX",  # Baylor
    "2390": "FL",  # Miami
    "2393": "TN",  # Middle Tennessee
    "242": "TX",  # Rice
    "2426": "MD",  # Navy
    "2429": "NC",  # Charlotte
    "2433": "LA",  # UL Monroe
    "2439": "NV",  # UNLV
    "2440": "NV",  # Nevada
    "245": "TX",  # Texas A&M
    "2459": "IL",  # Northern Illinois
    "248": "TX",  # Houston
    "2483": "OR",  # Oregon
    "249": "TX",  # North Texas
    "2509": "IN",  # Purdue
    "251": "TX",  # Texas
    "252": "UT",  # BYU
    "2534": "TX",  # Sam Houston
    "254": "UT",  # Utah
    "256": "VA",  # James Madison
    "2567": "TX",  # SMU
    "2572": "MS",  # Southern Miss
    "2579": "SC",  # South Carolina
    "258": "VA",  # Virginia
    "259": "VA",  # Virginia Tech
    "2623": "MO",  # Missouri State
    "2628": "TX",  # TCU
    "2633": "TN",  # Tennessee
    "2636": "TX",  # UTSA
    "2638": "TX",  # UTEP
    "264": "WA",  # Washington
    "2641": "TX",  # Texas Tech
    "2649": "OH",  # Toledo
    "265": "WA",  # Washington State
    "2653": "AL",  # Troy
    "2655": "LA",  # Tulane
    "2711": "MI",  # Western Michigan
    "275": "WI",  # Wisconsin
    "2751": "WY",  # Wyoming
    "276": "WV",  # Marshall
    "277": "WV",  # West Virginia
    "278": "CA",  # Fresno State
    "290": "GA",  # Georgia Southern
    "295": "VA",  # Old Dominion
    "309": "LA",  # Louisiana
    "324": "SC",  # Coastal Carolina
    "326": "TX",  # Texas State
    "328": "UT",  # Utah State
    "333": "AL",  # Alabama
    "338": "GA",  # Kennesaw State
    "344": "MS",  # Mississippi State
    "349": "NY",  # Army
    "356": "IL",  # Illinois
    "2005": "CO",  # Air Force
    "2006": "OH",  # Akron
    "2026": "NC",  # App State
    "2032": "AR",  # Arkansas State
    "2050": "IN",  # Ball State
    "55": "AL",  # Jacksonville State
}


def state_for_team(team_id: str) -> str | None:
    return FBS_TEAM_US_STATE.get(str(team_id).strip())