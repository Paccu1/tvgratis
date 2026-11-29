import json, re, time
from urllib.request import Request, urlopen
from urllib.parse import urlencode, quote, urlparse
from pathlib import Path

def fetch(url):
    with urlopen(Request(url, headers={'User-Agent':'OpenVODCatalog/1.0'}), timeout=25) as r:
        return json.load(r)

def abierta(value):
    for v in value if isinstance(value,list) else [value]:
        u=urlparse(str(v))
        if u.scheme in ('http','https') and u.hostname=='creativecommons.org' and re.fullmatch(r'/(?:publicdomain/(?:zero|mark)|licenses/(?:by|by-sa))/(?:1\.0|2\.0|2\.5|3\.0|4\.0)/?',u.path):
            return str(v)
    return None

def limpio(v):
    return str(v).replace('"', "'").replace('\n',' ').replace('\r',' ')

def generar():
    base='mediatype:movies AND (language:spa OR language:Spanish OR language:es OR language:español) AND licenseurl:*'
    consultas=[(base,250),(base+' AND (subject:series OR subject:television OR title:episodio OR title:temporada)',150),(base+' AND (subject:animacion OR subject:documental OR subject:Mexico OR subject:Argentina OR subject:Peru)',100)]
    docs={}
    for q, limite in consultas:
        for page in range(1,(limite+49)//50+1):
            params=[('q',q),('fl[]','identifier'),('rows','50'),('page',str(page)),('output','json'),('sort[]','identifier asc')]
            try:
                lote=fetch('https://archive.org/advancedsearch.php?'+urlencode(params))['response']['docs']
                for d in lote: docs[d['identifier']]=d
                if len(lote)<50: break
            except Exception as e:
                print('Busqueda omitida:',str(e)); break
            time.sleep(1)
    lines=['#EXTM3U']; report=[]; urls=set()
    patron=re.compile(r'\b(?:S(\d{1,2})[ ._-]*E(\d{1,3})|(\d{1,2})x(\d{1,3})|(?:temporada|season)[ ._-]*(\d+)[ ._-]*(?:episodio|episode|capitulo|capítulo)[ ._-]*(\d+))\b',re.I)
    def episodio(s):
        m=patron.search(s.replace('_',' '))
        return tuple(int(x) for x in m.groups() if x is not None) if m else None
    for ident in docs:
        time.sleep(0.6)
        try:
            data=fetch('https://archive.org/metadata/'+quote(ident,safe=''))
            m=data.get('metadata',{}); licencia=abierta(m.get('licenseurl',''))
            if not licencia or str(m.get('access-restricted-item','')).lower() in ('true','1','yes'): continue
            lang=m.get('language',[]); lang=lang if isinstance(lang,list) else [lang]
            if not any(str(x).strip().lower() in ('spa','es','spanish','español') for x in lang): continue
            title=limpio(m.get('title',ident))
            files=[f for f in data.get('files',[]) if f.get('name','').lower().endswith('.mp4') and str(f.get('private','')).lower() not in ('true','1','yes') and not re.search(r'preview|trailer|sample',f['name'],re.I)]
            if not files: continue
            def score(f):
                try: size=int(f.get('size') or 0)
                except (ValueError,TypeError): size=0
                return (str(f.get('format','')).lower()=='h.264',size)
            grupos={}
            for f in files:
                ep=episodio(f['name']) or episodio(title)
                if ep and (ep not in grupos or score(f)>score(grupos[ep])): grupos[ep]=f
            if not grupos: grupos[None]=max(files,key=score)
            for ep,f in grupos.items():
                url='https://archive.org/download/'+quote(ident,safe='')+'/'+quote(f['name'],safe='/')
                if url in urls: continue
                urls.add(url)
                nombre=title
                if ep:
                    nombre=patron.sub('',title.replace('_',' ')).strip(' -_.')+' S%02dE%02d'%ep
                group='Series' if ep else 'Peliculas'
                lines.extend([f'#EXTINF:-1 tvg-language="spa" tvg-logo="https://archive.org/services/img/{quote(ident,safe="")}" group-title="{group}",{nombre}',url])
                report.append({'title':nombre,'identifier':ident,'license':licencia,'url':url,'language_source':'item metadata','type':group,'creator':m.get('creator',''),'source':'https://archive.org/details/'+quote(ident,safe='')})
        except Exception as e: print('Archive omitido:',ident,str(e))
    Path('vod_espanol.m3u').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    Path('vod_espanol_licencias.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Registros consultados:',len(docs))
    print('Peliculas:',sum(r['type']=='Peliculas' for r in report))
    print('Episodios:',sum(r['type']=='Series' for r in report))
    print('VOD Archive:',len(report))

if __name__=='__main__': generar()
