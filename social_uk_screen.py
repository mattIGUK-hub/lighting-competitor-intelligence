"""Conservative screening of search excerpts, never scoring evidence."""
import re
LOCATIONS = ("United Kingdom", "UK", "Great Britain", "England", "Scotland",
             "Wales", "Northern Ireland", "London", "Manchester", "Birmingham",
             "Edinburgh", "Glasgow", "Bristol", "Leeds", "Cardiff", "Belfast",
             "Newcastle upon Tyne", "Liverpool", "Sheffield")
ACTIVITIES = ("project", "installation", "case study", "showroom", "exhibition",
              "event", "seminar", "workshop", "conference", "lighting design",
              "launch", "office", "team", "CPD", "site visit")
def pattern(terms):
    return re.compile(r"(?<!\w)(?:" + "|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True)) + r")(?!\w)", re.I)
LOCATION_RE = pattern(LOCATIONS)
ACTIVITY_RE = pattern(ACTIVITIES)
def screen_uk(title="", content=""):
    """Return controlled labels only. Excerpts may be incomplete or misleading."""
    fields = [x[:12000] for x in (title, content) if isinstance(x, str) and x.strip()]
    result = {"uk_screen_status": "no_excerpt" if not fields else "no_clear_uk_context",
              "uk_location_terms": [], "uk_activity_terms": [],
              "uk_relevance_verified": False}
    for field in fields:
        for part in re.split(r"(?<=[.!?])\s+|\n+|…|\.\.\.", field):
            for loc in LOCATION_RE.finditer(part):
                for activity in ACTIVITY_RE.finditer(part):
                    if abs(loc.start()-activity.start()) <= 100:
                        result["uk_location_terms"].append(loc.group().casefold())
                        result["uk_activity_terms"].append(activity.group().casefold())
    if result["uk_location_terms"]:
        result["uk_screen_status"] = "possible_uk_activity"
        for key in ("uk_location_terms", "uk_activity_terms"):
            result[key] = sorted(set(result[key]))
    return result
