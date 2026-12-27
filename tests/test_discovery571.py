import unittest
from discovery571 import sample, recovery
from uk_context import short_case
from monitoring_dates import publication_metadata

def row(i, title='Generic'):
    return dict(id=str(i),brand='Dextra',title=title,source_type='official_website',
                source_url='https://www.dextragroup.co.uk/case-studies/port-regis-school/',
                discovery_kind='sitemap', uk_context_status='listing_page')

class Discovery571(unittest.TestCase):
    def test_detail(self):
        r=row(1)
        self.assertTrue(short_case(r))
        for suffix in ['','page','/page/2','all','index.html','2']:
            self.assertFalse(short_case(dict(r,source_url='https://example.org/case-studies/'+suffix)))
        self.assertFalse(short_case(dict(r,source_type='trade_press')))
    def test_rotation(self):
        rows=[row(i) for i in range(10)] + [row(i,'University of Cambridge') for i in range(10,20)]
        picked=sample(rows,6)
        self.assertEqual(len(picked),6)
        self.assertIn(rows[0],picked)
        self.assertIn(rows[10],picked)
        self.assertEqual(sample([row(1),row(9,'Port Regis School')],6)[0]['id'],'9')
    def test_recovery(self):
        rows=[row(i) for i in range(100)]
        self.assertEqual(len(recovery(rows)),84)
        self.assertFalse(recovery([dict(row(1),rechecked571='done')]))
    def test_date(self):
        page='<h1>University of Cambridge</h1><h2>Highlighting a modern classic</h2><p>11.10.2019</p>'
        self.assertIsNone(publication_metadata(page)[0])
        self.assertEqual(publication_metadata(page,True)[0],'2019-10-11')
        self.assertIsNone(publication_metadata(page+'<meta name="dcterms.issued" content="2026-01-01">',True)[0])
        self.assertIsNone(publication_metadata('<time class="dt-updated" datetime="2026-12-27"></time>')[0])
        self.assertEqual(publication_metadata('<time class="dt-published" datetime="2026-05-03"></time>')[0],'2026-05-03')
