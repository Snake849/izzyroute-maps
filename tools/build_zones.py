"""Prépare les cartes hors ligne d'IzzyRoute.

Pour chaque zone de zones.json :
  1. télécharge le fichier OpenStreetMap de Geofabrik ;
  2. ne garde que les routes : type, limite, nom et tracé ;
  3. écrit un fichier compact découpé en tuiles, puis le compresse (.izr.gz) ;
  4. écrit catalog.json, la liste que l'appli télécharge.

Format .izr (petit-boutiste), lu par lib/services/offline_map.dart :
  "IZR1"
  u32 nombre de noms, puis pour chacun : u16 longueur + texte UTF-8
  u32 nombre de tuiles, puis pour chacune : i32 tx, i32 ty, u32 position, u32 longueur
  données des tuiles. Une tuile = carré de TILE degrés. Pour chaque tuile :
    varint nombre de routes, puis pour chaque route :
      varint numéro OSM, u8 type de route, u8 limite (0 = inconnue),
      varint (numéro du nom + 1, 0 = sans nom), varint nombre de points,
      points en millionièmes de degré : premier point puis écarts (zigzag varint).
"""

import gzip
import json
import os
import re
import struct
import sys
import time
import urllib.request

import osmium

TILE = 0.02  # ≈ 2 km

# Codes des types de route (mêmes valeurs dans l'appli).
ROADS = [
    'motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'unclassified',
    'residential', 'living_street', 'service', 'motorway_link', 'trunk_link',
    'primary_link', 'secondary_link', 'tertiary_link',
]
ROAD_CODE = {r: i for i, r in enumerate(ROADS)}


def parse_maxspeed(v):
    """Même logique que parseMaxspeed() dans l'appli, pour les valeurs chiffrées."""
    if not v:
        return 0
    s = v.strip().lower()
    m = re.match(r'^(\d+)\s*(mph)?', s)
    if m:
        n = int(m.group(1))
        n = round(n * 1.609) if m.group(2) else n
        return n if 0 < n < 255 else 0
    m = re.search(r'zone:?(\d+)', s)
    if m:
        return int(m.group(1))
    return 0  # valeurs comme « TN:urban » : l'appli estime elle-même


def varint(n, out):
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return


def zigzag(n):
    return (n << 1) if n >= 0 else ((-n << 1) - 1)


class Roads(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.ways = []

    def way(self, w):
        hw = w.tags.get('highway')
        if hw not in ROAD_CODE:
            return
        pts = []
        for n in w.nodes:
            if not n.location.valid():
                continue
            pts.append((round(n.lat * 1e6), round(n.lon * 1e6)))
        if len(pts) < 2:
            return
        name = w.tags.get('name:fr') or w.tags.get('name') or ''
        self.ways.append((w.id, ROAD_CODE[hw], parse_maxspeed(w.tags.get('maxspeed')), name, pts))


def build(pbf, out_path):
    h = Roads()
    h.apply_file(pbf, locations=True, idx='flex_mem')

    names, name_idx = [], {}
    tiles = {}
    min_lat = min_lon = 1e9
    max_lat = max_lon = -1e9
    for wid, code, speed, name, pts in h.ways:
        if name and name not in name_idx:
            name_idx[name] = len(names)
            names.append(name)
        lats = [p[0] for p in pts]
        lons = [p[1] for p in pts]
        min_lat, max_lat = min(min_lat, min(lats)), max(max_lat, max(lats))
        min_lon, max_lon = min(min_lon, min(lons)), max(max_lon, max(lons))
        tx0, tx1 = int(min(lons) / 1e6 // TILE), int(max(lons) / 1e6 // TILE)
        ty0, ty1 = int(min(lats) / 1e6 // TILE), int(max(lats) / 1e6 // TILE)
        rec = bytearray()
        varint(wid, rec)
        rec.append(code)
        rec.append(speed)
        varint(name_idx[name] + 1 if name else 0, rec)
        varint(len(pts), rec)
        plat = plon = 0
        for lat, lon in pts:
            varint(zigzag(lat - plat), rec)
            varint(zigzag(lon - plon), rec)
            plat, plon = lat, lon
        for tx in range(tx0, tx1 + 1):
            for ty in range(ty0, ty1 + 1):
                tiles.setdefault((tx, ty), []).append(bytes(rec))

    head = bytearray(b'IZR1')
    head += struct.pack('<I', len(names))
    for n in names:
        b = n.encode('utf-8')[:65535]
        head += struct.pack('<H', len(b)) + b
    head += struct.pack('<I', len(tiles))
    dir_size = len(tiles) * 16
    data = bytearray()
    directory = bytearray()
    base = len(head) + dir_size
    for (tx, ty), recs in sorted(tiles.items()):
        block = bytearray()
        varint(len(recs), block)
        for r in recs:
            block += r
        directory += struct.pack('<iiII', tx, ty, base + len(data), len(block))
        data += block
    raw = bytes(head + directory + data)
    with gzip.open(out_path, 'wb', compresslevel=9) as f:
        f.write(raw)
    bbox = [min_lat / 1e6, min_lon / 1e6, max_lat / 1e6, max_lon / 1e6]
    return {'ways': len(h.ways), 'rawSize': len(raw), 'bbox': [round(x, 4) for x in bbox]}


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    zones = json.load(open(os.path.join(root, 'zones.json'), encoding='utf-8'))
    out = os.path.join(root, 'out')
    os.makedirs(out, exist_ok=True)
    only = set(sys.argv[1:])
    catalog = {'version': time.strftime('%Y-%m-%d'), 'tile': TILE, 'zones': []}
    for z in zones:
        if only and z['id'] not in only:
            continue
        pbf = z.get('local') or os.path.join(out, z['id'] + '.osm.pbf')
        if not z.get('local'):
            url = f"https://download.geofabrik.de/{z['geofabrik']}-latest.osm.pbf"
            print('Téléchargement', url, flush=True)
            urllib.request.urlretrieve(url, pbf)
        file = z['id'] + '.izr.gz'
        info = build(pbf, os.path.join(out, file))
        info.update({
            'id': z['id'], 'name': z['name'], 'country': z['country'],
            'file': file, 'size': os.path.getsize(os.path.join(out, file)),
        })
        print(info, flush=True)
        catalog['zones'].append(info)
        if not z.get('local'):
            os.remove(pbf)
    with open(os.path.join(out, 'catalog.json'), 'w', encoding='utf-8') as f:
        json.dump(catalog, f, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
