"""Build the static water-filter database site (NSF certifications x EPA tap-water tests).

usage: python3 build_site.py DATA_DIR OUT_DIR [--site-url https://waterfilterdb.com] [--gtm-id GTM-XXX] [--amazon-tag xxx-20]

DATA_DIR: nsf.json.gz (parse_nsf.py), ucmr5.json.gz (agg_ucmr.py), sdwis.json.gz (merge_sdwis.py, optional)
Pages:
  /                              home: search by city / ZIP / filter, hubs
  /filter/<slug>/                one page per NSF-certified product (score + certified contaminants)
  /type/<slug>/                  filter types (pitcher, under-sink, RO, whole house, fridge ...)
  /contaminant/<slug>/           filters certified to reduce one contaminant (ranked)
  /brand/<slug>/                 certificate holders
  /water/<st>/                   state hub, utilities by population
  /water/<st>/<slug>/            one page per utility: EPA UCMR 5 PFAS + lithium results + matching filters
  /methodology/, /about/, /get-quote/, search-index.json, sitemaps, robots.txt
"""
import argparse, gzip, json, os, re, html, math, collections, datetime, shutil

ap = argparse.ArgumentParser()
ap.add_argument('data'); ap.add_argument('out')
ap.add_argument('--site-url', default='https://waterfilterdb.com')
ap.add_argument('--gtm-id', default='GTM-WJLNPS5L')
ap.add_argument('--amazon-tag', default='')
ap.add_argument('--lead-endpoint', default='https://api.web3forms.com/submit')
ap.add_argument('--web3forms-key', default='4787cd2e-e46f-48c2-aabe-cf38d67b1ad3')
ap.add_argument('--name', default='WaterFilterDB')
ap.add_argument('--lastmod', default='2026-12-10', help='sitemap lastmod; bump only when page content really changes')
ap.add_argument('--indexnow-key', default='b7e3c1f04a9d4e2f8c6a5d1e0f3b2a97')
ap.add_argument('--index-keep', default=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'index_keep.txt'),
                help='indexing waves: deep templated pages (/filter/<slug>/, /water/<st>/<slug>/) are noindex + left out of sitemaps unless listed here (one path per line) or kept by the rules below')
ap.add_argument('--keep-min-pop', type=int, default=100000, help='also keep utility pages for systems serving at least this many people')
ap.add_argument('--keep-us-filters', action='store_true', help='also keep every US-retail consumer filter page')
ap.add_argument('--queue-out', default='', help='write every still-gated deep page, in base wave order (big utilities first, then US-retail filters, then the rest by score), to this file; open_wave.py reads it')
ap.add_argument('--index-all', action='store_true', help='turn the gate off (index every page, as before 2026-12-12)')
ap.add_argument('--experts', default=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'experts'), help='dir of expert reviewer specs (*.json), see experts/README.md')
ap.add_argument('--articles', default=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'articles'), help='dir of blog article specs (*.json), see articles/README.md')
A = ap.parse_args()
SITE = A.site_url.rstrip('/'); NAME = A.name
TODAY = datetime.date.today()
esc = lambda s: html.escape(str(s if s is not None else ''), quote=True)
def slugify(s): return re.sub(r'[^a-z0-9]+', '-', (s or '').lower()).strip('-')[:80] or 'x'
def plural(n, w, p=None): return f'{n:,} {w}' if n == 1 else f'{n:,} {p or w + "s"}'
def load(n):
    p = os.path.join(A.data, n)
    return json.load(gzip.open(p, 'rt')) if os.path.exists(p) else None

# ---------------- blog article specs (rendered at the end, but loaded first so data pages can link to them) ----------------
ARTICLES = []
if os.path.isdir(A.articles):
    for fn in sorted(os.listdir(A.articles)):
        if fn.endswith('.json'):
            a = json.load(open(os.path.join(A.articles, fn), encoding='utf-8'))
            if a.get('status') == 'published': ARTICLES.append(a)
ARTICLES.sort(key=lambda a: (a.get('date_modified') or a['date_published'], a['slug']), reverse=True)
# Expert reviewers: _build/experts/<slug>.json, only status "published" is built or linked (see experts/README.md).
EXPERTS = {}
if os.path.isdir(A.experts):
    for fn in sorted(os.listdir(A.experts)):
        if fn.endswith('.json'):
            e = json.load(open(os.path.join(A.experts, fn), encoding='utf-8'))
            e['slug'] = fn[:-5]
            if e.get('status') == 'published': EXPERTS[e['slug']] = e
for a in ARTICLES:
    if a.get('reviewed_by') and a['reviewed_by'] not in EXPERTS:
        print(f"warning: {a['slug']}: reviewer '{a['reviewed_by']}' is not a published expert, no review line shown")
GUIDES = collections.defaultdict(list)  # 'contaminant:total-pfas' / 'type:refrigerator' / 'water' / 'brand:Brita' -> articles
for a in ARTICLES:
    for k in a.get('link_from', []): GUIDES[k].append(a)
def guides_box(*keys):
    seen = []; [seen.append(a) for k in keys for a in GUIDES.get(k, []) if a not in seen]
    if not seen: return ''
    return ('<div class="card guide"><b>Related guide' + ('s' if len(seen) > 1 else '') + ':</b> '
            + ' · '.join(f'<a href="/blog/{a["slug"]}/">{esc(a["title"])}</a>' for a in seen[:3]) + '</div>')

NSF = load('nsf.json.gz'); UCMR = load('ucmr5.json.gz'); SDWIS = load('sdwis.json.gz') or {}

# ---------------- contaminants ----------------
STD_NAME = {'042': 'NSF/ANSI 42 (aesthetic)', '044': 'NSF/ANSI 44 (softeners)', '053': 'NSF/ANSI 53 (health effects)',
            '055': 'NSF/ANSI 55 (UV)', '058': 'NSF/ANSI 58 (reverse osmosis)', '062': 'NSF/ANSI 62 (distillation)',
            '177': 'NSF/ANSI 177 (shower)', '401': 'NSF/ANSI 401 (emerging contaminants)', 'P231': 'NSF P231 (microbiological purifiers)'}
AESTHETIC = {'chlorine', 'taste-and-odor', 'chloramine', 'nominal-particulate', 'zinc', 'bacteriostatic-effects', 'filter-first',
             'hardness', 'efficiency-rated', 'free-available-chlorine', 'scale'}
def claim_key(c):
    c = re.sub(r'\s+', ' ', c).strip()
    if c.lower().startswith('nominal particulate'): c = 'Nominal Particulate Reduction'
    if c.lower().startswith('arsenic'): c = 'Arsenic Reduction'
    if c.lower().startswith('disinfection performance'): c = 'Disinfection Performance'
    disp = re.sub(r'\s*Reduction\s*$', '', c, flags=re.I).strip()
    return slugify(disp), disp
PRIORITY = {  # points toward the 40-point health score
    'lead': 8, 'pfoa': 4, 'pfos': 4, 'total-pfas': 6, 'arsenic': 4, 'nitrate-nitrite': 3, 'fluoride': 2,
    'chromium-hexavalent': 2, 'microplastics': 2, 'cyst': 2, 'voc': 2, 'mercury': 1}
NICE = {'pfoa': 'PFOA', 'pfos': 'PFOS', 'total-pfas': 'PFAS (total)', 'voc': 'VOCs', 'tds': 'TDS (total dissolved solids)',
        'cyst': 'Cysts (Giardia, Cryptosporidium)', 'nitrate-nitrite': 'Nitrate / Nitrite', 'taste-and-odor': 'Taste and Odor'}
INFO = {
    'lead': 'Lead enters tap water from old service lines, solder and fixtures, not usually from the treatment plant. There is no safe level for children.',
    'total-pfas': 'PFAS ("forever chemicals") are a family of thousands of man-made compounds. The NSF total-PFAS claim covers a panel of 15 PFAS compounds.',
    'pfoa': 'PFOA is one of the two most studied PFAS chemicals. EPA set an enforceable limit of 4.0 parts per trillion in 2024.',
    'pfos': 'PFOS is one of the two most studied PFAS chemicals. EPA set an enforceable limit of 4.0 parts per trillion in 2024.',
    'microplastics': 'Microplastics claims are tested with particles of 0.5 to 1 micron under NSF/ANSI 401.',
    'chlorine': 'Chlorine is added to disinfect water. It is safe at utility levels but affects taste and smell.',
    'chloramine': 'Chloramine is a longer-lasting disinfectant used by many large utilities. Standard carbon filters remove it poorly.',
    'fluoride': 'Fluoride is added by many utilities. Few filters are certified to reduce it, mostly reverse osmosis systems.',
    'arsenic': 'Arsenic occurs naturally in groundwater in parts of the West, Midwest and New England.',
    'nitrate-nitrite': 'Nitrate comes from fertilizer and septic systems, a concern mostly for private wells in farm areas.',
    'cyst': 'Cyst reduction covers chlorine-resistant parasites such as Giardia and Cryptosporidium.',
}
def cname(k, disp=None): return NICE.get(k, disp or k)

# ---------------- products ----------------
TYPE_MAP = [  # (regex on NSF product type, slug, label)
    (r'refrigerator', 'refrigerator', 'Refrigerator filters'), (r'pour through|pitcher', 'pitcher', 'Pitchers & dispensers'),
    (r'faucet mount', 'faucet', 'Faucet-mount filters'), (r'counter-?top', 'countertop', 'Countertop filters'),
    (r'point-of-entry|point of entry', 'whole-house', 'Whole-house filters'), (r'shower', 'shower', 'Shower filters'),
    (r'separate tap', 'under-sink-tap', 'Under-sink (separate faucet)'), (r'plumbed', 'under-sink', 'Under-sink (plumbed-in)'),
    (r'commerc|non home|component|resin|media|inhibitor|carbon|membrane|system: other|n/a', 'commercial', 'Commercial & components'),
]
TYPE_LABEL = {s: l for _, s, l in TYPE_MAP}
TYPE_LABEL.update({'reverse-osmosis': 'Reverse osmosis systems', 'softener': 'Water softeners', 'uv': 'UV disinfection systems', 'other': 'Other'})
TYPE_INTRO = {
    'pitcher': 'Gravity pitchers and dispensers are the cheapest way to filter drinking water, with no installation. Capacity per cartridge is small, so check the gallons rating.',
    'faucet': 'Faucet-mount filters clip onto a standard kitchen faucet. Cheap and renter-friendly, but they slow the flow.',
    'refrigerator': 'Refrigerator filters, both original (OEM) and aftermarket replacements. Many cheap aftermarket filters carry no certification, so the NSF listing matters here more than anywhere.',
    'under-sink': 'Plumbed-in under-sink filters connect to the cold line and filter all water from the kitchen tap.',
    'under-sink-tap': 'Under-sink systems with their own small faucet. High capacity and the broadest contaminant coverage outside of reverse osmosis.',
    'reverse-osmosis': 'Reverse osmosis (RO) systems push water through a membrane. They have the broadest coverage, including fluoride, arsenic, nitrate and PFAS, but waste some water and need installation.',
    'whole-house': 'Point-of-entry (whole-house) systems treat every tap and shower. They usually need professional installation.',
    'softener': 'Water softeners exchange hardness minerals (calcium, magnesium) for sodium or potassium. They protect pipes and appliances but are not drinking-water filters.',
    'shower': 'Shower filters certified under NSF/ANSI 177 reduce free chlorine.', 'uv': 'UV systems disinfect bacteria and viruses, mostly for private wells.',
    'countertop': 'Countertop units connect to the faucet with a diverter and sit next to the sink.',
}
INSTALL_TYPES = {'whole-house', 'softener', 'reverse-osmosis', 'uv'}

def ptype(types, stds):
    if '058' in stds: return 'reverse-osmosis'
    if '044' in stds: return 'softener'
    hits = [s for t in types for rx, s, _ in TYPE_MAP if re.search(rx, t, re.I)]
    cons = [h for h in hits if h != 'commercial']
    if cons: return cons[0]
    if '055' in stds: return 'uv'
    return hits[0] if hits else 'other'
CJK = re.compile(r'[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef\u3000-\u303f]+')
def clean(s): return re.sub(r'\s+', ' ', CJK.sub(' ', s or '')).strip(' -,')

def num(s):
    m = re.search(r'[\d,]*\.?\d+', (s or '').replace(',', ''))
    try: return float(m.group()) if m else None
    except ValueError: return None

prods = {}
for x in NSF:
    k = (x['company'], x['model'])
    d = prods.setdefault(k, dict(company=clean(x['company']), model=clean(re.sub(r'\s*\[[^\]]*\]', '', x['model'])), site=x['site'],
                                 types=set(), stds=set(), claims={}, extra={}))
    d['types'].add(x['type']); d['stds'].add(x['std']); d['extra'].update(x['extra'])
    for c in x['claims']:
        ck, disp = claim_key(c)
        d['claims'].setdefault(ck, [disp, set()])[1].add(x['std'])

COMPANY_SHORT = re.compile(r',?\s*(inc\.?|llc|l\.l\.c\.|ltd\.?|limited|corp\.?|corporation|co\.,? ?ltd\.?|company|gmbh|co\.)\s*$', re.I)
BRAND_FIX = {'Kaz USA': 'PUR', 'Solventum Purification': 'Solventum (3M)', 'Amway Co., Limited': 'Amway', 'The Brita Products': 'Brita'}
def short_company(c):
    s = c.split(', DBA ')[-1].split(' a ')[0]
    for k, v in BRAND_FIX.items():
        if c.startswith(k): return v
    s = re.sub(r'\s*\(.*?\)', '', s)
    for _ in range(2): s = COMPANY_SHORT.sub('', s).strip(' ,')
    return s

US_BRANDS = ('The Brita Products', 'Kaz USA', 'Aquasana', 'Clearly Filtered', 'Culligan', 'Pentair Residential', 'A.O. Smith', 'A. O. Smith',
             'iSpring', 'Whirlpool', 'GE Appliances', 'Samsung Electronics', 'Multipure', 'Kinetico', 'EcoWater', 'Instapure', 'Mavea', 'LARQ',
             'Express Water', 'Solventum', 'Access Business Group', 'Sub-Zero', 'Brondell', 'Waterdrop', 'AquaTru', 'ZeroWater', 'Frizzlife', 'APEC', 'Brio Water', '4Patriots')
P = []
used = set()
for d in prods.values():
    d['type'] = ptype(d['types'], d['stds'])
    d['brand'] = short_company(d['company'])
    d['us'] = d['company'].startswith(US_BRANDS) and '*' not in d['model']
    gal = num(d['extra'].get('(gallons)')); gpm = num(d['extra'].get('(gpm)')); gpd = num(d['extra'].get('Rate (gpd)'))
    d['gal'], d['gpm'], d['gpd'] = gal, gpm, gpd
    d['element'] = d['extra'].get('Element') or d['extra'].get('Module') or ''
    ck = set(d['claims'])
    health = {k for k in ck if k not in AESTHETIC}
    # ---- Filter Score (0-100), see /methodology/ ----
    pr = sum(v for k, v in PRIORITY.items() if k in ck)
    if 'total-pfas' in ck: pr += 0  # already counted
    s_health = min(40, pr) + min(5, len(health - set(PRIORITY)) / 20 * 5)
    s_cert = min(15, (3 if '042' in d['stds'] else 0) + (5 if '053' in d['stds'] else 0) + (4 if '058' in d['stds'] else 0)
                 + (3 if '401' in d['stds'] else 0) + (2 if ('055' in d['stds'] or '044' in d['stds'] or '177' in d['stds']) else 0))
    if d['type'] == 'reverse-osmosis': s_cap = 15
    elif gal: s_cap = max(0, min(20, (math.log10(gal) - math.log10(40)) / (math.log10(100000) - math.log10(40)) * 20))
    else: s_cap = 8
    if gpd: s_flow = min(10, gpd / 75 * 10)
    elif gpm: s_flow = min(10, 4 + gpm * 6)
    else: s_flow = 4
    s_aes = (4 if 'chlorine' in ck else 0) + (3 if 'taste-and-odor' in ck else 0) + (3 if 'chloramine' in ck else 0)
    d['parts'] = dict(health=round(s_health, 1), cert=s_cert, capacity=round(s_cap, 1), flow=round(s_flow, 1), aesthetic=s_aes)
    d['score'] = round(s_health + s_cert + s_cap + s_flow + s_aes)
    base = slugify(f"{d['brand']} {d['model']}")
    slug = base; i = 2
    while slug in used: slug = f'{base}-{i}'; i += 1
    used.add(slug); d['slug'] = slug
    P.append(d)
P.sort(key=lambda d: (-d['score'], d['brand'], d['model']))
USP = [d for d in P if d['us']]
CONSUMER = [d for d in P if d['type'] not in ('commercial', 'other')]
by_claim = collections.defaultdict(list); claim_disp = {}
for d in P:
    for k, (disp, _) in d['claims'].items():
        by_claim[k].append(d); claim_disp.setdefault(k, disp)
by_type = collections.defaultdict(list)
for d in P: by_type[d['type']].append(d)
by_brand = collections.defaultdict(list)
for d in P: by_brand[d['brand']].append(d)
brand_slug = {}
for b in sorted(by_brand, key=lambda b: (-len(by_brand[b]), b)):
    bs = slugify(b); i = 2
    while bs in brand_slug.values(): bs = f'{slugify(b)}-{i}'; i += 1
    brand_slug[b] = bs
type_pos = {id(d): i for t, ds in by_type.items() for i, d in enumerate(ds)}
brand_pos = {id(d): i for b, ds in by_brand.items() for i, d in enumerate(ds)}
def around(lst, i, n):  # n items nearest to position i (excluding i), spreads internal links across the whole list
    lo = max(0, min(i - n // 2, len(lst) - n - 1))
    return [x for x in lst[lo:lo + n + 1] if x is not lst[i]][:n]

# ---------------- utilities ----------------
EPA_LIMIT = {'PFOA': 0.004, 'PFOS': 0.004, 'PFHxS': 0.010, 'PFNA': 0.010, 'HFPO-DA': 0.010}  # ug/L (MCLs, April 2024 rule)
FIRM = {'PFOA', 'PFOS'}  # EPA said in 2025 it will keep these; the other three are under reconsideration
HRL = {'lithium': 10.0, 'PFBS': 2.0}  # EPA health reference levels, ug/L
UCMR_TO_CLAIM = {'PFOA': ['pfoa', 'total-pfas'], 'PFOS': ['pfos', 'total-pfas'], 'lithium': []}
PFAS = lambda c: c != 'lithium'
STATES = {'AL':'Alabama','AK':'Alaska','AZ':'Arizona','AR':'Arkansas','CA':'California','CO':'Colorado','CT':'Connecticut','DE':'Delaware','DC':'District of Columbia','FL':'Florida','GA':'Georgia','HI':'Hawaii','ID':'Idaho','IL':'Illinois','IN':'Indiana','IA':'Iowa','KS':'Kansas','KY':'Kentucky','LA':'Louisiana','ME':'Maine','MD':'Maryland','MA':'Massachusetts','MI':'Michigan','MN':'Minnesota','MS':'Mississippi','MO':'Missouri','MT':'Montana','NE':'Nebraska','NV':'Nevada','NH':'New Hampshire','NJ':'New Jersey','NM':'New Mexico','NY':'New York','NC':'North Carolina','ND':'North Dakota','OH':'Ohio','OK':'Oklahoma','OR':'Oregon','PA':'Pennsylvania','RI':'Rhode Island','SC':'South Carolina','SD':'South Dakota','TN':'Tennessee','TX':'Texas','UT':'Utah','VT':'Vermont','VA':'Virginia','WA':'Washington','WV':'West Virginia','WI':'Wisconsin','WY':'Wyoming','PR':'Puerto Rico','GU':'Guam','VI':'U.S. Virgin Islands','AS':'American Samoa','MP':'Northern Mariana Islands'}
def tcase(s):
    s = re.sub(r'\s+', ' ', s or '').strip()
    if not s: return s
    w = []
    for t in s.lower().split(' '):
        if t in ('of', 'and', 'the', 'at', 'in', 'on'): w.append(t)
        elif re.fullmatch(r'(wsc|mud|pud|wsd|cws|ws|wd|wa|sud|fwsd|usd|llc|inc|lp|wcid|msd|psd|gu|ii|iii|iv|wtp|rwa|rws|sd|cwd|mwd|ud)', t): w.append(t.upper())
        else: w.append(t[:1].upper() + t[1:])
    out = ' '.join(w)
    return out[:1].upper() + out[1:]

U = []
for pwsid, u in (UCMR or {}).items():
    st = u['state'] if u['state'] in STATES else (pwsid[:2] if pwsid[:2] in STATES else '')
    if not st: continue
    sd = SDWIS.get(pwsid, {})
    u['pwsid'] = pwsid; u['st'] = st; u['name'] = tcase(u['name'])
    cities = [tcase(c) for c in sd.get('cities', []) if c]
    city = cities[0] if cities else tcase(sd.get('city', '')) or ''
    u['city'] = city; u['cities'] = cities; u['pop'] = sd.get('pop') or 0; u['src'] = sd.get('src', '')
    u['counties'] = sd.get('counties', [])
    det = {c: a for c, a in u['c'].items() if a[1] > 0}
    u['det'] = det
    over = {c: a[2] / EPA_LIMIT[c] for c, a in det.items() if c in FIRM and a[2] >= EPA_LIMIT[c]}
    u['over2'] = {c: a[2] / EPA_LIMIT[c] for c, a in det.items() if c in EPA_LIMIT and c not in FIRM and a[2] >= EPA_LIMIT[c]}
    u['over'] = over
    u['npfas'] = sum(1 for c in det if PFAS(c))
    u['slug'] = slugify(f"{city or u['name']} {pwsid}") if city and slugify(city) not in slugify(u['name']) else slugify(f"{u['name']} {pwsid}")
    U.append(u)
U.sort(key=lambda u: (-u['pop'], u['name']))
by_state = collections.defaultdict(list)
for u in U: by_state[u['st']].append(u)

# ---------------- HTML shell ----------------
CSS = """:root{--bg:#f6f9fc;--card:#fff;--ink:#0f2233;--mute:#5b6b7a;--line:#dde6ee;--brand:#0b6bcb;--brand2:#0a4f96;--ok:#11845b;--warn:#b25e00;--bad:#c0262d;--chip:#eaf3fc}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#0d1620;--card:#132130;--ink:#e6eef5;--mute:#9db0c2;--line:#22364a;--brand:#4aa3ff;--brand2:#8cc4ff;--chip:#17324d}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
a{color:var(--brand)}header.top{background:var(--card);border-bottom:1px solid var(--line)}
.wrap{max-width:1040px;margin:0 auto;padding:0 16px}.nav{display:flex;gap:6px 18px;align-items:center;min-height:58px;flex-wrap:wrap;padding:8px 16px}@media(max-width:640px){.nav{flex-wrap:nowrap;overflow-x:auto;white-space:nowrap;gap:14px}.nav a.n{font-size:14px}.logo{font-size:18px}}
.logo{font-weight:800;font-size:20px;text-decoration:none;color:var(--ink)}.logo b{color:var(--brand)}.nav a.n{color:var(--mute);text-decoration:none;font-size:15px}
h1{font-size:30px;line-height:1.25;margin:22px 0 8px}h2{font-size:21px;margin:30px 0 10px}.lede{color:var(--mute);font-size:17px;margin:0 0 16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px;margin:14px 0}
.crumbs{font-size:13px;color:var(--mute);margin-top:14px}.crumbs a{color:var(--mute)}
table{width:100%;border-collapse:collapse;font-size:15px}th,td{text-align:left;padding:8px 6px;border-bottom:1px solid var(--line);vertical-align:top}th{font-size:13px;color:var(--mute);font-weight:600}
.tw{overflow-x:auto}.chip{display:inline-block;background:var(--chip);border-radius:20px;padding:2px 10px;margin:2px 4px 2px 0;font-size:13px;color:var(--ink);text-decoration:none}
.score{display:inline-flex;align-items:center;justify-content:center;min-width:46px;height:30px;border-radius:8px;font-weight:800;color:#fff;background:var(--brand)}
.s-hi{background:var(--ok)}.s-mid{background:var(--brand)}.s-lo{background:#7a8a99}
.big{font-size:40px;min-width:88px;height:64px;border-radius:14px}.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:12px}
.bar{height:8px;background:var(--line);border-radius:4px;overflow:hidden}.bar i{display:block;height:100%;background:var(--brand)}
.bad{color:var(--bad);font-weight:700}.ok{color:var(--ok);font-weight:700}.warn{color:var(--warn);font-weight:700}.mute{color:var(--mute)}
.btn{display:inline-block;background:var(--brand);color:#fff;border:0;border-radius:8px;padding:10px 16px;font-weight:700;text-decoration:none;cursor:pointer;font-size:15px}
.btn.alt{background:transparent;color:var(--brand);border:1px solid var(--brand)}
input,select{font:inherit;padding:10px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--ink);width:100%}
.search{position:relative}.res{position:absolute;left:0;right:0;background:var(--card);border:1px solid var(--line);border-radius:8px;z-index:5;max-height:360px;overflow:auto}.res a{display:block;padding:8px 12px;text-decoration:none;color:var(--ink);border-bottom:1px solid var(--line)}.res a small{color:var(--mute)}
.alert{border-left:4px solid var(--bad)}.good{border-left:4px solid var(--ok)}footer{color:var(--mute);font-size:13px;padding:30px 0;border-top:1px solid var(--line);margin-top:40px}
.form-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px}@media(max-width:640px){.form-grid{grid-template-columns:1fr}h1{font-size:25px}}
.disc{font-size:12px;color:var(--mute)}.verdict{font-size:19px;line-height:1.5}.todo{border-left:4px solid var(--brand)}.guide{border-left:4px solid var(--brand);font-size:15px}.art{max-width:760px}.art h2{margin-top:34px}.art p,.art li{font-size:17px}.art .tw table{font-size:14px}.meta{color:var(--mute);font-size:14px;margin:0 0 18px}.tag{display:inline-block;font-size:11px;font-weight:700;color:var(--ok);border:1px solid var(--ok);border-radius:4px;padding:0 5px;margin-left:6px;vertical-align:middle}details summary{cursor:pointer;color:var(--brand);margin:8px 0}"""

def gtm_head(): return (f"<script>(function(w,d,s,l,i){{w[l]=w[l]||[];w[l].push({{'gtm.start':new Date().getTime(),event:'gtm.js'}});var f=d.getElementsByTagName(s)[0],j=d.createElement(s),dl=l!='dataLayer'?'&l='+l:'';j.async=true;j.src='https://www.googletagmanager.com/gtm.js?id='+i+dl;f.parentNode.insertBefore(j,f);}})(window,document,'script','dataLayer','{A.gtm_id}');</script>" if A.gtm_id else '')
def gtm_body(): return (f'<noscript><iframe src="https://www.googletagmanager.com/ns.html?id={A.gtm_id}" height="0" width="0" style="display:none;visibility:hidden"></iframe></noscript>' if A.gtm_id else '')

PAGES = []
# Indexing gate (2026-12-12, after Google's Dec 2026 spam update hit 510kdb for ~73k templated pages launched at once):
# only the strongest deep pages stay indexable; reopen the rest in waves by adding paths to index_keep.txt.
GATED = re.compile(r'^/(filter|water/[a-z]{2})/[^/]+/$')
KEEP = set()
if os.path.exists(A.index_keep):
    KEEP = {l.strip() for l in open(A.index_keep) if l.strip().startswith('/')}
KEEP |= {f"/water/{u['st'].lower()}/{u['slug']}/" for u in U if u['pop'] >= A.keep_min_pop}
if A.keep_us_filters: KEEP |= {f"/filter/{d['slug']}/" for d in CONSUMER if d['us']}
GATE_STATS = collections.Counter()
def page(path, title, desc, body, crumbs=None, jsonld=None, noindex=False, prio='0.5', lastmod=None):
    url = SITE + path
    if not A.index_all and not noindex and GATED.match(path) and path not in KEEP:
        noindex = True; GATE_STATS[path.split('/')[1]] += 1
    cr = ''
    if crumbs:
        cr = '<div class="crumbs">' + ' › '.join(f'<a href="{h}">{esc(t)}</a>' if h else esc(t) for t, h in crumbs) + '</div>'
        bl = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": t, **({"item": SITE + h} if h else {})} for i, (t, h) in enumerate(crumbs)]}
        jsonld = (jsonld or []) + [bl]
    ld = ''.join(f'<script type="application/ld+json">{json.dumps(j, ensure_ascii=False)}</script>' for j in (jsonld or []))
    doc = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">{'<meta name="google-site-verification" content="NH1l3OArA3NaPFQfxw2TNYu-IKyJOjhCTLdNKMpyAWI" />' if path == '/' else ''}<meta name="viewport" content="width=device-width,initial-scale=1">
{gtm_head()}<title>{esc(title)}</title><meta name="description" content="{esc(desc)}"><link rel="canonical" href="{url}">
{'<meta name="robots" content="noindex,follow">' if noindex else ''}<meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(desc)}"><meta property="og:url" content="{url}"><meta property="og:type" content="website">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Cpath d='M16 3C16 3 6 14 6 20a10 10 0 0 0 20 0C26 14 16 3 16 3z' fill='%230b6bcb'/%3E%3C/svg%3E">
<style>{CSS}</style>{ld}</head><body>{gtm_body()}
<header class="top"><div class="wrap nav"><a class="logo" href="/">Water<b>Filter</b>DB</a><a class="n" href="/water/">Tap water by city</a><a class="n" href="/contaminant/">Contaminants</a><a class="n" href="/type/">Filter types</a><a class="n" href="/brand/">Brands</a><a class="n" href="/blog/">Guides</a><a class="n" href="/methodology/">How we score</a></div></header>
<main class="wrap">{cr}{body}</main>
<footer><div class="wrap">{NAME} is an independent database built from public records: NSF International certification listings and U.S. EPA drinking-water monitoring data (UCMR 5, SDWIS). We are not affiliated with NSF or EPA. Listings change; always confirm a certification on <a href="https://info.nsf.org/Certified/DWTU/">info.nsf.org</a>. Some links are affiliate links: we may earn a commission at no extra cost to you. Scores never depend on commissions.<br><a href="/about/">About</a> · <a href="/methodology/">Methodology</a> · <a href="/privacy/">Privacy & affiliate disclosure</a> · <a href="/get-quote/">Whole-house quote</a> · Data updated {TODAY:%B %Y}</div></footer></body></html>"""
    fp = os.path.join(A.out, path.strip('/'), 'index.html') if path != '/' else os.path.join(A.out, 'index.html')
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    open(fp, 'w', encoding='utf-8').write(doc)
    if not noindex: PAGES.append((path, prio, lastmod or A.lastmod))

def sc(s, big=False):
    cls = 's-hi' if s >= 60 else ('s-mid' if s >= 35 else 's-lo')
    return f'<span class="score {cls}{" big" if big else ""}" title="Filter Score {s}/100">{s}</span>'
def buy_link(d, label='Check price'):
    q = re.sub(r'\s+', '+', f"{d['brand']} {d['model']} water filter")
    tag = f'&tag={A.amazon_tag}' if A.amazon_tag else ''
    return f'<a class="btn alt" rel="sponsored nofollow noopener" target="_blank" href="https://www.amazon.com/s?k={esc(q)}{tag}">{label}</a>'
def plink(d): return f'<a href="/filter/{d["slug"]}/">{esc(d["brand"])} {esc(d["model"])}</a>' + ('<span class="tag">US retail</span>' if d.get('us') else '')
def ptable(ds, limit=None, show_type=True, extra_col=None):
    rows = []
    for d in ds[:limit] if limit else ds:
        key = ', '.join(cname(k, d['claims'][k][0]) for k in PRIORITY if k in d['claims'])
        rows.append(f"<tr><td>{sc(d['score'])}</td><td>{plink(d)}{'<br><span class=mute>' + esc(TYPE_LABEL.get(d['type'], '')) + '</span>' if show_type else ''}</td>"
                    f"<td>{esc(key) or '<span class=mute>aesthetic only</span>'}</td><td>{fmt_cap(d)}</td>{('<td>' + extra_col(d) + '</td>') if extra_col else ''}</tr>")
    return (f'<div class="tw"><table><tr><th>Score</th><th>Product</th><th>Key certified reductions</th><th>Capacity</th>{"<th></th>" if extra_col else ""}</tr>'
            + ''.join(rows) + '</table></div>')
def fmt_cap(d):
    if d['gpd']: return f"{d['gpd']:g} gal/day"
    if d['gal']: return f"{d['gal']:,.0f} gal"
    return '<span class="mute">n/a</span>'
def lead_form(context, title='Get free quotes for whole-house water treatment', sub='Local water-treatment pros send you a quote based on your water report. Free, no obligation.'):
    return f"""<div class="card" id="quote"><h2 style="margin-top:0">{esc(title)}</h2><p class="mute">{esc(sub)}</p>
<form class="lf" onsubmit="return wfLead(this)"><div class="form-grid"><input name="name" placeholder="Name" required><input name="email" type="email" placeholder="Email" required>
<input name="phone" placeholder="Phone (optional)"><input name="zip" placeholder="ZIP code" required pattern="[0-9]{{5}}">
<select name="need"><option>Whole-house filtration</option><option>Reverse osmosis install</option><option>Water softener</option><option>Water testing</option><option>Not sure yet</option></select>
<select name="timeline"><option>As soon as possible</option><option>Within 3 months</option><option>Just researching</option></select></div>
<input type="checkbox" name="botcheck" style="display:none" tabindex="-1" autocomplete="off"><input type="hidden" name="device" value="{esc(context)}">
<p><button class="btn" type="submit">Get my free quotes</button> <span class="lfmsg mute"></span></p><p class="disc">By submitting you agree that we may share your request with up to 3 local water-treatment companies who may contact you.</p></form></div>
<script>function wfLead(f){{if(f.botcheck&&f.botcheck.checked)return false;var d={{}};new FormData(f).forEach(function(v,k){{d[k]=v}});d.access_key='{A.web3forms_key}';d.page=location.href;d.subject='waterfilterdb lead: '+d.need+' ('+d.zip+')';d.from_name='WaterFilterDB';d.botcheck='';var m=f.querySelector('.lfmsg');m.textContent='Sending...';
fetch('{A.lead_endpoint}',{{method:'POST',headers:{{'Content-Type':'application/json','Accept':'application/json'}},body:JSON.stringify(d)}}).then(function(r){{return r.json()}}).then(function(j){{if(j.success){{f.innerHTML='<p class=ok>Thanks! Local pros will contact you shortly.</p>';window.dataLayer&&dataLayer.push({{event:'generate_lead',lead_type:'water'}})}}else m.textContent=j.message||'Please check the form'}}).catch(function(){{m.textContent='Network error, please try again'}});return false}}</script>"""

def fmt_ppt(v): return f'{v * 1000:,.1f} ppt' if v < 1 else f'{v:,.1f} ppb'

# ---------------- filter pages ----------------
for d in P:
    ck = d['claims']
    noindex = d['type'] == 'commercial'
    pri = [k for k in PRIORITY if k in ck]
    title = f"{d['brand']} {d['model']}: NSF Certified Contaminants & Score"
    if len(title) > 68: title = f"{d['brand']} {d['model']} NSF Certification"
    keyw = ', '.join(cname(k, ck[k][0]) for k in pri[:4])
    desc = (f"{d['brand']} {d['model']} ({TYPE_LABEL.get(d['type'], 'filter').lower().rstrip('s')}) is NSF certified to reduce {len(ck)} contaminants"
            + (f" including {keyw}" if keyw else '') + f". Filter Score {d['score']}/100 from the official NSF listing.")
    parts = d['parts']
    pbar = ''.join(f'<tr><td>{lab}</td><td style="width:50%"><div class="bar"><i style="width:{parts[k] / mx * 100:.0f}%"></i></div></td><td>{parts[k]:g} / {mx}</td></tr>'
                   for k, lab, mx in [('health', 'Health contaminants', 45), ('capacity', 'Capacity', 20), ('cert', 'Certification depth', 15), ('flow', 'Flow rate', 10), ('aesthetic', 'Taste, chlorine & chloramine', 10)])
    rows = ''.join(f"<tr><td><a href='/contaminant/{k}/'>{esc(cname(k, v[0]))}</a></td><td>{', '.join(esc(STD_NAME.get(s, s)) for s in sorted(v[1]))}</td></tr>"
                   for k, v in sorted(ck.items(), key=lambda kv: (kv[0] not in PRIORITY, kv[0] in AESTHETIC, kv[1][0])))
    missing = [k for k in ('lead', 'total-pfas', 'pfoa', 'microplastics', 'fluoride', 'arsenic') if k not in ck]
    specs = ''.join(f'<tr><th>{a}</th><td>{b}</td></tr>' for a, b in [
        ('Certificate holder', f"<a href='/brand/{brand_slug[d['brand']]}/'>{esc(d['company'])}</a>"), ('Type', esc(TYPE_LABEL.get(d['type'], 'Other'))),
        ('Replacement element', esc(d['element']) or '<span class=mute>not listed</span>'), ('Rated capacity', fmt_cap(d)),
        ('Flow rate', f"{d['gpm']:g} gpm" if d['gpm'] else '<span class=mute>n/a</span>'), ('Standards', ', '.join(esc(STD_NAME.get(s, s)) for s in sorted(d['stds']))),
        ('Listed product type', esc('; '.join(sorted(d['types']))))])
    tl = by_type[d['type']]; sim = around(tl, type_pos[id(d)], 10)
    bl_ = by_brand[d['brand']]; same_brand = around(bl_, brand_pos[id(d)], 8) if len(bl_) > 1 else []
    body = f"""<h1>{esc(d['brand'])} {esc(d['model'])}</h1><p class="lede">{esc(TYPE_LABEL.get(d['type'], ''))} · NSF certified to reduce {plural(len(ck), 'contaminant')}</p>
<div class="card" style="display:flex;gap:18px;align-items:center;flex-wrap:wrap">{sc(d['score'], True)}<div style="flex:1;min-width:220px"><b>Filter Score {d['score']}/100</b><br><span class="mute">Calculated only from the official NSF listing: what it is certified to remove, capacity and flow. <a href="/methodology/">How we score</a></span></div><div>{'' if noindex else buy_link(d)}</div></div>
<div class="card"><table>{pbar}</table></div>
<h2>Certified contaminant reductions</h2><div class="tw"><table><tr><th>Contaminant</th><th>Certified under</th></tr>{rows}</table></div>
{('<p class="mute">Not certified for: ' + ', '.join(f"<a href='/contaminant/{k}/'>{esc(cname(k, claim_disp.get(k, k)))}</a>" for k in missing if k in claim_disp) + '. A product can only claim reductions it was tested and certified for.</p>') if missing else ''}
<h2>Specifications</h2><div class="tw"><table>{specs}</table></div>
{('<h2>Compare similar ' + esc(TYPE_LABEL.get(d['type'], '').lower()) + '</h2>' + ptable(sim, show_type=False)) if sim else ''}
{('<h2>More from ' + esc(d['brand']) + '</h2><div class="card">' + ''.join(f'<a class="chip" href="/filter/{x["slug"]}/">{esc(x["model"])} <span class="mute">{x["score"]}</span></a>' for x in same_brand) + f' <a href="/brand/{brand_slug[d["brand"]]}/">All {len(bl_)} →</a></div>') if same_brand else ''}
{guides_box('type:' + d['type'], *('contaminant:' + k for k in pri))}
{lead_form(d['brand'] + ' ' + d['model']) if d['type'] in INSTALL_TYPES else ''}
<p class="disc">Source: NSF International official listing, retrieved {TODAY:%B %-d, %Y}. Confirm current status at <a rel="nofollow" href="https://info.nsf.org/Certified/DWTU/">info.nsf.org</a>.</p>"""
    ld = [{"@context": "https://schema.org", "@type": "Product", "name": f"{d['brand']} {d['model']}", "brand": {"@type": "Brand", "name": d['brand']},
           "category": TYPE_LABEL.get(d['type'], 'Water filter'), "description": desc, "mpn": d['model'][:60]}]
    page(f"/filter/{d['slug']}/", title, desc, body, [('Home', '/'), (TYPE_LABEL.get(d['type'], 'Other'), f"/type/{d['type']}/"), (d['model'], None)], ld, noindex, '0.5')

# ---------------- type pages ----------------
type_order = ['pitcher', 'faucet', 'countertop', 'under-sink', 'under-sink-tap', 'reverse-osmosis', 'refrigerator', 'whole-house', 'softener', 'shower', 'uv', 'commercial', 'other']
cards = []
for t in type_order:
    ds = by_type.get(t)
    if not ds: continue
    lab = TYPE_LABEL[t]
    pf = sum(1 for d in ds if 'total-pfas' in d['claims'] or 'pfoa' in d['claims'])
    ld_ = sum(1 for d in ds if 'lead' in d['claims'])
    body = f"""<h1>Best NSF-certified {esc(lab.lower())}, ranked</h1><p class="lede">{esc(TYPE_INTRO.get(t, ''))}</p>
{guides_box('type:' + t)}<div class="card">{plural(len(ds), 'certified product')} · {pf:,} certified for PFAS · {ld_:,} certified for lead. Ranked by <a href="/methodology/">Filter Score</a>.</div>
{ptable(ds, 300, show_type=False, extra_col=None if t == 'commercial' else (lambda d: buy_link(d, 'Price')))}
{lead_form(lab) if t in INSTALL_TYPES else ''}"""
    page(f'/type/{t}/', f'Best NSF Certified {lab} ({TODAY.year}), Ranked by Score', f'{len(ds):,} NSF-certified {lab.lower()} ranked by a transparent score: certified contaminant reductions, capacity and flow. {pf} are certified for PFAS.',
         body, [('Home', '/'), ('Filter types', '/type/'), (lab, None)], noindex=(t == 'commercial'), prio='0.8')
    cards.append(f'<a class="card" style="text-decoration:none;color:inherit;margin:0" href="/type/{t}/"><b>{esc(lab)}</b><br><span class="mute">{len(ds):,} products</span></a>')
page('/type/', 'Water Filter Types: NSF Certified Products by Type', 'Browse every NSF-certified water filter by type: pitchers, faucet, under-sink, reverse osmosis, refrigerator, whole-house and softeners.',
     f'<h1>Water filters by type</h1><div class="grid">{"".join(cards)}</div>', [('Home', '/'), ('Filter types', None)], prio='0.7')

# ---------------- contaminant pages ----------------
UCMR_CLAIM = {'pfoa': 'PFOA', 'pfos': 'PFOS'}
clinks = []
for k, ds in sorted(by_claim.items(), key=lambda kv: -len(kv[1])):
    disp = cname(k, claim_disp[k]); cons = [d for d in ds if d['type'] not in ('commercial', 'other')]
    if not cons: cons = ds
    tcount = collections.Counter(d['type'] for d in cons)
    tsum = ', '.join(f"{n:,} {TYPE_LABEL.get(t, t).lower()}" for t, n in tcount.most_common(4))
    city_bit = ''
    if k in ('pfoa', 'pfos', 'total-pfas'):
        hits = [u for u in U if u['over']]
        city_bit = (f'<div class="card alert"><b>{len(hits):,} U.S. water systems</b> measured PFOA or PFOS at or above EPA\'s 4.0 ppt limit in EPA\'s UCMR 5 testing. '
                    f'<a href="/water/">Check your city</a>.</div>')
        uc = UCMR_CLAIM.get(k)
        sel = [u for u in hits if (uc in u['over'] if uc else True)][:60]
        if sel:
            city_bit += (f'<details><summary>Largest water systems with {esc(uc or "PFOA or PFOS")} above the EPA limit ({len(sel)})</summary><div class="card">'
                         + ''.join(f"<a class='chip' href='/water/{u['st'].lower()}/{u['slug']}/'>{esc(u['city'] or u['name'])}, {u['st']}</a>" for u in sel) + '</div></details>')
    best_types = ', '.join(f"<a href='/type/{t}/'>{esc(TYPE_LABEL.get(t, t).lower())}</a>" for t, _ in tcount.most_common(3))
    body = f"""<h1>Water filters certified to remove {esc(disp)}</h1><p class="lede">{esc(INFO.get(k, f'Every product in the NSF listings certified for {disp} reduction, ranked by Filter Score.'))}</p>{city_bit}
{guides_box('contaminant:' + k)}<div class="card">{plural(len(cons), 'certified product')}: {esc(tsum)}. Most common types: {best_types}.</div>
{ptable(cons, 300, extra_col=lambda d: '' if d['type'] == 'commercial' else buy_link(d, 'Price'))}
<p class="disc">Only products whose NSF listing includes a {esc(disp)} reduction claim are shown. Marketing claims without certification are excluded.</p>"""
    noidx = len(cons) < 2
    page(f'/contaminant/{k}/', f'Best Water Filters for {disp} ({len(cons)} NSF Certified)', f'{len(cons):,} water filters certified by NSF to reduce {disp}, ranked by a transparent score. Pitchers, under-sink, RO and whole-house.',
         body, [('Home', '/'), ('Contaminants', '/contaminant/'), (disp, None)], noindex=noidx, prio='0.8')
    clinks.append((k, disp, len(cons)))
page('/contaminant/', 'Water Contaminants: Find a Filter Certified to Remove Each One', 'Pick a contaminant (PFAS, lead, microplastics, fluoride, arsenic...) and see every NSF-certified filter that reduces it.',
     '<h1>Find a filter by contaminant</h1><p class="lede">Each list shows only products with an NSF certification claim for that contaminant.</p><div class="card">'
     + ''.join(f'<a class="chip" href="/contaminant/{k}/">{esc(d)} <span class="mute">{n}</span></a>' for k, d, n in clinks) + '</div>', [('Home', '/'), ('Contaminants', None)], prio='0.8')

# ---------------- brand pages ----------------
for b, ds in by_brand.items():
    company = ds[0]['company']
    tc = collections.Counter(d['type'] for d in ds)
    body = f"""<h1>{esc(b)} water filters: NSF certified products</h1><p class="lede">{esc(company)} holds NSF certification for {plural(len(ds), 'product')}: {esc(', '.join(f'{n} {TYPE_LABEL.get(t, t).lower()}' for t, n in tc.most_common()))}.</p>
{guides_box('brand:' + b)}{('<p><a rel="nofollow noopener" href="' + esc(ds[0]['site']) + '" target="_blank">Official website</a></p>') if ds[0]['site'] else ''}{ptable(ds)}"""
    page(f'/brand/{brand_slug[b]}/', f'{b} Water Filters: {len(ds)} NSF Certified Products', f'All {len(ds)} {b} water filter products in the NSF certification listings, with certified contaminants and Filter Score.',
         body, [('Home', '/'), ('Brands', '/brand/'), (b, None)], prio='0.6')
page('/brand/', 'Water Filter Brands with NSF Certified Products', 'Every company holding NSF drinking-water treatment certifications.',
     '<h1>Brands</h1><div class="card">' + ''.join(f'<a class="chip" href="/brand/{brand_slug[b]}/">{esc(b)} <span class="mute">{len(ds)}</span></a>' for b, ds in sorted(by_brand.items(), key=lambda kv: kv[0].lower())) + '</div>',
     [('Home', '/'), ('Brands', None)], prio='0.5')

# ---------------- utility pages ----------------
def fit_filters(u, t=None, n=6):
    need = set()
    for c in u['det']:
        need.update(UCMR_TO_CLAIM.get(c, ['total-pfas']) if PFAS(c) else [])
    need.add('lead')  # service lines are outside UCMR; always relevant
    def fit(d): return len(need & set(d['claims']))
    pool = [d for d in CONSUMER if (t is None or d['type'] == t)]
    pool.sort(key=lambda d: (not d['us'], -fit(d), -d['score']))
    return [d for d in pool if fit(d)][:n], need

by_county = collections.defaultdict(list)
for u in U:
    for c in u['counties'][:1]: by_county[(u['st'], c)].append(u)
state_pos = {id(u): i for st, us in by_state.items() for i, u in enumerate(us)}
def nearby(u, n=10):
    out = []
    for c in u['counties'][:1]:
        cl = by_county[(u['st'], c)]
        out += around(cl, cl.index(u), n) if len(cl) > 1 else []
    sl = by_state[u['st']]
    for x in around(sl, state_pos[id(u)], n):
        if len(out) >= n: break
        if x not in out: out.append(x)
    return out[:n]

def utility_page(u):
    st = u['st']; city = u['city'] or u['name']; det = u['det']
    rows = []; nd_rows = []
    order = sorted(u['c'].items(), key=lambda kv: (-(kv[1][2] / EPA_LIMIT.get(kv[0], HRL.get(kv[0], 1))), kv[0]))
    for c, a in order:
        n, nd, mx, avg = a
        lim = EPA_LIMIT.get(c); hrl = HRL.get(c)
        if nd == 0: verdict = '<span class="mute">not detected</span>'
        elif lim and mx >= lim and c in FIRM: verdict = f'<span class="bad">{mx / lim:.1f}x EPA limit</span>'
        elif lim and mx >= lim: verdict = f'<span class="warn">{mx / lim:.1f}x 2024 EPA level*</span>'
        elif hrl and mx >= hrl: verdict = f'<span class="warn">above EPA health reference</span>'
        else: verdict = '<span class="warn">detected</span>' if (lim or hrl) else '<span class="warn">detected (no federal limit)</span>'
        ref = fmt_ppt(lim) + (' (EPA limit)' if c in FIRM else ' (2024 EPA level*)') if lim else (fmt_ppt(hrl) + ' (health ref.)' if hrl else '—')
        (rows if nd else nd_rows).append(f"<tr><td>{esc(c)}</td><td>{nd}/{n}</td><td>{fmt_ppt(mx) if nd else '—'}</td><td>{fmt_ppt(avg) if nd else '—'}</td><td>{ref}</td><td>{verdict}</td></tr>")
    over = u['over']
    pf = [c for c in det if PFAS(c)]
    li = det.get('lithium')
    li_hi = bool(li and li[2] >= 10)
    if over:
        worst = max(over, key=over.get)
        verdict = f'<b class="bad">Not great for PFAS.</b> EPA testing found {worst} at {over[worst]:.1f} times the federal limit. The utility has until 2031 to fix it, so a certified PFAS filter is worth it now.'
        cls = 'alert'
    elif u['over2']:
        verdict = f'<b class="warn">Mostly OK, with a caveat.</b> PFOA and PFOS were within EPA limits, but {", ".join(u["over2"])} was above a 2024 EPA level that is being reconsidered.'
        cls = 'alert'
    elif pf:
        verdict = f'<b class="warn">Mostly OK for PFAS.</b> EPA found small amounts of {len(pf)} PFAS "forever chemical{"s" if len(pf) > 1 else ""}", all below federal limits.'
        cls = ''
    else:
        verdict = '<b class="ok">Good news on PFAS.</b> EPA testing found no PFAS "forever chemicals" in this water system.'
        cls = 'good'
    if li_hi: verdict += f' Lithium was higher than EPA\'s health reference level (up to {li[2]:,.0f} ppb vs 10 ppb).'
    head = f'<div class="card {cls}"><p class="verdict" style="margin:0">{verdict}</p></div>'
    lith = ''
    fits, need = fit_filters(u)
    picks = {t: fit_filters(u, t, 3)[0] for t in ('pitcher', 'under-sink-tap', 'reverse-osmosis', 'whole-house')}
    pick_html = ''.join(f"<h3>{esc(TYPE_LABEL[t])}</h3>" + ptable(ds, show_type=False, extra_col=lambda d: buy_link(d, 'Price')) for t, ds in picks.items() if ds)
    need_txt = ', '.join(cname(k, claim_disp.get(k, k)) for k in sorted(need))
    cand = [d for d in USP if d['type'] in ('pitcher', 'faucet', 'countertop', 'under-sink', 'under-sink-tap', 'reverse-osmosis')]
    top = max(cand, key=lambda d: (len(need & set(d['claims'])), d['type'] in ('pitcher', 'faucet', 'countertop'), d['score']), default=None)
    if top:
        why = 'PFAS and lead' if ('total-pfas' in top['claims'] or 'pfoa' in top['claims']) and 'lead' in top['claims'] else 'lead and other contaminants'
        todo = (f'<div class="card todo"><b>What to do:</b> lead and PFAS can also come from your own pipes, so a certified filter is the simple fix. '
                f'A good match for {esc(city)}: {plink(top)}, certified for {why} (Filter Score {top["score"]}). '
                f'<p style="margin:10px 0 0">{buy_link(top)} <a class="btn" href="#quote">Whole-house quote</a> <a href="#filters">See all matches ↓</a></p></div>')
    else: todo = ''
    served = ', '.join(u['cities'][:12]) if u['cities'] else ''
    nb = nearby(u)
    nb_html = (f"<h2>Other water systems {'in ' + esc(u['counties'][0].title()) + ' County' if u['counties'] else 'nearby'}, {esc(STATES[st])}</h2><div class='card'>"
               + ''.join(f"<a class='chip' href='/water/{x['st'].lower()}/{x['slug']}/'>{esc(x['city'] or x['name'])}{' <span class=bad>!</span>' if x['over'] else ''}</a>" for x in nb)
               + f" <a href='/water/{st.lower()}/'>All {len(by_state[st]):,} in {esc(STATES[st])} →</a></div>") if nb else ''
    zips = u['zips']
    pop = f"{u['pop']:,}" if u['pop'] else 'n/a'
    src = {'SW': 'surface water', 'GW': 'groundwater', 'GU': 'groundwater under the influence of surface water', 'SWP': 'purchased surface water', 'GWP': 'purchased groundwater'}.get(u['src'], '')
    title = f"{city}, {st} Tap Water: PFAS Test Results ({TODAY.year})" if u['city'] else f"{u['name']} ({st}) Water Quality: PFAS Test Results"
    if over: desc = f"{u['name']} ({city}, {STATES[st]}) measured {', '.join(over)} above EPA limits in federal UCMR 5 testing. See every result and which filters are certified to remove it."
    elif pf: desc = f"{u['name']} ({city}, {STATES[st]}): {len(pf)} PFAS detected in EPA UCMR 5 testing, below federal limits. Full results and certified filters."
    else: desc = f"{u['name']} ({city}, {STATES[st]}): no PFAS detected in EPA UCMR 5 testing. Full results for 29 PFAS and lithium, plus certified filters."
    body = f"""<h1>Is {esc(city)} tap water safe? PFAS & lithium test results</h1><p class="lede">Water from {esc(u['name'])}, serving {pop} people{(' (' + esc(src) + ')') if src else ''}. Based on EPA testing 2023–2025.</p>{head}{todo}
<h2>What EPA found</h2>{('<div class="tw"><table><tr><th>Contaminant</th><th>Detections</th><th>Highest</th><th>Average when detected</th><th>Reference</th><th></th></tr>' + ''.join(rows) + '</table></div>') if rows else '<p>Nothing was detected.</p>'}
<details><summary>{len(nd_rows)} contaminants tested and not detected</summary><div class="tw"><table>{''.join(nd_rows)}</table></div></details>
<p class="disc">* EPA set limits for PFHxS, PFNA and HFPO-DA (GenX) in 2024 and announced in 2025 that it plans to rescind them; PFOA and PFOS limits remain. ppt = parts per trillion (ng/L). UCMR 5 tested 29 PFAS and lithium at every system serving 3,300+ people. Lead is not part of UCMR 5: it usually comes from service lines and home plumbing, so test at your tap.</p>{guides_box('water', 'water:' + st)}
<h2 id="filters">Filters certified for {esc(city)} water</h2><p>Based on what was found here, look for NSF certification for: <b>{esc(need_txt)}</b>. Ranked by how many of these they cover, then by Filter Score.</p>{pick_html}
{lead_form(f"{u['name']} ({u['pwsid']})", f'Want PFAS removed from every tap in {city}?', 'Get free quotes from local whole-house and reverse-osmosis installers. No obligation.')}
{('<h2>Areas served</h2><p>' + esc(served) + '</p>') if served else ''}{nb_html}{('<p class="mute">ZIP codes: ' + ', '.join(zips[:60]) + '</p>') if zips else ''}
<p class="disc">Water system ID (PWSID): {u['pwsid']}. Source: U.S. EPA Fifth Unregulated Contaminant Monitoring Rule (UCMR 5) occurrence data and SDWIS. Results are from samples at entry points to the distribution system. Contact {esc(u['name'])} for its latest Consumer Confidence Report.</p>"""
    ld = [{"@context": "https://schema.org", "@type": "Dataset", "name": f"PFAS test results for {u['name']}", "description": desc, "creator": {"@type": "Organization", "name": "U.S. EPA"},
           "spatialCoverage": f"{city}, {STATES[st]}", "license": "https://www.usa.gov/government-works"}]
    page(f"/water/{st.lower()}/{u['slug']}/", title, desc, body, [('Home', '/'), ('Tap water', '/water/'), (STATES[st], f'/water/{st.lower()}/'), (city, None)], ld, prio='0.7')

for u in U: utility_page(u)
srows = []
for st, us in sorted(by_state.items(), key=lambda kv: STATES[kv[0]]):
    ov = sum(1 for u in us if u['over']); dt = sum(1 for u in us if u['npfas'])
    tr = ''.join(f"<tr><td><a href='/water/{st.lower()}/{u['slug']}/'>{esc(u['city'] or u['name'])}</a><br><span class=mute>{esc(u['name'])}</span></td><td>{u['pop']:,}</td>"
                 f"<td>{'<span class=bad>Above limit</span>' if u['over'] else ('<span class=warn>' + str(u['npfas']) + ' detected</span>' if u['npfas'] else '<span class=ok>None detected</span>')}</td></tr>" for u in us)
    body = f"""<h1>{STATES[st]} tap water: PFAS results by city</h1><p class="lede">EPA tested {len(us):,} {STATES[st]} water systems for 29 PFAS and lithium. {ov:,} measured PFOA or PFOS above the 4.0 ppt limit; {dt:,} had at least one PFAS detected.</p>{guides_box('water', 'water:' + st)}
<div class="tw"><table><tr><th>City / utility</th><th>Population</th><th>PFAS</th></tr>{tr}</table></div>"""
    page(f'/water/{st.lower()}/', f'{STATES[st]} Tap Water Quality: PFAS Results for {len(us):,} Water Systems', f'PFAS test results for {len(us):,} {STATES[st]} water systems from EPA UCMR 5. {ov} exceed EPA limits for PFOA or PFOS.',
         body, [('Home', '/'), ('Tap water', '/water/'), (STATES[st], None)], prio='0.8')
    srows.append(f"<tr><td><a href='/water/{st.lower()}/'>{STATES[st]}</a></td><td>{len(us):,}</td><td>{dt:,}</td><td class='bad'>{ov:,}</td></tr>")
tot_over = sum(1 for u in U if u['over']); tot_det = sum(1 for u in U if u['npfas'])
page('/water/', 'U.S. Tap Water PFAS Results by State and City', f'EPA PFAS test results for {len(U):,} U.S. water systems. {tot_over:,} measured PFOA or PFOS above EPA limits.',
     f"""<h1>Tap water PFAS results by state</h1><p class="lede">EPA's UCMR 5 program tested every U.S. water system serving 3,300+ people. {tot_det:,} of {len(U):,} systems had PFAS detected; {tot_over:,} were at or above EPA's 4.0 ppt limit for PFOA or PFOS.</p>
<div class="tw"><table><tr><th>State</th><th>Systems tested</th><th>PFAS detected</th><th>Above EPA limit</th></tr>{''.join(srows)}</table></div>""", [('Home', '/'), ('Tap water', None)], prio='0.9')

# ---------------- blog / guides ----------------
# Article specs live in _build/articles/<slug>.json (see articles/README.md). Prose is hand-checked; every number that
# depends on the data comes from a [[stat ...]] or table token below, so it stays right when the data is rebuilt.
pfas_any = lambda d: bool({'total-pfas', 'pfoa', 'pfos'} & set(d['claims']))
FRIDGE = by_type.get('refrigerator', [])
STATS = {
    'n_products': len(P), 'n_consumer': len(CONSUMER), 'n_brands': len(by_brand), 'n_systems': len(U),
    'n_over': sum(1 for u in U if u['over']), 'n_detected': sum(1 for u in U if u['npfas']),
    'n_pfoa_over': sum(1 for u in U if 'PFOA' in u['over']), 'n_pfos_over': sum(1 for u in U if 'PFOS' in u['over']),
    'pop_over_m': round(sum(u['pop'] for u in U if u['over']) / 1e6), 'n_states_over': len({u['st'] for u in U if u['over']}),
    'n_pfas_filters': sum(1 for d in CONSUMER if pfas_any(d)), 'n_totalpfas': len([d for d in CONSUMER if 'total-pfas' in d['claims']]),
    'n_lead': len([d for d in CONSUMER if 'lead' in d['claims']]), 'n_microplastics': len([d for d in CONSUMER if 'microplastics' in d['claims']]), 'n_fluoride': len([d for d in CONSUMER if 'fluoride' in d['claims']]),
    'n_fridge': len(FRIDGE), 'n_fridge_lead': sum(1 for d in FRIDGE if 'lead' in d['claims']), 'n_fridge_pfas': sum(1 for d in FRIDGE if pfas_any(d)),
    'n_fridge_aesthetic': sum(1 for d in FRIDGE if not (set(d['claims']) - AESTHETIC)), 'n_fridge_microplastics': sum(1 for d in FRIDGE if 'microplastics' in d['claims']),
    'n_pitcher': len(by_type.get('pitcher', [])), 'n_pitcher_pfas': sum(1 for d in by_type.get('pitcher', []) if pfas_any(d)),
    'n_pitcher_lead': sum(1 for d in by_type.get('pitcher', []) if 'lead' in d['claims']), 'n_ro': len(by_type.get('reverse-osmosis', [])), 'n_ro_pfas': sum(1 for d in by_type.get('reverse-osmosis', []) if pfas_any(d)), 'n_ro_lead': sum(1 for d in by_type.get('reverse-osmosis', []) if 'lead' in d['claims']),
    'n_brita_nsf': sum(1 for d in P if 'brita' in (d['brand'] + ' ' + d['model']).lower()),
}
for std in STD_NAME: STATS['std_' + std] = sum(1 for d in CONSUMER if std in d['stds'])
STATS['pct_fridge_aesthetic'] = round(STATS['n_fridge_aesthetic'] / max(1, STATS['n_fridge']) * 100)
STATS['pct_over'] = round(STATS['n_over'] / max(1, STATS['n_systems']) * 100)

def _tok_args(s): return dict(re.findall(r'(\w+)="([^"]*)"', s))
def _products(a):
    ds = CONSUMER
    if a.get('type'): ds = [d for d in ds if d['type'] in a['type'].split(',')]
    if a.get('claim'): ds = [d for d in ds if set(a['claim'].split(',')) & set(d['claims'])]
    if a.get('match'): ds = [d for d in ds if a['match'].lower() in (d['brand'] + ' ' + d['model']).lower()]
    if a.get('us'): ds = [d for d in ds if d['us']]
    ds = sorted(ds, key=lambda d: (not d['us'], -d['score']))
    return ptable(ds, int(a.get('limit', 10)), show_type=a.get('show_type', '1') == '1', extra_col=lambda d: buy_link(d, 'Price'))
def _systems(a):
    us = sorted([u for u in U if u['over'] and (not a.get('state') or u['st'] == a['state'])], key=lambda u: -u['pop'])[:int(a.get('limit', 20))]
    return ('<div class="tw"><table><tr><th>City</th><th>Water system</th><th>People served</th><th>Highest PFOA / PFOS vs 4 ppt limit</th></tr>'
            + ''.join(f"<tr><td><a href='/water/{u['st'].lower()}/{u['slug']}/'>{esc(u['city'] or u['name'])}, {u['st']}</a></td><td>{esc(u['name'])}</td><td>{u['pop']:,}</td>"
                      f"<td class='bad'>{' · '.join(f'{c} {v:.1f}x' for c, v in sorted(u['over'].items()))}</td></tr>" for u in us) + '</table></div>')
def _states(a):
    rows = []
    for st, us in by_state.items():
        ov = sum(1 for u in us if u['over'])
        if ov: rows.append((ov, st, len(us)))
    rows.sort(reverse=True)
    return ('<div class="tw"><table><tr><th>State</th><th>Systems at or above the limit</th><th>Systems tested</th></tr>'
            + ''.join(f"<tr><td><a href='/water/{st.lower()}/'>{STATES[st]}</a></td><td class='bad'>{ov:,}</td><td>{n:,}</td></tr>" for ov, st, n in rows[:int(a.get('limit', 15))]) + '</table></div>')
def render_tokens(txt):
    def one(m):
        kind, rest = m.group(1), m.group(2) or ''
        a = _tok_args(rest)
        if kind == 'stat':
            v = STATS[rest.strip()]
            return f'{v:,}' if isinstance(v, int) else str(v)
        if kind == 'products': return _products(a)
        if kind == 'systems': return _systems(a)
        if kind == 'states': return _states(a)
        if kind == 'quote': return lead_form('blog: ' + a.get('context', ''), a.get('title', 'Get free quotes for whole-house water treatment'), a.get('sub', 'Local water-treatment pros send you a quote based on your water report. Free, no obligation.'))
        if kind == 'search': return '<div class="card search"><input id="q" placeholder="Your city, ZIP code, or a filter model..." oninput="q(this.value)" autocomplete="off"><div id="res" class="res"></div></div>' + SEARCH_JS
        raise ValueError('unknown token ' + kind)
    return re.sub(r'\[\[(\w+)\s*([^\]]*)\]\]', one, txt)

SEARCH_JS = """<script>var IX=null;function q(v){var r=document.getElementById('res');v=v.trim().toLowerCase();if(v.length<2){r.innerHTML='';return}
function go(){var out=[];for(var i=0;i<IX.length&&out.length<12;i++){var x=IX[i];if((x[0]+' '+x[1]+' '+x[2]).toLowerCase().indexOf(v)>=0||(/^\\d{5}$/.test(v)&&x[4].indexOf(v)>=0))out.push(x)}
r.innerHTML=out.map(function(x){return '<a href="'+x[3]+'">'+x[0]+(x[2]?', '+x[2]:'')+' <small>'+(x[5]=='w'?'tap water · '+x[1]:x[1])+'</small></a>'}).join('')||'<a>No match</a>'}
if(IX)go();else fetch('/search-index.json').then(function(r){return r.json()}).then(function(j){IX=j;go()})}</script>"""

def fmt_date(s): return datetime.date.fromisoformat(s).strftime('%B %-d, %Y')
def person_ld(e, full=False):
    url = f"{SITE}/experts/{e['slug']}/"
    d = {"@type": "Person", "@id": url + '#person', "name": e['name'], "url": url}
    if e.get('job_title'): d['jobTitle'] = e['job_title']
    same = [u for u in (e.get('linkedin'), e.get('website'), *e.get('same_as', [])) if u]
    if same: d['sameAs'] = same
    if not full: return d
    if e.get('org'): d['worksFor'] = {"@type": "Organization", "name": e['org'], **({"url": e['org_url']} if e.get('org_url') else {})}
    if e.get('photo'): d['image'] = SITE + e['photo'] if e['photo'].startswith('/') else e['photo']
    if e.get('areas'): d['knowsAbout'] = e['areas']
    if e.get('credentials'): d['hasCredential'] = [{"@type": "EducationalOccupationalCredential", "name": c} for c in e['credentials']]
    if e.get('bio'): d['description'] = re.sub(r'<[^>]+>', '', e['bio'])[:300]
    return d
for a in ARTICLES:
    body_html = render_tokens(a['body'])
    faq = a.get('faq', [])
    faq_html = ('<h2>Frequently asked questions</h2>' + ''.join(f'<h3>{esc(f["q"])}</h3><p>{render_tokens(f["a"])}</p>' for f in faq)) if faq else ''
    others = [o for o in ARTICLES if o is not a][:4]
    more = ('<h2>More guides</h2><ul>' + ''.join(f'<li><a href="/blog/{o["slug"]}/">{esc(o["title"])}</a></li>' for o in others) + '</ul>') if others else ''
    upd = a.get('date_modified') or a['date_published']
    meta = f'<p class="meta">By the {NAME} team · Published {fmt_date(a["date_published"])}' + (f' · Updated {fmt_date(upd)}' if upd != a['date_published'] else '') + ' · Data: NSF listings & EPA UCMR 5</p>'
    rv = EXPERTS.get(a.get('reviewed_by'))
    if rv:
        rdate = a.get('reviewed') or upd
        ttl = rv.get('short_title') or rv.get('job_title')
        meta += (f'<p class="meta" style="color:inherit;font-size:14px"><b style="color:var(--brand)">&#10003;</b> Reviewed by <a href="/experts/{rv["slug"]}/">{esc(rv["name"])}</a>'
                 + (f', {esc(ttl)}' if ttl else '') + f' · {fmt_date(rdate)}</p>')
    srcs = ('<h2>Sources</h2><ul class="disc">' + ''.join(f'<li><a rel="nofollow noopener" target="_blank" href="{esc(u)}">{esc(t)}</a></li>' for t, u in a.get('sources', [])) + '</ul>') if a.get('sources') else ''
    body = f'<article class="art"><h1>{esc(a["h1"])}</h1>{meta}<p class="lede">{render_tokens(a["lede"])}</p>{body_html}{faq_html}{srcs}{more}</article>'
    ld = [{"@context": "https://schema.org", "@type": "Article", "headline": a['title'], "description": a['description'], "datePublished": a['date_published'], "dateModified": upd,
           "author": {"@type": "Organization", "name": NAME, "url": SITE + '/about/'}, "publisher": {"@type": "Organization", "name": NAME}, "mainEntityOfPage": f"{SITE}/blog/{a['slug']}/"}]
    if faq:
        ld.append({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": f['q'], "acceptedAnswer": {"@type": "Answer", "text": re.sub(r'<[^>]+>', '', render_tokens(f['a']))}} for f in faq]})
    if rv:
        # reviewedBy / lastReviewed belong to WebPage in schema.org; the Article's mainEntityOfPage already names this URL.
        ld.append({"@context": "https://schema.org", "@type": "WebPage", "@id": f"{SITE}/blog/{a['slug']}/", "url": f"{SITE}/blog/{a['slug']}/",
                   "name": a['title'], "reviewedBy": person_ld(rv), "lastReviewed": rdate})
    page(f"/blog/{a['slug']}/", a['title'], a['description'], body, [('Home', '/'), ('Guides', '/blog/'), (a.get('crumb', a['h1']), None)], ld, prio='0.7', lastmod=upd)
if ARTICLES:
    page('/blog/', 'Water Filter Guides: PFAS, Lead, Fluoride & Certifications', 'Plain-English guides built on NSF certification listings and EPA tap-water test data: what filters really remove and what is in your water.',
         '<h1>Water filter guides</h1><p class="lede">Every guide is built on the same public data as the rest of the site: NSF certification listings and EPA test results. No paid placements.</p>'
         + ''.join(f'<a class="card" style="display:block;text-decoration:none;color:inherit" href="/blog/{a["slug"]}/"><b style="font-size:18px;color:var(--brand)">{esc(a["title"])}</b><br><span class="mute">{esc(a["description"])}</span></a>' for a in ARTICLES),
         [('Home', '/'), ('Guides', None)], prio='0.8', lastmod=max(a.get('date_modified') or a['date_published'] for a in ARTICLES))

# ---------------- expert reviewer pages ----------------
for e in EXPERTS.values():
    rev = [a for a in ARTICLES if a.get('reviewed_by') == e['slug']]
    links = ' · '.join(f'<a href="{esc(u)}" rel="noopener" target="_blank">{esc(t)}</a>' for t, u in (('LinkedIn', e.get('linkedin')), (e.get('org') or 'Website', e.get('website'))) if u)
    creds = ''.join(f'<li>{esc(c)}</li>' for c in e.get('credentials', []))
    body = ('<div style="display:flex;gap:20px;align-items:flex-start;flex-wrap:wrap;margin:10px 0 20px">'
            + (f'<img src="{esc(e["photo"])}" alt="{esc(e["name"])}" width="140" height="140" style="border-radius:50%;object-fit:cover">' if e.get('photo') else '')
            + f'<div><h1 style="margin:0">{esc(e["name"])}</h1><p class="lede" style="margin:4px 0">{esc(e.get("job_title", ""))}' + (f', {esc(e["org"])}' if e.get('org') else '') + f'</p><p>{links}</p></div></div>'
            + (f'<h2>About</h2>{e["bio"]}' if e.get('bio') else '')
            + (f'<h2>Credentials and experience</h2><ul class="disc">{creds}</ul>' if creds else '')
            + (f'<h2>Areas of expertise</h2><p>{esc(", ".join(e["areas"]))}</p>' if e.get('areas') else '')
            + ('<h2>Guides reviewed</h2><ul>' + ''.join(f'<li><a href="/blog/{r["slug"]}/">{esc(r["title"])}</a> <span class="mute">· reviewed {fmt_date(r.get("reviewed") or r.get("date_modified") or r["date_published"])}</span></li>' for r in rev) + '</ul>' if rev else '')
            + f'<p class="mute">Expert reviewers check our guides for technical accuracy. {NAME} is independent and not affiliated with NSF or EPA. <a href="/experts/">All reviewers</a></p>')
    page(f"/experts/{e['slug']}/", f"{e['name']}, {e.get('job_title', 'Expert reviewer')} | {NAME}",
         (e.get('meta_description') or f"{e['name']} reviews water filter and tap water guides on {NAME}. {e.get('job_title', '')}").strip(), body,
         [('Home', '/'), ('Expert reviewers', '/experts/'), (e['name'], None)],
         [{"@context": "https://schema.org", "@type": "ProfilePage", "url": f"{SITE}/experts/{e['slug']}/", "mainEntity": person_ld(e, full=True)}], prio='0.5', lastmod=e.get('updated'))
if EXPERTS:
    page('/experts/', f'Expert reviewers | {NAME}', f'The water quality professionals who review the guides on {NAME} for accuracy.',
         '<h1>Expert reviewers</h1><p class="lede">Our guides are checked by working water-quality professionals.</p>'
         + ''.join(f'<a class="card" style="display:block;text-decoration:none;color:inherit" href="/experts/{e["slug"]}/"><b style="font-size:18px;color:var(--brand)">{esc(e["name"])}</b><br><span class="mute">{esc(e.get("job_title", ""))}{", " + esc(e["org"]) if e.get("org") else ""}</span></a>' for e in EXPERTS.values()),
         [('Home', '/'), ('Expert reviewers', None)], prio='0.4')

# ---------------- search index ----------------
idx = [[u['city'] or u['name'], u['name'], u['st'], f"/water/{u['st'].lower()}/{u['slug']}/", ' '.join(u['zips'][:40]), 'w'] for u in U]
idx += [[f"{d['brand']} {d['model']}", TYPE_LABEL.get(d['type'], ''), '', f"/filter/{d['slug']}/", '', 'f'] for d in CONSUMER]
idx += [[cname(k, d), 'contaminant', '', f'/contaminant/{k}/', '', 'c'] for k, d, n in clinks]
idx += [[a['title'], 'guide', '', f"/blog/{a['slug']}/", '', 'g'] for a in ARTICLES]
json.dump(idx, open(os.path.join(A.out, 'search-index.json'), 'w'), separators=(',', ':'))

# ---------------- home, methodology, about, quote ----------------
top_pf = sorted([d for d in CONSUMER if 'total-pfas' in d['claims'] or 'pfoa' in d['claims']], key=lambda d: (not d['us'], -d['score']))[:10]
worst = sorted([u for u in U if u['over'] and u['pop'] >= 10000], key=lambda u: -max(u['over'].values()))[:12]
body = f"""<h1>What's in your tap water, and which filter actually removes it?</h1>
<p class="lede">We match EPA test results for {len(U):,} U.S. water systems with {len(P):,} NSF-certified water filters, and score every filter on what it is certified to remove. No paid rankings.</p>
<div class="card search"><input id="q" placeholder="Your city, ZIP code, or a filter model..." oninput="q(this.value)" autocomplete="off"><div id="res" class="res"></div></div>
<div class="grid"><div class="card"><b class="bad" style="font-size:28px">{tot_over:,}</b><br>water systems at or above EPA's PFOA/PFOS limit</div>
<div class="card"><b style="font-size:28px">{tot_det:,}</b><br>systems with PFAS detected</div><div class="card"><b style="font-size:28px">{len(by_claim.get('total-pfas', [])) + 0:,}</b><br>filters NSF certified for total PFAS</div></div>
<h2>Highest PFAS readings in larger cities</h2><div class="tw"><table><tr><th>City</th><th>Utility</th><th>Highest vs EPA limit</th></tr>
{''.join(f"<tr><td><a href='/water/{u['st'].lower()}/{u['slug']}/'>{esc(u['city'] or u['name'])}, {u['st']}</a></td><td>{esc(u['name'])}</td><td class='bad'>{max(u['over'].values()):.1f}x</td></tr>" for u in worst)}</table></div>
<h2>Top-scoring filters certified for PFAS</h2>{ptable(top_pf, extra_col=lambda d: buy_link(d, 'Price'))}
<h2>Browse</h2><div class="card">{''.join(f'<a class="chip" href="/type/{t}/">{esc(TYPE_LABEL[t])}</a>' for t in type_order if t in by_type and t not in ('commercial', 'other'))}</div>
{('<h2>Guides</h2><div class="card">' + ''.join(f'<a class="chip" href="/blog/{a["slug"]}/">{esc(a["title"])}</a>' for a in ARTICLES[:6]) + '<a class="chip" href="/blog/">All guides</a></div>') if ARTICLES else ''}
<div class="card">{''.join(f'<a class="chip" href="/contaminant/{k}/">{esc(cname(k, claim_disp[k]))}</a>' for k in PRIORITY if k in claim_disp)}<a class="chip" href="/contaminant/">All contaminants</a></div>{SEARCH_JS}"""
page('/', f'{NAME}: Tap Water PFAS Results & NSF Certified Water Filters', f'Look up EPA PFAS test results for your city and compare {len(P):,} NSF-certified water filters by a transparent score.', body,
     jsonld=[{"@context": "https://schema.org", "@type": "WebSite", "name": NAME, "url": SITE + '/'}], prio='1.0')
meth = f"""<h1>How the Filter Score works</h1><p class="lede">Every score is computed only from the product's official NSF listing. Brands cannot pay to change it, and affiliate commissions play no part.</p>
<div class="card"><table><tr><th>Component</th><th>Weight</th><th>How it is calculated</th></tr>
<tr><td>Health contaminants</td><td>45</td><td>Points for certified reductions of priority contaminants: lead 8, total PFAS 6, PFOA 4, PFOS 4, arsenic 4, nitrate 3, fluoride 2, hexavalent chromium 2, microplastics 2, cysts 2, VOCs 2, mercury 1 (max 40), plus up to 5 for breadth of other health claims.</td></tr>
<tr><td>Capacity</td><td>20</td><td>Rated gallons per cartridge on a log scale (40 gal = 0, 100,000 gal = 20). Reverse osmosis systems get 15; unlisted capacity gets 8.</td></tr>
<tr><td>Certification depth</td><td>15</td><td>NSF/ANSI 53 = 5, 58 = 4, 42 = 3, 401 = 3, 44/55/177 = 2 (max 15).</td></tr>
<tr><td>Flow rate</td><td>10</td><td>Gallons per minute (4 + 6 x gpm, max 10) or, for RO, gallons per day (75 gpd = 10). Gravity units get 4.</td></tr>
<tr><td>Taste & disinfectants</td><td>10</td><td>Chlorine 4, taste & odor 3, chloramine 3.</td></tr></table></div>
<h2>City match</h2><p>On each tap-water page we list the contaminants EPA detected there, add lead (which comes from pipes, not the plant), and rank filters first by how many of those they are certified for, then by Filter Score.</p>
<h2>Data sources</h2><ul><li><a href="https://info.nsf.org/Certified/DWTU/">NSF International listings</a> for drinking water treatment units (standards 42, 44, 53, 55, 58, 177, 401, P231).</li>
<li><a href="https://www.epa.gov/dwucmr/occurrence-data-unregulated-contaminant-monitoring-rule">EPA UCMR 5 occurrence data</a>: 29 PFAS and lithium at every system serving 3,300+ people.</li><li>EPA SDWIS: population served, source water and cities served.</li></ul>
<p>Limitations: some brands certify through other bodies (WQA, IAPMO, CSA) that are not yet included. A missing product is not necessarily uncertified.</p>"""
page('/methodology/', 'How We Score Water Filters (Methodology)', 'The transparent formula behind the Filter Score: certified contaminants, capacity, certification depth, flow and taste.', meth, [('Home', '/'), ('Methodology', None)], prio='0.4')
page('/about/', f'About {NAME}', f'{NAME} is an independent database of NSF-certified water filters and EPA tap-water test results.',
     f'<h1>About {NAME}</h1><p>{NAME} turns two public datasets into one question: what is in my water, and which certified filter removes it? We are independent and not affiliated with NSF International or the U.S. EPA.</p><p>We earn money through affiliate links and by connecting homeowners with local water-treatment installers when they ask for a quote. Neither affects the scores.</p>', [('Home', '/'), ('About', None)], prio='0.3')
page('/get-quote/', 'Free Whole-House Water Filter & Softener Quotes', 'Get free quotes from local water-treatment installers for whole-house filtration, reverse osmosis or a softener.',
     '<h1>Get free quotes from local water-treatment pros</h1><p class="lede">Tell us your ZIP code and what you need. Up to 3 local installers will send a quote.</p>' + lead_form('get-quote page'), [('Home', '/'), ('Get a quote', None)], prio='0.6')

page('/privacy/', 'Privacy Policy & Affiliate Disclosure', f'How {NAME} handles data, cookies, quote requests and affiliate links.',
     f"""<h1>Privacy policy & affiliate disclosure</h1><p class="mute">Last updated {TODAY:%B %-d, %Y}</p>
<h2>Affiliate disclosure</h2><p>{NAME} participates in affiliate programs, including the Amazon Services LLC Associates Program and programs run by water-filter brands. When you buy through a "Price" or "Check price" link we may earn a commission at no extra cost to you. As an Amazon Associate we earn from qualifying purchases. Commissions never affect the Filter Score, which is computed only from public NSF certification data (see <a href="/methodology/">methodology</a>).</p>
<h2>What we collect</h2><p>Browsing the site does not require an account. We use analytics cookies (Google Analytics via Google Tag Manager) to count visits and see which pages are useful. Affiliate partners may set their own cookies when you click a partner link.</p>
<p>If you request quotes, we collect what you type in the form (name, email, optional phone, ZIP code, project type and timeline) and the page you sent it from. We use it only to answer your request and share it with up to 3 local water-treatment companies who may contact you about it. We do not sell other data and do not send marketing email without consent.</p>
<h2>Your choices</h2><p>You can block cookies in your browser. To ask us to delete a quote request, submit the quote form again with "Delete my request" in the name field, or reply to any email we sent you.</p>
<h2>Data sources</h2><p>Product data comes from NSF International public listings; water data from U.S. EPA. We are not affiliated with NSF or EPA.</p>""",
     [('Home', '/'), ('Privacy', None)], prio='0.2')

# ---------------- sitemaps ----------------
open(os.path.join(A.out, 'robots.txt'), 'w').write(f'User-agent: *\nAllow: /\nSitemap: {SITE}/sitemap.xml\n')
# one sitemap per section, so Search Console shows indexed counts per page type
for f in os.listdir(A.out):
    if re.fullmatch(r'sitemap-.*\.xml', f): os.remove(os.path.join(A.out, f))
sec = collections.defaultdict(list)
for p, pr, lm in PAGES:
    s_ = p.strip('/').split('/')[0]
    sec[s_ if s_ in ('filter', 'water', 'brand', 'contaminant', 'type', 'blog') else 'pages'].append((p, pr, lm))
smaps = []
for s_, ps in sorted(sec.items()):
    for i in range(0, len(ps), 40000):
        fn = f'sitemap-{s_}{"" if i == 0 else "-" + str(i // 40000 + 1)}.xml'; smaps.append((fn, max(lm for _, _, lm in ps[i:i + 40000])))
        open(os.path.join(A.out, fn), 'w').write('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + ''.join(f'<url><loc>{SITE}{p}</loc><lastmod>{lm}</lastmod><priority>{pr}</priority></url>' for p, pr, lm in ps[i:i + 40000]) + '</urlset>')
open(os.path.join(A.out, 'sitemap.xml'), 'w').write('<?xml version="1.0" encoding="UTF-8"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
    + ''.join(f'<sitemap><loc>{SITE}/{fn}</loc><lastmod>{lm}</lastmod></sitemap>' for fn, lm in smaps) + '</sitemapindex>')
if A.indexnow_key: open(os.path.join(A.out, f'{A.indexnow_key}.txt'), 'w').write(A.indexnow_key)
open(os.path.join(A.out, 'urls.txt'), 'w').write(''.join(f'{SITE}{p}\n' for p, *_ in PAGES))
open(os.path.join(A.out, '404.html'), 'w').write('<!doctype html><meta charset=utf-8><title>Not found</title><p style="font-family:system-ui;padding:40px">Page not found. <a href="/">Go to WaterFilterDB</a></p>')
print('gated noindex:', dict(GATE_STATS))
if A.queue_out:
    q = [f"/water/{u['st'].lower()}/{u['slug']}/" for u in U]  # U is sorted by population served, largest first
    q += [f"/filter/{d['slug']}/" for d in sorted((d for d in P if d['type'] != 'commercial'), key=lambda d: (not d['us'], d['type'] == 'other', -d['score']))]
    q = [x for x in q if x not in KEEP]
    open(A.queue_out, 'w').write('\n'.join(q) + '\n')
    print('queue:', len(q))
print(f'pages={len(PAGES)} products={len(P)} consumer={len(CONSUMER)} utilities={len(U)} contaminants={len(by_claim)} brands={len(by_brand)}')
