"""Bounded public source discovery. No scoring or paid search calls."""
import os
from pathlib import Path
import json
import re
import time
import threading
from datetime import date, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, urlencode, quote
from urllib.request import urlopen as _open, Request
from urllib.error import HTTPError
from monitoring_dates import RETENTION_DAYS

_LOCKS = {}
_NEXT = {}
_BLOCKED = {}

class Deferred(ValueError):
    """No request sent because an earlier response imposed a cooldown."""

def restore_erco(until):
    remaining = float(until or 0) - time.time()
    if remaining > 0:
        _BLOCKED["erco.com"] = time.monotonic() + remaining
        if os.getenv("RUNNER_TEMP"):
            (Path(os.environ["RUNNER_TEMP"])/"erco-rate-limit").write_text(str(until))

def erco_until():
    remaining = _BLOCKED.get("erco.com",0) - time.monotonic()
    return int(time.time()+remaining)+1 if remaining > 0 else None

def urlopen(req, timeout=8):
    host = urlsplit(req.full_url).hostname
    key = 'erco.com' if host == 'erco.com' or host.endswith('.erco.com') else host
    # The change monitor runs in a separate process on the same Actions runner.
    marker = Path(os.environ["RUNNER_TEMP"])/"erco-rate-limit" if key=="erco.com" and os.getenv("RUNNER_TEMP") else None
    with _LOCKS.setdefault(key, threading.Lock()):
        if marker and marker.exists() and float(marker.read_text() or 0) > time.time():
            raise Deferred('Waiting for ERCO cooldown')
        if time.monotonic() < _BLOCKED.get(key, 0):
            raise Deferred('Waiting for rate limit to clear')
        for attempt in range(2):
            time.sleep(max(0, _NEXT.get(key, 0)-time.monotonic()))
            _NEXT[key] = time.monotonic() + (5 if key == 'erco.com' else .25)
            try:
                return _open(req, timeout=timeout)
            except HTTPError as exc:
                if exc.code != 429:
                    raise
                value = exc.headers.get('Retry-After', '') if exc.headers else ''
                delay = 5
                try:
                    delay = int(value) if value.isdigit() else parsedate_to_datetime(value).timestamp()-time.time()
                except (ValueError, TypeError, OverflowError):
                    pass
                delay = max(10 if key == 'erco.com' else 5, delay)
                if attempt or delay > 10:
                    if marker:
                        marker.write_text(str(time.time()+max(3600,delay)))
                    _BLOCKED[key] = time.monotonic()+max(3600, delay)
                    raise
                exc.close()
                _NEXT[key] = time.monotonic()+delay

ALIASES = {
    'Delta Light': ['Deltalight'], 'Phos': ['Phos Lighting','Phos London'],
    'Dextra': ['Dextra Group','Dextra Lighting'], 'Formation': ['Formation Lighting'],
    'Signify': ['Philips Lighting','Signify UK'], 'iGuzzini': ['iGuzzini UK'],
    'TRILUX': ['TRILUX UK']
}

def names(brand):
    return [brand] + ALIASES.get(brand, [])

def additional(sources):
    for brand in sorted({s['brand'] for s in sources}):
        for publisher, host in [('Lighting Insight','lightinginsight.com'),
                                ('Electrical Contracting News','electricalcontractingnews.com')]:
            yield dict(brand=brand, domain=host, paths=['/'], secondary=True,
                       name=publisher+' · '+brand, scope='UK trade coverage',
                       url='https://'+host+'/?s='+quote(brand), list_format='trade_press',
                       listing_feed='https://'+host+'/wp-json/wp/v2/posts')
    for brand, title, host, path, paths in [
        ('Signify','UK press releases','www.signify.com','/en-gb/our-company/news/press-releases',['/press-releases/']),
        ('Fagerhult','UK CPD and technical seminars','www.fagerhult.com','/en-GB/CPD-technical-seminars/',[]),
        ('Delta Light','UK project index','deltalight.com','/en-gb/projects',['/projects/']),
        ('Delta Light','UK inspiration','deltalight.com','/en-gb/inspiration',['/inspiration/','/projects/','/more-inspiration/'])]:
        yield dict(brand=brand, name=brand+' '+title, domain=host.removeprefix('www.'),
                   paths=paths, url='https://'+host+path, secondary=True, scope='UK when identified',
                   asset_only=not paths, asset_uk_focus=not paths,
                   **({"project_path":r"/(?:en-gb|en)/projects/[^/]+/?"} if path.endswith("/projects") else {}))

def press(source, day, headers, screen):
    cutoff = (date.fromisoformat(day)-timedelta(days=RETENTION_DAYS)).isoformat()
    posts, complete, errors = {}, True, []
    endpoint = source['listing_feed'].split('?')[0]
    reached = False
    for term in names(source['brand']):
        seen = set()
        expected = None
        try:
            for page in range(1,4):
                query = urlencode(dict(search=term, per_page=25, page=page,
                    after=cutoff+'T00:00:00', _fields='id,link,title,date_gmt,content'))
                req = Request(endpoint+'?'+query, headers={**headers,'Accept':'application/json'})
                with urlopen(req) as response:
                    if urlsplit(response.url).hostname.removeprefix('www.') != source['domain'].removeprefix('www.'):
                        raise ValueError('Unexpected publisher')
                    data = json.loads(response.read(3000000))
                    if not isinstance(data,list):
                        raise ValueError('Invalid publisher response')
                    total = int(response.headers.get('X-WP-Total', -1))
                    pages = int(response.headers.get('X-WP-TotalPages', -1))
                if expected is None:
                    expected = total
                complete &= expected == total
                for post in data:
                    if not (post['link'].startswith('https://') and
                            urlsplit(post['link']).hostname.removeprefix('www.') == source['domain'].removeprefix('www.')
                            and post['title']['rendered'] and post['content']['rendered'].strip()
                            and date.fromisoformat(post['date_gmt'][:10]).isoformat() <= day):
                        raise ValueError('Incomplete publisher entry')
                    seen.add(post['id'])
                    posts[post['link']] = post
                reached = True
                if pages < 0 or page >= pages or not data:
                    break
            complete &= total == len(seen) and pages == (total+24)//25 and page >= pages
        except Exception as exc:
            complete = False
            errors.append(str(exc)[:90])
            if not reached or '429' in str(exc):
                break
    if not reached:
        raise ValueError(errors[0] if errors else 'No publisher response')
    audit = {}
    rows = screen(list(posts.values()), source, day, audit)
    complete &= audit.get("readable",0) == len(posts)
    return rows, dict(search_complete=complete, articles_screened=len(posts),
                      **({'detail':errors[0]} if errors else {}))
