"""Open the next indexing wave: move N gated deep pages into index_keep.txt (2026-12-28 plan: 50 a week).

Order: pages Google already shows (GSC impressions while noindexed: clicks, then impressions, then position),
then the base order from build_site.py --queue-out (largest utilities, US-retail filters, the rest by score).

usage: python3 _build/open_wave.py QUEUE [--gsc gsc_pages.json] [--n 50] [--label "wave 2 (2026-01-04)"]
  QUEUE      file written by build_site.py --queue-out
  --gsc      JSON list of [path_or_url, clicks, impressions, position] rows from Search Console (optional)
Then rebuild with build_site.py and copy the output to the repo root."""
import argparse, json, os, re
ap = argparse.ArgumentParser()
ap.add_argument('queue'); ap.add_argument('--gsc', default=''); ap.add_argument('--n', type=int, default=50); ap.add_argument('--label', default='')
ap.add_argument('--keep', default=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'index_keep.txt'))
A = ap.parse_args()
keep = {l.strip() for l in open(A.keep) if l.strip().startswith('/')}
base = [l.strip() for l in open(A.queue) if l.strip().startswith('/') and l.strip() not in keep]
pos = {p: i for i, p in enumerate(base)}
gsc = {}
if A.gsc:
    for r in json.load(open(A.gsc)):
        p = re.sub(r'^https?://[^/]+', '', r[0])
        if p in pos: gsc[p] = (-r[1], -r[2], r[3])
pick = sorted(gsc, key=lambda p: gsc[p])[:A.n]
pick += [p for p in base if p not in gsc][:A.n - len(pick)]
with open(A.keep, 'a') as f:
    f.write(f'# {A.label or "wave"}: {len(pick)} pages ({sum(p in gsc for p in pick)} with GSC impressions)\n' + ''.join(p + '\n' for p in pick))
print(f'opened {len(pick)}; still gated {len(base) - len(pick)}')
for p in pick: print(p)
