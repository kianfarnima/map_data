"""Public transport lines with their stops in order.

Reads the OSM route relations (type=route) for metro, tram, light rail and bus
that have at least one stop inside the district, keeps the member order of the
stops and writes one row per stop.

Output: out/<slug>_transit_stops.csv    line, stop order, name, coordinates
        out/<slug>_transit_lines.geojson one line per route, stops in order
        out/transit_meta.json
"""
import csv
import json
import os
from collections import Counter

import osmium
from shapely import wkt
from shapely.geometry import LineString, MultiLineString, Point, mapping
from shapely.ops import unary_union

CFG = json.load(open("data/config.json"))
SLUG = CFG["slug"]
district = wkt.loads(open("data/boundary.wkt").read())
MODES = {"subway", "light_rail", "tram", "bus", "train", "railway", "monorail"}
MODE_FA = {"subway": "مترو", "light_rail": "قطار سبک شهری", "tram": "تراموا",
           "bus": "اتوبوس", "train": "قطار", "railway": "ریلی", "monorail": "مونوریل"}
STOP_ROLES = {"stop", "stop_entry_only", "stop_exit_only", "platform",
              "platform_entry_only", "platform_exit_only", ""}
ROUTES = {}


class R(osmium.SimpleHandler):
    def relation(self, r):
        t = {k: v for k, v in r.tags}
        if t.get("type") != "route" or t.get("route") not in MODES:
            return
        stops = []
        for m in r.members:
            if m.type == "n" and (m.role or "").startswith(("stop", "platform")):
                if not stops or stops[-1] != m.ref:
                    stops.append(m.ref)
        ways = [m.ref for m in r.members if m.type == "w"]
        if len(stops) >= 2:
            ROUTES[r.id] = {"tags": t, "stops": stops, "ways": ways}


R().apply_file("data/iran.osm.pbf", locations=False)
need = {s for v in ROUTES.values() for s in v["stops"]}
need_ways = {w for v in ROUTES.values() for w in v["ways"]}
print("routes:", len(ROUTES), "stop nodes:", len(need), "ways:", len(need_ways))

WAYPTS = {}


class WB(osmium.SimpleHandler):
    def way(self, w):
        if w.id in need_ways:
            pts = [(n.lon, n.lat) for n in w.nodes]
            if len(pts) >= 2:
                WAYPTS[w.id] = pts


WB().apply_file("data/iran.osm.pbf", locations=True)
print("ways found:", len(WAYPTS))

NODES = {}


class N(osmium.SimpleHandler):
    def node(self, n):
        if n.id not in need:
            return
        t = {k: v for k, v in n.tags}
        NODES[n.id] = {"lon": n.location.lon, "lat": n.location.lat,
                       "name": t.get("name:fa") or t.get("name") or "",
                       "kind": t.get("public_transport") or t.get("railway")
                       or t.get("highway") or ""}


N().apply_file("data/iran.osm.pbf", locations=True)
print("stops found:", len(NODES))

clip = district.buffer(0.002)   # about 200 m outside the boundary
rows, feats = [], []
lines = 0
for rid, spec in ROUTES.items():
    t = spec["tags"]
    pts = [(NODES[s], s) for s in spec["stops"] if s in NODES]
    if len(pts) < 2:
        continue
    inside = [i for i, (p, _) in enumerate(pts)
              if district.covers(Point(p["lon"], p["lat"]))]
    if not inside:
        continue
    # keep only the part that touches the district, with one stop on each side
    lo = max(0, min(inside) - 1)
    hi = min(len(pts) - 1, max(inside) + 1)
    line = pts[lo:hi + 1]
    name = t.get("name") or ""
    mode = t.get("route")
    base = {
        "خط": name,
        "حالت": MODE_FA.get(mode, mode),
        "کد": t.get("ref", ""),
        "از": t.get("from", ""),
        "به": t.get("to", ""),
        "شبکه": t.get("network", ""),
        "شناسه OSM": "relation/%d" % rid,
    }
    for i, (p, sid) in enumerate(line, 1):
        rows.append(dict(base, **{
            "ترتیب ایستگاه": i,
            "نام ایستگاه": p["name"],
            "عرض جغرافیایی": round(p["lat"], 7),
            "طول جغرافیایی": round(p["lon"], 7),
            "داخل منطقه": "بله" if district.covers(Point(p["lon"], p["lat"])) else "خیر",
            "شناسه ایستگاه": "node/%d" % sid,
        }))
    # real alignment: the way members of the relation, cut to the district
    parts = []
    for wid in spec["ways"]:
        if wid not in WAYPTS:
            continue
        try:
            g = LineString(WAYPTS[wid]).intersection(clip)
        except Exception:
            continue
        if not g.is_empty:
            parts.append(g)
    if parts:
        geom = unary_union(parts)
    else:
        geom = LineString([(p["lon"], p["lat"]) for p, _ in line])
    feats.append({
        "type": "Feature",
        "geometry": mapping(geom),
        "properties": dict(base, stops="، ".join(
            f"{i}. {p['name'] or '(بدون نام)'}" for i, (p, _) in enumerate(line, 1))),
    })
    lines += 1

rows.sort(key=lambda r: (r["حالت"], r["کد"], r["خط"], r["شناسه OSM"], r["ترتیب ایستگاه"]))
if rows:
    with open(f"out/{SLUG}_transit_stops.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
json.dump({"type": "FeatureCollection", "features": feats},
          open(f"out/{SLUG}_transit_lines.geojson", "w"), ensure_ascii=False)

meta = {
    "lines": lines,
    "stops": len(rows),
    "lines_by_mode": dict(Counter(f["properties"]["حالت"] for f in feats)),
    "stop_roles": "members of the route relation, in OSM member order",
    "clip": "stop sequence from one stop before the district to one stop after it; line geometry is cut to 200 m around the boundary",
    "note": "ترتیب ایستگاه‌ها همان ترتیب عضوهای رابطه مسیر در OSM است. هر خط دو جهت جدا دارد.",
}
json.dump(meta, open("out/transit_meta.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(meta, ensure_ascii=False, indent=1))
