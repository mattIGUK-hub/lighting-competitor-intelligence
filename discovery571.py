"""Prioritisation only. Discovery dates never establish publication."""
from uk_context import UK_PLACE, short_case, FOREIGN_LOCATION

def uk_hint(row):
    title = row.get("title", "")
    return bool(row.get("uk_evidence") or
                (UK_PLACE.search(title) and not FOREIGN_LOCATION.search(title)))

def sample(rows, limit):
    # Keep two slots for the oldest unseen/least recently checked pages.
    ordered = sorted(rows, key=lambda r: (r.get("uk_context_checked_at") or "", r["id"]))
    priority = [r for r in ordered if uk_hint(r) and not r.get("uk_context_checked_at")][:limit-2]
    ids = {r["id"] for r in priority}
    return (priority + [r for r in ordered if r["id"] not in ids])[:limit]

def recovery(rows):
    # One-off audit of the deployment-day cohort. Other previously skipped
    # case studies stay eligible until inspected. Preserve rate-limit deferrals.
    cohort, backlog = [], []
    for r in rows:
        if r.get("rechecked571") or r.get("source_type") != "official_website":
            continue
        if (r["brand"] in ("Dextra", "TRILUX") and r.get("first_seen") == "2026-12-27"
                and r.get("discovery_kind") == "sitemap"):
            cohort.append(r)
        elif r.get("uk_context_status") == "listing_page" and short_case(r):
            backlog.append(r)
    return sorted(cohort, key=lambda r: not uk_hint(r))[:18] + sorted(
        backlog, key=lambda r: (not uk_hint(r), r["id"]))[:84]
