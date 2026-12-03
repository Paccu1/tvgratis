import json,re,unicodedata
from pathlib import Path
from collections import defaultdict

def norm(s):
    s=unicodedata.normalize('NFKD',str(s).casefold())
    return ' '.join(re.findall(r'[a-z0-9]+',''.join(c for c in s if not unicodedata.combining(c))))

def main():
    catalog=json.loads(Path('catalogo_objetivo.json').read_text())
    index=defaultdict(set)
    for i,r in enumerate(catalog):
        for title in (r['latino'],r['original']):
            index[(r['tipo'],norm(title),r['anio'])].add(i)
    matches=defaultdict(int)
    # Only use the existing open-license generator's records; never infer rights from a title.
    path=Path('vod_espanol_licencias.json')
    records=json.loads(path.read_text()) if path.exists() else []
    for r in records:
        title=r['title']; typ='SERIES' if r['category']=='Series' else 'PELICULAS'
        title=re.sub(r'\s+S\d+E\d+$','',title,flags=re.I)
        m=re.search(r'\s*\((\d{4})\)\s*$',title)
        if not m: continue
        ids=index.get((typ,norm(title[:m.start()]),int(m[1])),set())
        if len(ids)==1: matches[next(iter(ids))]+=1
    report=[dict(r,coincidencias=matches[i],estado='Candidato: revisar derechos y audio' if matches[i] else 'Sin coincidencia confirmada') for i,r in enumerate(catalog)]
    Path('public/catalogo_coincidencias.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print('Títulos con coincidencia exacta:',len(matches),'de',len(catalog))
if __name__=='__main__': main()
