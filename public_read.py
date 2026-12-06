from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs, unquote, urlunsplit
from datetime import datetime, timezone
from decimal import Decimal
import json, unicodedata, re, argparse
ROOT=Path(__file__).resolve().parent
FIELDS='id kind slug title summary author topics published_at event_start event_end source_url'.split()
KINDS={'publication','news','event'}; TOPICS={'education','history','values','society'}
def instant(value):
    # Compare exact fractional seconds, including more than six digits.
    m=re.fullmatch(r'(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d+))?(Z|[+-]\d{2}:\d{2})',value)
    if not m:raise ValueError('Invalid timestamp')
    base=datetime.fromisoformat(m[1]+m[3].replace('Z','+00:00')).astimezone(timezone.utc)
    return base,Decimal('0.'+(m[2] or '0'))
def tokens(s):
    groups=[]; cur=''
    for c in s.lower().replace('ё','е'):
        if unicodedata.category(c).startswith('L') or unicodedata.category(c)=='Nd': cur+=c
        elif cur: groups.append(cur); cur=''
    return set(groups+([cur] if cur else []))
def integer(v, upper=None):
    if not re.fullmatch(r'[0-9]+',str(v)): raise ValueError('Некорректный номер или размер страницы')
    n=int(v)
    if n<1 or (upper and n>upper): raise ValueError('Некорректный номер или размер страницы')
    return n
def projection(r,detail=False):
    return {k:r[k] for k in FIELDS+(['body'] if detail else [])}
def list_records(rows,q='',kind=None,topic=None,page=1,page_size=10):
    page=integer(page); page_size=integer(page_size,50)
    if kind is not None and kind not in KINDS: raise ValueError('Неизвестный тип')
    if topic is not None and topic not in TOPICS: raise ValueError('Неизвестная тема')
    wanted=tokens(q)
    found=[r for r in rows if r['status']=='published' and (kind is None or r['kind']==kind) and (topic is None or topic in r['topics']) and wanted <= tokens(' '.join(r[k] for k in ('title','summary','body')))]
    found.sort(key=lambda r:r['id']); found.sort(key=lambda r:instant(r['published_at']),reverse=True)
    return {'total':len(found),'public_total':sum(r['status']=='published' for r in rows),'items':[projection(r) for r in found[(page-1)*page_size:page*page_size]],'page':page,'page_size':page_size}
def detail_record(rows,slug):
    return next((projection(r,True) for r in rows if r['status']=='published' and r['slug']==slug),None)
class Handler(BaseHTTPRequestHandler):
    def send_data(self,status,data,ctype='application/json; charset=utf-8'):
        if not isinstance(data,bytes): data=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status); self.send_header('Content-Type',ctype); self.send_header('Content-Length',str(len(data))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        u=urlsplit(self.path)
        if u.path in ('/','/style.css','/app.js'):
            filename,ctype={'/':('index.html','text/html'),'/style.css':('style.css','text/css'),'/app.js':('app.js','text/javascript')}[u.path]
            return self.send_data(200,(ROOT/'public'/filename).read_bytes(),ctype+'; charset=utf-8')
        if not (u.path=='/api/items' or u.path.startswith('/api/items/')): return self.send_data(404,{'error':'Страница не найдена'})
        try: rows=json.loads((ROOT/'data/content_seed.json').read_text(encoding='utf-8'))
        except (OSError,ValueError): return self.send_data(503,{'error':'Источник данных недоступен'})
        if u.path=='/api/items':
            try:
                params=parse_qs(u.query,keep_blank_values=True)
                if any(len(v)!=1 for v in params.values()): raise ValueError('Повтор параметра')
                result=list_records(rows,**{k:v[0] for k,v in params.items()})
                return self.send_data(200,result)
            except (ValueError,TypeError) as e: return self.send_data(400,{'error':str(e)})
        result=detail_record(rows,unquote(u.path.removeprefix('/api/items/')))
        return self.send_data(200 if result else 404,result or {'error':'Запись не найдена'})
def main():
    p=argparse.ArgumentParser(); p.add_argument('--port',type=int,default=8000); a=p.parse_args(); print(f'http://127.0.0.1:{a.port}/',flush=True); ThreadingHTTPServer(('127.0.0.1',a.port),Handler).serve_forever()
if __name__=='__main__': main()
