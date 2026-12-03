import csv, json, sys, collections
src=sys.argv[1]; zipf=sys.argv[2]; out=sys.argv[3]
sysinfo={}; agg=collections.defaultdict(lambda: collections.defaultdict(lambda: [0,0,0.0,0.0]))  # n, ndet, max, sum
with open(src,encoding='latin-1') as f:
    r=csv.DictReader(f,delimiter='\t')
    for row in r:
        p=row['PWSID']
        if p not in sysinfo: sysinfo[p]=dict(name=row['PWSName'],size=row['Size'],state=row['State'],region=row['Region'])
        c=row['Contaminant']; a=agg[p][c]; a[0]+=1
        if row['AnalyticalResultsSign']=='=' and row['AnalyticalResultValue']:
            v=float(row['AnalyticalResultValue']); a[1]+=1; a[2]=max(a[2],v); a[3]+=v
zips=collections.defaultdict(list)
with open(zipf,encoding='latin-1') as f:
    for row in csv.DictReader(f,delimiter='\t'): zips[row['PWSID']].append(row['ZIPCODE'])
res={}
for p,info in sysinfo.items():
    info['zips']=sorted(set(zips.get(p,[])))
    info['c']={c:[a[0],a[1],round(a[2],5),round(a[3]/a[1],5) if a[1] else 0] for c,a in agg[p].items()}
    res[p]=info
json.dump(res,open(out,'w'))
print(len(res), collections.Counter(c for v in res.values() for c,a in v['c'].items() if a[1]).most_common(40))
