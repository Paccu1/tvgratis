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
    q='mediatype:movies AND (language:spa OR language:Spanish OR language:es) AND licenseurl:*'
    params=[('q',q),('fl[]','identifier'),('rows','60'),('page','1'),('output','json'),('sort[]','identifier asc')]
    docs=fetch('https://archive.org/advancedsearch.php?'+urlencode(params))['response']['docs']
    lines=['#EXTM3U']; report=[]
    for doc in docs:
        ident=doc['identifier']; time.sleep(0.5)
        try:
            data=fetch('https://archive.org/metadata/'+quote(ident,safe=''))
            m=data.get('metadata',{}); license=abierta(m.get('licenseurl',''))
            if not license or m.get('access-restricted-item') in (True,'true'): continue
            lang=m.get('language',[]); lang=lang if isinstance(lang,list) else [lang]
            if not any(str(x).lower() in ('spa','es','spanish','español') for x in lang): continue
            title=limpio(m.get('title',ident)); ep=re.search(r'\b(?:S\d{1,2}E\d{1,3}|\d{1,2}x\d{1,3})\b',title,re.I)
            files=[f for f in data.get('files',[]) if f.get('name','').lower().endswith('.mp4') and f.get('private') not in (True,'true') and not re.search(r'preview|trailer|sample',f['name'],re.I)]
            if not files: continue
            f=max(files,key=lambda f:(f.get('format')=='h.264',int(f.get('size') or 0)))
            url='https://archive.org/download/'+quote(ident,safe='')+'/'+quote(f['name'],safe='/')
            group='Series' if ep else 'Peliculas'
            lines.extend([f'#EXTINF:-1 tvg-language="spa" tvg-logo="https://archive.org/services/img/{quote(ident,safe="")}" group-title="{group}",{title}',url])
            report.append({'title':title,'identifier':ident,'license':license,'url':url,'language_source':'item metadata'})
        except Exception as e: print('Archive omitido:',ident,str(e))
    Path('vod_espanol.m3u').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    Path('vod_espanol_licencias.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('VOD Archive:',len(report))

if __name__=='__main__': generar()
