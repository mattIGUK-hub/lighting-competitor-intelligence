"""Extract explicit project/completion years and lock first qualification date."""
import re
from html.parser import HTMLParser
from datetime import date
from monitoring_dates import valid_day

LABEL = re.compile(r"\b(?:project\s+(?:year|date|completion(?:\s+date|\s+year)?)|completion\s+(?:year|date)|year\s+of\s+completion|completed\s+in)\s*[:\s-]*((?:19|20)\d{2})\b", re.I)
class ProjectText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden = 0
        self.parts = []
    def handle_starttag(self, tag, attrs):
        if tag in {"script","style","nav","header","footer","aside","template","noscript"}:
            self.hidden += 1
    def handle_endtag(self, tag):
        if tag in {"script","style","nav","header","footer","aside","template","noscript"}:
            self.hidden = max(0,self.hidden-1)
    def handle_data(self, value):
        if not self.hidden and value.strip():
            self.parts.append(" ".join(value.split()))

def project_year_metadata(page):
    parser=ProjectText()
    parser.feed(page)
    matches=list(LABEL.finditer(" ".join(parser.parts)))
    years={int(m.group(1)) for m in matches}
    if len(years)==1:
        return next(iter(years)),matches[0].group(0)
    return None, "conflict" if years else ""

def capture_project_year(record,page):
    year,quote=project_year_metadata(page)
    if quote=="conflict":
        record["project_year_conflict"]=True
    elif year:
        if record.get("project_year") and record["project_year"]!=year:
            record["project_year_conflict"]=True
        else:
            record["project_year"]=year
            record["project_year_source"]=record["source_url"]
            record["project_year_quote"]=quote
            record.pop("project_year_conflict",None)

def qualify_project(record,day):
    """Initial qualification only; old or unknown project years never qualify."""
    if record.get("project_qualified_at"):
        return
    if record.get("project_year_conflict") or record.get("publication_date_conflict"):
        return
    if not record.get("project_year_source") or record.get("project_year")!=int(day[:4]):
        return
    # Require actual UK evidence, not the source locale.
    # Some official cards explicitly give the project country alongside the title.
    card_location = (record.get("discovery_kind") == "project_portfolio" and
                     re.search(r",\s*United Kingdom\b", record.get("title", ""), re.I))
    if not record.get("uk_evidence") and not card_location:
        return
    anchor=valid_day(record.get("published_at") or record.get("first_seen"))
    if anchor and anchor[:4]==day[:4] and anchor<=day:
        record["project_qualified_at"]=day
