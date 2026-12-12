"""Build neighborhood (admin_level 11) and zone (admin_level 10) polygons from OSM.

Outputs:
  data/areas.geojson           full OSM polygons (real boundaries, may cross the district)
  data/areas_district.geojson  the part of each polygon inside the district
  data/areas_meta.json         area, share inside the district, part count, validity

No guessed geometry: a relation whose rings do not close is skipped and reported.
"""
import json
import pickle

import osmium
from shapely import wkt
from shapely.geometry import LineString, mapping, shape
from shapely.ops import polygonize, unary_union

KM = 111.32 * 111.32 * 0.81  # approximate km2 per square degree at 35.7N
district = wkt.loads(open("data/boundary.wkt").read())
coords = pickle.load(open("data/node_coords_big.pkl", "rb"))

rels = {}


class RH(osmium.SimpleHandler):
    def relation(self, r):
        t = dict(r.tags)
        if not (t.get("boundary") == "administrative"
                and t.get("admin_level") in ("9", "10", "11")):
            return
        outer = [m.ref for m in r.members if m.type == "w" and m.role != "inner"]
        inner = [m.ref for m in r.members if m.type == "w" and m.role == "inner"]
        if outer:
            rels[r.id] = {"tags": t, "outer": outer, "inner": inner}


RH().apply_file("data/iran.osm.pbf", locations=False)
print("relations:", len(rels))

need = {w for v in rels.values() for w in v["outer"] + v["inner"]}
ways = {}


class WH(osmium.SimpleHandler):
    def way(self, w):
        if w.id in need:
            ways[w.id] = [n.ref for n in w.nodes]


WH().apply_file("data/iran.osm.pbf", locations=False)


def make_geom(ids):
    """Close the member ways into polygons. Return None if the rings stay open."""
    lines = []
    for wid in ids:
        pts = [coords[n] for n in ways.get(wid, []) if n in coords]
        if len(pts) >= 2:
            lines.append(LineString(pts))
    if not lines:
        return None
    polys = list(polygonize(unary_union(lines)))
    if not polys:
        return None
    g = unary_union(polys)
    if not g.is_valid:
        g = g.buffer(0)
    return g


full, clipped, meta, skipped = [], [], [], []
for rid, v in rels.items():
    t = v["tags"]
    if t.get("admin_level") == "9":  # the district itself comes from boundary.wkt
        continue
    name = t.get("name") or t.get("name:en") or ("relation/%d" % rid)
    geom = make_geom(v["outer"])
    if geom is None:
        skipped.append({"osm_id": "relation/%d" % rid, "name": name,
                        "level": t.get("admin_level"), "reason": "rings stay open"})
        continue
    inn = make_geom(v["inner"])
    if inn is not None:
        geom = geom.difference(inn)
    if geom.is_empty or geom.area <= 0:
        continue
    inter = geom.intersection(district)
    if inter.is_empty:
        continue
    lvl = t.get("admin_level")
    if inter.area * KM < 0.0005:  # touches the border but has no area inside
        continue
    full_km2 = round(geom.area * KM, 4)
    dist_km2 = round(inter.area * KM, 4)
    share = round(100 * inter.area / geom.area, 1) if geom.area else 0.0
    rec = {
        "osm_id": "relation/%d" % rid,
        "name": name,
        "name_en": t.get("name:en", ""),
        "level": lvl,
        "place": t.get("place", ""),
        "ref": t.get("ref", ""),
        "full_km2": full_km2,
        "district_km2": dist_km2,
        "share_pct": share,
        "parts": len(getattr(geom, "geoms", [geom])),
        "valid": bool(geom.is_valid),
        "mostly_outside": share < 50,
        "centroid": [round(inter.centroid.x, 5), round(inter.centroid.y, 5)],
    }
    meta.append(rec)
    props = {k: rec[k] for k in ("osm_id", "name", "name_en", "level", "place",
                                 "full_km2", "district_km2", "share_pct",
                                 "parts", "valid", "mostly_outside")}
    full.append({"type": "Feature", "properties": props, "geometry": mapping(geom)})
    clipped.append({"type": "Feature", "properties": props, "geometry": mapping(inter)})

# the district itself: use the boundary polygon, the relation ring is not reliable
bd = json.load(open("data/bbox.json"))
meta.append({"osm_id": bd["osm_id"], "name": bd["name"], "name_en": "",
             "level": bd.get("admin_level", "9"), "place": "district", "ref": "",
             "full_km2": round(district.area * KM, 3),
             "district_km2": round(district.area * KM, 3), "share_pct": 100.0,
             "parts": len(getattr(district, "geoms", [district])),
             "valid": bool(district.is_valid), "mostly_outside": False,
             "centroid": [round(district.centroid.x, 5), round(district.centroid.y, 5)]})
meta.sort(key=lambda m: (m["level"], -m["district_km2"]))

nb = [m for m in meta if m["level"] == "11"]
union = unary_union([shape(s["geometry"]) for s in clipped
                     if s["properties"]["level"] == "11"]) if nb else None
if union is not None:
    covered = union.intersection(district).area * KM
    dst = district.area * KM
    print("level 11 polygons: %d, union in district %.3f km2 of %.3f km2 (%.1f%%)"
          % (len(nb), covered, dst, 100 * covered / dst))
    print("sum of polygon shares: %.3f km2 (overlap if larger)"
          % sum(m["district_km2"] for m in nb))

print("\n%-4s %-28s %8s %8s %7s %5s" % ("lvl", "name", "full", "in-dst", "share", "parts"))
for m in meta:
    print("%-4s %-28s %8.3f %8.3f %6.1f%% %5d%s"
          % (m["level"], m["name"], m["full_km2"], m["district_km2"], m["share_pct"],
             m["parts"], "  <- mostly outside district" if m["mostly_outside"] else ""))
print("\nskipped relations:", len(skipped))
for s in skipped:
    if s["level"] in ("9", "10", "11"):
        print("  ", s["osm_id"], s["name"], s["level"], s["reason"])

json.dump({"type": "FeatureCollection", "features": full},
          open("data/areas.geojson", "w"), ensure_ascii=False)
json.dump({"type": "FeatureCollection", "features": clipped},
          open("data/areas_district.geojson", "w"), ensure_ascii=False)
json.dump(meta, open("data/areas_meta.json", "w"), ensure_ascii=False, indent=1)
json.dump(skipped, open("data/areas_skipped.json", "w"), ensure_ascii=False, indent=1)

print("areas:", len(full), "features")
