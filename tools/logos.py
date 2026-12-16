#!/usr/bin/env python3
"""Trouve un logo (Wikimedia Commons) pour chaque sujet suivi.

Usage : python3 -I tools/logos.py <prefs.json> <dossier logos/> <dossier db/> [budget en minutes] [domaines.json]

- [domaines.json] : {"sujet": "site-officiel.be", ...} (facultatif). Pour un sujet
  qui a un site, on prend d'abord l'icône du site (service d'icônes de Google, puis
  DuckDuckGo) ; sinon, ou à défaut, un logo de Wikimedia Commons.

- <prefs.json> : le document `prefs/main` de la base (champ `subjects`).
- Écrit logos/<clé>.png et logos.json (GitHub Pages, à côté de logos/),
  et db/logos_index.json (document `logos/index` de la base de la page Claude,
  logos en data URI : la page Claude ne peut afficher que ses propres images).
- logos/index.json garde les recherches déjà faites ; un sujet sans logo est
  recherché de nouveau après 7 jours.
"""
import base64, datetime, hashlib, io, json, os, re, sys, time, unicodedata, urllib.parse, urllib.request

from PIL import Image

UA = 'NewsLogoFetcher/1.0 (generic client)'
API = 'https://commons.wikimedia.org/w/api.php'
KIND = re.compile(r'\b(logo|logotype|wordmark|emblem|embl[eè]me|insignia|flag of|drapeau)', re.I)
BAD = re.compile(r'\b(old|former|ancien|historic|19\d\d|map|carte|photo|building|b[aâ]timent)\b', re.I)
H, MAXW = 48, 160
RETRY_DAYS = 7
GENERIC = set('logo logos logotype wordmark emblem embleme insignia flag of drapeau du de la le les the and et svg png '
              'new nouveau official officiel color colour couleur black white noir blanc blue bleu horizontal vertical '
              'portrait landscape small large full text simple flat icon symbol'.split())


def norm(s):
    s = unicodedata.normalize('NFD', str(s).lower())
    return ''.join(c for c in s if not unicodedata.combining(c)).strip()


def get(url, tries=6):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read()
            if body.startswith(b'You are making too many requests') or b'cirrussearch-too-busy' in body[:300]:
                raise urllib.error.HTTPError(url, 429, 'busy', {}, None)
            return body
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and i < tries - 1:
                print('attente (429)', file=sys.stderr, flush=True)
                time.sleep(30 * (i + 1)); continue
            raise


def search(subject):
    n = norm(subject)
    word = re.compile(r'(^|[^a-z0-9])' + re.escape(n) + r'($|[^a-z0-9])')
    for q in (f'intitle:"{subject}" intitle:logo', f'intitle:"{subject}" logo', f'intitle:"{subject}" emblem OR flag'):
        p = {'action': 'query', 'format': 'json', 'generator': 'search', 'gsrnamespace': 6,
             'gsrsearch': q, 'gsrlimit': 15, 'prop': 'imageinfo', 'iiprop': 'url|mime|size',
             'iiurlheight': H * 2}
        d = json.loads(get(API + '?' + urllib.parse.urlencode(p)))
        pages = sorted((d.get('query') or {}).get('pages', {}).values(), key=lambda x: x.get('index', 99))
        best = None
        for pg in pages:
            t = pg['title'][5:].rsplit('.', 1)[0].replace('_', ' ')
            ii = (pg.get('imageinfo') or [{}])[0]
            if ii.get('mime') not in ('image/svg+xml', 'image/png', 'image/jpeg', 'image/webp'):
                continue
            if not word.search(norm(t)) or not KIND.search(t) or BAD.search(t):
                continue
            extra = [w for w in re.findall(r'[a-z0-9]+', norm(t).replace(n, ' ')) if w not in GENERIC and not w.isdigit()]
            if len(extra) > 1:  # « Lyon TCL logo RESA » n'est pas le logo de « RESA »
                continue
            score = (0 if ii['mime'] == 'image/svg+xml' else 1) + (0 if re.search(r'logo', t, re.I) else 2) + len(t) / 100
            if best is None or score < best[0]:
                best = (score, ii, pg['title'])
        if best:
            ii = best[1]
            img = re.sub(r'^https://thumb\.wikimedia\.org/', 'https://upload.wikimedia.org/', ii.get('thumburl') or ii['url'])
            return {'img': img, 'url': ii['descriptionurl'], 't': best[2]}
        time.sleep(3)
    return None


def site_icon(dom):
    dom = re.sub(r'^https?://', '', str(dom)).split('/')[0].strip().lower()
    if not re.fullmatch(r'[a-z0-9.-]+\.[a-z]{2,}', dom):
        return None
    for url in (f'https://t1.gstatic.com/faviconV2?client=SOCIAL&type=FAVICON&fallback_opts=TYPE,SIZE,URL&url=https://{dom}&size=128',
                f'https://icons.duckduckgo.com/ip3/{dom}.ico'):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=20) as r:
                raw = r.read()
            im = Image.open(io.BytesIO(raw))
            if min(max(im.info.get('sizes') or [im.size])) >= 32:
                return {'raw': raw, 'url': 'https://' + dom, 't': url.split('/')[2] + ' ' + dom}
        except Exception:
            continue  # 404 = pas d'icône pour ce site
    return None


def shrink(raw):
    im = Image.open(io.BytesIO(raw)).convert('RGBA')
    bg = Image.new('RGBA', im.size, (255, 255, 255, 255))
    flat = Image.alpha_composite(bg, im).convert('L')
    box = Image.eval(flat, lambda v: 255 if v < 245 else 0).getbbox()  # rogne les marges blanches/transparentes
    if box:
        im = im.crop(box)
    k = min(H / im.height, MAXW / im.width)
    im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    out = io.BytesIO(); im.save(out, 'PNG', optimize=True)
    return out.getvalue()


def main(prefs, ldir, ddir, budget='10', domains=None):
    stop = time.time() + float(budget) * 60
    os.makedirs(ldir, exist_ok=True); os.makedirs(ddir, exist_ok=True)
    idx_path = os.path.join(ldir, 'index.json')
    idx = json.load(open(idx_path)) if os.path.exists(idx_path) else {}
    subs = [s for s in (json.load(open(prefs, encoding='utf-8')).get('subjects') or []) if isinstance(s, str) and s.strip()][:20]
    now = datetime.datetime.now(datetime.timezone.utc)
    doms = {norm(k): v for k, v in (json.load(open(domains, encoding='utf-8')) if domains and os.path.exists(domains) else {}).items()}
    new = 0
    for s in subs:
        k = norm(s)
        e = idx.get(k)
        if e and e.get('none') and doms.get(k) and e.get('dom') != doms[k]:
            e = None  # nouveau site connu : on réessaie tout de suite
        if e and (not e.get('none') or now - datetime.datetime.fromisoformat(e['at']) < datetime.timedelta(days=RETRY_DAYS)):
            continue
        if time.time() > stop:
            break
        try:
            hit = site_icon(doms[k]) if doms.get(k) else None
            if not hit:
                time.sleep(5)
                hit = search(s)
            if hit:
                time.sleep(1)
                png = shrink(hit.get('raw') or get(hit['img']))
                key = hashlib.sha1(k.encode()).hexdigest()[:12]
                open(os.path.join(ldir, key + '.png'), 'wb').write(png)
                idx[k] = {'n': s, 'f': f'logos/{key}.png', 'url': hit['url']}
                new += 1
                print('logo', s, '<-', hit['t'])
            else:
                idx[k] = {'n': s, 'none': True, 'at': now.isoformat(), 'dom': doms.get(k)}
                print('aucun logo', s)
        except Exception as ex:
            print('erreur', s, ex, file=sys.stderr)
        json.dump(idx, open(idx_path, 'w'), ensure_ascii=False, indent=0)
    json.dump(idx, open(idx_path, 'w'), ensure_ascii=False, indent=0)
    want = {norm(s) for s in subs}
    root = os.path.dirname(os.path.abspath(ldir))
    hits = {k: v for k, v in idx.items() if k in want and not v.get('none') and os.path.exists(os.path.join(root, v['f']))}
    json.dump({k: {'f': v['f'], 'n': v['n']} for k, v in hits.items()},
              open(os.path.join(root, 'logos.json'), 'w'), ensure_ascii=False)
    items = {k: {'n': v['n'], 'd': 'data:image/png;base64,' + base64.b64encode(open(os.path.join(root, v['f']), 'rb').read()).decode()}
             for k, v in hits.items()}
    json.dump({'items': items, 'updated': now.isoformat()}, open(os.path.join(ddir, 'logos_index.json'), 'w'))
    print(f'{len(hits)} sujets avec logo sur {len(subs)}, {new} nouveaux')


if __name__ == '__main__':
    main(*sys.argv[1:6])
