
import json
import re
import time
import unicodedata
from urllib.request import Request, urlopen
from urllib.parse import urlencode, quote, urlparse
from pathlib import Path
from collections import Counter

VERSION = "2.0"
MAX_REGISTROS = 500
POR_PAGINA = 50
PAUSA = 1.0

IDIOMAS = {
    "spa", "es", "esp", "spanish",
    "espanol", "castellano",
    "es-419", "es-mx", "es-es"
}

PATRON_EPISODIO = re.compile(
    r'\bS(\d{1,2})[ ._-]*E(\d{1,3})\b'
    r'|\b(\d{1,2})x(\d{1,3})\b'
    r'|\b(?:Temporada|Season)\s*(\d+)'
    r'\s*[-: ]*\s*'
    r'(?:Episodio|Episode|Capitulo)'
    r'\s*(\d+)\b',
    re.I
)

def normalizar(value):
    return ''.join(
        c for c in unicodedata.normalize(
            'NFD', str(value).lower()
        )
        if unicodedata.category(c) != 'Mn'
    )

def fetch(url):
    for intento in range(3):
        try:
            req = Request(
                url,
                headers={
                    'User-Agent': 'OpenVODCatalog/2.0'
                }
            )
            with urlopen(req, timeout=30) as r:
                return json.load(r)

        except Exception:
            if intento == 2:
                raise
            time.sleep(3 * (intento + 1))

def abierta(value):
    valores = value if isinstance(value, list) else [value]

    for v in valores:
        u = urlparse(str(v))

        if (
            u.scheme in ('http', 'https')
            and u.hostname == 'creativecommons.org'
            and re.fullmatch(
                r'/(?:publicdomain/(?:zero|mark)|'
                r'licenses/(?:by|by-sa))/'
                r'(?:1\.0|2\.0|2\.5|3\.0|4\.0)/?',
                u.path
            )
        ):
            return str(v)

    return None

def limpio(v):
    return (
        str(v)
        .replace('"', "'")
        .replace('\n', ' ')
        .replace('\r', ' ')
        .strip()
    )

def es_espanol(value):
    valores = value if isinstance(value, list) else [value]

    for v in valores:
        texto = normalizar(v)

        if texto in IDIOMAS:
            return True

        if re.search(
            r'\b(spanish|espanol|castellano|spa)\b',
            texto
        ):
            return True

    return False

def episodio(texto):
    m = PATRON_EPISODIO.search(
        normalizar(texto)
    )

    if not m:
        return None

    numeros = [
        int(x) for x in m.groups()
        if x is not None
    ]

    return 'S%02dE%02d' % tuple(numeros)

def buscar():
    base = (
        'mediatype:movies AND '
        '(language:spa OR language:Spanish '
        'OR language:es OR language:esp '
        'OR language:Español) '
        'AND licenseurl:*'
    )

    consultas = [
        (
            'Series',
            base + ' AND (subject:series OR '
            'subject:television OR '
            'title:episodio OR title:capitulo)',
            150
        ),
        (
            'Peliculas',
            base,
            200
        ),
        (
            'Cine latinoamericano',
            base + ' AND (subject:Mexico OR '
            'subject:Argentina OR subject:Peru OR '
            'subject:Colombia OR subject:Chile)',
            50
        ),
        (
            'Animacion',
            base + ' AND (subject:animation OR '
            'subject:animacion OR subject:cartoons)',
            50
        ),
        (
            'Documentales',
            base + ' AND (subject:documentary OR '
            'subject:documental)',
            50
        )
    ]

    identificadores = {}

    for categoria, consulta, limite in consultas:

        encontrados = 0
        pagina = 1

        while encontrados < limite:

            if len(identificadores) >= MAX_REGISTROS:
                return identificadores

            params = [
                ('q', consulta),
                ('fl[]', 'identifier'),
                ('rows', str(min(
                    POR_PAGINA,
                    limite - encontrados
                ))),
                ('page', str(pagina)),
                ('output', 'json'),
                ('sort[]', 'identifier asc')
            ]

            try:
                data = fetch(
                    'https://archive.org/advancedsearch.php?'
                    + urlencode(params)
                )

                docs = data['response']['docs']

                if not docs:
                    break

                for doc in docs:
                    ident = doc.get('identifier')

                    if ident:
                        identificadores.setdefault(
                            ident, categoria
                        )

                encontrados += len(docs)
                pagina += 1
                time.sleep(PAUSA)

            except Exception as e:
                print('Error de busqueda:', categoria, e)
                break

        print(
            'Busqueda:', categoria,
            'Registros:', encontrados
        )

    return identificadores

def archivo_valido(f):
    nombre = f.get('name', '')

    if not nombre.lower().endswith('.mp4'):
        return False

    if str(f.get('private', '')).lower() in (
        'true', '1'
    ):
        return False

    if re.search(
        r'preview|trailer|sample|thumbnail',
        nombre,
        re.I
    ):
        return False

    return True

def tamano(f):
    try:
        return int(f.get('size') or 0)
    except (ValueError, TypeError):
        return 0

def calidad(f):
    formato = normalizar(f.get('format', ''))

    return (
        'h.264' in formato,
        tamano(f)
    )

def generar():

    print('Generador VOD version:', VERSION)
    print('Limite de registros:', MAX_REGISTROS)

    registros = buscar()

    lineas = ['#EXTM3U']
    reporte = []
    urls = set()
    contador = Counter()

    print('Registros unicos:', len(registros))

    for ident, categoria in registros.items():

        time.sleep(PAUSA)

        try:
            data = fetch(
                'https://archive.org/metadata/'
                + quote(ident, safe='')
            )

            m = data.get('metadata', {})

            licencia = abierta(
                m.get('licenseurl', '')
            )

            if not licencia:
                contador['sin_licencia'] += 1
                continue

            if str(
                m.get('access-restricted-item', '')
            ).lower() in ('true', '1'):
                continue

            if not es_espanol(
                m.get('language', [])
            ):
                contador['sin_espanol'] += 1
                continue

            titulo = limpio(
                m.get('title', ident)
            )

            archivos = [
                f for f in data.get('files', [])
                if archivo_valido(f)
            ]

            if not archivos:
                contador['sin_video'] += 1
                continue

            episodios = {}

            for f in archivos:

                ep = episodio(f['name'])

                if ep:
                    anterior = episodios.get(ep)

                    if (
                        anterior is None
                        or calidad(f) > calidad(anterior)
                    ):
                        episodios[ep] = f

            seleccionados = []

            if episodios:

                for ep, f in sorted(
                    episodios.items()
                ):
                    nombre = titulo

                    if not episodio(nombre):
                        nombre += ' ' + ep

                    seleccionados.append(
                        (nombre, 'Series', f)
                    )

            else:

                f = max(
                    archivos,
                    key=calidad
                )

                ep = episodio(titulo)

                grupo = (
                    'Series'
                    if ep
                    else 'Peliculas'
                )

                seleccionados.append(
                    (titulo, grupo, f)
                )

            for nombre, grupo, f in seleccionados:

                url = (
                    'https://archive.org/download/'
                    + quote(ident, safe='')
                    + '/'
                    + quote(f['name'], safe='/')
                )

                if url in urls:
                    continue

                urls.add(url)

                logo = (
                    'https://archive.org/services/img/'
                    + quote(ident, safe='')
                )

                info = (
                    '#EXTINF:-1 '
                    'tvg-language="spa" '
                    f'tvg-name="{limpio(nombre)}" '
                    f'tvg-logo="{logo}" '
                    f'group-title="{grupo} Latino",'
                    f'{limpio(nombre)}'
                )

                lineas.extend([info, url])

                reporte.append({
                    'title': nombre,
                    'identifier': ident,
                    'license': licencia,
                    'url': url,
                    'category': grupo,
                    'search_category': categoria,
                    'language_source': 'item metadata'
                })

                contador[grupo] += 1

        except Exception as e:
            contador['errores'] += 1
            print('Archive omitido:', ident, str(e))

    Path('vod_espanol.m3u').write_text(
        '\n'.join(lineas) + '\n',
        encoding='utf-8'
    )

    Path('vod_espanol_licencias.json').write_text(
        json.dumps(
            reporte,
            ensure_ascii=False,
            indent=2
        ),
        encoding='utf-8'
    )

    print('================================')
    print('GENERADOR VOD VERSION:', VERSION)
    print('REGISTROS CONSULTADOS:', len(registros))
    print('PELICULAS:', contador['Peliculas'])
    print('EPISODIOS:', contador['Series'])
    print('SIN LICENCIA:', contador['sin_licencia'])
    print('SIN ESPANOL:', contador['sin_espanol'])
    print('SIN VIDEO:', contador['sin_video'])
    print('ERRORES:', contador['errores'])
    print('VOD Archive:', len(reporte))
    print('================================')

if __name__ == '__main__':
    generar()
