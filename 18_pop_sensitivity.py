"""Why the municipality and census-tract populations disagree (Monirieh test).

The indicator table uses the municipality figure as its official basis.  The
census-tract layer of the GIS repository gives a second, independent figure.
This script measures three things for every neighborhood and in detail for
Monirieh, the largest gap:

1. how much of the neighborhood area the census zones cover;
2. how much of each zone's population falls inside the neighborhood, inside
   the district, and outside both;
3. what the population becomes under a second allocation rule: the whole zone
   counted where its centre point falls.

Output: out/<slug>_monirieh_zones.csv     every census zone that touches Monirieh
        out/pop_sensitivity_meta.json     per-neighborhood coverage and gap
"""
import csv
import json
import math
import os
from collections import defaultdict

import shapefile
from pyproj import Transformer
from shapely import wkt as shapely_wkt
from shapely.geometry import Point, shape
from shapely.ops import transform, unary_union

CFG = json.load(open("data/config.json"))
SLUG = CFG["slug"]
REPO = "data/gis_repo"
district = shapely_wkt.loads(open("data/boundary.wkt").read())
MINX, MINY, MAXX, MAXY = district.bounds
LAT0 = (MINY + MAXY) / 2
LON0 = (MINX + MAXX) / 2
KY = 110540.0
KX = 111320.0 * math.cos(math.radians(LAT0))
T_UTM = Transformer.from_crs(32639, 4326, always_xy=True).transform


def to_m(lon, lat):
    return ((lon - LON0) * KX, (lat - LAT0) * KY)


def proj(g):
    return transform(lambda x, y, z=None: to_m(x, y), g)


def read_layer(path):
    """Read a shapefile as WGS84 geometries plus records (same rule as 17)."""
    cpg = path[:-4] + ".cpg"
    encodings = ["utf-8", "cp1256"]
    if os.path.exists(cpg):
        tag = open(cpg, errors="ignore").read().lower()
        if "1256" in tag:
            encodings = ["cp1256", "utf-8"]
    best = None
    for enc in encodings:
        try:
            r = shapefile.Reader(path, encoding=enc, encodingErrors="replace")
            shapes, props = [], []
            for sr in r.iterShapeRecords():
                props.append(sr.record.as_dict())
                shapes.append(sr.shape)
            best = (r.bbox, shapes, props)
        except Exception:
            continue
    if best is None:
        raise RuntimeError("cannot read " + path)
    bbox, shapes, props = best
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
    return geoms, props


def num(v):
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


# neighborhoods as the indicator table uses them
NB = []
for f in json.load(open(f"out/{SLUG}_neighborhood_indicators.geojson"))["features"]:
    g = shape(f["geometry"])
    if g.is_empty or g.area <= 0:
        continue
    NB.append({"name": f["properties"]["محله"], "geom": g})
NB.sort(key=lambda n: n["name"])

MUNI = {}
for r in csv.DictReader(open(f"out/{SLUG}_neighborhood_population.csv", encoding="utf-8-sig")):
    if (r["جمعیت (نفر)"] or "").strip():
        MUNI[r["محله"]] = int(r["جمعیت (نفر)"])

INDL = {r["محله"]: r for r in csv.DictReader(
    open(f"out/{SLUG}_neighborhood_indicators.csv", encoding="utf-8-sig"))}
AREA_KM2 = {r["محله"]: float(r["مساحت (کیلومترمربع)"]) for r in INDL.values()}
CENSUS = {r["محله"]: float(r["جمعیت نواحی سرشماری (نفر)"] or 0) for r in INDL.values()}

# ---------------------------------------------------------------- census zones
geoms, props = read_layer(os.path.join(REPO, "Population/population.shp"))
zones = []
for g, rec in zip(geoms, props):
    if g is None or g.is_empty or g.geom_type not in ("Polygon", "MultiPolygon"):
        continue
    inside = g.intersection(district)
    if inside.is_empty:
        continue
    zones.append({"g": g, "inside": inside, "pop": num(rec.get("POPULATION")),
                  "units": num(rec.get("SUM_VAHED")),
                  "hh": num(rec.get("NO_FAMILY")),
                  "inside_m2": proj(inside).area})

print("census zones touching district:", len(zones))

# ---------------------------------------------------------------- Monirieh detail
MON = "منیریه"
mon = next(n for n in NB if n["name"] == MON)
mon_m = proj(mon["geom"])
mon_area = mon_m.area
rows = []
cover = 0.0
cover_parts = []
area_split = 0.0
centroid_split = 0.0
for i, z in enumerate(zones):
    inter = z["g"].intersection(mon["geom"])
    if inter.is_empty:
        continue
    a_nb = proj(inter).area
    if a_nb <= 0:
        continue
    a_zone = proj(z["g"]).area
    a_dist = z["inside_m2"]
    share = a_nb / a_zone if a_zone else 0.0
    pop_nb = z["pop"] * share
    cen = z["g"].centroid
    in_cen = mon["geom"].contains(cen)
    area_split += pop_nb
    if in_cen:
        centroid_split += z["pop"]
    cover_parts.append(proj(inter))
    rows.append({
        "شناسه ناحیه": i,
        "جمعیت ناحیه": round(z["pop"]),
        "خانوار ناحیه": round(z["hh"]),
        "واحد مسکونی ناحیه": round(z["units"]),
        "مساحت ناحیه (مترمربع)": round(a_zone),
        "مساحت داخل منطقه (مترمربع)": round(a_dist),
        "مساحت داخل محله (مترمربع)": round(a_nb),
        "سهم مساحت داخل محله (درصد)": round(share * 100, 1),
        "سهم مساحت داخل منطقه (درصد)": round(a_dist / a_zone * 100, 1) if a_zone else 0,
        "جمعیت نسبت‌داده‌شده (نفر)": round(pop_nb),
        "مرکز ناحیه داخل محله": "بله" if in_cen else "خیر",
    })
rows.sort(key=lambda r: -r["جمعیت نسبت‌داده‌شده (نفر)"])
covered_m2 = unary_union(cover_parts).area if cover_parts else 0.0
coverage = covered_m2 / mon_area * 100 if mon_area else 0.0

with open(f"out/{SLUG}_monirieh_zones.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)

# ---------------------------------------------------------------- every neighborhood
diag = []
for n in NB:
    m2 = proj(n["geom"]).area
    parts, area_alt, cen_alt, pop_sum = [], 0.0, 0.0, 0.0
    for z in zones:
        inter = z["g"].intersection(n["geom"])
        if inter.is_empty:
            continue
        a_nb = proj(inter).area
        if a_nb <= 0:
            continue
        a_zone = proj(z["g"]).area
        parts.append(proj(inter))
        area_alt += z["pop"] * (a_nb / a_zone if a_zone else 0.0)
        pop_sum += z["pop"]
        if n["geom"].contains(z["g"].centroid):
            cen_alt += z["pop"]
    cov = (unary_union(parts).area / m2 * 100) if (parts and m2) else 0.0
    muni = MUNI.get(n["name"])
    diag.append({
        "محله": n["name"],
        "مساحت (کیلومترمربع)": round(m2 / 1e6, 3),
        "پوشش نواحی سرشماری (درصد)": round(cov, 1),
        "جمعیت شهرداری": muni if muni else "",
        "جمعیت سرشماری (نسبت مساحت)": round(area_alt),
        "جمعیت سرشماری (مرکز ناحیه)": round(cen_alt),
        "اختلاف شهرداری و سرشماری (درصد)":
            round((muni - area_alt) / area_alt * 100, 1)
            if (muni and area_alt) else "",
        "نفر بر واحد مسکونی (سرشماری)": "",
    })
    units = float(INDL[n["name"]].get("واحد مسکونی (نواحی سرشماری)") or 0)
    if muni and units:
        diag[-1]["نفر بر واحد مسکونی (سرشماری)"] = round(muni / units, 2)

with open(f"out/{SLUG}_pop_diag.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(diag[0].keys()))
    w.writeheader()
    w.writerows(sorted(diag, key=lambda r: -(r["نفر بر واحد مسکونی (سرشماری)"] or 0)))

mon_units = float(INDL[MON].get("واحد مسکونی (نواحی سرشماری)") or 0)
dist_units = float(INDL["کل منطقه"].get("واحد مسکونی (نواحی سرشماری)") or 0)
dist_pop = float(INDL["کل منطقه"].get("جمعیت (نفر)") or 0)
meta = {
    "unit": MON,
    "monirieh": {
        "area_km2": round(mon_area / 1e6, 3),
        "municipality_pop": MUNI.get(MON),
        "census_pop_area_split": round(area_split),
        "census_pop_centroid": round(centroid_split),
        "zone_coverage_pct": round(coverage, 1),
        "zones_touching": len(rows),
        "housing_units": round(mon_units),
        "persons_per_unit": round(MUNI[MON] / mon_units, 2) if mon_units else None,
        "census_persons_per_unit": round(CENSUS[MON] / mon_units, 2) if mon_units else None,
        "district_persons_per_unit": round(dist_pop / dist_units, 2) if dist_units else None,
        "district_census_persons_per_unit":
            round(CENSUS["کل منطقه"] / dist_units, 2) if dist_units else None,
        "district_census_shortfall_pct":
            round((dist_pop - CENSUS["کل منطقه"]) / dist_pop * 100, 1) if dist_pop else None,
    },
    "note": "پوشش یعنی چه درصد از مساحت محله زیر نواحی سرشماری است. «مرکز ناحیه» "
            "روش دومی است که کل جمعیت یک ناحیه را به محله‌ای می‌دهد که مرکز آن در آن است.",
}
json.dump(meta, open("out/pop_sensitivity_meta.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(meta, ensure_ascii=False, indent=1))
print("coverage by zone in Monirieh:", round(coverage, 1), "%")
for d in sorted(diag, key=lambda r: -(r["نفر بر واحد مسکونی (سرشماری)"] or 0)):
    print(d["محله"], d["پوشش نواحی سرشماری (درصد)"], d["نفر بر واحد مسکونی (سرشماری)"],
          d["اختلاف شهرداری و سرشماری (درصد)"], d["جمعیت شهرداری"],
          d["جمعیت سرشماری (نسبت مساحت)"], sep=" | ")
