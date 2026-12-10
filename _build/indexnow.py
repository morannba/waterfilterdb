"""Submit every URL in urls.txt to IndexNow (Bing, Yandex, Seznam...). Changes no site files.
usage: python3 _build/indexnow.py [--site https://waterfilterdb.com] [--key KEY] [--urls urls.txt]"""
import argparse, json, time, urllib.error, urllib.request
ap = argparse.ArgumentParser()
ap.add_argument('--site', default='https://waterfilterdb.com'); ap.add_argument('--key', default='b7e3c1f04a9d4e2f8c6a5d1e0f3b2a97'); ap.add_argument('--urls', default='urls.txt')
A = ap.parse_args()
urls = [u.strip() for u in open(A.urls) if u.strip()]
host = A.site.split('//')[1].strip('/')
for i in range(0, len(urls), 10000):
    body = json.dumps({'host': host, 'key': A.key, 'keyLocation': f'{A.site}/{A.key}.txt', 'urlList': urls[i:i + 10000]}).encode()
    req = urllib.request.Request('https://api.indexnow.org/indexnow', body, {'Content-Type': 'application/json; charset=utf-8'})
    try: print(i, len(urls[i:i + 10000]), urllib.request.urlopen(req, timeout=60).status)
    except urllib.error.HTTPError as e: print(i, 'HTTP', e.code, e.read()[:200])
    time.sleep(2)
