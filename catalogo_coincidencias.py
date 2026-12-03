import json, re, unicodedata
from pathlib import Path
from collections import defaultdict
from urllib.parse import urlparse
from vod_espanol import license_open

def norm(s):
    s=unicodedata.normalize('NFKD',str(s).casefold())
    return ' '.join(re.findall(r'[a-z0-9]+',''.join(c for c in s if not unicodedata.combining(c))))

def main():
    catalog=json.loads(Path('catalogo_objetivo.json').read_text(encoding='utf-8'))
    index=defaultdict(set)
    for i,r in enumerate(catalog):
        for title in (r['latino'],r['original']):
            index[(r['tipo'],norm(title),int(r['anio']))].add(i)
    matches=defaultdict(list); seen=set()
    path=Path('vod_espanol_licencias.json')
    records=json.loads(path.read_text(encoding='utf-8')) if path.exists() else []
    for r in records:
        url=r.get('url',''); u=urlparse(url)
        if u.scheme!='https' or u.hostname!='archive.org' or not u.path.startswith('/download/') or not license_open(r.get('license','')) or url in seen: continue
        if r.get('audio')=='otro_idioma': continue
        typ={'Series':'SERIES','Peliculas':'PELICULAS'}.get(r.get('category'))
        if not typ: continue
        title=r.get('title',''); ep=re.search(r'\s+(S\d+E\d+)$',title,re.I)
        if typ=='SERIES' and (not ep or r.get('season_unknown')): continue
        if ep: title=title[:ep.start()]
        m=re.search(r'\s*\((\d{4})\)\s*$',title)
        if not m: continue
        ids=index.get((typ,norm(title[:m.start()]),int(m[1])),set())
        if len(ids)!=1: continue
        i=next(iter(ids)); seen.add(url); matches[i].append((r,ep.group(1).upper() if ep else ''))
    public=Path('public'); public.mkdir(exist_ok=True)
    lines=['#EXTM3U']; report=[]
    def clean(s): return str(s).replace('"',"'").replace('\n',' ').replace('\r',' ')
    for i,r in enumerate(catalog):
        entries=matches.get(i,[])
        report.append(dict(r,coincidencias=len(entries),estado='Coincidencia con licencia declarada; revisar derechos' if entries else 'Sin coincidencia confirmada',fuentes=[dict(url=x['url'],license=x['license'],source=x.get('source'),audio=x.get('audio')) for x,e in entries]))
        for x,e in entries:
            title=clean(f"{r['latino']} ({r['anio']})"+(' '+e if e else ''))
            group=clean(('Series' if r['tipo']=='SERIES' else 'Peliculas')+' - '+r['genero'])
            lines.extend([f'#EXTINF:-1 tvg-name="{title}" group-title="{group}",{title}',x['url']])
    (public/'top1000.m3u').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    (public/'catalogo_coincidencias.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Titulos con coincidencia exacta:',len(matches),'de',len(catalog),'Entradas M3U:',len(seen))
if __name__=='__main__': main()
