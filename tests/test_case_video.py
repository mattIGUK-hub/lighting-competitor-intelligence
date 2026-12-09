import unittest
from io import BytesIO
from unittest.mock import patch
from case_video import record_video_date

class CaseVideoTests(unittest.TestCase):
    link = 'https://www.youtube.com/watch?v=r5uNXYvWPls'
    page = '<footer><a href="https://youtu.be/abcdefghijk">Other</a></footer><a href="'+link+'">Watch the video</a>'

    def setUp(self):
        self.row = dict(brand='Signify', discovery_kind='project_portfolio')

    def test_linked_date(self):
        with patch('case_video.urlopen',return_value=BytesIO(b'<meta content="2026-09-22" itemprop="uploadDate">')):
            record_video_date(self.row,self.page,'2026-12-09')
        self.assertEqual(self.row['linked_video_date'],{'url':self.link,'date':'2026-09-22'})
        self.row['published_at']='2026-08-10'
        with patch('case_video.urlopen') as req:
            record_video_date(self.row,self.page,'2026-12-09')
            req.assert_not_called()
        self.assertNotIn('linked_video_date',self.row)

    def test_distinct_films(self):
        with patch('case_video.urlopen') as req:
            record_video_date(self.row,self.page+'<iframe src="https://player.vimeo.com/video/123"></iframe>','2026-12-09')
            req.assert_not_called()

    def test_vimeo(self):
        with patch('case_video.urlopen',return_value=BytesIO(b'{"video_id":123,"upload_date":"2026-01-03 10:00:00"}')):
            record_video_date(self.row,'<iframe src="https://player.vimeo.com/video/123"></iframe>','2026-12-09')
        self.assertEqual(self.row['linked_video_date']['date'],'2026-01-03')
