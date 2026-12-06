import json,re
from pathlib import Path
from public_read import instant
from urllib.parse import urlsplit
from jsonschema import Draft202012Validator,FormatChecker
SCHEMA=json.loads((Path(__file__).parent/'data/content_schema.json').read_text(encoding='utf-8'))['$defs']['ContentItem']
PROPS=SCHEMA['properties']; FC=FormatChecker()
DATES={'created_at','updated_at','published_at','event_start','event_end'}
def diagnostics(rows):
    out=[]; seen={'id':set(),'slug':set()}
    def emit(i,r,p,c,msg):
        out.append(dict(index0=i,id=r.get('id') if isinstance(r,dict) else None,path='/'+str(i)+''.join('/'+str(x).replace('~','~0').replace('/','~1') for x in p),code=c,description=msg))
    if not isinstance(rows,list):return [dict(index0=None,id=None,path='',code='DATASET_TYPE',description='Ожидается массив')]
    for i,r in enumerate(rows):
        def err(p,c,m):emit(i,r,p,c,m)
        if not isinstance(r,dict):err([], 'ITEM_TYPE','Ожидается объект');continue
        bad=set(); times={}
        for k in PROPS:
            if k not in r:err([k],'REQUIRED','Обязательное поле');bad.add(k);continue
            v=r[k]; errors=list(Draft202012Validator(PROPS[k],format_checker=FC).iter_errors(v))
            if k=='version' and type(v) is not int:err([k],'VERSION_TYPE','Требуется целое число');bad.add(k);continue
            if k in DATES and v is not None and not errors:
                try:
                    times[k]=instant(v)
                except (ValueError,TypeError):errors.append(None)
            if k=='source_url' and isinstance(v,str) and v and not errors:
                try:
                    if not urlsplit(v).hostname:raise ValueError()
                except ValueError:errors.append(None)
            if errors:bad.add(k)
            for e in errors:
                rule=e.validator if e is not None else 'format'; p=[k]+(list(e.path) if e is not None else [])
                if k in DATES:code='TIMESTAMP_FORMAT'
                elif k=='source_url':code='SOURCE_URL_FORMAT'
                elif k=='topics':code={'uniqueItems':'TOPICS_DUPLICATE','minItems':'TOPICS_EMPTY','enum':'TOPIC_ENUM'}.get(rule,'TOPICS_TYPE')
                elif k=='version':code='VERSION_RANGE'
                elif k in ('id','slug'):code=k.upper()+'_FORMAT'
                elif rule=='type':code=k.upper()+'_TYPE'
                elif rule=='enum':code=k.upper()+'_ENUM'
                elif rule=='pattern':code=k.upper()+'_BLANK'
                else:code=k.upper()+'_LENGTH'
                # Empty text can violate two schema rules; retain one length diagnostic.
                if code.endswith('_BLANK') and isinstance(v,str) and not v:continue
                if not any(x['index0']==i and x['path']=='/'+str(i)+'/'+ '/'.join(map(str,p)) and x['code']==code for x in out):err(p,code,e.message if e is not None else 'Некорректный формат')
        for k in r.keys()-PROPS.keys():err([k],'UNKNOWN_FIELD','Неизвестное поле')
        for k in seen:
            if k not in bad:
                if r[k] in seen[k]:err([k],k.upper()+'_DUPLICATE','Повтор значения')
                seen[k].add(r[k])
        a,b,p,s,e=[times.get(k) for k in ('created_at','updated_at','published_at','event_start','event_end')]
        if a and b and a>b:err(['updated_at'],'CREATED_AFTER_UPDATED','Раньше создания')
        if 'status' not in bad and 'published_at' not in bad:
            status=r['status']
            if status=='published':
                if p is None:err(['published_at'],'PUBLISHED_AT_REQUIRED','Укажите дату публикации')
                elif (a and p<a) or (b and p>b):err(['published_at'],'PUBLISHED_AT_OUT_OF_RANGE','Дата вне интервала создания и изменения')
            if status=='draft' and p is not None:err(['published_at'],'DRAFT_PUBLISHED_AT_NOT_NULL','Требуется null')
            if status=='archived' and p is None:err(['published_at'],'ARCHIVED_PUBLISHED_AT_REQUIRED','Сохраните дату публикации')
        if 'kind' not in bad:
            for k,d in [('event_start',s),('event_end',e)]:
                if k in bad:continue
                if r['kind']=='event' and d is None:err([k],k.upper()+'_REQUIRED','Укажите дату события')
                if r['kind']!='event' and d is not None:err([k],'NON_'+k.upper()+'_NOT_NULL','Требуется null')
            if r['kind']=='event' and s and e and e<=s:err(['event_end'],'EVENT_TIME_ORDER','Конец должен быть позже начала')
    return out
