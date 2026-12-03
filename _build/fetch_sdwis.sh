#!/bin/bash
OUT=$1
STATES="AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY PR GU VI AS MP"
for t in WATER_SYSTEM GEOGRAPHIC_AREA; do
for s in $STATES; do
  for start in 0 5000 10000; do
    end=$((start+4999))
    f="$OUT/${t}_${s}_${start}.json"
    [ -s "$f" ] && continue
    if [ $t = WATER_SYSTEM ]; then url="https://data.epa.gov/efservice/WATER_SYSTEM/STATE_CODE/$s/PWS_TYPE_CODE/CWS/ROWS/$start:$end/JSON"
    else url="https://data.epa.gov/efservice/GEOGRAPHIC_AREA/PWSID/BEGINNING/$s/PWS_TYPE_CODE/CWS/ROWS/$start:$end/JSON"; fi
    for i in 1 2 3; do curl -s -m 300 "$url" -o "$f" && python3 -c "import json,sys;json.load(open('$f'))" 2>/dev/null && break; sleep 5; done
    n=$(python3 -c "import json;print(len(json.load(open('$f'))))" 2>/dev/null)
    echo "$t $s $start $n"
    [ "${n:-0}" -lt 5000 ] && break
  done
done; done
echo DONE
