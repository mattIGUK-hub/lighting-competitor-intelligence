"""Budgeted public LinkedIn URL discovery, isolated from scoring."""
import json
import os
import re
import hashlib
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from social_uk_screen import screen_uk

OUT = Path(__file__).resolve().parent / "docs" / "social-discovery.json"
# Company account slugs verified against public LinkedIn company pages.
ACCOUNTS = {
    "iGuzzini": "iguzzini", "ERCO": "erco", "Fagerhult": "fagerhult",
    "Zumtobel": "zumtobel-lighting", "XAL": "xal", "TRILUX": "trilux",
    "Delta Light": "delta-light",
    "Phos": "phoslondon", "Signify": "signifycompany",
    "Dextra": "dextra-group-plc", "Formation": "formation-lighting",
}
BRANDS = tuple(ACCOUNTS)
RETENTION_DAYS = 400
QUERIES = (
    'site:linkedin.com/posts/{account}_ "{brand}" UK London lighting project case study',
    'site:linkedin.com/posts/{account}_ "{brand}" United Kingdom lighting events exhibition showroom',
    'site:linkedin.com/posts/{account}_ "{brand}" UK British lighting design news sustainability',
)
COMPANY_QUERY = 'site:linkedin.com/company/{account} "{brand}" UK projects events exhibitions updates'
PILOT_START = "2026-12-04"
PILOT_END = "2026-12-07"

def company_page_screen(brand, row):
    """Record a page-level observation only, without retaining excerpts."""
    url = row.get("url")
    if not isinstance(url, str):
        return None
    try:
        page = urlsplit(url)
        host = page.hostname or ""
        if (page.scheme != "https" or not (host == "linkedin.com" or host.endswith(".linkedin.com"))
                or page.username or page.password or page.port not in (None, 443)):
            return None
    except ValueError:
        return None
    path = page.path.lower().rstrip("/")
    account_path = "/company/" + ACCOUNTS[brand]
    if path not in (account_path, account_path + "/posts"):
        return None
    content = row.get("content")
    screen = screen_uk(content=content)
    # Use the known recap as a benchmark after retrieval, never as a search term.
    recap_match = (brand == "iGuzzini" and isinstance(content, str)
                   and bool(re.search(r"wrap on LiGHT26", content, re.I))
                   and "business design centre" in content.lower())
    return {"source_url": "https://www.linkedin.com" + path,
            "recap_benchmark_match": recap_match, **screen}

MONTHLY_LIMIT = 1000

def searches_per_brand(brand_count):
    """Equal daily coverage sized for a 31-day month."""
    return min(len(QUERIES), MONTHLY_LIMIT // (31 * brand_count)) if brand_count > 0 else 0

DAILY_LIMIT = len(BRANDS) * searches_per_brand(len(BRANDS))
ALLOWED = re.compile(r"^/(?:posts/[^/]+|feed/update/urn:li:activity:\d+|pulse/[^/]+)/?$", re.I)
ACTIVITY = re.compile(r"(?:activity[-:])(\d{16,22})(?:[-/]|$)", re.I)

def canonical_post(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value.strip())
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not (host == "linkedin.com" or host.endswith(".linkedin.com")):
            return None
        if parsed.username or parsed.password or parsed.port not in (None, 443):
            return None
        path = parsed.path.rstrip("/")
        if not ALLOWED.fullmatch(path):
            return None
        return urlunsplit(("https", "www.linkedin.com", path, "", ""))
    except ValueError:
        return None

def publisher_matches(brand, url):
    """Exact public post author slug; a brand mention is not authorship.

    Generic activity URLs and Pulse articles lack an unambiguous author
    prefix and remain outside this narrowly scoped pilot.
    """
    account = ACCOUNTS.get(brand)
    normalized = canonical_post(url)
    if not account or not normalized:
        return False
    path = urlsplit(normalized).path
    match = re.fullmatch(r"/posts/([^_]+)_.+", path, re.I)
    return bool(match and match.group(1).casefold() == account.casefold())

def date_estimate(url, day):
    """Decode an activity ID locally; never treat it as verified publication."""
    normalized = canonical_post(url)
    if not normalized:
        return None
    match = re.search(r"-activity-(\d{19})(?:-|$)", urlsplit(normalized).path)
    if not match:
        return None
    try:
        value = datetime.fromtimestamp((int(match.group(1)) >> 22) / 1000, timezone.utc)
        if value.date().isoformat() < "2003-05-05" or value.date().isoformat() > day:
            return None
        return value.isoformat(timespec="milliseconds")
    except (ValueError, OverflowError, OSError):
        return None

def annotate_date(row, day):
    estimated = date_estimate(row.get("source_url"), day)
    row["estimated_created_at"] = estimated
    row["date_method"] = "linkedin_activity_id_undocumented" if estimated else "unavailable"
    row["date_verified"] = False
    return row

def candidate(brand, url, day):
    normalized = canonical_post(url)
    if not normalized or not publisher_matches(brand, normalized):
        return None
    activity = ACTIVITY.search(normalized)
    identity = activity.group(1) if activity else normalized
    return annotate_date({
        "id": hashlib.sha256((brand.casefold()+"|"+identity).encode()).hexdigest()[:24],
        "brand": brand,
        "platform": "LinkedIn",
        "source_url": normalized,
        "first_seen": day,
        "published_at": None,
        "review_status": "unverified_social_candidate",
        "publisher_check": "official_account_url_prefix_match",
        "publisher_account": ACCOUNTS[brand],
        "discovery_method": "public_search",
    }, day)

def search(key, query):
    body = json.dumps({
        "query": query,
        "search_depth": "basic",
        "auto_parameters": False,
        "include_domains": ["linkedin.com"],
        "max_results": 10,
        "include_answer": False,
        "include_raw_content": False,
        "include_images": False,
        "time_range": "year",
    }).encode()
    request = Request("https://api.tavily.com/search", data=body,
                      headers={"Authorization": "Bearer "+key,
                               "Content-Type": "application/json"}, method="POST")
    with urlopen(request, timeout=12) as response:
        result = json.loads(response.read(1_000_000))
    return result.get("results", [])

def save(payload):
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
    tmp.replace(OUT)

def main():
    now = datetime.now(timezone.utc)
    day = now.date().isoformat()
    month = day[:7]
    cutoff = (now.date()-timedelta(days=RETENTION_DAYS)).isoformat()
    payload = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    records = {}
    excluded = 0
    for row in payload.get("candidates", []):
        if row.get("first_seen", "") < cutoff:
            continue
        if not publisher_matches(row.get("brand"), row.get("source_url")):
            excluded += 1
            continue
        row["publisher_check"] = "official_account_url_prefix_match"
        row["publisher_account"] = ACCOUNTS[row["brand"]]
        if "uk_screen_status" not in row:
            row.update(screen_uk())
        records[row["id"]] = annotate_date(row, day)
    ledger = {d: int(n) for d,n in payload.get("search_attempts_by_day", {}).items() if d >= cutoff}
    health = []
    key = os.environ.get("TAVILY_API_KEY", "").strip()
    def persist(state):
        save({"schema_version": 1, "generated_at": now.isoformat(),
              "status": state, "coverage": "partial_public_index_only",
              "search_attempts_by_day": ledger, "daily_limit": DAILY_LIMIT,
              "monthly_limit": MONTHLY_LIMIT, "source_status": health,
              "candidates": sorted(records.values(), key=lambda r:(r["first_seen"],r["id"]), reverse=True),
              "total_retained": len(records),
              "publisher_filter": "exact_company_post_slug",
              "date_estimation_version": 1,
              "uk_screen_version": 1,
              "prior_candidates_excluded_this_run": excluded})
    if not key:
        persist("missing_secret")
        print("Social discovery skipped: secret unavailable.")
        return
    # Do not repeat a daily search batch on pushes or reruns.
    if ledger.get(day, 0) > 0:
        # Apply the new filter to existing candidates without spending credits.
        if excluded or payload.get("publisher_filter") != "exact_company_post_slug" or payload.get("date_estimation_version") != 1 or payload.get("uk_screen_version") != 1:
            payload.update({
                "candidates": sorted(records.values(), key=lambda r:(r["first_seen"],r["id"]), reverse=True),
                "total_retained": len(records),
                "publisher_filter": "exact_company_post_slug",
                "prior_candidates_excluded_this_run": excluded,
                "publisher_filter_applied_at": now.isoformat(),
                "date_estimation_version": 1,
                "uk_screen_version": 1,
            })
            save(payload)
        print("Social discovery already attempted today; retaining filtered previous results.")
        return
    if not DAILY_LIMIT:
        persist("brand_capacity_exceeded")
        return
    if sum(n for d,n in ledger.items() if d.startswith(month)) + DAILY_LIMIT > MONTHLY_LIMIT:
        persist("monthly_budget_reached")
        return
    # Reserve the full daily batch before contacting the provider.
    # The workflow persists the ledger after collection.
    ledger[day] = DAILY_LIMIT
    persist("started")
    # Rotate topic coverage when the budget requires fewer than three searches.
    # Every brand receives the same topics and search count each day.
    count = searches_per_brand(len(BRANDS))
    offset = (now.date().toordinal() * count) % len(QUERIES)
    daily_queries = tuple(QUERIES[(offset + i) % len(QUERIES)] for i in range(count))
    pilot = PILOT_START <= day <= PILOT_END
    if pilot:
        daily_queries = (*daily_queries[:-1], COMPANY_QUERY)
    stop = False
    for brand in BRANDS:
        found = 0
        attempted = 0
        rejected = 0
        page_checks = []
        posts_by_route = {"company_page": set(), "direct_post": set()}
        state = "ok"
        for template in daily_queries:
            if stop:
                state = "not_checked"
                break
            attempted += 1
            try:
                rows = search(key, template.format(brand=brand, account=ACCOUNTS[brand]))
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    if template == COMPANY_QUERY:
                        observation = company_page_screen(brand, row)
                        if observation is not None:
                            page_checks.append(observation)
                            continue
                    item = candidate(brand, row.get("url"), day)
                    if not item:
                        rejected += 1
                    if item:
                        route = "company_page" if template == COMPANY_QUERY else "direct_post"
                        posts_by_route[route].add(item["id"])
                        item.update(screen_uk(row.get("title"), row.get("content")))
                        previous = records.get(item["id"])
                        if previous is None:
                            records[item["id"]] = item
                            found += 1
                        elif item["uk_screen_status"] == "possible_uk_activity" or previous.get("uk_screen_status") == "no_excerpt":
                            previous.update({k:v for k,v in item.items() if k.startswith("uk_")})
            except HTTPError as exc:
                state = "http_"+str(exc.code)
                if exc.code in (401,403,429,432,433):
                    stop = True
                    break
            except (URLError, TimeoutError, ValueError, OSError):
                state = "request_error"
            # No provider responses, snippets, credentials or headers are logged.
        health.append({"brand":brand,"status":state,"searches_attempted":attempted,"new_candidates":found,"rejected_results":rejected})
        if pilot:
            health[-1]["company_page_observations"] = page_checks
            health[-1]["post_ids_by_search_route"] = {
                route: sorted(ids) for route, ids in posts_by_route.items()
            }
    persist("partial" if any(h["status"]!="ok" for h in health) else "ok")
    print("Social discovery finished. Retained public URL candidates:", len(records))

if __name__ == "__main__":
    main()
