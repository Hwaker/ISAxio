import unittest, tempfile, threading, json, urllib.request, urllib.error, subprocess, sys, os, time
from pathlib import Path
from http.server import ThreadingHTTPServer
from datetime import datetime,timezone
import server as s
class EditorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.db=Path(self.tmp.name)/'test.sqlite3';s.DB=self.db;s.initialize();s.set_editor('test-editor','test-password-123');s.CLOCK=lambda:datetime(2026,12,5,12,tzinfo=timezone.utc);self.start();self.cookie='';self.csrf=''
    def start(self):
        self.http=ThreadingHTTPServer(('127.0.0.1',0),s.Handler);self.thread=threading.Thread(target=self.http.serve_forever,daemon=True);self.thread.start();self.base=f'http://127.0.0.1:{self.http.server_port}'
    def stop(self):self.http.shutdown();self.http.server_close();self.thread.join()
    def tearDown(self):self.stop();self.tmp.cleanup()
    def req(self,path,d=None,auth=True,csrf=True):
        h={};
        if auth and self.cookie:h['Cookie']=self.cookie
        if csrf and self.csrf:h['X-CSRF-Token']=self.csrf
        if d is not None:h['Content-Type']='application/json'
        try:r=urllib.request.urlopen(urllib.request.Request(self.base+path,data=None if d is None else json.dumps(d).encode(),headers=h))
        except urllib.error.HTTPError as e:r=e
        with r:
            if r.headers.get('Set-Cookie'):self.cookie=r.headers['Set-Cookie'].split(';')[0]
            return r.status,json.load(r)
    def login(self):
        st,d=self.req('/api/login',{'name':'test-editor','password':'test-password-123'});self.assertEqual(st,200);self.csrf=d['csrf']
    def data(self,**kw):return dict(kind='publication',slug='cycle-test',title='Проверка',summary='Аннотация',body='<script>alert(1)</script>',author='',topics=['values'],event_start=None,event_end=None,source_url='',**{})|kw
    def create(self,**kw):
        st,r=self.req('/api/editor/items',self.data(**kw));self.assertEqual(st,201);return r
    def action(self,r,act,**kw):return self.req('/api/editor/items/'+r['id']+'/'+act,{'expected_version':r['version']}|kw)
    def test_access(self):
        self.assertEqual(self.req('/api/editor')[0],401)
        for p in ['items','logout']+[f'items/pub-001/{a}' for a in ['edit','publish','archive','restore']]:self.assertEqual(self.req('/api/editor/'+p,{})[0],401)
        self.assertEqual(self.req('/api/login',{'name':'test-editor','password':'wrong'})[0],401);self.login();old=self.cookie
        self.assertEqual(self.req('/api/editor/items',self.data(),csrf=False)[0],403)
        self.assertEqual(self.req('/api/editor/logout',{})[0],200);self.cookie=old;self.assertEqual(self.req('/api/editor/items',self.data())[0],401)
    def test_cycle_restart(self):
        self.login();r=self.create();self.assertEqual((r['status'],r['version'],r['published_at']),('draft',1,None));self.assertEqual(self.req('/api/items/cycle-test',auth=False)[0],404)
        self.assertEqual(self.action(r,'edit',title=' ')[0],400);self.assertEqual(self.req('/api/editor')[1]['items'][-1],r)
        st,r=self.action(r,'edit',title='Исправлено');self.assertEqual((st,r['version']),(200,2));st,r=self.action(r,'publish');self.assertEqual((st,r['version'],r['published_at']),(200,3,'2026-12-05T12:00:00Z'))
        st,p=self.req('/api/items/cycle-test',auth=False);self.assertEqual((st,p['body']),(200,'<script>alert(1)</script>'));self.assertNotIn('version',p);self.assertIn(r['id'],[x['id'] for x in self.req('/api/items?page_size=50',auth=False)[1]['items']]);st,a=self.action(r,'archive');self.assertEqual((st,a['version'],a['published_at']),(200,4,r['published_at']));self.assertEqual(self.req('/api/items/cycle-test',auth=False)[0],404)
        self.stop();s.initialize();self.start();self.assertEqual(self.req('/api/items/cycle-test',auth=False)[0],404);self.assertEqual(next(x for x in self.req('/api/editor')[1]['items'] if x['id']==a['id']),a);st,d=self.action(a,'restore');self.assertEqual((st,d['status'],d['version'],d['published_at']),(200,'draft',5,None))
    def test_versions(self):
        self.login();r=self.create();self.assertEqual(self.action(r,'edit',title=r['title']),(200,r));st,n=self.action(r,'edit',title='Новый');self.assertEqual((st,n['version']),(200,2));self.assertEqual(self.action(r,'edit',title='Новый')[0],409);self.assertEqual(self.action(n,'archive')[0],400);self.assertEqual(self.action(n,'edit',title='Новый'),(200,n))
    def test_validation(self):
        self.login();r=self.create();base=self.req('/api/editor')[1]['items'];
        for i,kw in enumerate([{'slug':'cycle-test'},{'title':' '},{'topics':['values','values']},{'source_url':'javascript:alert(1)'},{'kind':'event'},{'kind':'event','event_start':'2020-01-01T12:00:00Z','event_end':'2020-01-01T15:00:00+03:00'},{'event_start':'2020-01-01T12:00:00Z'},{'event_start':'2020-02-30T12:00:00Z'},{'kind':'bad'},{'author':None}]):
            with self.subTest(i=i):self.assertEqual(self.req('/api/editor/items',self.data(slug='bad-'+str(i))|kw)[0],400)
        self.assertEqual(self.req('/api/editor')[1]['items'],base);self.create(slug='past',kind='event',event_start='2020-01-01T12:00:00Z',event_end='2020-01-01T16:00:00+03:00')
    def test_process_restart(self):
        self.login();r=self.create();st,r=self.action(r,'publish');self.assertEqual(st,200)
        import socket
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        original=self.base;self.base=f'http://127.0.0.1:{port}'
        try:
            for _ in range(2):
                proc=subprocess.Popen([sys.executable,'server.py','--port',str(port)],env=os.environ|{'AXIOLOGY_DB':str(self.db)},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                try:
                    for attempt in range(100):
                        try:st,p=self.req('/api/items/cycle-test',auth=False);break
                        except OSError:time.sleep(.05)
                    else:self.fail('Server did not start')
                    self.assertEqual((st,p['id']),(200,r['id']));self.assertEqual(next(x for x in self.req('/api/editor')[1]['items'] if x['id']==r['id']),r)
                finally:proc.terminate();proc.wait(timeout=10)
        finally:self.base=original

if __name__=='__main__':unittest.main(verbosity=2)
