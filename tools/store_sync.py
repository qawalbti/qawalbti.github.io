# -*- coding: utf-8 -*-
"""Keep the catalogue in sync with the live Basata store.

Runs inside the published site repo (default: the repo root, or argv[1]).
What it does every run:
  1. reads the store home page and extracts every published product (slug, name, price)
  2. compares with tools/products.json (the single source of prices)
  3. rewrites the price on every product card and every sticky buy bar in the repo
  4. for products that exist in the store but not on the site: generates /p/<slug>/,
     downloads the cover (400/800 webp + og jpg), adds a card, adds a sitemap entry
  5. updates the homepage counters (total / free / per-category chips)
Exit code 0 = nothing changed, 1 = files changed (the workflow commits them).
"""
import html
import io
import json
import os
import re
import sys
import time
import urllib.request

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else '.')
STORE = 'https://qawalbti.basata.shop'
SITE = 'https://qawalbti.github.io'
DATA = os.path.join(ROOT, 'tools', 'products.json')
UA = {'User-Agent': 'Mozilla/5.0 (compatible; qawalbti-catalog-sync/1.0)',
      'Cache-Control': 'no-cache', 'Pragma': 'no-cache'}


def fetch(url, timeout=60):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout).read()


def read(p):
    with open(p, encoding='utf-8') as f:
        return f.read()


def write(p, s):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f:
        f.write(s)


# ---------------------------------------------------------------- store list
def store_products():
    # cache-buster: the store CDN can serve a stale list right after a price change
    page = fetch(STORE + '/?v=%d' % int(time.time())).decode('utf-8', 'replace')
    arts = re.findall(r'<article[^>]*>.*?</article>', page, re.S)
    out = []
    for a in arts:
        sl = re.search(r'href="/p/([a-z0-9\-]+)"', a)
        nm = re.search(r'aria-label="([^"]+)"', a)
        img = re.search(r'<img[^>]+src="([^"]+)"', a)
        if not sl:
            continue
        text = html.unescape(re.sub(r'<[^>]+>', ' ', a))
        m = re.search(r'([\d٠-٩,]{1,6})\s*ج\.م', text)
        price = 'مجاني' if (m and m.group(1).strip() in ('0', '٠')) else ('%s ج.م' % m.group(1) if m else '')
        img_url = html.unescape(img.group(1)) if img else None
        if img_url and img_url.startswith('/'):
            img_url = STORE + img_url
        out.append({'slug': sl.group(1),
                    'name': html.unescape(nm.group(1)).strip() if nm else sl.group(1),
                    'price': price,
                    'img': img_url})
    return out


# ---------------------------------------------------------------- price pass
CARD_RE = re.compile(r'<article class="card"[^>]*>.*?</article>', re.S)
PRICE_RE = re.compile(r'<div class="price[^"]*">(.*?)</div>', re.S)
SLUG_RE = re.compile(r'href="(?:\.\./)*/?p/([a-z0-9\-]+)/?(?:index\.html)?"')
BUYBAR_RE = re.compile(r'(<div class="buybar"><span class="p[^"]*">)(.*?)(</span>)', re.S)
PP_RE = re.compile(r'(<p class="pp-price[^"]*">)([^<]*)(<)')
LD_RE = re.compile(r'("price"\s*:\s*")([0-9]+)(")')


def html_files():
    for base, _dirs, names in os.walk(ROOT):
        if '.git' in base:
            continue
        for n in names:
            if n.endswith('.html'):
                yield os.path.join(base, n)


def sync_prices(prices):
    changed = 0

    def fix_card(m):
        nonlocal changed
        card = m.group(0)
        sm = SLUG_RE.search(card)
        pm = PRICE_RE.search(card)
        if not sm or not pm:
            return card
        label = prices.get(sm.group(1))
        if not label:
            return card
        if 'مجاني' in label:
            want, new = 'مجاني', '<div class="price free">مجاني</div>'
        else:
            num = re.match(r'(\d{2,4})', label)
            if not num:
                return card
            want, new = num.group(1), '<div class="price">%s <i>ج.م</i></div>' % num.group(1)
        shown = pm.group(1).strip()
        if shown == want or (want + ' ') in shown:
            return card
        changed += 1
        return card[:pm.start()] + new + card[pm.end():]

    for path in html_files():
        s = read(path)
        o = s
        s = CARD_RE.sub(fix_card, s)
        if os.sep + 'p' + os.sep in path and path.endswith('index.html'):
            slug = os.path.basename(os.path.dirname(path))
            label = prices.get(slug)
            if label:
                want = 'مجاني' if 'مجاني' in label else re.match(r'(\d{2,4})', label).group(1) + ' ج.م'

                def fix_bar(m):
                    nonlocal changed
                    if m.group(2).strip() == want:
                        return m.group(0)
                    changed += 1
                    return m.group(1) + want + m.group(3)

                s = BUYBAR_RE.sub(fix_bar, s)
                num = None if 'مجاني' in label else re.match(r'(\d{2,4})', label).group(1)

                def fix_pp(m):
                    nonlocal changed
                    want = 'مجاني' if num is None else num
                    if m.group(2).strip() == want:
                        return m.group(0)
                    changed += 1
                    return m.group(1) + want + ' ' + m.group(3)

                s = PP_RE.sub(fix_pp, s)
                if num is not None:
                    def fix_ld(m):
                        nonlocal changed
                        if m.group(2) == num:
                            return m.group(0)
                        changed += 1
                        return m.group(1) + num + m.group(3)
                    s = LD_RE.sub(fix_ld, s)
        if s != o:
            write(path, s)
    return changed


# ---------------------------------------------------------------- new pages
def card_html(slug, name, price, cat, prefix=''):
    price_html = 'مجاني' if 'مجاني' in price else price.replace(' ج.م', ' <i>ج.م</i>')
    return ('<article class="card" data-cat="%s" data-s="%s %s">\n'
            '  <div class="thumb">\n'
            '    <img src="%simages/%s-400.webp" srcset="%simages/%s-400.webp 400w, %simages/%s-800.webp 800w"\n'
            '      sizes="(min-width:960px) 25vw, 100vw" alt="غلاف %s"\n'
            '      width="400" height="400" loading="lazy" decoding="async">\n  </div>\n'
            '  <div class="card-b">\n    <h3><a href="/p/%s/">%s</a></h3>\n'
            '    <div class="price">%s</div>\n    <span class="go">شوف المنتج</span>\n  </div>\n</article>'
            % (cat, name, cat, prefix, slug, prefix, slug, prefix, slug, name,
               slug, name, price_html))


def make_images(url, slug):
    from PIL import Image
    raw = fetch(url)
    im = Image.open(io.BytesIO(raw)).convert('RGB')
    for size in (400, 800):
        out = im.copy()
        out.thumbnail((size, size), Image.LANCZOS)
        write(os.path.join(ROOT, 'images', '%s-%d.webp' % (slug, size)), '')  # touch path
        out.save(os.path.join(ROOT, 'images', '%s-%d.webp' % (slug, size)), 'WEBP', quality=88)
    og = os.path.join(ROOT, 'images', 'og', '%s.jpg' % slug)
    os.makedirs(os.path.dirname(og), exist_ok=True)
    sq = im.copy()
    sq.thumbnail((800, 800), Image.LANCZOS)
    sq.save(og, 'JPEG', quality=88)


def new_page(slug, name, price, cat, img, template_free='35whk', template_paid='ko16t'):
    free = 'مجاني' in price
    tpl = read(os.path.join(ROOT, 'p', template_free if free else template_paid, 'index.html'))
    header = tpl[tpl.find('<header class="head">'):tpl.find('<main id="main">')]
    tail = tpl[tpl.rfind('</main>'):]
    title = '%s | كتالوج قوالبتي' % name
    meta = ('%s — ملف رقمي عربي من قوالبتي. %s'
            % (name, 'مجاني: بتسجّل بياناتك على المتجر وتحمّله في نفس اللحظة.'
               if free else 'السعر %s على متجر بساطة، والتحميل فوري بعد الدفع.' % price))
    url = '%s/p/%s/' % (SITE, slug)
    store_url = '%s/p/%s' % (STORE, slug)
    ld = {"@context": "https://schema.org", "@type": "Product", "name": name,
          "description": meta, "image": ['%s/images/og/%s.jpg' % (SITE, slug)],
          "brand": {"@type": "Brand", "name": "قوالبتي"}, "category": cat,
          "offers": {"@type": "Offer", "url": store_url,
                     "price": "0" if free else re.match(r'(\d{2,4})', price).group(1),
                     "priceCurrency": "EGP", "availability": "https://schema.org/InStock",
                     "seller": {"@type": "Organization", "name": "قوالبتي"}}}
    crumb = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "كتالوج قوالبتي", "item": SITE + "/"},
        {"@type": "ListItem", "position": 2, "name": cat, "item": SITE + "/?cat=" + cat},
        {"@type": "ListItem", "position": 3, "name": name, "item": url}]}
    head = (
        '<!doctype html>\n<html lang="ar" dir="rtl">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '<title>%s</title>\n<meta name="description" content="%s">\n'
        '<link rel="canonical" href="index.html">\n<meta property="og:type" content="product">\n'
        '<meta property="og:site_name" content="قوالبتي">\n<meta property="og:locale" content="ar_EG">\n'
        '<meta property="og:title" content="%s">\n<meta property="og:description" content="%s">\n'
        '<meta property="og:url" content="%s">\n<meta property="og:image" content="%s/images/og/%s.jpg">\n'
        '<meta name="twitter:card" content="summary_large_image">\n'
        '<meta name="twitter:title" content="%s">\n<meta name="twitter:description" content="%s">\n'
        '<meta name="twitter:image" content="%s/images/og/%s.jpg">\n'
        '<meta name="theme-color" content="#0d2c48">\n'
        '<link rel="icon" href="../../assets/icon-192.png" sizes="192x192">\n'
        '<link rel="icon" href="../../assets/icon-512.png" sizes="512x512">\n'
        '<link rel="apple-touch-icon" href="../../assets/icon-180.png">\n'
        '<link rel="stylesheet" href="../../assets/fonts.css">\n'
        '<link rel="stylesheet" href="../../assets/style.css">\n'
        '<script src="../../assets/app.js" defer></script>\n'
        '<script type="application/ld+json">%s</script>\n'
        '<script type="application/ld+json">%s</script>\n'
        '</head><body class="has-buybar">\n'
        % (title, meta, title, meta, url, SITE, slug, title, meta, SITE, slug,
           json.dumps(ld, ensure_ascii=False), json.dumps(crumb, ensure_ascii=False)))
    cat_href = '../../index.html%%3Fcat=%s.html' % cat.replace(' ', '&#32;')
    price_html = 'مجاني' if free else '%s <small>ج.م</small>' % re.match(r'(\d{2,4})', price).group(1)
    buy_note = ('الملف مجاني — بتسجّل بياناتك على المتجر وتحمّله في نفس اللحظة.' if free
                else 'الدفع والتحميل بيتم على متجر بساطة، والتحميل فوري بعد الدفع.')
    btn = 'حمّل النسخة المجانية من المتجر' if free else 'اشترِ من المتجر'
    tick = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" '
            'stroke-linecap="round" stroke-linejoin="round"><path d="m4 12 5 5L20 6"/></svg>')
    arrow = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" '
             'stroke-linecap="round" stroke-linejoin="round"><path d="M15 3h6v6"/>'
             '<path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/></svg>')
    facts = ['الصيغة: ملف رقمي', 'اللغة: العربية',
             'تحميل فوري بعد التسجيل' if free else 'تحميل فوري بعد الدفع',
             'تحديثات مجانية مدى الحياة', 'يعمل على الموبايل والكمبيوتر']
    body = (header + '<main id="main"><div class="wrap">\n'
            '<nav class="crumb" aria-label="مسار التصفح"><a href="../../index.html">الكتالوج</a>'
            '<span>/</span><a href="%s">%s</a><span>/</span>'
            '<span style="opacity:1;color:#3d4d59">%s</span></nav>\n'
            '<article class="pp">\n'
            '  <div class="pp-media"><img src="../../images/%s-800.webp" alt="غلاف %s" width="800" height="800" fetchpriority="high" decoding="async"></div>\n'
            '  <div class="pp-info">\n'
            '    <div class="tagrow"><a class="tag cat" href="%s">%s</a><span class="tag">ملف رقمي</span>%s</div>\n'
            '    <h1>%s</h1>\n    <p class="pp-price%s">%s</p>\n'
            '    <p class="buy-note">%s</p>\n'
            '    <a class="btn-buy" href="%s" target="_blank" rel="noopener">%s\n      %s\n    </a>\n'
            '    <ul class="facts">%s</ul>\n  </div>\n</article>\n\n'
            '<section class="desc">\n  <h2 class="sec-h">عن المنتج</h2>\n  <p>%s</p>\n</section>\n</main>\n'
            % (cat_href, cat, name, slug, name, cat_href, cat,
               '<span class="tag" style="background:#fde8c4;color:#7a4a05">مجاني</span>' if free else '',
               name, ' free' if free else '', price_html, buy_note, store_url, btn, arrow,
               ''.join('<li>%s<span>%s</span></li>' % (tick, f) for f in facts), meta))
    bar = ('<div class="buybar"><span class="p%s">%s</span><a href="%s" target="_blank" rel="noopener">%s</a></div>'
           % (' free' if free else '', 'مجاني' if free else price,
              store_url, 'حمّل من المتجر' if free else 'اشترِ من المتجر'))
    tail = re.sub(r'<div class="buybar">.*?</div>', bar, tail, count=1, flags=re.S)
    write(os.path.join(ROOT, 'p', slug, 'index.html'), body + tail)


# ---------------------------------------------------------------- homepage
def guess_cat(name):
    rules = [('فرح', 'أعراس'), ('زواج', 'أعراس'), ('سكن', 'بيت وسكن'), ('شقة', 'بيت وسكن'),
             ('إيجار', 'بيت وسكن'), ('مذاكرة', 'دراسة وطلاب'), ('دراسة', 'دراسة وطلاب'),
             ('جامعة', 'دراسة وطلاب'), ('مصاريف', 'مصاريف وميزانية'), ('ميزانية', 'مصاريف وميزانية'),
             ('وزن', 'صحة ووزن'), ('دايت', 'صحة ووزن'), ('أكل', 'أكل ومطاعم'), ('مطعم', 'أكل ومطاعم'),
             ('كافيه', 'أكل ومطاعم'), ('شغل', 'شغل ووظيفة'), ('مستقل', 'شغل ووظيفة'),
             ('وظيفة', 'شغل ووظيفة'), ('مقابلة', 'شغل ووظيفة'), ('مفكرة', 'مفكرات وأجندات'),
             ('بلانر', 'مفكرات وأجندات'), ('٢٠٢٧', 'مفكرات وأجندات'), ('ستيكر', 'مفكرات وأجندات'),
             ('أطفال', 'كتب'), ('حروفي', 'كتب'), ('رمضان', 'كتب'), ('كتاب', 'كتب')]
    for key, cat in rules:
        if key in name:
            return cat
    return 'كتب'


def rebuild_itemlist(s):
    """Rebuild the homepage ItemList JSON-LD from the cards actually on the page."""
    import json as _json
    m = re.search(r'<script type="application/ld\+json">(\s*\{"@context": "https://schema\.org", "@type": "ItemList".*?)</script>', s, re.S)
    if not m:
        return s
    entries = []
    for c in re.findall(r'<article class="card"[^>]*>.*?</article>', s, re.S):
        sm = re.search(r'href="/p/([a-z0-9\-]+)/"', c)
        nm = re.search(r'<h3><a[^>]*>(.*?)</a></h3>', c, re.S)
        if not sm or not nm:
            continue
        entries.append({"@type": "ListItem", "position": len(entries) + 1,
                        "url": "%s/p/%s/" % (SITE, sm.group(1)),
                        "name": html.unescape(re.sub(r'<[^>]+>', '', nm.group(1))).strip()})
    d = {"@context": "https://schema.org", "@type": "ItemList", "itemListElement": entries}
    return s[:m.start(1)] + _json.dumps(d, ensure_ascii=False) + s[m.end(1):]


def homepage_sync(new_items):
    path = os.path.join(ROOT, 'index.html')
    s = read(path)
    grid_at = s.find('<div class="grid" id="grid">')
    if grid_at < 0:
        return s
    depth, gend = 0, None
    for m in re.finditer(r'<div\b|</div>', s[grid_at:]):
        depth += 1 if m.group(0) == '<div' else -1
        if depth == 0:
            gend = grid_at + m.end()
            break
    grid = s[grid_at:gend]
    cards = re.findall(r'<article class="card"[^>]*>.*?</article>', grid, re.S)
    present = {SLUG_RE.search(c).group(1) for c in cards if SLUG_RE.search(c)}
    added = []
    for item in new_items:
        if item['slug'] in present:
            continue
        cat = guess_cat(item['name'])
        if 'مجاني' in item['price']:
            free_at = s.find('<section id="free-files">')
            if free_at > 0:
                ins = s.find('<div class="grid">', free_at) + len('<div class="grid">')
                s = s[:ins] + '\n' + card_html(item['slug'], item['name'], item['price'], cat) + s[ins:]
                added.append(item['slug'])
        else:
            grid = s[grid_at:gend]
            s = s[:gend - len('</div>')] + '\n' + card_html(item['slug'], item['name'], item['price'], cat) + s[gend - len('</div>'):]
            added.append(item['slug'])
            gend = s.find('</div>', s.find('<article class="card"', grid_at)) if False else gend + len(card_html(item['slug'], item['name'], item['price'], cat)) + 1
    # counters
    paid = re.findall(r'<article class="card"[^>]*>.*?</article>', s[s.find('<div class="grid" id="grid">'):s.find('<section id="free-files">')], re.S)
    total = len(re.findall(r'<article class="card"', s))
    free = len(re.findall(r'<article class="card"', s[s.find('<section id="free-files">'):])) if '<section id="free-files">' in s else 0
    s = re.sub(r'<li><b>\d+</b> منتج</li>', '<li><b>%d</b> منتج</li>' % total, s, count=1)
    s = re.sub(r'<li><b>\d+</b> ملف مجاني</li>', '<li><b>%d</b> ملف مجاني</li>' % free, s, count=1)
    s = re.sub(r'<p class="count" id="count">([^<]*)<b>\d+</b>', r'<p class="count" id="count">\g<1><b>%d</b>' % len(paid), s, count=1)
    counts = {}
    for c in paid:
        m = re.search(r'data-cat="([^"]+)"', c)
        if m:
            counts[html.unescape(m.group(1))] = counts.get(html.unescape(m.group(1)), 0) + 1

    def chip(m):
        cat = html.unescape(m.group(1))
        n = len(paid) if cat == 'all' else counts.get(cat, 0)
        return re.sub(r'(<span class="n">)\d+(</span>)', r'\g<1>%d\g<2>' % n, m.group(0), count=1)

    s = re.sub(r'<button class="chip" data-cat="([^"]*)"[^>]*>.*?</button>', chip, s, flags=re.S)
    s = rebuild_itemlist(s)
    write(path, s)
    return added


def main():
    store = store_products()
    if len(store) < 30:
        print('ERROR: store list looks broken (%d products parsed) — failing loudly' % len(store))
        return 1
    prices = {p['slug']: p['price'] for p in store if p['price']}
    old = {}
    if os.path.exists(DATA):
        old = {p['slug']: p for p in json.load(open(DATA, encoding='utf-8'))}
    new_items = [p for p in store if not os.path.exists(os.path.join(ROOT, 'p', p['slug'], 'index.html'))]

    for item in new_items:
        cat = guess_cat(item['name'])
        print('+ new product:', item['slug'], item['name'], item['price'], '→', cat)
        if item.get('img'):
            try:
                make_images(item['img'], item['slug'])
            except Exception as e:
                print('  image failed:', e)
        new_page(item['slug'], item['name'], item['price'], cat, item.get('img'))

    fixed = sync_prices(prices)
    print('prices rewritten:', fixed)

    added = homepage_sync(new_items) if new_items else []
    if added:
        print('cards added:', added)

    # sitemap
    sm_path = os.path.join(ROOT, 'sitemap.xml')
    sm = read(sm_path)
    sm_changed = False
    for p in store:
        loc = '%s/p/%s/' % (SITE, p['slug'])
        if loc not in sm:
            sm = sm.replace('</urlset>', '<url><loc>%s</loc><changefreq>monthly</changefreq>'
                                        '<priority>0.7</priority></url>\n</urlset>' % loc)
            sm_changed = True
    if sm_changed:
        write(sm_path, sm)

    merged = []
    for p in store:
        prev = old.get(p['slug'], {})
        merged.append({'slug': p['slug'], 'name': p['name'], 'price': p['price'],
                       'desc': prev.get('desc', '')})
    data_changed = json.dumps(merged, ensure_ascii=False, sort_keys=True) != \
        json.dumps(list(old.values()), ensure_ascii=False, sort_keys=True)
    if data_changed:
        write(DATA, json.dumps(merged, ensure_ascii=False, indent=1))

    changed = bool(new_items or fixed or added or sm_changed or data_changed)
    summary = ('store products: %d | new pages: %d | prices rewritten: %d | '
               'cards added: %d | sitemap: %s | data: %s'
               % (len(store), len(new_items), fixed, len(added or []), sm_changed, data_changed))
    print(summary)
    step_summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if step_summary:
        with open(step_summary, 'a', encoding='utf-8') as f:
            f.write('## store-sync\n\n' + summary + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
