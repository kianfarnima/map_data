"""Check polygon quality, district coverage and the unassigned records."""
import json
import pickle
import csv
import osmium
from shapely import wkt
from shapely.geometry import LineString, Point, shape
from shapely.ops import polygonize, unary_union

district = wkt.loads(open("data/boundary.wkt").read())
coords = pickle.load(open("data/node_coords_big.pkl", "rb"))
KM = 111.32 * 111.32 * 0.81

rels = {}


class RH(osmium.SimpleHandler):
    def relation(self, r):
        t = dict(r.tags)
        if t.get("boundary") == "administrative" and t.get("admin_level") in ("10", "11"):
            rels[r.id] = {"tags": t,
                          "outer": [m.ref for m in r.members if m.type == "w" and m.role != "inner"],
                          "inner": [m.ref for m in r.members if m.type == "w" and m.role == "inner"]}


RH().apply_file("data/iran.osm.pbf", locations=False)
need = {w for v in rels.values() for w in v["outer"] + v["inner"]}
ways = {}


class WH(osmium.SimpleHandler):
    def way(self, w):
        if w.id in need:
            ways[w.id] = [n.ref for n in w.nodes]


WH().apply_file("data/iran.osm.pbf", locations=False)


def geom_of(ids):
    lines = [LineString([coords[n] for n in ways[w] if n in coords])
             for w in ids if len([n for n in ways.get(w, []) if n in coords]) >= 2]
    if not lines:
        return None, "none"
    polys = list(polygonize(unary_union(lines)))
    if not polys:
        return None, "open"
    return unary_union(polys), "polygonize"


polys = []
for rid, v in rels.items():
    g, how = geom_of(v["outer"])
    if g is None:
        print("FAILED", rid, v["tags"].get("name"), how)
        continue
    inn, _ = geom_of(v["inner"])
    if inn:
        g = g.difference(inn)
    inter = g.intersection(district)
    polys.append((rid, v["tags"], g, inter))
    print("%-6s %-32s full %6.3f  in-district %6.3f  %5.1f%%  parts %d  valid %s"
          % (v["tags"].get("admin_level"), v["tags"].get("name"), g.area * KM,
             inter.area * KM, 100 * inter.area / max(g.area, 1e-12),
             len(getattr(g, "geoms", [g])), g.is_valid))

nb = [p for p in polys if p[1].get("admin_level") == "11"]
union = unary_union([p[2] for p in nb])
inside = union.intersection(district)
print("\nlevel11 union in district: %.3f km2, district %.3f km2, coverage %.1f%%"
      % (inside.area * KM, district.area * KM, 100 * inside.area / district.area))
gaps = district.difference(union)
print("gap area: %.3f km2, gap parts: %d" % (gaps.area * KM, len(getattr(gaps, "geoms", [gaps]))))
overlap = unary_union([p[2] for p in nb]).area - sum(p[2].area for p in nb)
print("overlap between level11 polygons: %.4f km2" % (overlap * KM))

rows = list(csv.DictReader(open("out/region11_pois.csv", encoding="utf-8-sig")))
empty = [r for r in rows if not r["neighborhood"]]
print("\nrecords without neighborhood:", len(empty))
for r in empty:
    p = Point(float(r["lon"]), float(r["lat"]))
    cands = sorted(((p.distance(q[2]), q[1].get("name"), q[1].get("admin_level")) for q in polys), key=lambda x: x[0])
    in_zone = [q[1].get("name") for q in polys if q[1].get("admin_level") == "10" and q[2].contains(p)]
    print("  ", r["osm_id"], r["name"], r["category"], r["lat"], r["lon"],
          "| zone:", in_zone, "| nearest(km,name,lvl):",
          [(round(d * 111.32, 3), n, l) for d, n, l in cands[:3]])
