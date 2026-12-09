import json
import unittest
from unittest.mock import patch
from io import BytesIO
from marketing_activity_collector import CONFIG, fetch_source
from project_years import qualify_project
from uk_context import fetch_article_evidence

class ProjectPortfolios(unittest.TestCase):
    def test_structured_feeds(self):
        configs=json.loads(CONFIG.read_text())['sources']
        for brand,item in [
            ('Phos',{'URL':'/projects/casa-madi','PageTitle':'Casa Madi'}),
            ('Signify',{'link':'https://www.signify.com/en-gb/case-studies/pool-upgrade','title':'Pool upgrade','tags':['Country/United Kingdom'],'publishedDate':'Thu, 24 Sep 2026 19:27:58 +0000'})]:
            src=next(s for s in configs if s['brand']==brand and s.get('listing_feed'))
            response=BytesIO(json.dumps([item]).encode())
            response.headers={'Content-Type':'application/json'}
            with patch('marketing_activity_collector.urlopen',return_value=response):
                _,rows,status=fetch_source(src,'2026-12-09')
            self.assertEqual(status['items_found'],1)
            self.assertEqual(rows[0]['published_at'],'2026-09-24' if brand=='Signify' else None)

    def test_short_project_verification(self):
        row={'source_url':'https://formationlighting.com/project/new-school/','brand':'Formation','discovery_kind':'project_portfolio','title':'New School'}
        response=BytesIO(b'<main><p>Our lighting project for this school in London includes classrooms and study areas.</p><p>Project year: 2026</p></main>')
        response.headers={'Content-Type':'text/html'}
        response.url=row['source_url']
        with patch('uk_context.urlopen',return_value=response):
            proof,_=fetch_article_evidence(row,{'Formation':{'formationlighting.com'}},'2026-12-09')
        self.assertIsNotNone(proof)
        self.assertEqual(row['project_year'],2026)

    def test_country_on_portfolio_card(self):
        row={'title':'School, United Kingdom','discovery_kind':'project_portfolio','first_seen':'2026-11-29','project_year':2026,'project_year_source':'https://example.com/projects/school'}
        qualify_project(row,'2026-12-09')
        self.assertEqual(row['project_qualified_at'],'2026-12-09')
