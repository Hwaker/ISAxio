import unittest,tempfile,json,hashlib,copy
from pathlib import Path
from datetime import datetime,timezone
from collections import Counter
import server as s
from import_content import import_file
from validation import diagnostics
D=Path(__file__).parent/'data'; E=Path(__file__).parent/'evidence'
def load(p):return json.loads(p.read_text(encoding='utf-8'))
def dump(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf-8')
def key(x):return (x.get('index0',x.get('index')),x['id'],x['path'],x['code'])
def snapshot():
    with s.tx() as c:return sorted(s.rows(c),key=lambda r:r['id'])
def digest(r):return hashlib.sha256(json.dumps(r,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode('utf-8')).hexdigest()
class ImportTests(unittest.TestCase):
    def test_protocol(self):
        E.mkdir(exist_ok=True); log=[]
        with tempfile.TemporaryDirectory() as td:
            old=s.DB;s.DB=Path(td)/'test.sqlite3';s.CLOCK=lambda:datetime(2026,9,15,9,tzinfo=timezone.utc)
            try:
                s.initialize();s.set_editor('test-editor','test-password-123')
                with s.tx() as c:auth=[tuple(x) for x in c.execute('SELECT * FROM editor')]
                seed=load(D/'content_seed.json');target=sorted(seed,key=lambda r:r['id'])
                # Start from a genuinely different valid set.
                initial=copy.deepcopy(seed);initial[0]['title']='Начальное состояние';dump(Path(td)/'initial.json',initial);self.assertTrue(import_file(Path(td)/'initial.json')['ok'])
                def run(name,p,ok,fail=False):
                    before=snapshot();result=import_file(p,_fail=fail);after=snapshot();self.assertEqual(result['ok'],ok)
                    if not ok:self.assertEqual(before,after)
                    with s.tx() as c:
                        self.assertEqual(auth,[tuple(x) for x in c.execute('SELECT * FROM editor')]);self.assertTrue(s.PH.verify(c.execute('SELECT password FROM editor').fetchone()[0],'test-password-123'))
                    log.append(dict(case=name,input=str(p.name),before=digest(before),after=digest(after),count_before=len(before),count_after=len(after),same=before==after,auth_unchanged=True,response=result));dump(E/'import_protocol.json',log);dump(E/(name+'_before.json'),before);dump(E/(name+'_after.json'),after);return result
                run('valid',D/'content_seed.json',True);self.assertEqual(snapshot(),target);self.assertEqual(Counter(r['status'] for r in snapshot()),{'published':12,'draft':4,'archived':2})
                run('repeat',D/'content_seed.json',True);self.assertEqual(snapshot(),target)
                bad=run('invalid',D/'content_invalid.json',False);self.assertEqual(Counter(map(key,bad['errors'])),Counter(map(key,load(D/'expected_validation.json')['errors'])))
                run('rollback',Path(td)/'initial.json',False,True)
                p=E/'truncated.json';p.write_text('[{"id":',encoding='utf-8');self.assertEqual(run('truncated',p,False)['code'],'JSON_PARSE')
                p=E/'duplicate.json';dump(p,[seed[0],dict(seed[1],id=seed[0]['id'])]);self.assertEqual(run('duplicate',p,False)['errors'][0]['code'],'ID_DUPLICATE')
                ev=next(r for r in seed if r['kind']=='event');p=E/'equal_dates.json';dump(p,[dict(ev,event_end=ev['event_start'])]);self.assertEqual(run('equal_dates',p,False)['errors'][0]['code'],'EVENT_TIME_ORDER')
                dump(E/'rollback_input.json',initial)
                # Public contract after successful seed import.
                expected=load(D/'expected_public.json')
                for case in expected['list_cases']:
                    exp=case['expected']
                    if exp['http_status']==200:
                        a=s.list_records(snapshot(),**case['query']);self.assertEqual((a['total'],[r['id'] for r in a['items']]),(exp['total'],exp['ids']))
                    else:
                        with self.assertRaises((ValueError,TypeError)):s.list_records(snapshot(),**case['query'])
                for case in expected['detail_cases']:
                    r=s.detail_record(snapshot(),case['slug']);self.assertEqual(200 if r else 404,case['expected']['http_status'])
                    if r:self.assertEqual(r['id'],case['expected']['id'])
                run('corrected',D/'content_corrected.json',True);self.assertEqual(snapshot(),sorted(load(D/'content_corrected.json'),key=lambda r:r['id']))
                run('sources',D/'content_real.json',True);self.assertEqual(len(snapshot()),3)
                # Actual login HTTP after rollback/corrected imports.
                import threading,urllib.request
                http=s.ThreadingHTTPServer(('127.0.0.1',0),s.Handler);t=threading.Thread(target=http.serve_forever,daemon=True);t.start()
                try:
                    req=urllib.request.Request(f'http://127.0.0.1:{http.server_port}/api/login',data=json.dumps({'name':'test-editor','password':'test-password-123'}).encode(),headers={'Content-Type':'application/json'})
                    with urllib.request.urlopen(req) as resp:self.assertEqual(resp.status,200)
                finally:http.shutdown();http.server_close();t.join()
            finally:s.DB=old
    def test_extra_types(self):
        r=load(D/'content_seed.json')[0]
        for field,value in [('version',1.0),('title',None),('topics',{}),('created_at','2026-02-30T12:00:00Z'),('source_url','https://:80'),('id','')]:
            with self.subTest(field=field):self.assertTrue(diagnostics([dict(r,**{field:value})]))
        self.assertTrue(diagnostics({}));self.assertEqual(diagnostics([r]),[])
if __name__=='__main__':unittest.main(verbosity=2)
