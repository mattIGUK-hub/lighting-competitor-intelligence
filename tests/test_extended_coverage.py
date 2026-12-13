import json
import unittest
from unittest.mock import patch
from io import BytesIO
from urllib.error import HTTPError
from urllib.request import Request
from coverage_extensions import additional, urlopen
from content_coverage import sitemap_links, track_listing, extra_sources
from asset_discovery import card_links, discover_assets
from marketing_activity_collector import CONFIG, fetch_source

DAY = '2026-12-13'
BASE = 'https://example.org/'
SRC = dict(brand='Delta Light',domain='example.org',url=BASE+'search',name='publisher',
           scope='UK trade coverage',paths=['/'],list_format='trade_press',listing_feed=BASE+'posts')

def reply(data, headers=None, url=BASE):
    res=BytesIO(data.encode())
    res.headers=headers or {}
    res.url=url
    return res

def report(items, total=None):
    n=len(items) if total is None else total
    return reply(json.dumps(items),{'X-WP-Total':str(n),'X-WP-TotalPages':str((n+24)//25)})

def post(i):
    return dict(id=i,link=BASE+'design-roadshow/'+str(i),date_gmt='2026-04-01T12:00:00',
                title={'rendered':'Design roadshow'},
                content={'rendered':'<p>Deltalight exhibited its latest lighting designs at the design exhibition in London this spring.</p>'})

class Extended(unittest.TestCase):
    def check_feed(self, replies):
        with patch('coverage_extensions.urlopen',side_effect=replies):
            src, rows, status=fetch_source(SRC, DAY)
        track_listing(src,rows,status,{},DAY,{})
        return rows,status['coverage']

    def test_quiet(self):
        self.assertEqual(self.check_feed([report([]),report([])]),([], 'No recent activity'))

    def test_failed_alias(self):
        self.assertEqual(self.check_feed([report([]),TimeoutError()])[1],'Limited')

    def test_no_totals(self):
        self.assertEqual(self.check_feed([reply('[]'),reply('[]')])[1],'Limited')

    def test_unavailable(self):
        self.assertEqual(self.check_feed([TimeoutError()])[1],'Unavailable')

    def test_unreadable(self):
        item=post(1)
        item['content']['rendered']='<div>menu</div>'
        self.assertEqual(self.check_feed([report([item]),report([])])[1],'Limited')

    def test_paging_alias_duplicate(self):
        pages=[report([post(i) for i in range(25)],26),report([post(25)],26),report([post(25)])]
        rows,state=self.check_feed(pages)
        self.assertEqual((len(rows),state),(26,'Healthy'))
        self.assertTrue(all(r['review_status']=='needs_review' for r in rows))

    def test_sharp_drop(self):
        s=dict(status='ok',search_complete=True,items_found=0)
        track_listing(SRC,[],s,{'items_found':7},DAY,{})
        self.assertEqual(s['coverage'],'Investigate')

    def test_new_sources(self):
        base=json.loads(CONFIG.read_text())['sources']
        all_sources=base+list(extra_sources(base))+list(additional(base))
        self.assertEqual(len({(s['brand'],s['url']) for s in all_sources}),95)

    def test_maps(self):
        src=dict(SRC,url=BASE+'sitemap.xml')
        roots='Sitemap: https://untrusted.test/map.xml\nSitemap: '+BASE+'fr.xml\nSitemap: '+BASE+'en-gb.xml'
        def index(name):
            return reply('<sitemapindex><sitemap><loc>'+BASE+name+'</loc></sitemap></sitemapindex>')
        page=reply('<urlset><url><loc>'+BASE+'news/london-office-opening</loc></url></urlset>')
        with patch('content_coverage.urlopen', side_effect=[reply(roots),index('sub.xml'),index('articles.xml'),page]) as get:
            self.assertEqual(len(sitemap_links(src,{},DAY)),1)
            self.assertEqual(src['resolved_url'],BASE+'en-gb.xml')
            self.assertIn('application/xml',get.call_args.args[0].headers['Accept'])

    def test_compressed_map(self):
        import gzip
        page=reply('')
        page.write(gzip.compress(b'<urlset><url><loc>https://example.org/news/london-office-opening</loc></url></urlset>'))
        page.seek(0)
        with patch('content_coverage.urlopen',return_value=page):
            self.assertEqual(len(sitemap_links(dict(url=BASE+'map.xml.gz',domain='example.org'),{},DAY)),1)

    def test_cards(self):
        page='''<article><h2>London lighting</h2><p>Technical seminar</p><a href="/file.pdf">Download</a></article>
        <article><a href="/other.pdf">Download</a></article>
        <script type="application/ld+json">{"name":"UK lighting webinar","url":"/learn-here"}</script>'''
        rows=discover_assets(card_links(page),SRC,DAY)
        self.assertEqual(len(rows),2)
        self.assertTrue(all(not r['published_at'] for r in rows))

    def test_retry(self):
        with patch('coverage_extensions.time.sleep'),patch('coverage_extensions._open',side_effect=[
                HTTPError(BASE,429,'limited',{'Retry-After':'5'},None),reply('ok')]) as get:
            self.assertEqual(urlopen(Request(BASE)).read(),b'ok')
            self.assertEqual(get.call_count,2)

    def test_cooldown(self):
        with patch('coverage_extensions._BLOCKED',{}),patch('coverage_extensions.time.sleep'),patch('coverage_extensions._open',side_effect=HTTPError(BASE,429,'limited',{'Retry-After':'60'},None)) as get:
            with self.assertRaises(HTTPError):
                urlopen(Request(BASE))
            with self.assertRaises(ValueError):
                urlopen(Request(BASE))
            self.assertEqual(get.call_count,1)
