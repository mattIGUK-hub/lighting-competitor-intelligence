"""Monitor public uploads from pinned publisher IDs. Preserve evidence across feed rotations."""
import concurrent.futures
import html
import json
import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path
from urllib.request import Request, urlopen

CHANNELS = Path(__file__).with_name("video_channels.json")
ATOM = "{http://www.w3.org/2005/Atom}"
YT = "{http://www.youtube.com/xml/schemas/2015}"
MEDIA = "{http://search.yahoo.com/mrss/}"
PLACE = re.compile(r"\b(?:United Kingdom|UK|Britain|England|Scotland|Wales|Northern Ireland|London|Manchester|Leeds|Liverpool|Birmingham|Edinburgh|Glasgow|Cardiff|Belfast|Bristol|Sheffield|Clerkenwell|Business Design Centre|LiGHT\s?(?:2\d|20\d\d)|Light Expo London)\b", re.I)
OVERSEAS = re.compile(r"\b(?:Ontario|Canada|Australia|New South Wales|Alabama|Connecticut|Tennessee|New Hampshire|Kentucky|United States|USA|New Zealand|British Columbia)\b|\b(?:London|Manchester|Birmingham|Bristol),\s*(?:ON|AL|CT|TN|NH|KY)\b", re.I)
ADMIN = re.compile(r"https?://\S+|www\.\S+|\S+@\S+")
BOILERPLATE = re.compile(r"\b(?:subscribe|follow us|contact|offices?|headquarters|distributors?|available in|based in|registered|find us|shipping|sales team)\b", re.I)
SUBJECT = re.compile(r"\b(?:light(?:ing|s|ed)?|install(?:ation|ed)|retrofit|project|illuminat\w*|upgrade|CPD|webinar|training|exhibition|showroom|expo|campaign|highlights?|recap|case study|design week|film|museum|gallery|stadium|hospital|school|station|university|design festival|event)\b", re.I)

def screening(title, description):
    """Return the exact contextual line used to qualify a film."""
    for line in [title, *re.split(r'[\r\n]+|(?<=[.!?])\s+', description)]:
        line = ADMIN.sub("", html.unescape(re.sub(r'<[^>]+>', ' ', line))).strip()[:450]
        if BOILERPLATE.search(line) or OVERSEAS.search(line):
            continue
        match = PLACE.search(line)
        if match and (SUBJECT.search(line) or re.search(r'\bLiGHT\s?(?:2\d|20\d\d)\b',line,re.I)):
            return line
    return ""

def fetch(url):
    req = Request(url, headers={"User-Agent":"UKLightingFilmMonitor/1.0"})
    with urlopen(req,timeout=14) as resp:
        return resp.read(4_000_000)

def uploads(platform, owner):
    if platform == "youtube":
        root = ET.fromstring(fetch("https://www.youtube.com/feeds/videos.xml?channel_id="+owner))
        if root.findtext(YT+"channelId") not in {owner,owner[2:]} or root.tag != ATOM+"feed":
            raise ValueError("Unexpected channel feed")
        for item in root.findall(ATOM+"entry"):
            video = item.findtext(YT+"videoId","")
            if item.findtext(YT+"channelId")==owner and re.fullmatch(r"[\w-]{11}",video):
                yield ("https://www.youtube.com/watch?v="+video,item.findtext(ATOM+"title",""),
                       item.findtext(ATOM+"published",""),item.findtext(MEDIA+"group/"+MEDIA+"description",""))
    else:
        items = json.loads(fetch(f"https://vimeo.com/api/v2/user{owner}/videos.json"))
        if not isinstance(items,list):
            raise ValueError("Unexpected Vimeo response")
        for item in items:
            if str(item["user_id"])==str(owner) and str(item["id"]).isdigit():
                yield ("https://vimeo.com/"+str(item["id"]),item["title"],item["upload_date"],item.get("description") or "")

def scan_channel(task, today):
    brand,platform,owner=task
    health={"brand":brand,"platform":platform,"owner":owner}
    if not owner:
        return {**health,"status":"no_verified_channel"},[],set()
    rows=[]
    observed=set()
    try:
        for link,title,published,description in uploads(platform,owner):
            observed.add(link)
            try:
                published=date.fromisoformat(published[:10])
            except (ValueError,TypeError):
                continue
            proof=screening(title,description)
            if not proof or not 0 <= (today-published).days <= 400:
                continue
            if brand=="iGuzzini" and platform=="vimeo" and not re.search(r'i\s?guzzini', title+" "+description,re.I):
                continue
            kind="education" if re.search(r"\b(?:webinar|CPD|masterclass)\b",title,re.I) else "campaign" if re.search(r"\b(?:expo|campaign|highlights|recap|LiGHT\s?2\d)\b",title,re.I) else "film"
            rows.append(dict(brand=brand,platform=platform,owner=owner,url=link,title=title,published_at=published.isoformat(),proof=proof,content_type=kind))
        return {**health,"status":"ok","uploads_checked":len(observed),"qualified":len(rows)},rows,observed
    except Exception as exc:
        return {**health,"status":"unavailable","detail":str(exc)[:120]},[],set()

def scan(previous, today):
    channels=json.loads(CHANNELS.read_text())
    tasks = [(brand, platform, owner) for brand, entries in channels.items()
             for platform, configured in entries.items()
             for owner in (configured if isinstance(configured, list) else [configured])]
    active=set(tasks)
    cutoff=(today-timedelta(days=400)).isoformat()
    films={r['url']:r for r in previous.get('films',[]) if (r['brand'],r['platform'],r['owner']) in active and r['published_at']>=cutoff}
    health=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        for state,rows,observed in pool.map(lambda t:scan_channel(t,today),tasks):
            health.append(state)
            for link in observed:
                films.pop(link,None)
            films.update({r['url']:r for r in rows})
    return {"channels":health,"films":sorted(films.values(),key=lambda r:(r['published_at'],r['url']),reverse=True)}
