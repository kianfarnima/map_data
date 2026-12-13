"""Building footprints for the district from the Microsoft open data.

OSM has only ~1,560 building footprints in region 11 (about 6% of the area).
This script adds the Microsoft Global ML Building Footprints layer, which covers
Iran, so the building count and the footprint share use a complete layer.

Input:  data/boundary.wkt, dataset-links.csv (downloaded once to data/ms/)
Output: out/<slug>_buildings_ms.geojson   footprints inside the district
        out/buildings_ms_meta.json        source, tile and counts

License: CDLA Permissive 2.0 (Microsoft Global ML Building Footprints).
"""
import csv
import gzip
import json
import math
import os
import urllib.request

from shapely import wkt
from shapely.geometry import Polygon, mapping, shape

CFG = json.load(open("data/config.json"))
SLUG = CFG["slug"]
dist = wkt.loads(open("data/boundary.wkt").read())
MINX, MINY, MAXX, MAXY = dist.bounds
LAT0 = (MINY + MAXY) / 2
KY = 110540.0
KX = 111320.0 * math.cos(math.radians(LAT0))

LINKS = "https://bfppub.blob.core.windows.net/$web/2026-11-12/dataset-links.csv"
CACHE = "data/ms"
os.makedirs(CACHE, exist_ok=True)
links_path = os.path.join(CACHE, "dataset-links.csv")
if not os.path.exists(links_path):
    urllib.request.urlretrieve(LINKS, links_path)


def tile_xy(lat, lon, z):
    n = 2 ** z
    x = int((lon + 180.0) / 360.0 * n)
    y = int((1.0 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat)))
             / math.pi) / 2.0 * n)
    return x, y


def quadkey(lat, lon, z=9):
    x, y = tile_xy(lat, lon, z)
    s = ""
    for i in range(z, 0, -1):
        d = 0
        m = 1 << (i - 1)
        if x & m:
            d += 1
        if y & m:
            d += 2
        s += str(d)
    return s


keys = set()
for lon in (MINX, (MINX + MAXX) / 2, MAXX):
    for lat in (MINY, (MINY + MAXY) / 2, MAXY):
        keys.add(quadkey(lat, lon))
rows = [r for r in csv.DictReader(open(links_path)) if r.get("Location") == "Iran"]
by_key = {r["QuadKey"]: r for r in rows}
tiles = []
for k in sorted(keys):
    r = by_key.get(k)
    if r is None:
        raise SystemExit("no Microsoft tile for quadkey %s" % k)
    path = os.path.join(CACHE, k + ".csv.gz")
    if not os.path.exists(path) or os.path.getsize(path) < 1000:
        print("downloading", k, r["Size"])
        urllib.request.urlretrieve(r["Url"], path)
    tiles.append((k, path))

feats = []
total = 0
for k, path in tiles:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            total += 1
            try:
                rec = json.loads(line)
                g = shape(rec["geometry"])
            except Exception:
                continue
            bx = g.bounds
            if bx[2] < MINX or bx[0] > MAXX or bx[3] < MINY or bx[1] > MAXY:
                continue
            if not g.is_valid:
                g = g.buffer(0)
            if g.is_empty or g.geom_type not in ("Polygon", "MultiPolygon"):
                continue
            if not g.intersects(dist):
                continue
            inside = g.intersection(dist)
            a = inside.area * KX * KY       # only the part inside the district
            p = rec.get("properties") or {}
            feats.append({"type": "Feature", "geometry": mapping(g),
                          "properties": {"source": "Microsoft ML Building Footprints",
                                         "confidence": p.get("confidence"),
                                         "height": p.get("height"),
                                         "area_m2": round(a)}})

json.dump({"type": "FeatureCollection", "features": feats},
          open(f"out/{SLUG}_buildings_ms.geojson", "w"), ensure_ascii=False)

area = sum(f["properties"]["area_m2"] for f in feats)
meta = {
    "source": "Microsoft Global ML Building Footprints (CDLA Permissive 2.0)",
    "snapshot": "2026-11-12",
    "tiles": [k for k, _ in tiles],
    "features_read": total,
    "buildings_in_district": len(feats),
    "footprint_m2": area,
    "district_km2": round(dist.area * KX * KY / 1e6, 3),
    "footprint_share_pct": round(area / (dist.area * KX * KY) * 100, 1),
}
json.dump(meta, open("out/buildings_ms_meta.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(meta, ensure_ascii=False, indent=1))
