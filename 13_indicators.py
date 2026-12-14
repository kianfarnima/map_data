"""Phase 1: keep polygon geometry and build the neighborhood indicator table.

Input:  data/iran.osm.pbf, data/boundary.wkt, data/areas_district.geojson,
        data/node_coords_big.pkl, out/<slug>_pois.csv
Output: out/<slug>_polygons.geojson   all tagged polygons inside the district
        out/<slug>_buildings.geojson  building footprints
        out/<slug>_green.geojson      green space polygons
        out/<slug>_neighborhood_indicators.csv   one row per neighborhood
        out/indicators_meta.json      method notes and counts

The raw extract (03b_ways.py) replaced every polygon with its centre point, so
this script reads the PBF again to keep the footprints.
"""
import csv
import json
import math
import os
import pickle
from collections import Counter, defaultdict

import osmium
from shapely import wkt
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, mapping, shape
from shapely.ops import transform, unary_union
from shapely.prepared import prep
from shapely.strtree import STRtree

CFG = json.load(open("data/config.json"))
SLUG = CFG["slug"]
district = wkt.loads(open("data/boundary.wkt").read())
MINX, MINY, MAXX, MAXY = district.bounds
LAT0 = (MINY + MAXY) / 2
LON0 = (MINX + MAXX) / 2
KY = 110540.0                       # metres per degree latitude
KX = 111320.0 * math.cos(math.radians(LAT0))  # metres per degree longitude
coords = pickle.load(open("data/node_coords_big.pkl", "rb"))


def to_m(lon, lat):
    return ((lon - LON0) * KX, (lat - LAT0) * KY)


def proj(g):
    return transform(lambda x, y, z=None: to_m(x, y), g)


def area_m2(g):
    return proj(g).area


# ---------------------------------------------------------------- neighbors
NB = []
for f in json.load(open("data/areas_district.geojson"))["features"]:
    p = f["properties"]
    if str(p.get("level")) != "11":
        continue
    g = shape(f["geometry"])
    if g.is_empty or g.area <= 0:
        continue
    NB.append({"name": p.get("name", ""), "osm_id": p.get("osm_id", ""),
               "geom": g, "geom_m": proj(g), "area_km2": 0.0})
NB.sort(key=lambda n: n["name"])
for n in NB:
    n["area_km2"] = n["geom_m"].area / 1e6
NB_TREE = STRtree([n["geom_m"] for n in NB])
print("neighborhoods:", len(NB))

GREEN_LEISURE = {"park", "garden", "playground", "pitch", "nature_reserve",
                 "dog_park", "recreation_ground", "common", "village_green"}
GREEN_LANDUSE = {"grass", "forest", "recreation_ground", "meadow", "village_green",
                 "flowerbed", "greenfield"}
GREEN_NATURAL = {"wood", "scrub", "grassland", "heath", "tree_row"}
HIGHWAY_SKIP = {"abandoned", "proposed", "construction", "razed", "platform"}

poly_feats, build_feats, green_feats = [], [], []
roads = []  # (LineString in metres, highway kind, name)

# ------------------------------------------- multipolygon buildings (relations)
# A large building can be stored as one relation with many open way members,
# so the way handler above cannot see it. Collect those relations first.
REL_SPECS = {}


class R(osmium.SimpleHandler):
    def relation(self, r):
        t = dict(r.tags)
        if t.get("type") != "multipolygon":
            return
        if "building" not in t or t["building"] == "no":
            return
        ways = [(m.ref, m.role or "outer") for m in r.members if m.type == "w"]
        if ways:
            REL_SPECS[r.id] = {"tags": t, "ways": ways}


R().apply_file("data/iran.osm.pbf", locations=False)
MEMBER_WAYS = {ref for s in REL_SPECS.values() for ref, _ in s["ways"]}
MEMBER_PTS = {}   # way id -> node coordinates
print("multipolygon building relations:", len(REL_SPECS),
      "member ways:", len(MEMBER_WAYS))


class W(osmium.SimpleHandler):
    def way(self, w):
        t = dict(w.tags)
        if w.id in MEMBER_WAYS:
            mp = [coords[n.ref] for n in w.nodes if n.ref in coords]
            if len(mp) >= 2:
                MEMBER_PTS[w.id] = mp      # ring pieces are often untagged
        if not t:
            return
        pts = [coords[n.ref] for n in w.nodes if n.ref in coords]
        if len(pts) < 2:
            return
        if not any(MINX - 0.01 <= p[0] <= MAXX + 0.01 and MINY - 0.01 <= p[1] <= MAXY + 0.01
                   for p in pts):
            return
        hw = t.get("highway")
        if hw and hw not in HIGHWAY_SKIP:
            try:
                ln = proj(LineString(pts))
            except Exception:
                return
            if ln.length > 0:
                roads.append((ln, hw, t.get("name:fa") or t.get("name") or ""))
            return
        closed = len(pts) >= 4 and pts[0] == pts[-1]
        if not closed:
            return
        try:
            g = Polygon(pts)
            if not g.is_valid:
                g = g.buffer(0)
            if g.is_empty or g.geom_type not in ("Polygon", "MultiPolygon"):
                return
        except Exception:
            return
        if not g.intersects(district):
            return
        pid = "way/%d" % w.id
        kind = _kind(t)
        props = {"osm_id": pid, "kind": kind, "name": t.get("name:fa") or t.get("name") or ""}
        for k in ("building", "building:levels", "height", "leisure", "landuse", "natural",
                  "amenity", "shop", "tourism", "healthcare", "man_made", "sport"):
            if k in t:
                props[k] = t[k]
        props["area_m2"] = round(area_m2(g))
        feat = {"type": "Feature", "geometry": mapping(g), "properties": props}
        poly_feats.append(feat)
        if "building" in t and t["building"] != "no":
            build_feats.append(feat)
        if kind == "فضای سبز":
            green_feats.append(feat)


def _kind(t):
    if t.get("leisure") in GREEN_LEISURE or t.get("landuse") in GREEN_LANDUSE \
            or t.get("natural") in GREEN_NATURAL:
        return "فضای سبز"
    if "building" in t and t.get("building") != "no":
        return "ساختمان"
    if t.get("amenity"):
        return "خدمات"
    if t.get("shop"):
        return "تجاری"
    if t.get("leisure") or t.get("sport"):
        return "ورزش و تفریح"
    if t.get("landuse"):
        return "کاربری زمین"
    return "سایر"


W().apply_file("data/iran.osm.pbf", locations=False)


def _rings(parts):
    """Join open way pieces end to end into closed coordinate rings."""
    rings = []
    parts = [list(p) for p in parts if len(p) >= 2]
    while parts:
        cur = parts.pop()
        while cur[0] != cur[-1]:
            for i, s in enumerate(parts):
                if s[0] == cur[-1]:
                    cur += s[1:]
                elif s[-1] == cur[-1]:
                    cur += list(reversed(s))[1:]
                elif s[0] == cur[0]:
                    cur = list(reversed(s)) + cur[1:]
                elif s[-1] == cur[0]:
                    cur = s + cur[1:]
                else:
                    continue
                parts.pop(i)
                break
            else:
                break
        if cur[0] != cur[-1]:
            cur.append(cur[0])
        if len(cur) >= 4:
            rings.append(cur)
    return rings


def _rel_geom(spec):
    outer = _rings([[tuple(p) for p in MEMBER_PTS[ref]]
                    for ref, role in spec["ways"]
                    if role != "inner" and ref in MEMBER_PTS])
    inner = _rings([[tuple(p) for p in MEMBER_PTS[ref]]
                    for ref, role in spec["ways"]
                    if role == "inner" and ref in MEMBER_PTS])
    shells = [Polygon(r) for r in outer if len(r) >= 4]
    holes = [Polygon(r) for r in inner if len(r) >= 4]
    polys = []
    for sh in shells:
        hs = [h.exterior.coords for h in holes if sh.contains(h.representative_point())]
        p = Polygon(sh.exterior.coords, hs)
        if not p.is_valid:
            p = p.buffer(0)
        if not p.is_empty and p.geom_type in ("Polygon", "MultiPolygon"):
            polys.append(p)
    if not polys:
        return None
    if len(polys) == 1:
        return polys[0]
    return MultiPolygon(polys)


REL_FEATS = []
REL_ADDED = set()
for rid, spec in REL_SPECS.items():
    if not any(ref in MEMBER_PTS for ref, _ in spec["ways"]):
        continue
    try:
        g = _rel_geom(spec)
    except Exception:
        continue
    if g is None or g.is_empty or not g.intersects(district):
        continue
    t = spec["tags"]
    props = {"osm_id": "relation/%d" % rid, "kind": "ساختمان",
             "name": t.get("name:fa") or t.get("name") or ""}
    for k in ("building", "building:levels", "height", "leisure", "landuse", "natural",
              "amenity", "shop", "tourism", "healthcare", "man_made", "sport"):
        if k in t:
            props[k] = t[k]
    props["area_m2"] = round(area_m2(g))
    REL_FEATS.append({"type": "Feature", "geometry": mapping(g), "properties": props})
    REL_ADDED.add(rid)

# drop way features that only repeat a relation footprint
REL_MEMBER_OF_ADDED = {ref for rid in REL_ADDED for ref, _ in REL_SPECS[rid]["ways"]}
if REL_MEMBER_OF_ADDED:
    poly_feats = [f for f in poly_feats
                  if not (f["properties"]["osm_id"].startswith("way/")
                          and int(f["properties"]["osm_id"][4:]) in REL_MEMBER_OF_ADDED)]
    build_feats = [f for f in build_feats
                   if not (f["properties"]["osm_id"].startswith("way/")
                           and int(f["properties"]["osm_id"][4:]) in REL_MEMBER_OF_ADDED)]
    green_feats = [f for f in green_feats
                   if not (f["properties"]["osm_id"].startswith("way/")
                           and int(f["properties"]["osm_id"][4:]) in REL_MEMBER_OF_ADDED)]
poly_feats.extend(REL_FEATS)
build_feats.extend(REL_FEATS)
for f in REL_FEATS:
    if f["properties"]["kind"] == "فضای سبز":
        green_feats.append(f)
print("polygons:", len(poly_feats), "buildings:", len(build_feats),
      "green:", len(green_feats), "road ways:", len(roads),
      "relation buildings:", len(REL_FEATS))

# ------------------------------------------- complete building layer (Microsoft)
# OSM has only ~1,560 footprints in this district. 14_buildings.py adds the
# Microsoft open layer, so the count and the footprint share use complete data.
MS_FEATS = []
ms_path = f"out/{SLUG}_buildings_ms.geojson"
if os.path.exists(ms_path):
    MS_FEATS = json.load(open(ms_path))["features"]
else:
    print("warning: no Microsoft building layer, building rows fall back to OSM")

for name, feats in ((f"out/{SLUG}_polygons.geojson", poly_feats),
                    (f"out/{SLUG}_buildings.geojson", build_feats),
                    (f"out/{SLUG}_green.geojson", green_feats)):
    json.dump({"type": "FeatureCollection", "features": feats},
              open(name, "w"), ensure_ascii=False)

# ---------------------------------------------------------------- aggregation
def nb_hits(geom_m):
    """Neighborhoods that overlap a projected polygon, with the shared area."""
    out = []
    for i in NB_TREE.query(geom_m):
        n = NB[i]
        try:
            a = n["geom_m"].intersection(geom_m).area
        except Exception:
            continue
        if a > 1:
            out.append((n, a))
    return out


def nb_lines(geom_m):
    """Neighborhoods crossed by a projected line, with the length inside each."""
    out = []
    for i in NB_TREE.query(geom_m):
        n = NB[i]
        try:
            L = n["geom_m"].intersection(geom_m).length
        except Exception:
            continue
        if L > 1:
            out.append((n, L))
    return out


def _levels(p):
    v = p.get("building:levels")
    if v:
        try:
            return max(1.0, float(str(v).replace(",", ".").split(";")[0]))
        except ValueError:
            pass
    h = p.get("height")
    if h:
        try:
            return max(1.0, float(str(h).replace(",", ".").split()[0]) / 3.2)
        except ValueError:
            pass
    return 0.0


# ---------------------------------------------------------------- population
# Municipality estimate per neighborhood (15_population.py).  It is the
# denominator of the per-person rows.
POP = {}
_pop_path = f"out/{SLUG}_neighborhood_population.csv"
if os.path.exists(_pop_path):
    for r in csv.DictReader(open(_pop_path, encoding="utf-8-sig")):
        v = (r.get("جمعیت (نفر)") or "").strip()
        if v:
            POP[r["محله"]] = int(v)
POP_META = json.load(open("out/population_meta.json")) \
    if os.path.exists("out/population_meta.json") else {}
CENSUS_TOTAL = POP_META.get("census_total") or sum(POP.values())

# GIS repository columns (17_gis_repo.py) merged into every row
GIS = {}
_gis_path = f"out/{SLUG}_gis_repo_neighborhood.csv"
if os.path.exists(_gis_path):
    for r in csv.DictReader(open(_gis_path, encoding="utf-8-sig")):
        name = r.pop("محله")
        vals = {}
        for k, v in r.items():
            if v not in ("", None):
                try:
                    vals[k] = int(v) if float(v) == int(float(v)) else float(v)
                except ValueError:
                    vals[k] = v
        GIS[name] = vals

# Population basis.  The municipality table is the official figure of the
# district.  Two neighborhoods have no row there, so their population comes
# from the census-tract layer of the GIS repository.  The column "مبنای جمعیت"
# names the basis of each row and "اختلاف مبناها (درصد)" shows the gap.
POP_MUNI = dict(POP)
for _name in POP_META.get("unmatched", []):
    _cen = (GIS.get(_name) or {}).get("جمعیت نواحی سرشماری (نفر)")
    if _cen:
        POP[_name] = int(round(float(_cen)))
BASIS_OFFICIAL = "رسمی منطقه (۱۳۹۵)"
BASIS_MUNI = "شهرداری (۱۳۹۵)"
BASIS_CENSUS = "سرشماری (نواحی)"

stats = {n["name"]: {"floors": [], "footprint": 0.0, "floor_area": 0.0,
                     "buildings": 0, "levels_known": 0, "levels_n": 0,
                     "ms_footprint": 0.0, "ms_buildings": 0,
                     "green": 0.0, "road_len": 0.0, "road_named": 0.0,
                     "pois": 0, "cats": Counter()} for n in NB}
NB_BY_NAME = {n["name"]: n for n in NB}
district_m = proj(district)

for f in build_feats:
    g = shape(f["geometry"])
    gm = proj(g)
    lv = _levels(f["properties"])
    hits = nb_hits(gm)
    tot = sum(a for _, a in hits) or 1.0
    for n, a in hits:
        s = stats[n["name"]]
        s["footprint"] += a
        lvl = lv if lv else 0
        if lv:
            s["levels_known"] += a
            s["floors"].append((a, lv))
    # count building once, in the neighbourhood with the largest share
    if hits:
        best = max(hits, key=lambda h: h[1])[0]["name"]
        stats[best]["buildings"] += 1
        if lv:
            stats[best]["levels_n"] += 1

for f in MS_FEATS:
    gm = proj(shape(f["geometry"]))
    hits = nb_hits(gm)
    for n, a in hits:
        stats[n["name"]]["ms_footprint"] += a
    if hits:
        stats[max(hits, key=lambda h: h[1])[0]["name"]]["ms_buildings"] += 1


for f in green_feats:
    gm = proj(shape(f["geometry"]))
    for n, a in nb_hits(gm):
        stats[n["name"]]["green"] += a

for ln, hw, name in roads:
    for n, L in nb_lines(ln):
        stats[n["name"]]["road_len"] += L
        if name:
            stats[n["name"]]["road_named"] += L

# ---------------------------------------------------------------- POIs
pois = list(csv.DictReader(open(f"out/{SLUG}_pois.csv", encoding="utf-8-sig")))
poi_pts = defaultdict(list)   # service group -> [(x, y)]
poi_xy = []
SETS = {
    "سلامت": {"pharmacy", "hospital", "clinic", "dentist", "doctors", "laboratory",
              "blood_bank", "nursing_home", "veterinary", "healthcare"},
    "آموزش": {"school", "kindergarten", "college", "university", "library",
              "language_school", "music_school", "driving_school", "training",
              "research_institute"},
    "حمل‌ونقل عمومی": {"bus_stop", "bus_station", "subway_entrance", "station", "halt",
                      "platform", "stop_position", "tram_stop"},
    "خرید روزانه": {"supermarket", "convenience", "greengrocer", "bakery", "butcher",
                    "marketplace", "department_store", "mall"},
}
# buildings and road lines are counted in their own layers, so they are not
# services here (otherwise the same feature is counted twice)
POI_SKIP_GROUPS = {"ساختمان و عارضه", "معابر و علائم ترافیکی"}
for r in pois:
    try:
        lon, lat = float(r["lon"]), float(r["lat"])
    except (TypeError, ValueError):
        continue
    p = to_m(lon, lat)
    poi_xy.append(p)
    if (r.get("group") or "") in POI_SKIP_GROUPS:
        continue
    cat = r.get("category_raw") or ""
    for s, cats in SETS.items():
        if cat in cats:
            poi_pts[s].append(p)
    nb = r.get("neighborhood") or ""
    if nb in stats:
        stats[nb]["pois"] += 1
        stats[nb]["cats"][cat or "(بی‌نوع)"] += 1

POI_TREE = {s: STRtree([Point(p) for p in pts]) for s, pts in poi_pts.items()}
GREEN_UNION = unary_union([proj(shape(f["geometry"])) for f in green_feats]) \
    if green_feats else None

# ---------------------------------------------------------------- 800 m access
STEP = 200.0


def grid_points(geom_m):
    minx, miny, maxx, maxy = geom_m.bounds
    pts = []
    y = miny + STEP / 2
    while y < maxy:
        x = minx + STEP / 2
        while x < maxx:
            p = Point(x, y)
            if geom_m.covers(p):
                pts.append(p)
            x += STEP
        y += STEP
    if not pts:
        rp = geom_m.representative_point()
        pts = [rp]
    return pts


def access(pts, key, radius):
    """Share of sample points within `radius` metres of a facility of this service."""
    if not pts:
        return None
    if key == "فضای سبز":
        if GREEN_UNION is None or GREEN_UNION.is_empty:
            return 0.0
        ok = sum(1 for p in pts if GREEN_UNION.distance(p) <= radius)
        return 100.0 * ok / len(pts)
    tree = POI_TREE.get(key)
    if tree is None:
        return 0.0
    ok = 0
    for p in pts:
        idx = tree.query(p.buffer(radius))
        if any(tree.geometries[i].distance(p) <= radius for i in idx):
            ok += 1
    return 100.0 * ok / len(pts)


def nearest_m(pts, key):
    """Mean distance in metres from the sample points to the nearest facility."""
    tree = POI_TREE.get(key)
    if not pts or tree is None or not len(tree):
        return None
    return sum(tree.geometries[tree.nearest(p)].distance(p) for p in pts) / len(pts)


ACCESS_KEYS = ["فضای سبز", "سلامت", "آموزش", "حمل‌ونقل عمومی", "خرید روزانه"]
ACCESS_RADII = [800, 400]   # 800 m is near 100% everywhere, 400 m separates neighborhoods
# transit stops are dense, so a radius test says little; measure distance and a 200 m share
TRANSIT_KEY = "حمل‌ونقل عمومی"
TRANSIT_RADIUS = 200
FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
_known_levels = [x for n in NB for x in stats[n["name"]]["floors"]]
DISTRICT_LEVELS = (sum(a * lv for a, lv in _known_levels) / sum(a for a, _ in _known_levels)
                   if _known_levels else 1.0)
rows = []


def build_row(name, area_km2, s, pts, extra, ms=True):
    levels = sum(a * lv for a, lv in s["floors"]) / s["levels_known"] if s["levels_known"] else None
    levels_used = levels or DISTRICT_LEVELS
    footprint = s["ms_footprint"] if ms else s["footprint"]
    # unknown buildings get the mean of the known ones: the floor area is a rough estimate
    floor_area = footprint * levels_used
    ha = area_km2 * 100
    pop = CENSUS_TOTAL if name == "کل منطقه" else POP.get(name)
    cen = (GIS.get(name) or {}).get("جمعیت نواحی سرشماری (نفر)")
    cen = int(round(float(cen))) if cen else None
    if name == "کل منطقه":
        basis = BASIS_OFFICIAL
    elif name in POP_MUNI:
        basis = BASIS_MUNI
    else:
        basis = BASIS_CENSUS
    pop_diff = round((pop - cen) / cen * 100, 1) if (pop and cen) else ""
    health = sum(v for c, v in s["cats"].items() if c in SETS["سلامت"])
    edu = sum(v for c, v in s["cats"].items() if c in SETS["آموزش"])
    shop = sum(v for c, v in s["cats"].items() if c in SETS["خرید روزانه"])

    def per_1000(n):
        return round(n / pop * 1000, 1) if pop else ""

    row = {
        "محله": name,
        "مساحت (کیلومترمربع)": round(area_km2, 3),
        "جمعیت (نفر)": pop or "",
        "مبنای جمعیت": basis,
        "اختلاف مبناها (درصد)": pop_diff,
        "تراکم جمعیت (نفر در کیلومترمربع)": round(pop / area_km2) if pop else "",
        "تعداد ساختمان": s["ms_buildings"] if ms else s["buildings"],
        "تعداد ساختمان در OSM": s["buildings"],
        "ساختمان با طبقات معلوم": s["levels_n"],
        "مساحت زیربنا (مترمربع)": round(footprint),
        "سهم زیربنا از محله (درصد)": round(footprint / (area_km2 * 1e6) * 100, 1),
        "میانگین طبقات": round(levels, 2) if levels else "",
        "مجموع زیربنای طبقات (تخمینی، مترمربع)": round(floor_area),
        "تراکم ساختمانی (مترمربع در هکتار)": round(floor_area / ha) if ha else "",
        "فضای سبز (مترمربع)": round(s["green"]),
        "سهم فضای سبز (درصد)": round(s["green"] / (area_km2 * 1e6) * 100, 1),
        "فضای سبز سرانه (مترمربع به ازای نفر)": round(s["green"] / pop, 1) if pop else "",
        "طول معابر (کیلومتر)": round(s["road_len"] / 1000, 2),
        "تراکم معابر (کیلومتر در کیلومترمربع)": round(s["road_len"] / 1000 / area_km2, 2)
        if area_km2 else "",
        "سهم معابر نام‌دار (درصد)": round(s["road_named"] / s["road_len"] * 100) if s["road_len"] else "",
        "تعداد کاربری (POI)": s["pois"],
        "تراکم کاربری (در کیلومترمربع)": round(s["pois"] / area_km2, 1) if area_km2 else "",
        "تنوع کاربری (تعداد نوع)": len([c for c in s["cats"] if c != "(بی‌نوع)"]),
        "کاربری سلامت به ازای هزار نفر": per_1000(health),
        "کاربری آموزش به ازای هزار نفر": per_1000(edu),
        "خرید روزانه به ازای هزار نفر": per_1000(shop),
    }
    for r in ACCESS_RADII:
        for k in ACCESS_KEYS:
            row[f"دسترسی {str(r).translate(FA_DIGITS)} متری: {k} (درصد)"] = round(access(pts, k, r), 1)
    row[f"دسترسی {str(TRANSIT_RADIUS).translate(FA_DIGITS)} متری: {TRANSIT_KEY} (درصد)"] = \
        round(access(pts, TRANSIT_KEY, TRANSIT_RADIUS), 1)
    nd = nearest_m(pts, TRANSIT_KEY)
    row["میانگین فاصله تا نزدیک‌ترین ایستگاه حمل‌ونقل عمومی (متر)"] = round(nd) if nd is not None else ""
    row.update(extra)
    return row


for n in NB:
    pts = grid_points(n["geom_m"])
    rows.append(build_row(n["name"], n["area_km2"], stats[n["name"]], pts,
                          GIS.get(n["name"], {})))

dist_area = district_m.area / 1e6
KEYS_SUM = ("footprint", "buildings", "levels_known", "levels_n", "green",
            "road_len", "road_named", "pois", "ms_footprint", "ms_buildings")
tot = {k: sum(stats[n["name"]][k] for n in NB) for k in KEYS_SUM}
tot["floors"] = [x for n in NB for x in stats[n["name"]]["floors"]]
tot["cats"] = Counter()
for n in NB:
    tot["cats"].update(stats[n["name"]]["cats"])
rows.append(build_row("کل منطقه", dist_area, tot, grid_points(district_m),
                      GIS.get("کل منطقه", {})))

# ---------------------------------------------------------------- population sensitivity
# Two bases beside the official column: the census-tract layer and the 1403
# district estimate split by the share of housing units of each neighborhood.
# Ranks use density and 1 is the densest neighborhood.
EST_1403 = 322571
UNITS = {n["name"]: float((GIS.get(n["name"]) or {}).get("واحد مسکونی (نواحی سرشماری)") or 0)
         for n in NB}
_units_sum = sum(UNITS.values())
P1403 = {n: (round(EST_1403 * UNITS[n] / _units_sum) if _units_sum else "") for n in UNITS}


def _density(v, area):
    try:
        return float(v) / area if v and area else None
    except (TypeError, ValueError):
        return None


D_A, D_B, D_C = {}, {}, {}
for n in NB:
    nm = n["name"]
    D_A[nm] = _density(POP.get(nm), n["area_km2"])
    D_B[nm] = _density((GIS.get(nm) or {}).get("جمعیت نواحی سرشماری (نفر)"), n["area_km2"])
    D_C[nm] = _density(P1403.get(nm), n["area_km2"])


def _rank_desc(d):
    vals = sorted(((k, v) for k, v in d.items() if v is not None), key=lambda kv: -kv[1])
    return {k: i + 1 for i, (k, _) in enumerate(vals)}


R_A, R_B, R_C = _rank_desc(D_A), _rank_desc(D_B), _rank_desc(D_C)


def _spearman(a, b):
    keys = sorted(set(a) & set(b))
    if len(keys) < 3:
        return None
    n = len(keys)
    d2 = sum((a[k] - b[k]) ** 2 for k in keys)
    return round(1 - 6 * d2 / (n * (n * n - 1)), 3)


SHIFT = {n: max(abs(R_A[n] - R_B[n]), abs(R_A[n] - R_C[n]), abs(R_B[n] - R_C[n]))
         for n in R_A}


def _insert_after(d, anchor, items):
    out = {}
    for k, v in d.items():
        out[k] = v
        if k == anchor:
            out.update(items)
    return out


_new_rows = []
for r in rows:
    nm = r["محله"]
    if nm == "کل منطقه":
        add = {"جمعیت برآورد ۱۴۰۳ (نفر)": EST_1403, "رتبه تراکم (شهرداری)": "",
               "رتبه تراکم (سرشماری)": "", "رتبه تراکم (برآورد ۱۴۰۳)": "",
               "بیشترین تغییر رتبه": "", "نفر بر واحد مسکونی (سرشماری)": ""}
    else:
        add = {
            "جمعیت برآورد ۱۴۰۳ (نفر)": P1403.get(nm, ""),
            "رتبه تراکم (شهرداری)": R_A.get(nm, ""),
            "رتبه تراکم (سرشماری)": R_B.get(nm, ""),
            "رتبه تراکم (برآورد ۱۴۰۳)": R_C.get(nm, ""),
            "بیشترین تغییر رتبه": SHIFT.get(nm, ""),
            "نفر بر واحد مسکونی (سرشماری)":
                round(POP[nm] / UNITS[nm], 2) if (POP.get(nm) and UNITS.get(nm)) else "",
        }
    _new_rows.append(_insert_after(r, "اختلاف مبناها (درصد)", add))
rows = _new_rows

head = list(rows[0].keys())
with open(f"out/{SLUG}_neighborhood_indicators.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=head)
    w.writeheader()
    w.writerows(rows)

with open(f"out/{SLUG}_pop_sensitivity.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["محله", "مساحت (کیلومترمربع)", "جمعیت شهرداری (نفر)",
                "جمعیت سرشماری (نفر)", "جمعیت برآورد ۱۴۰۳ (نفر)",
                "تراکم شهرداری", "تراکم سرشماری", "تراکم برآورد ۱۴۰۳",
                "رتبه شهرداری", "رتبه سرشماری", "رتبه برآورد ۱۴۰۳",
                "بیشترین تغییر رتبه", "نفر بر واحد مسکونی (سرشماری)"])
    for n in NB:
        nm = n["name"]
        w.writerow([nm, round(n["area_km2"], 3), POP.get(nm, ""),
                    (GIS.get(nm) or {}).get("جمعیت نواحی سرشماری (نفر)", ""),
                    P1403.get(nm, ""),
                    round(D_A[nm]) if D_A[nm] else "", round(D_B[nm]) if D_B[nm] else "",
                    round(D_C[nm]) if D_C[nm] else "", R_A.get(nm, ""), R_B.get(nm, ""),
                    R_C.get(nm, ""), SHIFT.get(nm, ""),
                    round(POP[nm] / UNITS[nm], 2) if (POP.get(nm) and UNITS.get(nm)) else ""])

# indicators inside the neighborhood layer, for GIS use
nbi = {r["محله"]: r for r in rows}
feats = []
for n in NB:
    row = dict(nbi[n["name"]])
    feats.append({"type": "Feature", "properties": row,
                  "geometry": mapping(n["geom"])})
json.dump({"type": "FeatureCollection", "features": feats},
          open(f"out/{SLUG}_neighborhood_indicators.geojson", "w"), ensure_ascii=False)

meta = {
    "polygons": len(poly_feats),
    "buildings": len(build_feats),
    "building_source": "Microsoft Global ML Building Footprints (CDLA Permissive 2.0)"
                       if MS_FEATS else "OSM",
    "buildings_ms": len(MS_FEATS),
    "building_relations": len(REL_FEATS),
    "green_polygons": len(green_feats),
    "road_ways": len(roads),
    "neighborhoods": len(NB),
    "grid_step_m": STEP,
    "access_radius_m": ACCESS_RADII,
    "transit_radius_m": TRANSIT_RADIUS,
    "transit_measures": [f"share within {TRANSIT_RADIUS} m", "mean distance to nearest stop (m)"],
    "population_source": POP_META.get("source", "") if POP else "",
    "population_matched": len(POP),
    "population_unknown": [n for n in POP_META.get("unmatched", []) if n not in POP],
    "population_basis": {"official": BASIS_MUNI,
                        "filled_from_census": BASIS_CENSUS,
                        "district_row": BASIS_OFFICIAL},
    "population_filled": {n: POP[n] for n in POP_META.get("unmatched", []) if n in POP},
    "population_sum_18": sum(POP[n["name"]] for n in NB if n["name"] in POP),
    "population_district_official": CENSUS_TOTAL,
    "population_estimate_1403": EST_1403,
    "population_estimate_1403_basis":
        "برآورد جمعیت ۱۴۰۳ منطقه (مخزن GIS)، تقسیم‌شده با سهم واحد مسکونی هر محله",
    "pop_sensitivity": {
        "rank_measure": "تراکم جمعیت (نفر در کیلومترمربع)، رتبه ۱ = متراکم‌ترین",
        "spearman_municipality_census": _spearman(R_A, R_B),
        "spearman_municipality_estimate1403": _spearman(R_A, R_C),
        "spearman_census_estimate1403": _spearman(R_B, R_C),
        "max_rank_shift": max(SHIFT.values()) if SHIFT else 0,
        "neighborhoods_shift_3plus": [n for n, s in sorted(SHIFT.items(), key=lambda kv: -kv[1])
                                      if s >= 3],
    },
    "levels_known_buildings": sum(1 for f in build_feats if _levels(f["properties"])),
    "gis_repo_columns": len(GIS.get(next(iter(GIS), ""), {})) if GIS else 0,
    "gis_repo_source": "https://github.com/aminkalan/GIS (17_gis_repo.py)",
    "note": "ستون‌های «مخزن GIS» از ۷۹ فایل shapefile و جدول‌های آماری مخزن aminkalan/GIS گرفته شدند و به همین جدول افزوده شدند. پلی‌گون‌ها، ساختمان‌ها و فضای سبز از PBF استخراج شدند؛ خروجی خام قبلی فقط نقطه مرکز داشت. ساختمان‌های چندضلعی از نوع relation هم از عضوهای راه ساخته شدند. پوشش ساختمان OSM در این محله‌ها کم است (۱۵۷۳ ساختمان)، پس تعداد و مساحت زیربنا از لایه Microsoft گرفته شد و تعداد OSM در ستون جدا آمده است. معابر و ساختمان‌ها از شمارش کاربری (POI) جدا شدند و دوبار شمرده نمی‌شوند. جمعیت هر محله برآورد شهرداری تهران (data.tehran.ir، نزدیک سرشماری ۱۳۹۵) است. این عدد مبنای رسمی هر محله و مخرج همه شاخص‌های سرانه است. آذربایجان و خرمشهر در جدول شهرداری ردیف ندارند؛ جمعیت آن دو از لایه نواحی سرشماری مخزن GIS گرفته شد و ستون «مبنای جمعیت» این را نشان می‌دهد. ستون «اختلاف مبناها (درصد)» فاصله جمعیت شهرداری و نواحی سرشماری را در هر محله می‌دهد. جمع ۱۸ محله ۳۱۶٬۲۷۷ نفر است، ۲٫۷٪ بیشتر از جمعیت رسمی منطقه (۳۰۷٬۹۴۰)، چون آن دو محله از مبنای دوم پر شده‌اند.",
}
json.dump(meta, open("out/indicators_meta.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(meta, ensure_ascii=False, indent=1))
print(json.dumps(rows[-1], ensure_ascii=False, indent=1))
