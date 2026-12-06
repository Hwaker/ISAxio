import unittest, tempfile, threading, json, urllib.request, urllib.error
from pathlib import Path
from datetime import datetime,timezone
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
import server as s
class ConcurrencyTests(unittest.TestCase):
    def test_two_clients(self):
        old_db,old_clock=s.DB,s.CLOCK
        with tempfile.TemporaryDirectory() as tmp:
            s.DB=Path(tmp)/'race.sqlite3';s.CLOCK=lambda:datetime(2026,9,15,9,tzinfo=timezone.utc)
            s.initialize();s.set_editor('test-editor','test-password-123')
            http=ThreadingHTTPServer(('127.0.0.1',0),s.Handler);thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start();base=f'http://127.0.0.1:{http.server_port}'
            def req(path,data=None,headers=None):
                h=dict(headers or {})
                if data is not None:h['Content-Type']='application/json'
                try:r=urllib.request.urlopen(urllib.request.Request(base+path,data=None if data is None else json.dumps(data).encode(),headers=h),timeout=20)
                except urllib.error.HTTPError as e:r=e
                with r:return r.status,json.load(r),r.headers
            try:
                barrier=threading.Barrier(2,timeout=20)
                def client(name):
                    status,d,h=req('/api/login',{'name':'test-editor','password':'test-password-123'});assert status==200
                    headers={'Cookie':h['Set-Cookie'].split(';')[0],'X-CSRF-Token':d['csrf']}
                    status,d,_=req('/api/editor',headers=headers);assert status==200
                    r=next(r for r in d['items'] if r['id']=='pub-001');payload={'expected_version':r['version'],'body':r['body']+' '+name}
                    barrier.wait();status,out,_=req('/api/editor/items/pub-001/edit',payload,headers)
                    return dict(client=name,read_version=r['version'],request=payload,status=status,response=out),headers
                with ThreadPoolExecutor(2) as pool:results=list(pool.map(client,['A','B']))
                a,b=[x[0] for x in results];self.assertEqual(sorted([a['status'],b['status']]),[200,409]);self.assertEqual(a['read_version'],b['read_version']);winner=next(x for x in (a,b) if x['status']==200);loser_headers=next(h for x,h in results if x['status']==409)
                status,d,_=req('/api/editor',headers=loser_headers);r=next(r for r in d['items'] if r['id']=='pub-001');self.assertEqual(r['body'],winner['request']['body']);self.assertEqual(r['version'],a['read_version']+1)
                status,noop,_=req('/api/editor/items/pub-001/edit',{'expected_version':r['version'],'body':r['body']},loser_headers);self.assertEqual(status,200);self.assertEqual(noop,r)
                merged=r['body']+' объединение';status,new,_=req('/api/editor/items/pub-001/edit',{'expected_version':r['version'],'body':merged},loser_headers);self.assertEqual(status,200);self.assertEqual(new['version'],r['version']+1)
                Path(__file__).with_name('benchmark').joinpath('concurrency.json').write_text(json.dumps(dict(clients=[a,b],final=r,noop={'status':200,'record':noop},merge={'status':status,'record':new}),ensure_ascii=False,indent=2),encoding='utf-8')
            finally:http.shutdown();http.server_close();thread.join();s.DB=old_db;s.CLOCK=old_clock
if __name__=='__main__':unittest.main()
