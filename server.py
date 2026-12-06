from public_read import *
import sqlite3, os, secrets, getpass, hashlib, hmac, time
from datetime import timezone
from contextlib import contextmanager
from http.cookies import SimpleCookie
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from jsonschema import Draft202012Validator, FormatChecker
DB=Path(os.environ.get('AXIOLOGY_DB', ROOT/'content.sqlite3'))
CLOCK=lambda:datetime.now(timezone.utc)
SCHEMA=json.loads((ROOT/'data/content_schema.json').read_text(encoding='utf-8'))
VALIDATOR=Draft202012Validator({'$defs':SCHEMA['$defs'],'$ref':'#/$defs/ContentItem'},format_checker=FormatChecker())
EDITABLE=set('kind slug title summary body author topics event_start event_end source_url'.split())
PH=PasswordHasher(); TTL=3600
class ApiError(Exception):
    def __init__(self,status,msg): self.status=status; super().__init__(msg)
@contextmanager
def tx(write=False):
    c=sqlite3.connect(DB,timeout=10); c.row_factory=sqlite3.Row
    try:
        if write:c.execute('BEGIN IMMEDIATE')
        yield c; c.commit()
    except BaseException:c.rollback(); raise
    finally:c.close()
from validation import diagnostics
def validate(r):
    errors=diagnostics([r])
    if errors:raise ApiError(400,'; '.join(x['path']+': '+x['code']+' — '+x['description'] for x in errors))
def put(c,r,create=False):
    validate(r)
    try:
        if create:c.execute('INSERT INTO content VALUES (?,?,?,?)',(r['id'],r['slug'],r['status'],json.dumps(r,ensure_ascii=False)))
        else:c.execute('UPDATE content SET slug=?, status=?, payload=? WHERE id=?',(r['slug'],r['status'],json.dumps(r,ensure_ascii=False),r['id']))
    except sqlite3.IntegrityError:raise ApiError(400,'id/slug: значение уже существует')
def initialize():
    with tx(True) as c:
        c.execute('CREATE TABLE IF NOT EXISTS content(id TEXT PRIMARY KEY,slug TEXT UNIQUE NOT NULL,status TEXT NOT NULL,payload TEXT NOT NULL)')
        c.execute('CREATE TABLE IF NOT EXISTS editor(name TEXT PRIMARY KEY,password TEXT NOT NULL)')
        c.execute('CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,csrf TEXT NOT NULL,expires INTEGER NOT NULL)')
        c.execute('CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY)')
        if not c.execute("SELECT 1 FROM settings WHERE key='seeded'").fetchone():
            for r in json.loads((ROOT/'data/content_seed.json').read_text(encoding='utf-8')):put(c,r,True)
            c.execute("INSERT INTO settings VALUES ('seeded')")
def set_editor(name,password):
    if not name or len(password)<12:raise ValueError('Пароль: минимум 12 символов')
    with tx(True) as c:
        c.execute('DELETE FROM sessions'); c.execute('DELETE FROM editor'); c.execute('INSERT INTO editor VALUES (?,?)',(name,PH.hash(password)))
def rows(c,public=False):return [json.loads(x[0]) for x in c.execute('SELECT payload FROM content'+(" WHERE status='published'" if public else ''))]
def stamp():return CLOCK().isoformat().replace('+00:00','Z')
def mutate(c,action,data,rid=None):
    if action=='create':
        if set(data)!=EDITABLE:raise ApiError(400,'Требуются все редактируемые поля')
        now=stamp(); r=dict(data,id=secrets.token_hex(16),status='draft',version=1,created_at=now,updated_at=now,published_at=None); put(c,r,True); return r
    x=c.execute('SELECT payload FROM content WHERE id=?',(rid,)).fetchone()
    if not x:raise ApiError(404,'Запись не найдена')
    r=json.loads(x[0]); v=data.get('expected_version')
    if type(v)!=int or v<1:raise ApiError(400,'expected_version: требуется целое число')
    if v!=r['version']:raise ApiError(409,'Запись изменена; обновите список')
    old=r.copy()
    if action=='edit':
        if set(data)-EDITABLE-{'expected_version'}:raise ApiError(400,'Неизвестное поле')
        r.update({k:v for k,v in data.items() if k in EDITABLE})
        if isinstance(r['topics'],list) and all(isinstance(t,str) for t in r['topics']) and sorted(r['topics'])==sorted(old['topics']):r['topics']=old['topics']
    else:
        if set(data)!={'expected_version'}:raise ApiError(400,'Лишние поля')
        transitions={'publish':('draft','published'),'archive':('published','archived'),'restore':('archived','draft')}
        if action not in transitions or r['status']!=transitions[action][0]:raise ApiError(400,'Недопустимый переход')
        r['status']=transitions[action][1]
        if action=='publish':r['published_at']=stamp()
        if action=='restore':r['published_at']=None
    if r!=old:r['version']+=1; r['updated_at']=stamp()
    put(c,r);return r
class Handler(BaseHTTPRequestHandler):
    def send_data(self,status,data,ctype='application/json; charset=utf-8',cookie=None):
        if not isinstance(data,bytes):data=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Security-Policy',"default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        if cookie:self.send_header('Set-Cookie',cookie)
        self.end_headers();self.wfile.write(data)
    def token(self):
        try:
            cookie=SimpleCookie(self.headers.get('Cookie',''));return hashlib.sha256(cookie['session'].value.encode()).hexdigest()
        except (KeyError,ValueError):return ''
    def auth(self,c,csrf=False):
        s=c.execute('SELECT csrf FROM sessions WHERE token=? AND expires>?',(self.token(),int(time.time()))).fetchone()
        if not s:raise ApiError(401,'Требуется вход')
        if csrf and not hmac.compare_digest(s['csrf'].encode('utf-8'),self.headers.get('X-CSRF-Token','').encode('utf-8')):raise ApiError(403,'CSRF: неверный токен')
        return s['csrf']
    def body(self):
        if self.headers.get_content_type()!='application/json':raise ApiError(400,'Требуется JSON')
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=200000:raise ValueError()
            d=json.loads(self.rfile.read(n));assert isinstance(d,dict);return d
        except (ValueError,AssertionError):raise ApiError(400,'Некорректный JSON')
    def route(self,method):
        if self.headers.get('Host','').split(':')[0] not in ('127.0.0.1','localhost'):raise ApiError(400,'Допустим только локальный адрес')
        u=urlsplit(self.path); path=u.path
        files={'/':('index.html','text/html'),'/style.css':('style.css','text/css'),'/app.js':('app.js','text/javascript'),'/editor':('editor.html','text/html'),'/editor.js':('editor.js','text/javascript')}
        if method=='GET' and path in files:
            f,t=files[path];return self.send_data(200,(ROOT/'public'/f).read_bytes(),t+'; charset=utf-8')
        if method=='GET' and (path=='/api/items' or path.startswith('/api/items/')):
            with tx() as c:rs=rows(c,True)
            if path=='/api/items':
                p=parse_qs(u.query,keep_blank_values=True)
                if any(len(v)!=1 for v in p.values()):raise ApiError(400,'Повтор параметра')
                try:return self.send_data(200,list_records(rs,**{k:v[0] for k,v in p.items()}))
                except (ValueError,TypeError) as e:raise ApiError(400,str(e))
            r=detail_record(rs,unquote(path.removeprefix('/api/items/')))
            return self.send_data(200 if r else 404,r or {'error':'Запись не найдена'})
        if path=='/api/login' and method=='POST':
            origin=self.headers.get('Origin')
            if origin and origin!='http://'+self.headers.get('Host',''):raise ApiError(403,'Недопустимый Origin')
            d=self.body()
            if not all(isinstance(d.get(k),str) for k in ('name','password')):raise ApiError(400,'Введите имя и пароль')
            with tx(True) as c:
                x=c.execute('SELECT password FROM editor WHERE name=?',(d['name'],)).fetchone()
                try:ok=x and PH.verify(x[0],d['password'])
                except (VerificationError,InvalidHashError):ok=False
                if not ok:raise ApiError(401,'Неверное имя или пароль')
                token=secrets.token_urlsafe(32); csrf=secrets.token_urlsafe(32)
                c.execute('DELETE FROM sessions WHERE token=? OR expires<=?',(self.token(),int(time.time())))
                c.execute('INSERT INTO sessions VALUES (?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),csrf,int(time.time())+TTL))
            return self.send_data(200,{'csrf':csrf},cookie=f'session={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={TTL}')
        if path.startswith('/api/editor'):
            with tx(method!='GET') as c:
                csrf=self.auth(c,method!='GET')
                if method=='GET' and path=='/api/editor':return self.send_data(200,{'csrf':csrf,'items':rows(c)})
                if method=='POST' and path=='/api/editor/logout':
                    c.execute('DELETE FROM sessions WHERE token=?',(self.token(),));result={'ok':True};cookie='session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0'
                elif method=='POST' and path=='/api/editor/items':result=mutate(c,'create',self.body());cookie=None
                elif method=='POST' and (m:=re.fullmatch(r'/api/editor/items/([A-Za-z0-9_-]+)/(edit|publish|archive|restore)',path)):result=mutate(c,m[2],self.body(),m[1]);cookie=None
                else:raise ApiError(404,'Маршрут не найден')
            return self.send_data(201 if path=='/api/editor/items' else 200,result,cookie=cookie)
        raise ApiError(404,'Страница не найдена')
    def handle_method(self,method):
        try:self.route(method)
        except ApiError as e:self.send_data(e.status,{'error':str(e)})
        except sqlite3.Error:self.send_data(503,{'error':'Хранилище недоступно'})
    def do_GET(self):self.handle_method('GET')
    def do_POST(self):self.handle_method('POST')
def main():
    p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=8000);p.add_argument('--init',action='store_true');p.add_argument('--create-editor',action='store_true');a=p.parse_args();initialize()
    if a.create_editor:
        name=input('Имя редактора: ');password=getpass.getpass('Пароль: ');set_editor(name,password);return
    if a.init:return
    print(f'http://127.0.0.1:{a.port}/',flush=True);ThreadingHTTPServer(('127.0.0.1',a.port),Handler).serve_forever()
if __name__=='__main__':main()
