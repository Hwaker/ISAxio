from public_read import tokens, instant, projection, integer, KINDS, TOPICS
from collections import defaultdict
class SearchIndex:
    def __init__(self, rows):
        self.rebuild(rows)
    def rebuild(self, rows):
        self.rows={r['id']:r for r in rows if r['status']=='published'}
        self.postings=defaultdict(set)
        for rid,r in self.rows.items():
            for t in tokens(' '.join(r[k] for k in ('title','summary','body'))):self.postings[t].add(rid)
    def search(self,q='',kind=None,topic=None,page=1,page_size=10):
        page=integer(page);page_size=integer(page_size,50)
        if kind is not None and kind not in KINDS:raise ValueError('Неизвестный тип')
        if topic is not None and topic not in TOPICS:raise ValueError('Неизвестная тема')
        wanted=tokens(q); sets=[self.postings.get(t,set()) for t in wanted]
        ids=set.intersection(*sets) if sets else self.rows.keys()
        found=[self.rows[i] for i in ids if (kind is None or self.rows[i]['kind']==kind) and (topic is None or topic in self.rows[i]['topics'])]
        found.sort(key=lambda r:r['id']);found.sort(key=lambda r:instant(r['published_at']),reverse=True)
        return dict(total=len(found),public_total=len(self.rows),items=[projection(r) for r in found[(page-1)*page_size:page*page_size]],page=page,page_size=page_size)
