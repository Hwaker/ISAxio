"""Local operator tool; requires filesystem access to the database."""
import argparse,json,sys,sqlite3
from pathlib import Path
import server
from validation import diagnostics

def import_file(path, *, _fail=False):
    try:
        data=json.loads(Path(path).read_text(encoding='utf-8'),parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
    except (UnicodeError,ValueError,OSError) as e:
        return {'ok':False,'code':'FILE_READ' if isinstance(e,OSError) else 'JSON_PARSE','description':str(e)}
    errors=diagnostics(data)
    if errors:return {'ok':False,'code':'VALIDATION','errors':errors}
    try:
        with server.tx(True) as c:
            c.execute('DELETE FROM content')
            for r in data:server.put(c,r,True)
            if _fail:raise RuntimeError('TEST_ROLLBACK')
        return {'ok':True,'count':len(data)}
    except (RuntimeError,sqlite3.Error,server.ApiError) as e:return {'ok':False,'code':'ROLLBACK','description':str(e)}

def main():
    p=argparse.ArgumentParser(description='Полная замена содержания; остановите сервер и сохраните резервную копию.');p.add_argument('file',type=Path);p.add_argument('--db',type=Path);a=p.parse_args()
    if a.db:server.DB=a.db
    server.initialize(); result=import_file(a.file);print(json.dumps(result,ensure_ascii=False,indent=2));return 0 if result['ok'] else 1
if __name__=='__main__':sys.exit(main())
