"""Diagnose neighborhood relations: members, roles, ring assembly and area."""
import json
import pickle
import osmium
from shapely import wkt
from shapely.geometry import LineString
from shapely.ops import polygonize, unary_union

TARGETS = {8321734, 8321755, 14405239, 8321667, 8321736}
district = wkt.loads(open("data/boundary.wkt").read())
coords = pickle.load(open("data/node_coords_big.pkl", "rb"))

rels = {}
ways_of = {}


class RH(osmium.SimpleHandler):
    def relation(self, r):
        if r.id in TARGETS:
            rels[r.id] = {
                "tags": dict(r.tags),
                "members": [(m.type, m.ref, m.role) for m in r.members],
            }
        elif dict(r.tags).get("boundary") == "administrative" or dict(r.tags).get("place"):
            ways_of[r.id] = [m.ref for m in r.members if m.type == "w"]


RH().apply_file("data/iran.osm.pbf", locations=False)

need = {m[1] for v in rels.values() for m in v["members"] if m[0] == "w"}
ways = {}


class WH(osmium.SimpleHandler):
    def way(self, w):
        if w.id in need:
            ways[w.id] = [n.ref for n in w.nodes]


WH().apply_file("data/iran.osm.pbf", locations=False)

for rid, v in rels.items():
    print("=" * 70)
    print("relation", rid, v["tags"])
    lines = []
    for typ, ref, role in v["members"]:
        if typ != "w":
            print("   ", typ, ref, role, "(skipped)")
            continue
        ids = ways.get(ref, [])
        have = [n for n in ids if n in coords]
        pts = [coords[n] for n in have]
        print("   way", ref, "role", role, "nodes", len(ids), "cached", len(have),
              "closed", bool(ids) and ids[0] == ids[-1], "len<3" if len(pts) < 3 else "")
        if len(pts) >= 2:
            lines.append(LineString(pts))
    if lines:
        polys = list(polygonize(unary_union(lines)))
        print("   polygonize ->", len(polys), "parts",
              "area_km2", round(sum(p.area for p in polys) * 111.32 * 111.32 * 0.81, 4))
        if polys:
            g = unary_union(polys)
            print("   bounds", [round(x, 5) for x in g.bounds],
                  "inside district", round(g.intersection(district).area * 111.32 * 111.32 * 0.81, 4))
