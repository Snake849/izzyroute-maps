"""Prépare le fichier « communauté » d'IzzyRoute, chaque jour.

Lit dans Firebase (Firestore) les réponses des conducteurs, garde ce qui est
validé, et écrit out/community.json.gz :
  - limits : numéro de route OSM → limite validée (km/h)
  - bumps  : liste de [lat, lng] des dos-d'âne validés

Mêmes règles que dans l'appli :
  - limite : validée par un administrateur, ou par LIMIT_THRESHOLD téléphones
  - dos-d'âne : confirmé par un administrateur, ou par BUMP_THRESHOLD téléphones
    avec plus de « oui » que de « non » ; un « non » d'administrateur l'emporte.

Les réponses sont lisibles par tous (règles Firestore), donc aucun mot de passe
n'est nécessaire : on passe par l'API REST publique de Firestore.
"""

import gzip
import json
import os
import time
import urllib.parse
import urllib.request

PROJECT = os.environ.get('FIREBASE_PROJECT', 'izzyroute')
API_KEY = os.environ.get('FIREBASE_API_KEY', '')
LIMIT_THRESHOLD = 10
BUMP_THRESHOLD = 3
BASE = f'https://firestore.googleapis.com/v1/projects/{PROJECT}/databases/(default)/documents'


def value(v):
    if v is None:
        return None
    if 'integerValue' in v:
        return int(v['integerValue'])
    if 'doubleValue' in v:
        return float(v['doubleValue'])
    if 'booleanValue' in v:
        return v['booleanValue']
    if 'stringValue' in v:
        return v['stringValue']
    return None


def read_all(collection):
    docs, token = [], None
    while True:
        params = {'pageSize': 300}
        if token:
            params['pageToken'] = token
        if API_KEY:
            params['key'] = API_KEY
        url = f'{BASE}/{collection}?{urllib.parse.urlencode(params)}'
        with urllib.request.urlopen(url, timeout=60) as r:
            page = json.load(r)
        for d in page.get('documents', []):
            docs.append({k: value(v) for k, v in d.get('fields', {}).items()})
        token = page.get('nextPageToken')
        if not token:
            return docs


def validated_limits(votes):
    by_way = {}
    for v in votes:
        if not isinstance(v.get('wayId'), int) or not isinstance(v.get('limit'), int) or not v.get('uid'):
            continue
        by_way.setdefault(v['wayId'], []).append(v)
    out = {}
    for way, vs in by_way.items():
        admin = [v['limit'] for v in vs if v.get('admin') is True]
        if admin:
            out[str(way)] = admin[-1]
            continue
        counts = {}
        for v in vs:
            counts[v['limit']] = counts.get(v['limit'], 0) + 1
        best = max(counts.items(), key=lambda kv: kv[1])
        if best[1] >= LIMIT_THRESHOLD:
            out[str(way)] = best[0]
    return out


def validated_bumps(reports):
    cells = {}
    for r in reports:
        cell = r.get('cell')
        if not cell or not r.get('uid') or r.get('lat') is None or r.get('lng') is None:
            continue
        c = cells.setdefault(cell, {'yes': 0, 'no': 0, 'adminYes': False, 'adminNo': False,
                                     'lat': r['lat'], 'lng': r['lng']})
        if r.get('confirmed') is True:
            c['yes'] += 1
        else:
            c['no'] += 1
        if r.get('admin') is True:
            c['adminYes' if r.get('confirmed') is True else 'adminNo'] = True
    out = []
    for c in cells.values():
        if c['adminNo']:
            continue
        if c['adminYes'] or (c['yes'] >= BUMP_THRESHOLD and c['yes'] > c['no']):
            out.append([round(c['lat'], 6), round(c['lng'], 6)])
    return out


def main():
    votes = read_all('speed_votes')
    reports = read_all('bump_reports')
    data = {
        'version': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'limits': validated_limits(votes),
        'bumps': validated_bumps(reports),
    }
    os.makedirs('out', exist_ok=True)
    with gzip.open('out/community.json.gz', 'wt', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
    print(f"{len(votes)} réponses limites → {len(data['limits'])} limites validées ; "
          f"{len(reports)} réponses dos-d'âne → {len(data['bumps'])} dos-d'âne validés")


if __name__ == '__main__':
    main()
