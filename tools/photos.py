#!/usr/bin/env python3
"""Ajoute une photo (Wikimedia Commons, licence libre) à chaque info de news.json.

Usage : python3 -I tools/photos.py <news.json> <dossier photos/> <dossier db/> [budget en minutes, 20 par défaut]

Au-delà du budget, les infos restantes n'ont pas de photo (elles seront
complétées au passage suivant, les photos trouvées sont gardées). Les recherches
s'arrêtent aussi après plusieurs refus de suite de Wikimedia.

- Sujet : champ `pq` de l'info (ex. « Lukas Dhont »), sinon `city`. On prend d'abord l'image
  principale de l'article Wikipédia du même titre (`pq` seulement), sinon on cherche sur Commons.
- Écrit photos/<clé>.webp (pour GitHub Pages) et db/<clé>.json (document
  `photos/<clé>` de la base de la page Claude, image en data URI).
- Ajoute à chaque info `photo` (clé), `photo_by` (auteur · licence) et
  `photo_url` (page Commons). Réutilise les photos déjà trouvées (photos/index.json).
"""
import base64, hashlib, html, io, json, os, re, sys, time, urllib.parse, urllib.request

from PIL import Image

UA = 'LeMondeAujourdhuiPhotos/1.1 (https://github.com/skycrow2-cloud/le-monde-aujourdhui)'
API = 'https://commons.wikimedia.org/w/api.php'
WIKI = 'https://en.wikipedia.org/w/api.php'
BAD = re.compile(r'\b(maps?|carte|flags?|drapeau|coat[ _]of[ _]arms|blason|logos?|locator|location[ _]map|diagram|'
                 r'signature|seal|emblem|plan|svg|chart|stamps?|banknote|coins?)\b', re.I)
W, H = 480, 270
RETRY_NONE = 7 * 86400   # une recherche sans résultat est retentée après 7 jours
MAX_FAILS = 5            # échecs de suite avant d'arrêter de solliciter Wikimedia


class Busy(Exception):
    """Wikimedia refuse ou est surchargé : à retenter plus tard, ce n'est pas « aucune photo »."""


def wait(seconds, stop, why):
    if time.time() + seconds > stop:
        raise Busy(why)
    print('attente', seconds, 's :', why, file=sys.stderr, flush=True)
    time.sleep(seconds)


def get(url, stop, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503):
                raise
            if i == tries - 1:
                raise Busy(f'HTTP {e.code}')
            after = e.headers.get('Retry-After') or ''
            wait(max(int(after) if after.isdigit() else 0, 15 * (i + 1)) + 2, stop, f'HTTP {e.code}')


def api(params, stop, tries=3, base=API):
    """Appel de l'API. Une erreur arrive avec un code HTTP 200 : ne pas la prendre pour une réponse vide."""
    for i in range(tries):
        d = json.loads(get(base + '?' + urllib.parse.urlencode(params), stop))
        if 'error' not in d:
            return d
        code = d['error'].get('code', 'erreur')
        if i == tries - 1:
            raise Busy(code)
        wait(20 * (i + 1), stop, code)


def search(q, stop):
    p = {'action': 'query', 'format': 'json', 'generator': 'search', 'gsrnamespace': 6,
         'gsrsearch': q + ' filetype:bitmap', 'gsrlimit': 12, 'prop': 'imageinfo',
         'iiprop': 'url|size|mime|extmetadata', 'iiurlwidth': 960}
    d = api(p, stop)
    pages = sorted((d.get('query') or {}).get('pages', {}).values(), key=lambda x: x.get('index', 99))
    good = re.compile(r'skyline|panorama|view|vue|centre|center|downtown|aerial|cathedral|hall|square|place|street|portrait|20[12]\d', re.I)
    pages.sort(key=lambda pg: 0 if good.search(pg['title']) else 1)
    return next((h for h in map(usable, pages) if h), None)


def usable(pg):
    """Image exploitable (JPEG assez grand, licence libre, pas une carte ni un logo), sinon None."""
    ii = (pg.get('imageinfo') or [{}])[0]
    if ii.get('mime') != 'image/jpeg' or BAD.search(pg['title']):
        return None
    if ii.get('width', 0) < 640 or ii.get('height', 0) < 400:
        return None
    m = ii.get('extmetadata', {})
    lic = (m.get('LicenseShortName') or {}).get('value', '')
    if not re.search(r'CC|Public domain|PD', lic, re.I):
        return None
    by = html.unescape(re.sub(r'<[^>]+>', '', (m.get('Artist') or {}).get('value', ''))).strip()
    thumb = ii.get('thumburl') or ii['url']
    thumb = re.sub(r'^https://thumb\.wikimedia\.org/', 'https://upload.wikimedia.org/', thumb).split('?')[0]
    return {'img': thumb, 'by': (by[:60] + ' · ' if by else '') + lic, 'url': ii['descriptionurl']}


def lead_images(queries, stop):
    """Image principale de l'article Wikipédia de même titre : deux requêtes pour 50 sujets, sans recherche."""
    out = {}
    for n in range(0, len(queries), 50):
        qs = queries[n:n + 50]
        d = api({'action': 'query', 'format': 'json', 'redirects': 1, 'titles': '|'.join(qs),
                 'prop': 'pageimages', 'piprop': 'name', 'pilimit': 50}, stop, base=WIKI).get('query', {})
        moved = {x['from']: x['to'] for k in ('normalized', 'redirects') for x in d.get(k, [])}
        image = {p['title']: 'File:' + p['pageimage'].replace('_', ' ')
                 for p in d.get('pages', {}).values() if p.get('pageimage')}
        files = {}
        for q in qs:
            t = q
            for _ in range(3):
                t = moved.get(t, t)
            if t in image:
                files[q] = image[t]
        if not files:
            continue
        d = api({'action': 'query', 'format': 'json', 'titles': '|'.join(sorted(set(files.values()))),
                 'prop': 'imageinfo', 'iiprop': 'url|size|mime|extmetadata', 'iiurlwidth': 960}, stop)
        pages = {p['title']: p for p in d.get('query', {}).get('pages', {}).values()}
        for q, t in files.items():
            hit = usable(pages[t]) if t in pages else None
            if hit:
                out[q] = hit
    return out


def country(it):
    try:
        import pycountry
        c = pycountry.countries.get(alpha_2=str((it.get('flags') or [''])[0]).upper())
        return c.name if c else ''
    except Exception:
        return ''


def crop(raw):
    im = Image.open(io.BytesIO(raw)).convert('RGB')
    k = max(W / im.width, H / im.height)
    im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    x, y = (im.width - W) // 2, (im.height - H) // 4
    out = io.BytesIO(); im.crop((x, y, x + W, y + H)).save(out, 'WEBP', quality=62, method=6)
    return out.getvalue()


def main(news, pdir, ddir, budget='20'):
    stop = time.time() + float(budget) * 60
    os.makedirs(pdir, exist_ok=True); os.makedirs(ddir, exist_ok=True)
    idx_path = os.path.join(pdir, 'index.json')
    idx = json.load(open(idx_path)) if os.path.exists(idx_path) else {}
    for f in os.listdir(ddir):
        k = f[:-5]
        if f.endswith('.json') and k not in idx and os.path.exists(os.path.join(pdir, k + '.webp')):
            j = json.load(open(os.path.join(ddir, f)))
            idx[k] = {'q': j['q'], 'by': j['by'], 'url': j['url']}
    data = json.load(open(news, encoding='utf-8'))
    found = new = fails = 0

    def key_of(q):
        return hashlib.sha1(q.lower().encode()).hexdigest()[:12]

    def todo(key):
        old = idx.get(key)
        return old is None or bool(old.get('none') and time.time() - old.get('t', 0) > RETRY_NONE)

    pqs = dict.fromkeys(str(it.get('pq') or '').strip() for it in data.get('items', []))
    pqs = [q for q in pqs if q and '|' not in q and todo(key_of(q))]
    leads = {}
    if pqs and time.time() < stop:
        try:
            leads = lead_images(pqs, stop)
        except Exception as e:
            print('erreur Wikipédia', e, file=sys.stderr, flush=True)
    for it in data.get('items', []):
        q = str(it.get('pq') or '').strip()
        if not q and it.get('city'):
            q = '"%s" %s' % (it['city'], country(it))
        if not q:
            continue
        key = key_of(q)
        if todo(key) and (q in leads or fails < MAX_FAILS) and time.time() < stop:
            try:
                hit = leads.get(q)
                if not hit:
                    time.sleep(8)
                    hit = search(q, stop)
                if hit:
                    time.sleep(4)
                    webp = crop(get(hit['img'], stop))
                    open(os.path.join(pdir, key + '.webp'), 'wb').write(webp)
                    hit['data'] = 'data:image/webp;base64,' + base64.b64encode(webp).decode()
                idx[key] = {'q': q, **({k: hit[k] for k in ('by', 'url')} if hit else {'none': True, 't': int(time.time())})}
                fails = 0
                if hit:
                    json.dump({'d': hit['data'], 'by': hit['by'], 'url': hit['url'], 'q': q},
                              open(os.path.join(ddir, key + '.json'), 'w'))
                    new += 1
                json.dump(idx, open(idx_path, 'w'), ensure_ascii=False, indent=0)
            except Exception as e:
                print('erreur', q, e, file=sys.stderr, flush=True)
                fails += 1
                if fails == MAX_FAILS:
                    print('Wikimedia refuse trop de requêtes, arrêt des recherches', file=sys.stderr, flush=True)
        e = idx.get(key, {'none': True})
        for f in ('photo', 'photo_by', 'photo_url'):
            it.pop(f, None)
        if not e.get('none'):
            it.update(photo=key, photo_by=e['by'], photo_url=e['url']); found += 1
    json.dump(idx, open(idx_path, 'w'), ensure_ascii=False, indent=0)
    json.dump(data, open(news, 'w', encoding='utf-8'), ensure_ascii=False)
    print(f'{found} infos avec photo, {new} nouvelles photos')


if __name__ == '__main__':
    main(*sys.argv[1:5])
