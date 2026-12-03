# WaterFilterDB build

Static site for https://waterfilterdb.com (GitHub Pages). Data: NSF drinking-water treatment listings + EPA UCMR 5 + SDWIS.

1. Download NSF listings per standard: `curl "https://info.nsf.org/Certified/DWTU/Listings.asp?Standard=053" -o raw/l053.html` (042 044 053 055 058 062 177 401 P231)
2. `python3 parse_nsf.py raw nsf.json` then gzip -> data/nsf.json.gz
3. UCMR 5 zip from https://www.epa.gov/dwucmr/occurrence-data-unregulated-contaminant-monitoring-rule : `python3 agg_ucmr.py UCMR5_All.txt UCMR5_ZIPCodes.txt ucmr5.json` -> gzip
4. `bash fetch_sdwis.sh raw/sdwis && python3 merge_sdwis.py raw/sdwis data/sdwis.json.gz`
5. `python3 build_site.py data OUT --site-url https://waterfilterdb.com [--gtm-id GTM-XXX] [--amazon-tag xxx-20]`, then copy OUT/* to repo root.
