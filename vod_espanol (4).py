import json, re, time, subprocess, unicodedata
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode, quote, urlparse
from collections import Counter

VERSION='3.0'
MAX_REGISTROS=2000
LOTE=50
MAX_PAGINAS=40
MAX_NUEVOS=150
MAX_SEGUNDOS=900
CACHE=Path('.audio-cache/vod-v3.json')
BASE='mediatype:movies AND (language:spa OR language:Spanish OR language:es OR language:esp OR language:Español) AND licenseurl:*'
CONSULTAS=[BASE+' AND (subject:series OR subject:television OR title:episodio OR title:capitulo OR title:temporada)', BASE+' AND (subject:animation OR subject:animacion OR subject:cartoons)', BASE+' AND (subject:Mexico OR subject:Argentina OR subject:Peru OR subject:Colombia)', BASE]

def norm(s):
    return ''.join(c for c in unicodedata.normalize('NFD',str(s).lower()) if unicodedata.category(c)!='Mn').replace('_',' ')
def clean(s): return str(s).replace('"',"'").replace('\n',' ').replace('\r',' ').strip()
def fetch(url):
    with urlopen(Request(url,headers={'User-Agent':'OpenVODCatalog/3.0'}),timeout=15) as r: return json.load(r)
def values(v): return v if isinstance(v,list) else [v]
def spanish(v): return any(norm(x).strip() in {'spa','es','esp','spanish','espanol','castellano','es-419','es-mx','es-es'} for x in values(v))
def license_open(v):
    for x in values(v):
        u=urlparse(str(x))
        if u.scheme in ('http','https') and u.hostname=='creativecommons.org' and re.fullmatch(r'/(?:publicdomain/(?:zero|mark)/1\.0|licenses/(?:by|by-sa)/(?:1\.0|2\.0|2\.5|3\.0|4\.0))/?',u.path): return str(x)
def truth(v): return str(v).lower() in ('true','1','yes')
def episode(s):
    s=norm(s)
    for p in [r'\bs(\d{1,2})[ .-]*e(\d{1,3})\b',r'\b(\d{1,2})x(\d{1,3})\b',r'\b(?:temporada|season)\s*(\d+)\s*[-: ]*\s*(?:episodio|episode|capitulo)\s*(\d+)\b']:
        m=re.search(p,s)
        if m: return tuple(map(int,m.groups()))
    m=re.search(r'\b(?:episodio|episode|capitulo|cap\.)\s*[-. ]*(\d{1,3})\b',s)
    if m: return (0,int(m[1]))
def score(f):
    try: size=int(f.get('size') or 0)
    except (ValueError,TypeError): size=0
    return ('h.264' in norm(f.get('format','')),size)
def probe(url):
    try:
        p=subprocess.run(['ffprobe','-v','error','-rw_timeout','6000000','-show_entries','stream=codec_type,codec_name:stream_tags=language','-of','json',url],capture_output=True,text=True,timeout=12)
        streams=json.loads(p.stdout).get('streams',[])
        audio=[s for s in streams if s.get('codec_type')=='audio']; video=[s for s in streams if s.get('codec_type')=='video']
        if not audio or not video: return 'pendiente'
        if any(spanish(s.get('tags',{}).get('language','')) for s in audio): return 'es_etiquetado'
        if all(s.get('tags',{}).get('language','').lower() not in ('','und','unknown') for s in audio): return 'otro_idioma'
    except Exception: pass
    return 'pendiente'
def inspect(ident):
    data=fetch('https://archive.org/metadata/'+quote(ident,safe='')); m=data.get('metadata',{})
    lic=license_open(m.get('licenseurl',''))
    if not lic or truth(m.get('access-restricted-item')) or not spanish(m.get('language',[])): return []
    title=clean(m.get('title',ident)); files=[f for f in data.get('files',[]) if f.get('name','').lower().endswith('.mp4') and not truth(f.get('private')) and not re.search(r'preview|trailer|sample|thumbnail',f['name'],re.I)]
    if not files: return []
    groups={}
    for f in files:
        ep=episode(f['name']) or episode(title)
        if ep and (ep not in groups or score(f)>score(groups[ep])): groups[ep]=f
    if not groups: groups[None]=max(files,key=score)
    result=[]
    for ep,f in groups.items():
        url='https://archive.org/download/'+quote(ident,safe='')+'/'+quote(f['name'],safe='/')
        name=title
        if ep:
            name=re.sub(r'(?i)\b(?:S\d+\s*E\d+|\d+x\d+|(?:episodio|cap[ií]tulo|episode)\s*\d+)\b','',title).strip(' -_.')
            name+=' S%02dE%02d'%ep
        result.append(dict(title=name,identifier=ident,license=lic,url=url,category='Series' if ep else 'Peliculas',creator=m.get('creator',''),source='https://archive.org/details/'+quote(ident,safe=''),language_source='item metadata',audio='pendiente',season_unknown=bool(ep and ep[0]==0)))
    return result

def generar():
    start=time.monotonic(); print('GENERADOR VOD VERSION:',VERSION,flush=True)
    try: state=json.loads(CACHE.read_text())
    except (OSError,ValueError): state={}
    seen=state.setdefault('seen',{}); catalog=state.setdefault('catalog',{}); pages=state.setdefault('pages',[1]*len(CONSULTAS)); count=Counter(); candidates={}
    for i,q in enumerate(CONSULTAS):
        for _ in range(10):
            if time.monotonic()-start>120: break
            page=pages[i]
            try:
                docs=fetch('https://archive.org/advancedsearch.php?'+urlencode([('q',q),('fl[]','identifier'),('rows',LOTE),('page',page),('output','json'),('sort[]','identifier asc')]))['response']['docs']
            except Exception as e: print('Busqueda pendiente:',e); break
            for d in docs:
                ident=d.get('identifier')
                if ident and ident not in seen: candidates[ident]=None
            # Do not advance past unprocessed candidates: retain queue in cache.
            pages[i]=1 if len(docs)<LOTE or page>=MAX_PAGINAS else page+1
            if len(docs)<LOTE: break
            time.sleep(0.5)
    queue=dict.fromkeys(state.get('queue',[])); queue.update(candidates)
    for ident in list(queue):
        if count['consultados']>=MAX_NUEVOS or time.monotonic()-start>MAX_SEGUNDOS-120: break
        if ident in seen: queue.pop(ident,None); continue
        count['consultados']+=1
        try:
            records=inspect(ident)
            for r in records: catalog[r['url']]=r
            seen[ident]=int(time.time()); queue.pop(ident,None)
        except Exception as e: print('Reintento futuro:',ident,e)
        time.sleep(0.5)
    for r in catalog.values():
        if count['audio']>=10 or time.monotonic()-start>MAX_SEGUNDOS: break
        if r['audio']=='pendiente' and not r.get('probe_attempted'):
            r['audio']=probe(r['url']); r['probe_attempted']=True; count['audio']+=1
    state['queue']=list(queue); CACHE.parent.mkdir(exist_ok=True); CACHE.write_text(json.dumps(state,ensure_ascii=False),encoding='utf-8')
    lines=['#EXTM3U']; report=[]
    for r in catalog.values():
        if r['audio']=='otro_idioma': continue
        title=clean(r['title']); group=r['category']; logo='https://archive.org/services/img/'+quote(r['identifier'],safe='')
        lines.extend([f'#EXTINF:-1 tvg-language="spa" tvg-name="{title}" tvg-logo="{logo}" group-title="{group} Latino",{title}',r['url']]); report.append(r)
    Path('vod_espanol.m3u').write_text('\n'.join(lines)+'\n',encoding='utf-8'); Path('vod_espanol_licencias.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('REGISTROS CONSULTADOS:',count['consultados']); print('PENDIENTES:',len(queue)); print('PELICULAS:',sum(r['category']=='Peliculas' for r in report)); print('EPISODIOS:',sum(r['category']=='Series' for r in report)); print('VOD Archive:',len(report))
if __name__=='__main__': generar()
