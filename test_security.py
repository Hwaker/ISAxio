import json, unittest
from test_editor import EditorTests
from public_read import FIELDS
import server as s

class SecurityTests(EditorTests):
    # Reuse fixture and helpers, but do not duplicate inherited tests.
    def snapshot(self):
        with s.tx() as c:return sorted(s.rows(c),key=lambda r:r['id'])
    def denied(self,path,data,code=401,**kw):
        before=self.snapshot();self.assertEqual(self.req(path,data,**kw)[0],code);self.assertEqual(self.snapshot(),before)
    def test_anon_create(self):self.denied('/api/editor/items',self.data())
    def test_anon_edit(self):self.denied('/api/editor/items/pub-001/edit',{'expected_version':1,'title':'Changed'})
    def test_anon_publish(self):
        r=next(r for r in self.snapshot() if r['status']=='draft');self.denied('/api/editor/items/'+r['id']+'/publish',{'expected_version':r['version']})
    def test_logout_replay(self):
        self.login();old=self.cookie;self.req('/api/editor/logout',{});self.cookie=old;self.denied('/api/editor/items',self.data())
    def test_csrf(self):
        self.login();self.denied('/api/editor/items',self.data(),403,csrf=False);self.csrf='wrong';self.denied('/api/editor/items',self.data(),403)
    def test_csrf_non_ascii(self):
        self.login();self.csrf="é";self.denied("/api/editor/items",self.data(),403)
    def test_public_visibility(self):
        st,d=self.req('/api/items?page_size=50');self.assertEqual((st,d['total']),(200,12));self.assertEqual({x['id'] for x in d['items']},{x['id'] for x in self.snapshot() if x['status']=='published'})
    def test_hidden_details(self):
        for r in self.snapshot():
            if r['status']!='published':self.assertEqual(self.req('/api/items/'+r['slug']),(404,{'error':'Запись не найдена'}))
        self.assertEqual(self.req('/api/items/not-found')[0],404)
    def test_projection(self):
        r=next(r for r in self.snapshot() if r['status']=='published');st,d=self.req('/api/items/'+r['slug']);self.assertEqual(st,200);self.assertEqual(set(d),set(FIELDS+['body']))
    def test_pages(self):
        for q in ['page=0','page=1.5','page_size=51']:self.assertEqual(self.req('/api/items?'+q)[0],400)
        st,d=self.req('/api/items?page=99');self.assertEqual((st,d['total'],d['items']),(200,12,[]))
    def test_invalid_title(self):
        self.login();r=self.create();self.denied('/api/editor/items/'+r['id']+'/edit',{'expected_version':r['version'],'title':' '},400)
    def test_stale(self):
        self.login();r=self.create();self.assertEqual(self.action(r,'edit',title='New')[0],200);self.denied('/api/editor/items/'+r['id']+'/edit',{'expected_version':r['version'],'title':'Old'},409)
    def test_event_interval(self):
        self.login();r=self.create(kind='event',event_start='2020-01-01T12:00:00Z',event_end='2020-01-01T13:00:00Z');self.denied('/api/editor/items/'+r['id']+'/edit',{'expected_version':r['version'],'event_end':r['event_start']},400)
    def test_text_payload(self):
        self.login();r=self.create(body='<img src=x onerror=alert(1)>');self.assertEqual(self.action(r,'publish')[0],200);self.assertEqual(self.req('/api/items/'+r['slug'],auth=False)[1]['body'],r['body'])
    def test_private_files(self):
        for p in ['/data/content_seed.json','/content.sqlite3','/server.py','/api/import']:self.assertEqual(self.req(p)[0],404)

# Select only methods defined in this module; original regression suite is separate.
def load_tests(loader,tests,pattern):
    return unittest.TestSuite(SecurityTests(n) for n in sorted(SecurityTests.__dict__) if n.startswith('test_'))
