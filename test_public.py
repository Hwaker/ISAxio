import json, unittest, threading, urllib.request, urllib.error, urllib.parse
from http.server import ThreadingHTTPServer
from server import ROOT, Handler, list_records, detail_record, tokens
ROWS=json.loads((ROOT/'data/content_seed.json').read_text(encoding='utf-8')); EXPECT=json.loads((ROOT/'data/expected_public.json').read_text(encoding='utf-8'))
class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import server,tempfile
        cls.tmp=tempfile.TemporaryDirectory(); server.DB=__import__("pathlib").Path(cls.tmp.name)/"test.sqlite3"; server.initialize()
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),Handler); threading.Thread(target=cls.server.serve_forever,daemon=True).start(); cls.base=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls): cls.server.shutdown(); cls.server.server_close(); cls.tmp.cleanup()
    def request(self,path):
        try: r=urllib.request.urlopen(self.base+path)
        except urllib.error.HTTPError as e: r=e
        with r: return r.status,json.load(r)
    def test_list_vectors(self):
        for c in EXPECT['list_cases']:
            with self.subTest(c=c['name']):
                status,r=self.request('/api/items?'+urllib.parse.urlencode(c['query'])); e=c['expected']; self.assertEqual(status,e['http_status']);
                if status==200:
                    self.assertEqual(r['total'],e['total']); self.assertEqual([x['id'] for x in r['items']],e['ids']); self.assertTrue(all(set(x)==set(EXPECT['public_projection']['list_fields']) for x in r['items']))
    def test_detail_vectors(self):
        for c in EXPECT['detail_cases']:
            with self.subTest(c=c['name']):
                status,r=self.request('/api/items/'+c['slug']); e=c['expected']; self.assertEqual(status,e['http_status']);
                if status==200: self.assertEqual(r['id'],e['id']); self.assertEqual(set(r),set(EXPECT['public_projection']['detail_fields']))
    def test_equal_instants(self):
        a=dict(ROWS[0],id='b',published_at='2026-09-01T15:00:00+03:00'); b=dict(ROWS[0],id='a',published_at='2026-09-01T12:00:00Z'); self.assertEqual([x['id'] for x in list_records([a,b])['items']],['a','b'])
    def test_order_independence(self): self.assertEqual(list_records(ROWS),list_records(ROWS[::-1]))
    def test_empty_query(self): self.assertEqual(list_records(ROWS,q='---'),list_records(ROWS))
    def test_no_match(self): self.assertEqual(list_records(ROWS,q='несуществующийтокен')['total'],0)
    def test_long_title(self):
        a=dict(ROWS[0],title='Длинный заголовок '*100); self.assertEqual(list_records([a])['items'][0]['title'],a['title'])
    def test_tokens(self): self.assertEqual(tokens('ЁЖ_ёж-123 ²'),{'еж','123'})
    def test_private_path(self): self.assertEqual(self.request('/data/content_seed.json')[0],404)
    def test_empty_source(self): self.assertEqual(list_records([])['public_total'],0)
if __name__=='__main__': unittest.main(verbosity=2)
