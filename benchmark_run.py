import csv,json,random,statistics,math,platform,sys,time,os,importlib.metadata
from pathlib import Path
from datetime import datetime
from public_read import list_records
from indexed_read import SearchIndex
ROOT=Path(__file__).resolve().parent; OUT=ROOT/'benchmark'
def load(p):return json.loads(p.read_text(encoding='utf-8'))
def save(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8')
QUERY=dict(q='ценности',kind='publication',topic='values',page=1,page_size=10)
FIELDS='id kind slug title summary author topics published_at event_start event_end source_url'.split()
# Independent oracle: determine matching base records using the supplied acceptance vectors for empty/search queries,
# and independent Unicode-category token scanner for custom query; expand generator multiplicities, not generated rows.
import unicodedata
def words(s):
    a=[];cur=[]
    for c in s.lower().replace('ё','е'):
        if unicodedata.category(c)[0]=='L' or c.isdecimal():cur.append(c)
        elif cur:a.append(''.join(cur));cur=[]
    if cur:a.append(''.join(cur))
    return set(a)
def oracle(base,order,n,params):
    q=words(params.get('q','')); kind=params.get('kind');topic=params.get('topic');p=params.get('page',1);size=params.get('page_size',10)
    allowed={r['id'] for r in base.values() if (kind is None or r['kind']==kind) and (topic is None or topic in r['topics']) and q<=set.union(*(words(r[k]) for k in ('title','summary','body')))}
    # All generator base timestamps have at most microsecond resolution.
    ids=[i for i in range(n) if order[i%len(order)] in allowed]
    ids.sort(key=lambda i:datetime.fromisoformat(base[order[i%len(order)]]['published_at'].replace('Z','+00:00')),reverse=True)
    items=[]
    for i in ids[(p-1)*size:p*size]:
        r=base[order[i%len(order)]];item={k:r[k] for k in FIELDS};item.update(id=f'benchmark-{i+1:06d}',slug=f'bench-{i+1:06d}-{r["slug"]}');items.append(item)
    return dict(total=len(ids),public_total=n,items=items,page=p,page_size=size)
def main():
    base={r['id']:r for r in load(ROOT/'data/content_seed.json') if r['status']=='published'};order=sorted(base);random.Random(424242).shuffle(order)
    measurements=[];summary=[];proof=[]
    for n in (100,1000,10000):
        rows=load(OUT/f'benchmark_{n}.json');meta=load(OUT/f'benchmark_{n}.meta.json');assert order==meta['base_public_order']
        t=time.perf_counter_ns();idx=SearchIndex(rows);build=(time.perf_counter_ns()-t)/1e6
        cases=[QUERY,{},dict(q='неизвестныйтокен'),dict(kind='event',topic='education'),dict(page=math.ceil(n/10)),dict(page=math.ceil(n/10)+1)]
        for params in cases:
            expected=oracle(base,order,n,params);a=list_records(rows,**params);b=idx.search(**params);assert a==b==expected,(n,params);proof.append(dict(n=n,query=params,expected=expected,A='pass',B='pass'))
        # Rebuild after a content change: new token must match exactly one item, old snapshot not reused.
        modified=[dict(r) for r in rows];modified[0]['body']+=' уникальныймаркер';idx.rebuild(modified);expected=dict(total=1,public_total=n,items=[{k:modified[0][k] for k in FIELDS}],page=1,page_size=10);assert idx.search(q='уникальныймаркер')==list_records(modified,q='уникальныймаркер')==expected;proof.append(dict(n=n,query={'q':'уникальныймаркер'},expected=expected,A='pass',B='pass',change=modified[0]['id']));idx.rebuild(rows)
        funcs={'A':lambda:list_records(rows,**QUERY),'B':lambda:idx.search(**QUERY)}
        for j in range(35):
            for variant in ('AB' if j%2==0 else 'BA'):
                t=time.perf_counter_ns();result=funcs[variant]();elapsed=(time.perf_counter_ns()-t)/1e6
                if j>=5:measurements.append(dict(variant=variant,n=n,run=j-4,ms=elapsed))
        for variant in 'AB':
            vals=sorted(x['ms'] for x in measurements if x['n']==n and x['variant']==variant);summary.append(dict(n=n,variant=variant,median=statistics.median(vals),p95=vals[math.ceil(.95*len(vals))-1],build_ms=build if variant=='B' else None))
    with (OUT/'measurements.csv').open('w',encoding='utf-8',newline='') as f:w=csv.DictWriter(f,fieldnames=['variant','n','run','ms']);w.writeheader();w.writerows(measurements)
    save(OUT/'summary.json',summary);save(OUT/'correctness.json',proof)
    cpu=platform.processor();mem='unknown'
    if Path('/proc/cpuinfo').exists():cpu=next((l.split(':',1)[1].strip() for l in Path('/proc/cpuinfo').read_text().splitlines() if l.startswith('model name')),cpu)
    if Path('/proc/meminfo').exists():mem=Path('/proc/meminfo').read_text().splitlines()[0]
    save(OUT/'environment.json',dict(os=platform.platform(),python=sys.version,cpu=cpu,logical_cpu=os.cpu_count(),memory=mem,dependencies={k:importlib.metadata.version(k) for k in ('jsonschema','argon2-cffi')},query=QUERY,clock='perf_counter_ns',storage='in-memory, JSON loaded before timer'))
    print(summary)
if __name__=='__main__':main()
