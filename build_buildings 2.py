"""Builds buildings.json (everything) and data/ (small files the game loads)."""
import json, os, re, time, urllib.parse, urllib.request

API = 'https://en.wikipedia.org/w/api.php'
UA = 'building-guess-game/1.0 (GitHub Actions data build)'  # Wikipedia requires one
TEMPLATES = ['Infobox building', 'Infobox religious building', 'Infobox museum',
             'Infobox church', 'Infobox historic site']

def get(params):
    url = API + '?' + urllib.parse.urlencode(params)
    for attempt in range(8):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            data = json.load(urllib.request.urlopen(req, timeout=60))
            if 'error' not in data:
                return data
            print(data['error'])
        except Exception as e:
            print('retrying:', e)
        time.sleep(min(120, 5 * 2 ** attempt))
    raise SystemExit('Wikipedia kept failing')

def batches(template):
    base = dict(action='query', format='json', formatversion=2, maxlag=5,
        generator='embeddedin', geititle='Template:' + template, geinamespace=0, geilimit=20,
        prop='pageimages|coordinates|revisions|extracts|pageviews|langlinks',
        lllimit='max',
        piprop='thumbnail', pithumbsize=960, pilimit='max', colimit='max',
        rvprop='content', rvslots='main', exintro=1, explaintext=1, exsentences=3,
        exlimit='max', pvipdays=30)
    cont, pages = {}, {}
    while True:
        data = get({**base, **cont})
        for p in data.get('query', {}).get('pages', []):
            old = pages.setdefault(p['pageid'], {})
            links = old.get('langlinks', []) + p.get('langlinks', [])
            old.update({k: v for k, v in p.items() if v not in (None, {}, [], '')})
            old['langlinks'] = links
        if data.get('batchcomplete'):
            yield list(pages.values())
            pages = {}
        if 'continue' not in data:
            return
        cont = data['continue']
        time.sleep(0.1)

def field(text, names):
    m = re.search(r'\|[ \t]*(?:%s)[ \t]*=([\s\S]*?)(?=\n\s*\||\n\}\})' % names, text, re.I)
    if not m:
        return ''
    v = re.sub(r'<!--[\s\S]*?-->|<ref[^>]*/>|<ref[\s\S]*?</ref>', '', m[1])
    v = re.sub(r'\[\[(?:[^\]|]*\|)?([^\]]*)\]\]', r'\1', v)
    v = re.sub(r'<br\s*/?>|\n\s*\*|\*', '|', v, flags=re.I)
    v = re.sub(r"\{\{[^|{}]*\|?|\}\}|<[^>]*>|''+", '', v)
    return ', '.join(x.strip() for x in v.split('|') if x.strip() and not re.match(r'\w+\s*=', x.strip()))

def parse(p):
    try:
        img, at = p['thumbnail']['source'], p['coordinates'][0]
        text = p['revisions'][0]['slots']['main']['content']
    except (KeyError, IndexError):
        return None
    if not re.search(r'\.jpe?g', img, re.I) or re.search(
            r'map|plan|logo|drawing|render|engraving|painting', urllib.parse.unquote(img), re.I):
        return None
    who = field(text, 'architect|architects')
    done = re.search(r'\b(1\d{3}|20[0-2]\d)\b', field(text,
        'completion_date|year_completed|completed_date|completed|built|opened_date|opened|open'))
    if not done or field(text, 'demolished_date|demolished'):
        return None
    views = sum(v or 0 for v in p.get('pageviews', {}).values())
    return [p['title'], round(at['lon'], 5), round(at['lat'], 5), img,
            who[:160], int(done[1]), p.get('extract', '')[:450], p['pageid'], views, len(p.get('langlinks', []))]

def main():
    found = {}
    for t in TEMPLATES:
        for n, pages in enumerate(batches(t)):
            for p in pages:
                row = parse(p)
                if row:
                    found[p['pageid']] = row
            if n % 50 == 0:
                print(t, 'batch', n, 'kept', len(found), flush=True)
    rows = sorted(found.values(), key=lambda r: -r[8])
    # fame: 70% how many language editions cover it, 30% recent English page views
    eligible = [r for r in rows if r[8] >= 300]
    def ranks(col):
        order = {v: i for i, v in enumerate(sorted(r[col] for r in eligible))}
        return {r[7]: order[r[col]] / max(1, len(eligible) - 1) for r in eligible}
    langs, views = ranks(9), ranks(8)
    eligible.sort(key=lambda r: -(0.7 * langs[r[7]] + 0.3 * views[r[7]]))
    a, b = len(eligible) // 10, len(eligible) * 4 // 10  # top 10% easy, next 30% medium
    levels = {'easy': eligible[:a], 'medium': eligible[a:b], 'hard': eligible[b:]}
    if not all(levels.values()):
        raise SystemExit('A difficulty level came out empty, so nothing was saved')
    os.makedirs('data', exist_ok=True)
    def save(path, data):
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
    counts = {}
    for name, pool in levels.items():
        counts[name] = (len(pool) + 199) // 200
        for k in range(counts[name]):
            save(f'data/{name}-{k}.json', pool[k::counts[name]])  # even-sized files
        print(name, len(pool))
    save('data/index.json', counts)
    save('buildings.json', rows)
    print('done:', len(rows), 'buildings')

if __name__ == '__main__':
    main()
