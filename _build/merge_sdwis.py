import json, glob, os, sys, gzip, collections
raw=sys.argv[1]; out=sys.argv[2]
res={}
for f in glob.glob(os.path.join(raw,'WATER_SYSTEM_*.json')):
    for r in json.load(open(f)):
        res[r['pwsid']]=dict(pop=r.get('population_served_count') or 0, city=r.get('city_name') or '', src=r.get('primary_source_code') or '', cities=[], counties=[])
for f in glob.glob(os.path.join(raw,'GEOGRAPHIC_AREA_*.json')):
    for r in json.load(open(f)):
        d=res.setdefault(r['pwsid'],dict(pop=0,city='',src='',cities=[],counties=[]))
        for k,key in (('city_served','cities'),('county_served','counties')):
            v=r.get(k)
            if v:
                for x in str(v).split(','):
                    x=x.strip()
                    if x and x not in d[key]: d[key].append(x)
json.dump(res,gzip.open(out,'wt'))
print(len(res), sum(1 for v in res.values() if v['cities']))
