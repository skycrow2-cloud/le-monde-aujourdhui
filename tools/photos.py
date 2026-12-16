#!/usr/bin/env python3
"""Ajoute une photo (Wikimedia Commons, licence libre) à chaque info de news.json.

Usage : python3 -I tools/photos.py <news.json> <dossier photos/> <dossier db/> [budget en minutes, 20 par défaut]

Au-delà du budget, les infos restantes n'ont pas de photo (elles seront
complétées au passage suivant, les photos trouvées sont gardées).

- Requête de recherche : champ `pq` de l'info (ex. « Lukas Dhont »), sinon `city`.
- Écrit photos/<clé>.webp (pour GitHub Pages) et db/<clé>.json (document
  `photos/<clé>` de la base de la page Claude, image en data URI).
- Ajoute à chaque info `photo` (clé), `photo_by` (auteur · licence) et
  `photo_url` (page Commons). Réutilise les photos déjà trouvées (photos/index.json).
"""
import base64, hashlib, html, io, json, os, re, sys, time, urllib.parse, urllib.request

from PIL import Image

UA = 'NewsPhotoFetcher/1.0 (generic client)'
API = 'https://commons.wikimedia.org/w/api.php'
BAD = re.compile(r'\b(maps?|carte|flags?|drapeau|coat[ _]of[ _]arms|blason|logos?|locator|location[ _]map|diagram|'
                 r'signature|seal|emblem|plan|svg|chart|stamps?|banknote|coins?)\b', re.I)
W, H = 480, 270


def get(url, tries=7):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and i < tries - 1:
                print('429', url[:60], file=sys.stderr, flush=True)
                time.sleep(30 * (i + 1)); continue
            raise
    return None


def search(q):
    p = {'action': 'query', 'format': 'json', 'generator': 'search', 'gsrnamespace': 6,
         'gsrsearch': q + ' filetype:bitmap', 'gsrlimit': 12, 'prop': 'imageinfo',
         'iiprop': 'url|size|mime|extmetadata', 'iiurlwidth': 960}
    d = json.loads(get(API + '?' + urllib.parse.urlencode(p)))
    pages = sorted((d.get('query') or {}).get('pages', {}).values(), key=lambda x: x.get('index', 99))
    good = re.compile(r'skyline|panorama|view|vue|centre|center|downtown|aerial|cathedral|hall|square|place|street|portrait|20[12]\d', re.I)
    pages.sort(key=lambda pg: 0 if good.search(pg['title']) else 1)
    for pg in pages:
        ii = (pg.get('imageinfo') or [{}])[0]
        if ii.get('mime') != 'image/jpeg' or BAD.search(pg['title']):
            continue
        if ii.get('width', 0) < 640 or ii.get('height', 0) < 400:
            continue
        m = ii.get('extmetadata', {})
        lic = (m.get('LicenseShortName') or {}).get('value', '')
        if not re.search(r'CC|Public domain|PD', lic, re.I):
            continue
        by = html.unescape(re.sub(r'<[^>]+>', '', (m.get('Artist') or {}).get('value', ''))).strip()
        thumb = ii.get('thumburl') or ii['url']
        thumb = re.sub(r'^https://thumb\.wikimedia\.org/', 'https://upload.wikimedia.org/', thumb).split('?')[0]
        return {'img': thumb, 'by': (by[:60] + ' · ' if by else '') + lic, 'url': ii['descriptionurl']}
    return None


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
    found = new = 0
    for it in data.get('items', []):
        q = str(it.get('pq') or '').strip()
        if not q and it.get('city'):
            q = '"%s" %s' % (it['city'], country(it))
        if not q:
            continue
        key = hashlib.sha1(q.lower().encode()).hexdigest()[:12]
        if key not in idx and time.time() < stop:
            time.sleep(8)
            try:
                hit = search(q)
                if hit:
                    time.sleep(4)
                    webp = crop(get(hit['img']))
                    open(os.path.join(pdir, key + '.webp'), 'wb').write(webp)
                    hit['data'] = 'data:image/webp;base64,' + base64.b64encode(webp).decode()
                idx[key] = {'q': q, **({k: hit[k] for k in ('by', 'url')} if hit else {'none': True})}
                if hit:
                    json.dump({'d': hit['data'], 'by': hit['by'], 'url': hit['url'], 'q': q},
                              open(os.path.join(ddir, key + '.json'), 'w'))
                    new += 1
                json.dump(idx, open(idx_path, 'w'), ensure_ascii=False, indent=0)
            except Exception as e:
                print('erreur', q, e, file=sys.stderr)
                continue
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
