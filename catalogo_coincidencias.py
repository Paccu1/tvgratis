import json, re, unicodedata, time
from pathlib import Path
from collections import Counter, defaultdict
from urllib.parse import quote, urlencode, urlparse
from vod_espanol import fetch, inspect, license_open

def norm(s):
    return ' '.join(re.findall(r'[a-z0-9]+', ''.join(c for c in unicodedata.normalize('NFKD',str(s).casefold()) if not unicodedata.combining(c))))
def split_title(s):
    s=re.sub(r'\s+S\d+E\d+$','',str(s),flags=re.I).strip()
    m=re.search(r'\s*\((\d{4})\)$',s)
    return (s[:m.start()].strip(),int(m[1])) if m else (s,None)
def years(m):
    out=set()
    for k in ('year','date'):
        v=m.get(k,[])
        for x in v if isinstance(v,list) else [v]:
            if re.fullmatch(r'\d{4}(?:-\d{2}(?:-\d{2})?)?',str(x)): out.add(int(str(x)[:4]))
    return out

def match(r,m,index):
    if not license_open(m.get('licenseurl','')): return None,'licencia_ausente'
    if r.get('audio')=='otro_idioma': return None,'audio_no_espanol'
    u=urlparse(r.get('url',''))
    if u.scheme!='https' or u.hostname!='archive.org' or not u.path.startswith('/download/'): return None,'url_no_admitida'
    typ={'Series':'SERIES','Peliculas':'PELICULAS'}.get(r.get('category'))
    if not typ: return None,'tipo_desconocido'
    ep=re.search(r'\bS\d+E\d+$',r.get('title',''),re.I)
    if typ=='SERIES' and (not ep or r.get('season_unknown')): return None,'episodio_incompleto'
    title,y=split_title(r.get('title','')); ys=years(m)
    if y: ys.add(y)
    if len(ys)!=1: return None,'anio_ausente_o_ambiguo'
    ids=index.get((typ,norm(title),next(iter(ys))),set())
    if len(ids)!=1: return None,'titulo_no_coincide_o_ambiguo'
    return (next(iter(ids)),ep.group().upper() if ep else ''),'aceptado'

def main():
    cat=json.loads(Path('catalogo_objetivo.json').read_text(encoding='utf8')); index=defaultdict(set)
    for i,r in enumerate(cat):
        for t in (r['latino'],r['original']): index[(r['tipo'],norm(t),int(r['anio']))].add(i)
    cache=Path('.audio-cache/top1000-v3.json'); cache.parent.mkdir(exist_ok=True)
    try: state=json.loads(cache.read_text())
    except (OSError,ValueError): state={}
    cursor=state.get('cursor',0); found=state.get('found',{}); counts=Counter(); start=time.monotonic()
    # Bounded rotating targeted searches; do not download video files.
    for offset in range(min(40,len(cat))):
        if time.monotonic()-start>180: break
        i=(cursor+offset)%len(cat); r=cat[i]; counts['titulos_consultados']+=1
        titles=list(dict.fromkeys(re.sub(r'[^\w ]',' ',r[k]).strip() for k in ('original','latino')))
        q='mediatype:movies AND licenseurl:* AND (language:spa OR language:Spanish OR language:es OR language:esp) AND ('+' OR '.join('title:"'+t+'"' for t in titles)+')'
        try:
            docs=fetch('https://archive.org/advancedsearch.php?'+urlencode([('q',q),('fl[]','identifier'),('rows',10),('output','json')]))['response']['docs']
            if not docs: counts['sin_resultados']+=1
            for d in docs:
                if time.monotonic()-start>180: break
                ident=d['identifier']
                try:
                    m=fetch('https://archive.org/metadata/'+quote(ident,safe='')).get('metadata',{})
                    records=inspect(ident)
                    if not records: counts['sin_video_o_licencia_o_idioma']+=1
                    for rec in records:
                        result,reason=match(rec,m,index); counts[reason]+=1
                        if result:
                            j,ep=result; found[rec['url']]={'i':j,'ep':ep,'record':rec}
                except Exception: counts['error_metadatos']+=1
        except Exception: counts['error_busqueda']+=1
    state.update(cursor=(cursor+counts['titulos_consultados'])%len(cat),found=found); cache.write_text(json.dumps(state,ensure_ascii=False),encoding='utf8')
    public=Path('public'); public.mkdir(exist_ok=True); lines=['#EXTM3U']; grouped=defaultdict(list)
    def clean(s): return str(s).replace('"',"'").replace('\n',' ').replace('\r',' ')
    for url,item in found.items():
        i=item['i']; r=cat[i]; rec=item['record']; grouped[i].append(rec)
        title=clean(f"{r['latino']} ({r['anio']}) "+item['ep']).strip(); group=clean(('Series' if r['tipo']=='SERIES' else 'Peliculas')+' - '+r['genero'])
        lines.extend([f'#EXTINF:-1 tvg-name="{title}" group-title="{group}",{title}',url])
    (public/'top1000.m3u').write_text('\n'.join(lines)+'\n',encoding='utf8')
    (public/'catalogo_coincidencias.json').write_text(json.dumps([dict(r,coincidencias=len(grouped.get(i, [])),fuentes=grouped.get(i, [])) for i,r in enumerate(cat)],ensure_ascii=False,indent=2),encoding='utf8')
    (public/'top1000_diagnostico.json').write_text(json.dumps(dict(counts,titulos_encontrados=len(grouped),peliculas_encontradas=sum(cat[i]['tipo']=='PELICULAS' for i in grouped),series_encontradas=sum(cat[i]['tipo']=='SERIES' for i in grouped),entradas=len(found),indice_inicial=cursor,proximo_indice=state['cursor']),ensure_ascii=False,indent=2),encoding='utf8')
    print('TOP1000 v3.1:',dict(counts),'Titulos encontrados:',len(grouped),'Entradas:',len(found))
if __name__=='__main__': main()
