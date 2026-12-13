"""Population per neighborhood (municipality estimate, near the 1395 census).

Source: data.tehran.ir (Tehran municipality, center for statistics and city
monitoring), table "جمعیت محله‌های شهر تهران", collected by d-learn.ir.
The file gives one row per municipality neighborhood, so names are matched to
the OSM level-11 polygons with a small alias table.

Output: out/<slug>_neighborhood_population.csv
        out/population_meta.json
The downloaded workbook is cached in data/pop/ (not committed).
"""
import csv
import json
import os
import urllib.request

from openpyxl import load_workbook
from shapely import wkt

CFG = json.load(open("data/config.json"))
SLUG = CFG["slug"]
CACHE = "data/pop"
URL = "https://d-learn.ir/wp-content/uploads/2024/01/tehran-mahalat-population.xlsx"
FILE = f"{CACHE}/tehran-mahalat-population.xlsx"
DISTRICT = 11
# census 1395 (amar.org.ir), municipal district 11
CENSUS_TOTAL = 307940

os.makedirs(CACHE, exist_ok=True)
if not os.path.exists(FILE):
    print("downloading", URL)
    urllib.request.urlretrieve(URL, FILE)


def norm(s):
    s = str(s).replace("ي", "ی").replace("ك", "ک").replace("\u200c", " ")
    return " ".join(s.split()).strip()


# municipality row name -> OSM level-11 name
ALIAS = {
    "فروزش -امیربهادر": "فروزش - امیر بهادر",
    "قلمستان": "قلمستان - براداران جوادیان",
    "حشمت الدوله-جمالزاده": "جمالزاده",
    "انبارنفت": "انبار نفت",
    "انقلاب -فلسطین": "فلسطین - انقلاب",
}
# source rows that have no separate polygon in OSM
NO_POLY = {"سلامت"}

# OSM neighborhoods of the district
NB = []
for f in json.load(open("data/areas_district.geojson"))["features"]:
    p = f["properties"]
    if str(p.get("level")) == "11":
        NB.append(p.get("name", ""))
NBSET = {norm(n): n for n in NB}

rows = list(load_workbook(FILE, data_only=True).worksheets[0].iter_rows(values_only=True))
pop, used = {}, {}
extra = []
for r in rows[1:]:
    if r is None or len(r) < 4:
        continue
    try:
        dist = int(str(r[2]).strip())
    except ValueError:
        continue
    if dist != DISTRICT:
        continue
    name = norm(r[1])
    value = int(r[3])
    if name in NO_POLY:
        extra.append((name, value))
        continue
    target = NBSET.get(name)
    if target is None:
        target = NBSET.get(norm(ALIAS.get(name, "")))
    if target is None:
        print("unmatched source row:", name, value)
        continue
    pop[target] = value
    used[target] = name

print("matched:", len(pop), "of", len(NB), "neighborhoods; total", sum(pop.values()))

with open(f"out/{SLUG}_neighborhood_population.csv", "w", newline="",
          encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["محله", "جمعیت (نفر)", "ردیف منبع"])
    for n in NB:
        w.writerow([n, pop.get(n, ""), used.get(n, "")])

meta = {
    "source": "داده‌نما، مرکز آمار و رصد شهری، سازمان فناوری اطلاعات و ارتباطات شهرداری تهران (data.tehran.ir)",
    "url": URL,
    "table": "جمعیت محله‌های شهر تهران",
    "year": "نزدیک سرشماری ۱۳۹۵ (سال در جدول منبع مشخص نشده)",
    "neighborhoods_in_source": len(pop) + len(extra),
    "neighborhoods_matched": len(pop),
    "population_matched": sum(pop.values()),
    "census_total": CENSUS_TOTAL,
    "unmatched": [n for n in NB if n not in pop],
    "source_rows_without_polygon": [{"name": n, "population": v} for n, v in extra],
    "note": "جمعیت کل منطقه در جدول منبع ۳۰۷٬۴۶۹ نفر است و با سرشماری ۱۳۹۵ (۳۰۷٬۹۴۰ نفر) هم‌خوان است. "
            "دو محله OSM (آذربایجان و خرمشهر) در جدول منبع ردیف جدا ندارند و جمعیت آن‌ها خالی است. "
            "ردیف «سلامت» در منبع، چندضلعی جدا در OSM ندارد.",
}
json.dump(meta, open("out/population_meta.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(meta, ensure_ascii=False, indent=1))
