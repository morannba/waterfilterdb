import sys, re, json, glob, os
from bs4 import BeautifulSoup
raw = sys.argv[1]; out = sys.argv[2]
def txt(el): return re.sub(r'\s+',' ', el.get_text(' ')).replace('\xa0',' ').strip()
recs=[]
for f in sorted(glob.glob(os.path.join(raw,'l*.html'))):
    std=os.path.basename(f)[1:-5]
    html=open(f,encoding='utf-8',errors='replace').read()
    html=re.sub(r'<!--.*?-->','',html,flags=re.S)
    blocks=html.split('<hr noshade>')[1:]
    for b in blocks:
        s=BeautifulSoup(b,'lxml')
        h=s.find('font',attrs={'size':'+2'})
        if not h: continue
        company=txt(h)
        a=s.find('a',string=re.compile("Visit this company"))
        site=a['href'] if a else ''
        fac=s.find(string=re.compile('Facility'))
        facility=''
        if fac and fac.parent and fac.parent.parent: facility=txt(fac.parent.parent).replace('Facility :','').strip()
        cols=None; ptype=''
        for tr in s.find_all('tr'):
            tds=tr.find_all('td',recursive=False)
            t=txt(tr)
            if 'Brand Name / Trade Name' in t:
                cols=[txt(td) for td in tds]; continue
            if len(tds)==1 and tds[0].get('colspan')=='7':
                st=tds[0].find('strong')
                if st: ptype=txt(st).replace('[Pb]','').strip()
                continue
            if cols and len(tds)>=3 and tds[0].get('valign')=='top' and tds[0].get('align','').lower()=='left' and not tds[0].find('strong'):
                model=txt(tds[0])
                if not model: continue
                claims=[re.sub(r'\s+',' ',c).strip(' *') for c in tds[-1].get_text('\n').split('\n')]
                claims=[c for c in claims if c]
                extra={}
                for i,td in enumerate(tds[1:-1],1):
                    lab=cols[i] if i<len(cols) else str(i)
                    v=txt(td)
                    if lab and v: extra[lab]=v
                recs.append(dict(std=std,company=company,site=site,facility=facility,type=ptype,model=model,extra=extra,claims=claims))
json.dump(recs,open(out,'w'))
print(len(recs))
