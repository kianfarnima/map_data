"""Find the administrative boundary of the configured Tehran district in the OSM extract.

Writes data/boundary.wkt, data/boundary.geojson and data/bbox.json.
"""
import json
import re
import pickle

import osmium
from shapely.geometry import mapping
from shapely.ops import polygonize, unary_union
from shapely import wkt

CFG = json.load(open("data/config.json"))
PBF = "data/iran.osm.pbf"
D = CFG["district"]
FA = CFG["district_fa"]
# match "منطقه 11" / "منطقه ۱۱" as a whole word
PAT = re.compile(r"(?:منطقه|ناحیه)\s*[ ]?(%d|%s)(?![0-9۰-۹])" % (D, FA))

cands = {}


class H(osmium.SimpleHandler):
    def relation(self, r):
        t = dict(r.tags)
        if t.get("boundary") != "administrative":
            return
        name = (t.get("name") or "") + " | " + (t.get("name:en") or "")
        if "تهران" not in name and "Tehran" not in name:
            return
        hit = bool(PAT.search(t.get("name") or "")) or bool(
            re.search(r"(district|region)\s*0?%d\b" % D, (t.get("name:en") or ""), re.I))
        if not hit:
            return
        cands[r.id] = (t, [m.ref for m in r.members if m.type == "w"])
        print(r.id, "|", t.get("admin_level"), "|", t.get("name"), "|", t.get("name:en"),
              "| ways:", len(cands[r.id][1]))


H().apply_file(PBF, locations=False)

if not cands:
    raise SystemExit("no candidate relation found")

# cache node coords only around the configured district centre (keeps memory low)
need = {w for _, ws in cands.values() for w in ws}
coords = {}
CY, CX = CFG["center"]
B = 0.25
BOUNDS = (CX - B, CY - B, CX + B, CY + B)


class NH(osmium.SimpleHandler):
    def node(self, n):
        lon, lat = n.location.lon, n.location.lat
        if BOUNDS[0] <= lon <= BOUNDS[2] and BOUNDS[1] <= lat <= BOUNDS[3]:
            coords[n.id] = (lon, lat)


NH().apply_file(PBF, locations=False)

ways = {}


class WH(osmium.SimpleHandler):
    def way(self, w):
        if w.id in need:
            ways[w.id] = [n.ref for n in w.nodes]


WH().apply_file(PBF, locations=False)

best = None
for rid, (t, ws) in cands.items():
    lines = []
    for w in ws:
        pts = [coords[n] for n in ways.get(w, []) if n in coords]
        if len(pts) >= 2:
            from shapely.geometry import LineString
            lines.append(LineString(pts))
    if not lines:
        continue
    polys = list(polygonize(unary_union(lines)))
    if not polys:
        continue
    geom = unary_union(polys)
    print("built", rid, t.get("name"), "area_km2", round(geom.area * 111.32 * 111.32 * 0.81, 2))
    cand = (geom.area, rid, geom, t)
    if best is None or cand[0] > best[0]:
        best = cand

if best is None:
    raise SystemExit("could not build polygon for candidates")

_, rid, geom, t = best
geom = geom.simplify(0)
open("data/boundary.wkt", "w").write(geom.wkt)
open("data/boundary.geojson", "w").write(json.dumps(
    {"type": "Feature", "properties": {"osm_id": "relation/%d" % rid, "name": t.get("name"),
                                       "admin_level": t.get("admin_level")},
     "geometry": mapping(geom)}, ensure_ascii=False))
minx, miny, maxx, maxy = geom.bounds
json.dump({"minlon": minx, "minlat": miny, "maxlon": maxx, "maxlat": maxy,
           "osm_id": "relation/%d" % rid, "name": t.get("name"),
           "admin_level": t.get("admin_level"),
           "area_km2": round(geom.area * 111.32 * 111.32 * 0.81, 2)},
          open("data/bbox.json", "w"), ensure_ascii=False, indent=1)
pickle.dump(coords, open("data/node_coords.pkl", "wb"), protocol=4)
print("chosen:", rid, t.get("name"), "bbox:", [round(v, 4) for v in geom.bounds])
