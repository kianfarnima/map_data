"""Extract every usable layer and table of the aminkalan/GIS repository that
covers Region 11, and attach the results to the neighborhood table.

Input:  data/gis_repo/**            (git clone of https://github.com/aminkalan/GIS)
        out/<slug>_neighborhood_indicators.geojson   neighborhood polygons
        data/boundary.wkt                            district polygon
Output: out/<slug>_gis_repo_neighborhood.csv  one row per neighborhood
        out/<slug>_gis_repo_layers.csv        coverage of every shapefile
        out/<slug>_gis_repo_region_stats.csv  district-level table figures
        out/<slug>_gis_repo_layers.geojson    extracted features for GIS
        out/<slug>_houseprice.csv             Region 11 house price series
        out/gis_repo_meta.json

The repo has 79 shapefiles.  Most are city-wide thematic layers and only a few
reach Region 11; the coverage table keeps that fact visible instead of hiding a
zero.  Values are counted once per feature (largest neighborhood share) and
areas/lengths are split by the real intersection.
"""
import csv
import json
import math
import os
import re
import unicodedata
import warnings
from collections import Counter, defaultdict

import shapefile
import xlrd
from pyproj import Transformer
from shapely import wkt as shapely_wkt
from shapely.geometry import LineString, MultiLineString, Point, shape
from shapely.ops import transform

warnings.filterwarnings("ignore")

CFG = json.load(open("data/config.json"))
SLUG = CFG["slug"]
REPO = "data/gis_repo"
district = shapely_wkt.loads(open("data/boundary.wkt").read())
MINX, MINY, MAXX, MAXY = district.bounds
LAT0 = (MINY + MAXY) / 2
LON0 = (MINX + MAXX) / 2
KY = 110540.0
KX = 111320.0 * math.cos(math.radians(LAT0))


def to_m(lon, lat):
    return ((lon - LON0) * KX, (lat - LAT0) * KY)


def proj(g):
    return transform(lambda x, y, z=None: to_m(x, y), g)


def area_m2(g):
    return proj(g).area


def length_m(g):
    return proj(g).length


# ---------------------------------------------------------------- neighborhoods
NB = []
for f in json.load(open(f"out/{SLUG}_neighborhood_indicators.geojson"))["features"]:
    g = shape(f["geometry"])
    if g.is_empty or g.area <= 0:
        continue
    NB.append({"name": f["properties"]["محله"], "geom": g, "geom_m": proj(g)})
NB.sort(key=lambda n: n["name"])
NB_BY_NAME = {n["name"]: n for n in NB}
DISTRICT_M = proj(district)
print("neighborhoods:", len(NB))

T_UTM = Transformer.from_crs(32639, 4326, always_xy=True).transform


def _persian_score(values):
    txt = "".join(values)
    fa = sum(1 for ch in txt if "\u0600" <= ch <= "\u06ff")
    bad = txt.count("Ø") + txt.count("Ù") + txt.count("ط§") * 2
    return fa - bad


def read_layer(path):
    """Read a shapefile as WGS84 geometries plus records, with a good encoding."""
    cpg = path[:-4] + ".cpg"
    encodings = ["utf-8", "cp1256"]
    if os.path.exists(cpg):
        try:
            tag = open(cpg, errors="ignore").read().lower()
            if "1256" in tag:
                encodings = ["cp1256", "utf-8"]
        except OSError:
            pass
    best = None
    for enc in encodings:
        try:
            r = shapefile.Reader(path, encoding=enc, encodingErrors="replace")
            recs = r.iterShapeRecords()
            shapes, props, sample = [], [], []
            for sr in recs:
                d = sr.record.as_dict()
                props.append(d)
                shapes.append(sr.shape)
                sample.extend(str(v) for v in d.values() if isinstance(v, str))
                if len(sample) > 120:
                    sample = sample[:120]
            score = _persian_score(sample)
            if best is None or score > best[0]:
                best = (score, r.bbox, shapes, props, enc)
        except Exception:
            continue
    if best is None:
        raise RuntimeError("cannot read " + path)
    _, bbox, shapes, props, enc = best
    utm = bool(bbox) and min(bbox[0], bbox[2]) > 1000
    geoms = []
    for s in shapes:
        try:
            g = shape(s.__geo_interface__)
            if utm:
                g = transform(T_UTM, g)
        except Exception:
            g = None
        geoms.append(g)
    return geoms, props, utm, enc


def _kind(g):
    if g is None or g.is_empty:
        return None
    t = g.geom_type
    if t in ("Polygon", "MultiPolygon"):
        return "area"
    if t in ("LineString", "MultiLineString"):
        return "line"
    if t == "Point" or t == "MultiPoint":
        return "point"
    if t == "GeometryCollection":
        return None
    return None


def clip_district(g):
    try:
        gg = g.intersection(district)
    except Exception:
        return None
    if gg.is_empty:
        return None
    return gg


# ---------------------------------------------------------------- layer spec
# key, label, file (relative to repo), columns: list of (output column, mode)
# mode: count | area | length ; filter: field -> allowed values
SPECS = [
    ("parks", "پارک", "Tehran_park/Tehran_park.shp",
     [("تعداد پارک (مخزن GIS)", "count"), ("مساحت پارک (مترمربع)", "area")]),
    ("woods", "درختزار", "vegetation/woods-shape.shp",
     [("مساحت درختزار (مترمربع)", "area")]),
    ("lake", "پهنه آبی", "water/lake-shape.shp",
     [("مساحت پهنه آبی (مترمربع)", "area")]),
    ("worship", "محل عبادت", "history shrin/place-of-worship-shape.shp",
     [("تعداد محل عبادت", "count"), ("مساحت محل عبادت (مترمربع)", "area")]),
    ("military", "اراضی نظامی", "police militari/military-area-shape.shp",
     [("مساحت اراضی نظامی (مترمربع)", "area")]),
    ("farsude", "بافت فرسوده", "منطقه 12/Farsude.shp",
     [("مساحت بافت فرسوده (مترمربع)", "area")]),
    ("admin", "اراضی اداری", "elmi/administrativ-area-shape.shp",
     [("مساحت اراضی اداری (مترمربع)", "area")]),
    ("stadium", "استادیوم", "sport/stadium-shape.shp",
     [("تعداد استادیوم", "count"), ("مساحت استادیوم (مترمربع)", "area")]),
    ("pool", "استخر", "hotel camp muzeh/pool-shape.shp",
     [("تعداد استخر", "count"), ("مساحت استخر (مترمربع)", "area")]),
    ("major_roads", "معابر اصلی", "GIS - معابر تهران/major_roads.shp",
     [("طول معابر اصلی مخزن (کیلومتر)", "length")]),
    ("streets", "خیابان", "squar stree brigh/street-line.shp",
     [("طول خیابان‌های مخزن (کیلومتر)", "length")]),
    ("squares", "میدان", "squar stree brigh/square-line.shp",
     [("تعداد میدان و تقاطع", "count"), ("طول میدان و تقاطع (کیلومتر)", "length")]),
    ("bridges", "پل", "squar stree brigh/bridge-line-line.shp",
     [("تعداد پل", "count"), ("طول پل (کیلومتر)", "length")]),
    ("highway", "بزرگراه", "road 1/highway-line.shp",
     [("طول بزرگراه مخزن (کیلومتر)", "length")]),
    ("railway", "راه‌آهن", "road 1/single-railway-line.shp",
     [("طول راه‌آهن (کیلومتر)", "length")]),
    ("metro_line", "خط مترو", "منطقه 12/Metro_line.shp",
     [("طول خط مترو مخزن (کیلومتر)", "length")]),
    ("metro_station", "ایستگاه مترو", "منطقه 12/Metro_Station.shp",
     [("تعداد ایستگاه مترو مخزن", "count")]),
    ("roads12", "معابر منطقه ۱۲", "منطقه 12/Road.shp",
     [("طول معابر لایه منطقه ۱۲ (کیلومتر)", "length")]),
    ("landuse12", "کاربری منطقه ۱۲", "منطقه 12/Land_use.shp",
     [("تعداد قطعه کاربری منطقه ۱۲", "count"),
      ("مساحت قطعه کاربری منطقه ۱۲ (مترمربع)", "area")]),
]
# the repo stores the same park layer twice (Tehran_park and hotel camp muzeh/park)
DUPLICATES = {"hotel camp muzeh/park-shape.shp": "Tehran_park/Tehran_park.shp"}

# zoning categories (CODEIV_LAB) are grouped by keyword
ZONE_GROUPS = {
    "مسکونی": ("مسکون", "مسكون"),
    "تجاری و خدمات": ("تجاری", "تجاري", "خدمات", "بازار"),
    "مختلط": ("مختلط",),
}


def zone_group(label):
    s = str(label or "")
    for name, keys in ZONE_GROUPS.items():
        if any(k in s for k in keys):
            return name
    return "سایر"


# ---------------------------------------------------------------- accumulation
cols = [c for _, _, _, cs in SPECS for c, _ in cs]
data = {n["name"]: {c: 0.0 for c in cols} for n in NB}
count_owner = {}   # (layer, feature index) -> neighborhood name
col_counts = defaultdict(int)

cov_rows = []      # every shapefile, with or without coverage
geo_out = []
used_files = {unicodedata.normalize("NFC", s[2]) for s in SPECS}


for key, label, rel, cspec in SPECS:
    path = os.path.join(REPO, rel)
    if not os.path.exists(path):
        cov_rows.append({"فایل": rel, "لایه": label, "وضعیت": "فایل نیست",
                         "تعداد در منطقه": 0, "مساحت (مترمربع)": 0,
                         "طول (کیلومتر)": 0, "محله‌های دارای داده": 0})
        continue
    try:
        geoms, props, utm, enc = read_layer(path)
    except Exception as e:
        cov_rows.append({"فایل": rel, "لایه": label, "وضعیت": "خطای خواندن: %s" % e,
                         "تعداد در منطقه": 0, "مساحت (مترمربع)": 0,
                         "طول (کیلومتر)": 0, "محله‌های دارای داده": 0})
        continue
    n_dist = 0
    tot_area = 0.0
    tot_len = 0.0
    nb_set = set()
    for i, g in enumerate(geoms):
        kind = _kind(g)
        if kind is None:
            continue
        try:
            inside = clip_district(g)
        except Exception:
            inside = None
        if inside is None or inside.is_empty:
            continue
        a = area_m2(inside) if kind == "area" else 0.0
        L = length_m(inside) if kind == "line" else 0.0
        n_dist += 1
        tot_area += a
        tot_len += L
        rec = props[i] if i < len(props) else {}
        hits = []
        if kind == "point":
            # a point on a shared border still belongs to the nearest polygon
            near = sorted(NB, key=lambda n: n["geom"].distance(g))[:1]
            if near:
                hits.append((near[0], 1.0))
        else:
            for n in NB:
                try:
                    v = (n["geom"].intersection(inside).area if kind == "area"
                         else n["geom"].intersection(inside).length)
                except Exception:
                    v = 0.0
                if v > 0:
                    hits.append((n, v))
        if not hits:
            continue
        owner = max(hits, key=lambda h: h[1])[0]
        for col, mode in cspec:
            if mode == "count":
                data[owner["name"]][col] += 1
            elif mode == "area":
                for n, v in hits:
                    data[n["name"]][col] += area_m2(n["geom"].intersection(inside))
            else:
                for n, v in hits:
                    data[n["name"]][col] += length_m(n["geom"].intersection(inside))
        for n, _ in hits:
            nb_set.add(n["name"])
        geo_out.append({"type": "Feature",
                        "geometry": inside.__geo_interface__,
                        "properties": {"layer": label, "file": rel}})
    cov_rows.append({"فایل": rel, "لایه": label,
                     "وضعیت": "استفاده شد" if n_dist else "بدون عارضه در منطقه",
                     "تعداد در منطقه": n_dist,
                     "مساحت (مترمربع)": round(tot_area),
                     "طول (کیلومتر)": round(tot_len / 1000, 2),
                     "محله‌های دارای داده": len(nb_set)})
    print(f"{rel} | in district={n_dist} | area_ha={tot_area/1e4:.1f} "
          f"| len_km={tot_len/1000:.1f}")

# other shapefiles: coverage only
for dp, dn, fn in os.walk(REPO):
    if ".git" in dp:
        continue
    for f in sorted(fn):
        if not f.endswith(".shp"):
            continue
        rel = os.path.relpath(os.path.join(dp, f), REPO)
        if unicodedata.normalize("NFC", rel) in used_files:
            continue
        try:
            r = shapefile.Reader(os.path.join(REPO, rel), encoding="cp1256",
                                 encodingErrors="replace")
            utm = min(r.bbox[0], r.bbox[2]) > 1000
            n = 0
            area = 0.0
            L = 0.0
            for s in r.iterShapes():
                try:
                    g = shape(s.__geo_interface__)
                    if utm:
                        g = transform(T_UTM, g)
                except Exception:
                    continue
                if not g.intersects(district):
                    continue
                gg = clip_district(g)
                if gg is None:
                    continue
                if g.geom_type in ("Polygon", "MultiPolygon"):
                    a = area_m2(gg)
                    if a < 1:
                        continue
                    area += a
                elif g.geom_type in ("LineString", "MultiLineString"):
                    l = length_m(gg)
                    if l < 1:
                        continue
                    L += l
                n += 1
            note = "تکرار لایه پارک" if rel in DUPLICATES else (
                "عارضه دارد (در شاخص نیامد)" if n else "بدون عارضه در منطقه")
            cov_rows.append({"فایل": rel, "لایه": os.path.splitext(f)[0],
                             "وضعیت": note, "تعداد در منطقه": n,
                             "مساحت (مترمربع)": round(area),
                             "طول (کیلومتر)": round(L / 1000, 2),
                             "محله‌های دارای داده": ""})
        except Exception as e:
            cov_rows.append({"فایل": rel, "لایه": os.path.splitext(f)[0],
                             "وضعیت": "خطای خواندن: %s" % e,
                             "تعداد در منطقه": 0, "مساحت (مترمربع)": 0,
                             "طول (کیلومتر)": 0, "محله‌های دارای داده": ""})

# ---------------------------------------------------------------- population zones
POP_FIELDS = {
    "جمعیت نواحی سرشماری (نفر)": "POPULATION",
    "خانوار نواحی سرشماری": "NO_FAMILY",
    "جمعیت مرد (نواحی سرشماری)": "POP_MEN",
    "جمعیت زن (نواحی سرشماری)": "POP_WOMEN",
    "جمعیت باسواد (نواحی سرشماری)": "POP_LITRAC",
    "جمعیت شاغل (نواحی سرشماری)": "POP_WORKER",
    "جمعیت بیکار (نواحی سرشماری)": "POP_NOWORK",
    "واحد مسکونی (نواحی سرشماری)": "SUM_VAHED",
    "جمعیت زیر ۵ سال (نواحی سرشماری)": "POP_UNDER5",
    "جمعیت بالای ۶ سال (نواحی سرشماری)": "POP_OVER6",
}
pop_cols = list(POP_FIELDS)
for c in pop_cols:
    for n in NB:
        data[n["name"]][c] = 0.0
pop_zone_total = 0.0
pop_zone_inside = 0.0
pop_path = os.path.join(REPO, "Population/population.shp")
if os.path.exists(pop_path):
    geoms, props, utm, enc = read_layer(pop_path)
    for g, rec in zip(geoms, props):
        if _kind(g) != "area":
            continue
        try:
            inside = g.intersection(district)
        except Exception:
            continue
        if inside.is_empty:
            continue
        try:
            val = float(rec.get("POPULATION") or 0)
        except (TypeError, ValueError):
            val = 0.0
        pop_zone_total += val
        pop_zone_inside += val * (inside.area / g.area if g.area else 0.0)
        for n in NB:
            try:
                share = n["geom"].intersection(inside).area / g.area if g.area else 0.0
            except Exception:
                share = 0.0
            if share <= 0:
                continue
            for col, fld in POP_FIELDS.items():
                try:
                    v = float(rec.get(fld) or 0)
                except (TypeError, ValueError):
                    v = 0.0
                data[n["name"]][col] += v * share
    print("population zones inside district:", round(pop_zone_inside))

# ---------------------------------------------------------------- zoning
zone_cols = ["مساحت پهنه‌بندی (مترمربع)", "مساحت پهنه مسکونی (مترمربع)",
             "مساحت پهنه تجاری و خدمات (مترمربع)", "مساحت پهنه مختلط (مترمربع)",
             "مساحت سایر پهنه‌ها (مترمربع)", "تعداد پهنه (قطعه)"]
for c in zone_cols:
    for n in NB:
        data[n["name"]][c] = 0.0
zone_path = os.path.join(REPO, "Zoning/teh_zonning.shp")
zone_total = 0.0
if os.path.exists(zone_path):
    geoms, props, utm, enc = read_layer(zone_path)
    for g, rec in zip(geoms, props):
        if _kind(g) != "area":
            continue
        try:
            inside = g.intersection(district)
        except Exception:
            continue
        if inside.is_empty:
            continue
        a = area_m2(inside)
        if a < 10:
            continue
        zone_total += a
        grp = zone_group(rec.get("CODEIV_LAB") or rec.get("CODE"))
        gcol = {"مسکونی": "مساحت پهنه مسکونی (مترمربع)",
                "تجاری و خدمات": "مساحت پهنه تجاری و خدمات (مترمربع)",
                "مختلط": "مساحت پهنه مختلط (مترمربع)",
                "سایر": "مساحت سایر پهنه‌ها (مترمربع)"}[grp]
        owner = None
        best = 0.0
        for n in NB:
            try:
                ia = n["geom"].intersection(inside).area
            except Exception:
                ia = 0.0
            if ia <= 0:
                continue
            data[n["name"]]["مساحت پهنه‌بندی (مترمربع)"] += area_m2(
                n["geom"].intersection(inside))
            data[n["name"]][gcol] += area_m2(n["geom"].intersection(inside))
            if ia > best:
                best = ia
                owner = n
        if owner is not None:
            data[owner["name"]]["تعداد پهنه (قطعه)"] += 1
    print("zoning area inside district (ha):", round(zone_total / 1e4))

# lengths were accumulated in metres; the columns are in kilometres
for c in cols:
    if c.startswith("طول"):
        for n in NB:
            data[n["name"]][c] = data[n["name"]][c] / 1000.0

# ---------------------------------------------------------------- rates
for n in NB:
    d = data[n["name"]]
    p = d.get("جمعیت نواحی سرشماری (نفر)") or 0
    lit = d.get("جمعیت باسواد (نواحی سرشماری)") or 0
    over6 = d.get("جمعیت بالای ۶ سال (نواحی سرشماری)") or 0
    work = d.get("جمعیت شاغل (نواحی سرشماری)") or 0
    nowork = d.get("جمعیت بیکار (نواحی سرشماری)") or 0
    fam = d.get("خانوار نواحی سرشماری") or 0
    d["بعد خانوار نواحی سرشماری (نفر)"] = round(p / fam, 2) if fam else ""
    d["نرخ باسوادی نواحی سرشماری (درصد)"] = round(lit / over6 * 100, 1) if over6 else ""
    d["نرخ اشتغال نواحی سرشماری (درصد)"] = (
        round(work / (work + nowork) * 100, 1) if (work + nowork) else "")

# round numbers
extra_cols = pop_cols + ["بعد خانوار نواحی سرشماری (نفر)",
                         "نرخ باسوادی نواحی سرشماری (درصد)",
                         "نرخ اشتغال نواحی سرشماری (درصد)"] + zone_cols
all_cols = cols + extra_cols
for n in NB:
    for c in all_cols:
        v = data[n["name"]].get(c, 0)
        if isinstance(v, float):
            dec = 2 if c.startswith("طول") else (
                1 if "نرخ" in c or "بعد خانوار" in c else 0)
            data[n["name"]][c] = round(v, dec)

# district totals: sum counts/areas (population zones are area-split, so summing
# neighborhoods gives the share inside the district)
tot = {c: 0.0 for c in all_cols}
for n in NB:
    for c in all_cols:
        v = data[n["name"]].get(c)
        if isinstance(v, (int, float)):
            tot[c] += v
data["کل منطقه"] = {c: round(v, 2 if c.startswith("طول") else 1)
                    for c, v in tot.items()}
data["کل منطقه"]["بعد خانوار نواحی سرشماری (نفر)"] = (
    round(tot["جمعیت نواحی سرشماری (نفر)"] / tot["خانوار نواحی سرشماری"], 2)
    if tot["خانوار نواحی سرشماری"] else "")
data["کل منطقه"]["نرخ باسوادی نواحی سرشماری (درصد)"] = (
    round(tot["جمعیت باسواد (نواحی سرشماری)"] / tot["جمعیت بالای ۶ سال (نواحی سرشماری)"] * 100, 1)
    if tot["جمعیت بالای ۶ سال (نواحی سرشماری)"] else "")
data["کل منطقه"]["نرخ اشتغال نواحی سرشماری (درصد)"] = (
    round(tot["جمعیت شاغل (نواحی سرشماری)"] /
          (tot["جمعیت شاغل (نواحی سرشماری)"] + tot["جمعیت بیکار (نواحی سرشماری)"]) * 100, 1)
    if (tot["جمعیت شاغل (نواحی سرشماری)"] + tot["جمعیت بیکار (نواحی سرشماری)"]) else "")

with open(f"out/{SLUG}_gis_repo_neighborhood.csv", "w", newline="",
          encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["محله"] + all_cols)
    for name in [n["name"] for n in NB] + ["کل منطقه"]:
        w.writerow([name] + [data[name].get(c, "") for c in all_cols])

# a Persian directory name can reach os.walk in another unicode form, so the
# same shapefile may be listed twice; keep one row per file
_seen = {}
for r in cov_rows:
    key = unicodedata.normalize("NFC", r["فایل"])
    if key not in _seen or r["وضعیت"] == "استفاده شد":
        _seen[key] = r
cov_rows = list(_seen.values())

with open(f"out/{SLUG}_gis_repo_layers.csv", "w", newline="",
          encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(cov_rows[0].keys()))
    w.writeheader()
    w.writerows(cov_rows)

json.dump({"type": "FeatureCollection", "features": geo_out},
          open(f"out/{SLUG}_gis_repo_layers.geojson", "w"), ensure_ascii=False)

# ---------------------------------------------------------------- district tables
STATS = []


def add_stat(name, value, unit, year, source, note=""):
    if value in (None, "", "NA"):
        return
    STATS.append({"شاخص": name, "مقدار": value, "واحد": unit, "سال": year,
                  "منبع": source, "یادداشت": note})


def _num(v):
    try:
        if v is None or v == "":
            return None
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def norm_fa(s):
    return (str(s or "").replace("ي", "ی").replace("ك", "ک")
            .replace("\u200c", " ").replace("  ", " ").strip())


def find_region11_col(row):
    for i, v in enumerate(row):
        if re.fullmatch(r"منطقه\s*0?11", norm_fa(v)):
            return i
    return None


def read_grid(path):
    if path.endswith("x"):
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        for ws in wb.worksheets:
            yield ws.title, [list(r) for r in ws.iter_rows(values_only=True)]
    else:
        wb = xlrd.open_workbook(path)
        for sh in wb.sheets():
            yield sh.name, [sh.row_values(i) for i in range(sh.nrows)]


def labels_before(row, ci):
    parts = [re.sub(r"\s+", " ", norm_fa(x)) for x in row[:ci]
             if isinstance(x, str) and x.strip()]
    return " | ".join(parts)[:120]


# 1) parking 1404
p = os.path.join(REPO, "static/اطلاعات پاركينگ_هاي موجود در شهر تهران به تفكيك مناطق در سال 1404.xls")
try:
    for title, rows in read_grid(p):
        for ri, row in enumerate(rows[:6]):
            ci = find_region11_col(row)
            if ci is None:
                continue
            for r2 in rows[ri + 1:]:
                lab = labels_before(r2, ci)
                v = _num(r2[ci] if ci < len(r2) else None)
                if lab and v is not None:
                    unit = "مترمربع" if ("زیربنا" in lab or "متر" in lab) else "عدد"
                    add_stat("پارکینگ — " + lab, v, unit, "1404",
                             "اطلاعات پارکینگ‌های شهر تهران (مخزن GIS)")
            break
        break
except Exception as e:
    print("parking table:", e)

# 2) markets 1404 (rows by district)
p = os.path.join(REPO, "static/تعداد و مساحت ميادين و بازارهاي روز به تفکیک مناطق در سال 1404.xls")
try:
    for title, rows in read_grid(p):
        hi = next((i for i, r in enumerate(rows[:5]) if any(norm_fa(x) == "منطقه" for x in r)), None)
        if hi is None:
            continue
        head = rows[hi]
        for r in rows[hi + 1:]:
            if norm_fa(r[0]) != "منطقه 11":
                continue
            for j, v in enumerate(r[1:], 1):
                n = _num(v)
                if n is not None:
                    add_stat("میادین و بازارها — " + norm_fa(head[j]), n,
                             "مترمربع" if "مساحت" in norm_fa(head[j]) else "عدد",
                             "1404", "تعداد و مساحت میادین و بازارهای روز (مخزن GIS)")
        break
except Exception as e:
    print("markets table:", e)

# 3) sports complexes 1404 (numeric district rows)
p = os.path.join(REPO, "static/مجموعه_های ورزشی و مساحت متعلق به سازمان ورزش شهرداری تهران برحسب منطقه در سال 1404.xls")
try:
    for title, rows in read_grid(p):
        hi = next((i for i, r in enumerate(rows[:5])
                   if any("تعداد" in norm_fa(x) for x in r)), None)
        if hi is None:
            continue
        head = rows[hi]
        for r in rows[hi + 1:]:
            if _num(r[0]) != 11:
                continue
            for j, v in enumerate(r[1:], 1):
                n = _num(v)
                if n is not None:
                    h = re.sub(r"\s+", " ", norm_fa(head[j]))
                    add_stat("مجموعه ورزشی — " + h, n,
                             "مترمربع" if "متر" in h else "عدد", "1404",
                             "مجموعه‌های ورزشی سازمان ورزش (مخزن GIS)")
        break
except Exception as e:
    print("sports table:", e)

# 4) waste 1404
p = os.path.join(REPO, "static/میزان ضایعات شهری مناطق به تفکیک در سال 1404.xls")
try:
    for title, rows in read_grid(p):
        hi = next((i for i, r in enumerate(rows[:4])
                   if any(norm_fa(x) == "مبدا" for x in r)), None)
        if hi is None:
            continue
        head = rows[hi]
        for r in rows[hi + 1:]:
            if norm_fa(r[0]) != "منطقه 11":
                continue
            v = _num(r[-1])
            add_stat("ضایعات شهری — جمع سال", v, "کیلوگرم", "1404",
                     "میزان ضایعات شهری مناطق (مخزن GIS)")
        break
except Exception as e:
    print("waste table:", e)

# 5,6,7) three 1404 tables with a "منطقه 11" column
for fn, src, label in [
    ("static/بهبود و ارتقای ایمنی شبکه معابر و کاهش حوادث و سوانح ترافیکی شهر تهران در سال 1404.xls",
     "بهبود ایمنی معابر (مخزن GIS)", "ایمنی معابر"),
    ("static/بهينه نمودن تسهيلات دسترسي عابران و افراد معلول در سال 1404.xls",
     "تسهیلات عابران و افراد معلول (مخزن GIS)", "دسترسی معلولان"),
    ("static/شاخص هاي اداره كل حمل و نقل عمومي شهر تهران در سال 1404.xls",
     "شاخص‌های اداره کل حمل و نقل عمومی (مخزن GIS)", "حمل و نقل عمومی"),
]:
    try:
        for title, rows in read_grid(os.path.join(REPO, fn)):
            for ri, row in enumerate(rows[:6]):
                ci = find_region11_col(row)
                if ci is None:
                    continue
                for r2 in rows[ri + 1:]:
                    lab = labels_before(r2, ci)
                    v = _num(r2[ci] if ci < len(r2) else None)
                    if lab and v is not None:
                        add_stat("%s — %s" % (label, lab), v, "", "1404", src)
                break
            break
    except Exception as e:
        print(fn, e)

# 8) trip generation 1404
p = os.path.join(REPO, "static/شاخص_هاي سازمان حمل و نقل و ترافيك در توليد و جذب سفر به تفكيك مناطق در سال1404.xlsx")
try:
    for title, rows in read_grid(p):
        for ri, row in enumerate(rows[:6]):
            ci = find_region11_col(row)
            if ci is None:
                continue
            for r2 in rows[ri + 1:]:
                lab = labels_before(r2, ci)
                v = _num(r2[ci] if ci < len(r2) else None)
                if lab and v is not None:
                    add_stat("حمل و نقل و ترافیک — " + lab, round(v, 2), "", "1404",
                             "تولید و جذب سفر (مخزن GIS)")
            break
        break
except Exception as e:
    print("trip table:", e)

# 9) population estimate 1403
p = os.path.join(REPO, "static/برآورد جمعیت شهر تهران در سال 1403 (1).xlsx")
try:
    for title, rows in read_grid(p):
        hi = next((i for i, r in enumerate(rows[:5])
                   if any(norm_fa(x) == "منطقه" for x in r)
                   and any("1403" in str(x) for x in r)), None)
        if hi is None:
            continue
        head = rows[hi]
        for r in rows[hi + 1:]:
            if _num(r[0]) != 11:
                continue
            for j, v in enumerate(r[1:], 1):
                n = _num(v)
                if n is not None:
                    h = re.sub(r"\s+", " ", norm_fa(head[j]))
                    unit = "نفر" if re.fullmatch(r"13\d\d", h) else (
                        "نفر در هکتار" if "تراکم" in h else (
                            "هکتار" if "هکتار" in h else ""))
                    add_stat("برآورد جمعیت — " + h, n, unit, "1403",
                             "برآورد جمعیت شهر تهران ۱۴۰۳ (مخزن GIS)")
        break
except Exception as e:
    print("population estimate:", e)

# 10) census 1395 detail (tehran-population (3).xls)
p = os.path.join(REPO, "static/tehran-population (3).xls")
try:
    for title, rows in read_grid(p):
        hi = next((i for i, r in enumerate(rows[:3])
                   if any("سال" in norm_fa(x) for x in r)), None)
        if hi is None:
            continue
        head = rows[hi]
        for r in rows[hi + 1:]:
            if norm_fa(r[1]) != "منطقه 11" or _num(r[0]) != 1395:
                continue
            for j, v in enumerate(r[2:], 2):
                n = _num(v)
                if n is not None:
                    h = norm_fa(head[j])
                    add_stat("سرشماری ۱۳۹۵ — " + h, n,
                             "هکتار" if "مساحت" in h else "نفر", "1395",
                             "مرکز آمار ایران، جدول جمعیت مناطق (مخزن GIS)")
        break
except Exception as e:
    print("census table:", e)

# 11) house price series (CBI, csv)
hp_rows = []
p = os.path.join(REPO, "static/cbi_houseprice_tehran (4).csv")
if os.path.exists(p):
    for r in csv.DictReader(open(p, encoding="utf-8-sig")):
        try:
            if int(r["region"]) == 11:
                hp_rows.append({"سال": int(r["y"]), "ماه": int(r["m"]),
                                "قیمت هر مترمربع (تومان)": int(float(r["priceM2"])),
                                "تعداد معامله": int(float(r["count"]))})
        except (KeyError, TypeError, ValueError):
            continue
    hp_rows.sort(key=lambda x: (x["سال"], x["ماه"]))
    if hp_rows:
        with open(f"out/{SLUG}_houseprice.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(hp_rows[0].keys()))
            w.writeheader()
            w.writerows(hp_rows)
        last = hp_rows[-1]
        add_stat("قیمت هر مترمربع مسکن (آخرین ماه)", last["قیمت هر مترمربع (تومان)"],
                 "تومان", "%d/%02d" % (last["سال"], last["ماه"]),
                 "بانک مرکزی، قیمت مسکن تهران (مخزن GIS)",
                 "سری منبع %d ماهه است؛ واحد در میانه سری ناهمگون است، "
                 "پس تغییر سالانه محاسبه نشد." % len(hp_rows))
with open(f"out/{SLUG}_gis_repo_region_stats.csv", "w", newline="",
          encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=["شاخص", "مقدار", "واحد", "سال", "منبع", "یادداشت"])
    w.writeheader()
    w.writerows(STATS)

n_used = sum(1 for r in cov_rows if r["وضعیت"] == "استفاده شد")
n_zero = sum(1 for r in cov_rows if r["وضعیت"] == "بدون عارضه در منطقه")
meta = {
    "source": "https://github.com/aminkalan/GIS",
    "shapefiles": sum(1 for r in cov_rows if r["فایل"].endswith(".shp")),
    "duplicate_rows_removed": True,
    "layers_used": n_used,
    "layers_with_feature": sum(1 for r in cov_rows
                               if int(float(r["تعداد در منطقه"] or 0)) > 0),
    "layers_without_feature_in_district": n_zero,
    "features_extracted": len(geo_out),
    "census_zone_population_inside": round(pop_zone_inside),
    "census_zone_population_sum": round(pop_zone_total),
    "zoning_area_ha": round(zone_total / 1e4, 1),
    "neighborhood_columns": len(all_cols),
    "region_stats_rows": len(STATS),
    "note": "همه ۷۹ فایل shapefile مخزن بررسی شد. فقط لایه‌هایی که در منطقه ۱۱ عارضه دارند استخراج شدند؛ "
            "بقیه در جدول پوشش با صفر آمده‌اند. جمعیت نواحی سرشماری با نسبت مساحت هم‌پوشانی به محله‌ها نسبت داده شد. "
            "مساحت و طول با تصویر محلی متریک محاسبه شده است.",
}
json.dump(meta, open("out/gis_repo_meta.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(meta, ensure_ascii=False, indent=1))
print("columns:", len(all_cols))
print(json.dumps(data["کل منطقه"], ensure_ascii=False, indent=1))
