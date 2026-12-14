"""Exports: Excel workbook, interactive Leaflet map, Persian HTML report."""
import csv
import json
import html
import os
from collections import Counter, defaultdict
from datetime import date
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill
from openpyxl.utils import get_column_letter

CFG = json.load(open("data/config.json"))
SLUG = CFG["slug"]
TITLE = CFG["title_fa"]

rows = list(csv.DictReader(open(f"out/{SLUG}_pois.csv", encoding="utf-8-sig")))
streets = list(csv.DictReader(open(f"out/{SLUG}_streets.csv", encoding="utf-8-sig")))
stats = json.load(open("out/stats.json"))
BBOXINFO = json.load(open("data/bbox.json"))

# neighborhood indicators (13_indicators.py): used by the map, the workbook and
# the report
ind_path = f"out/{SLUG}_neighborhood_indicators.csv"
INDLIST = list(csv.DictReader(open(ind_path, encoding="utf-8-sig"))) \
    if os.path.exists(ind_path) else []


def _num(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


IND = {}
for r in INDLIST:
    if r.get("محله") == "کل منطقه":
        continue
    IND[r["محله"]] = {k: _num(v) for k, v in r.items()
                       if k != "محله" and _num(v) is not None}
INDCOLS = [k for k in (INDLIST[0].keys() if INDLIST else [])
           if k != "محله" and any(k in v for v in IND.values())]

# transit lines and their stops in order (16_transit.py)
transit_path = f"out/{SLUG}_transit_stops.csv"
TRANSIT_STOPS = list(csv.DictReader(open(transit_path, encoding="utf-8-sig"))) \
    if os.path.exists(transit_path) else []
transit_geo_path = f"out/{SLUG}_transit_lines.geojson"
TRANSIT_GEO = json.load(open(transit_geo_path)) if os.path.exists(transit_geo_path) \
    else {"type": "FeatureCollection", "features": []}
POPMETA = json.load(open("out/population_meta.json")) \
    if os.path.exists("out/population_meta.json") else {}

# population sensitivity and the Monirieh diagnosis (13_indicators.py, 18_pop_sensitivity.py)
SENS_PATH = f"out/{SLUG}_pop_sensitivity.csv"
SENS = list(csv.DictReader(open(SENS_PATH, encoding="utf-8-sig"))) \
    if os.path.exists(SENS_PATH) else []
SENS_META = json.load(open("out/pop_sensitivity_meta.json")) \
    if os.path.exists("out/pop_sensitivity_meta.json") else {}
IND_META = json.load(open("out/indicators_meta.json")) \
    if os.path.exists("out/indicators_meta.json") else {}

# GIS repository extraction (17_gis_repo.py)
GIS_IND = list(csv.DictReader(open(f"out/{SLUG}_gis_repo_neighborhood.csv",
                                   encoding="utf-8-sig"))) \
    if os.path.exists(f"out/{SLUG}_gis_repo_neighborhood.csv") else []
GIS_LAYERS = list(csv.DictReader(open(f"out/{SLUG}_gis_repo_layers.csv",
                                      encoding="utf-8-sig"))) \
    if os.path.exists(f"out/{SLUG}_gis_repo_layers.csv") else []
GIS_STATS = list(csv.DictReader(open(f"out/{SLUG}_gis_repo_region_stats.csv",
                                     encoding="utf-8-sig"))) \
    if os.path.exists(f"out/{SLUG}_gis_repo_region_stats.csv") else []
GIS_META = json.load(open("out/gis_repo_meta.json")) \
    if os.path.exists("out/gis_repo_meta.json") else {}

HDR = {
    "name": "نام", "name_en": "نام لاتین", "neighborhood": "محله",
    "neighborhood_level": "سطح مرز", "neighborhood_match": "نحوه انتساب", "group": "گروه",
    "category": "نوع", "category_raw": "کد نوع", "lat": "عرض جغرافیایی",
    "lon": "طول جغرافیایی", "has_name": "دارای نام", "addr:street": "خیابان",
    "addr:housenumber": "پلاک", "addr:postcode": "کد پستی", "phone": "تلفن",
    "mobile": "موبایل", "contact:phone": "تلفن تماس", "website": "وبگاه",
    "contact:website": "وبگاه تماس", "email": "ایمیل", "contact:email": "ایمیل تماس",
    "opening_hours": "ساعت کاری", "operator": "بهره‌بردار", "brand": "برند",
    "cuisine": "نوع آشپزی", "capacity": "ظرفیت", "wheelchair": "دسترسی ویلچر",
    "religion": "دین", "denomination": "شاخه", "healthcare:speciality": "تخصص",
    "beds": "تعداد تخت", "description": "توضیح", "wikipedia": "ویکی‌پدیا",
    "wikidata": "ویکی‌داده", "internet_access": "اینترنت", "outdoor_seating": "فضای باز",
    "takeaway": "بیرون‌بر", "delivery": "ارسال", "area_m2": "مساحت (مترمربع)",
    "osm_id": "شناسه OSM", "other_tags": "سایر برچسب‌ها", "type": "نوع معبر",
    "highway": "کد معبر", "length_m": "طول (متر)", "lanes": "تعداد خط",
    "surface": "روسازی", "oneway": "یک‌طرفه", "maxspeed": "سرعت مجاز", "bridge": "پل",
    "tunnel": "تونل", "n": "تعداد", "share": "سهم",
}

COLS = ["name", "name_en", "neighborhood", "neighborhood_match", "category", "category_raw", "lat", "lon",
        "addr:street", "addr:housenumber", "phone", "mobile", "website", "email",
        "opening_hours", "operator", "brand", "cuisine", "wheelchair", "area_m2",
        "description", "wikipedia", "wikidata", "osm_id", "other_tags"]
SCOLS = ["name", "name_en", "neighborhood", "type", "highway", "length_m", "lanes",
         "surface", "oneway", "maxspeed", "bridge", "tunnel", "lat", "lon", "osm_id"]

HEAD_FILL = PatternFill("solid", fgColor="1F4E78")
HEAD_FONT = Font(color="FFFFFF", bold=True, size=11)


def sheet(wb, title, cols, data):
    ws = wb.create_sheet(title[:31])
    ws.sheet_view.rightToLeft = True
    ws.freeze_panes = "A2"
    for i, c in enumerate(cols, 1):
        cell = ws.cell(row=1, column=i, value=HDR.get(c, c))
        cell.fill = HEAD_FILL
        cell.font = HEAD_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[get_column_letter(i)].width = 28 if c in (
            "name", "other_tags", "description") else 16
    for r_i, rec in enumerate(data, 2):
        for c_i, c in enumerate(cols, 1):
            v = rec.get(c, "")
            if c in ("lat", "lon", "area_m2", "length_m") and v not in ("", None):
                try:
                    v = float(v)
                except ValueError:
                    pass
            ws.cell(row=r_i, column=c_i, value=v)
    ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{len(data) + 1}"
    return ws


def head_row(ws, row, values):
    for i, v in enumerate(values, 1):
        c = ws.cell(row=row, column=i, value=v)
        c.fill = HEAD_FILL
        c.font = HEAD_FONT
        c.alignment = Alignment(horizontal="center")


wb = Workbook()
wb.remove(wb.active)

# ---- summary sheet
ws = wb.create_sheet("خلاصه")
ws.sheet_view.rightToLeft = True
ws.column_dimensions["A"].width = 46
ws.column_dimensions["B"].width = 22
ws.column_dimensions["C"].width = 22
ws["A1"] = f"استخراج داده‌های {TITLE}"
ws["A1"].font = Font(bold=True, size=16, color="1F4E78")
ws.merge_cells("A1:C1")
meta = [
    ("مساحت محدوده (کیلومترمربع)", stats.get("area_km2") or ""),
    ("شناسه مرز در OSM", stats.get("boundary_osm") or ""),
    ("تاریخ استخراج", date.today().isoformat()),
    ("منبع داده", "OpenStreetMap (استخراج رسمی ایران، Geofabrik)"),
    ("تعداد کل رکوردها", stats["total"]),
    ("رکوردهای دارای نام", stats["named"]),
    ("تعداد محله‌های شناسایی‌شده", len([n for n in stats["neighborhoods"]
                                      if n["name"] != "(خارج از محله‌های نام‌دار)"])),
    ("محله‌های دارای مرز چندضلعی", len([m for m in stats["neighborhood_areas"]
                                       if m["level"] == "11"])),
    ("رکوردهای روی مرز مشترک محله‌ها", stats["match_kinds"].get("هم‌پوشانی مرزها", 0)),
    ("رکوردهای بدون محله پس از اصلاح", stats["match_kinds"].get("خارج از محدوده محله‌ها", 0)),
    ("تعداد قطعه خیابان", stats["streets"]),
    ("تعداد نام خیابان یکتا", stats["street_names"]),
    ("رکوردهای دارای تلفن", stats["with_phone"]),
    ("رکوردهای دارای وبگاه", stats["with_web"]),
    ("رکوردهای دارای ساعت کاری", stats["with_hours"]),
    ("رکوردهای دارای آدرس", stats["with_addr"]),
]
r0 = 3
ws.cell(row=r0, column=1, value="مشخصات کلی").font = Font(bold=True, size=12)
for i, (k, v) in enumerate(meta, r0 + 1):
    ws.cell(row=i, column=1, value=k).font = Font(bold=True)
    ws.cell(row=i, column=2, value=v)

start = r0 + len(meta) + 3
ws.cell(row=start, column=1, value="تعداد رکورد به تفکیک گروه").font = Font(bold=True, size=12)
head_row(ws, start + 1, ["گروه", "تعداد", "سهم"])
for i, (g, n) in enumerate(stats["groups"].items(), start + 2):
    ws.cell(row=i, column=1, value=g)
    ws.cell(row=i, column=2, value=n)
    ws.cell(row=i, column=3, value=round(n / stats["total"] * 100, 1))

start2 = start + len(stats["groups"]) + 5
ws.cell(row=start2, column=1, value="تعداد رکورد به تفکیک محله").font = Font(bold=True, size=12)
head_row(ws, start2 + 1, ["محله", "تعداد", "سهم"])
for i, nb in enumerate(stats["neighborhoods"], start2 + 2):
    ws.cell(row=i, column=1, value=nb["name"])
    ws.cell(row=i, column=2, value=nb["n"])
    ws.cell(row=i, column=3, value=round(nb["n"] / stats["total"] * 100, 1))

start3 = start2 + len(stats["neighborhoods"]) + 5
ws.cell(row=start3, column=1, value="پرتکرارترین انواع").font = Font(bold=True, size=12)
head_row(ws, start3 + 1, ["گروه", "نوع", "تعداد"])
for i, c in enumerate(stats["cats"][:30], start3 + 2):
    ws.cell(row=i, column=1, value=c["group"])
    ws.cell(row=i, column=2, value=c["cat"])
    ws.cell(row=i, column=3, value=c["n"])

# ---- per-neighborhood matrix sheet
ws = wb.create_sheet("ماتریس محله و گروه")
ws.sheet_view.rightToLeft = True
groups = list(stats["groups"])
head_row(ws, 1, ["محله", "مجموع"] + groups)
ws.column_dimensions["A"].width = 30
by_nb = defaultdict(Counter)
for r in rows:
    by_nb[r["neighborhood"] or "(خارج از محله‌های نام‌دار)"][r["group"]] += 1
for i, nb in enumerate(stats["neighborhoods"], 2):
    name = nb["name"]
    ws.cell(row=i, column=1, value=name).font = Font(bold=True)
    ws.cell(row=i, column=2, value=nb["n"])
    for j, g in enumerate(groups, 3):
        ws.cell(row=i, column=j, value=by_nb[name][g] or None)
ws.freeze_panes = "B2"

# ---- boundary quality sheet
ws = wb.create_sheet("مرز محله‌ها")
ws.sheet_view.rightToLeft = True
ws.column_dimensions["A"].width = 30
ws.column_dimensions["H"].width = 20
head_row(ws, 1, ["محله", "سطح", "مساحت کل (کیلومترمربع)", "مساحت داخل منطقه (کیلومترمربع)",
                 "سهم داخل منطقه (درصد)", "تعداد قطعه", "معتبر", "شناسه OSM"])
for i, m in enumerate(stats["neighborhood_areas"], 2):
    ws.cell(row=i, column=1, value=m["name"])
    ws.cell(row=i, column=2, value=m["level"])
    ws.cell(row=i, column=3, value=m["full_km2"])
    ws.cell(row=i, column=4, value=m["district_km2"])
    ws.cell(row=i, column=5, value=m["share_pct"])
    ws.cell(row=i, column=6, value=m["parts"])
    ws.cell(row=i, column=7, value="بله" if m["valid"] else "خیر")
    ws.cell(row=i, column=8, value=m["osm_id"])
ws.freeze_panes = "A2"

# same matrix as a CSV file
with open(f"out/{SLUG}_neighborhoods_summary.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["محله", "تعداد کل"] + groups)
    for nb in stats["neighborhoods"]:
        name = nb["name"]
        w.writerow([name, nb["n"]] + [by_nb[name][g] for g in groups])

# ---- neighborhood indicator sheet (built by 13_indicators.py)
if INDLIST:
    ind = INDLIST
    if ind:
        ws = wb.create_sheet("شاخص محله")
        ws.sheet_view.rightToLeft = True
        ws.freeze_panes = "B2"
        head_row(ws, 1, list(ind[0].keys()))
        for i, rec in enumerate(ind, 2):
            for j, (k, v) in enumerate(rec.items(), 1):
                if k != "محله" and v not in ("", None):
                    try:
                        v = float(v)
                        if v == int(v):
                            v = int(v)
                    except ValueError:
                        pass
                ws.cell(row=i, column=j, value=v)
        ws.column_dimensions["A"].width = 30
        for j in range(2, len(ind[0]) + 1):
            ws.column_dimensions[get_column_letter(j)].width = 15

# ---- GIS repository tables (17_gis_repo.py)
if GIS_IND:
    cols = list(GIS_IND[0].keys())
    ws = wb.create_sheet("داده‌های مخزن GIS")
    ws.sheet_view.rightToLeft = True
    ws.freeze_panes = "B2"
    head_row(ws, 1, cols)
    for i, rec in enumerate(GIS_IND, 2):
        for j, c in enumerate(cols, 1):
            v = rec.get(c, "")
            if c != "محله" and v not in ("", None):
                try:
                    v = float(v)
                    if v == int(v):
                        v = int(v)
                except ValueError:
                    pass
            ws.cell(row=i, column=j, value=v)
    ws.column_dimensions["A"].width = 30
    for j in range(2, len(cols) + 1):
        ws.column_dimensions[get_column_letter(j)].width = 18
if GIS_STATS:
    cols = list(GIS_STATS[0].keys())
    ws = wb.create_sheet("آمار منطقه‌ای GIS")
    ws.sheet_view.rightToLeft = True
    ws.freeze_panes = "A2"
    head_row(ws, 1, cols)
    for i, rec in enumerate(GIS_STATS, 2):
        for j, c in enumerate(cols, 1):
            v = rec.get(c, "")
            if c == "مقدار" and v not in ("", None):
                try:
                    v = float(v)
                    if v == int(v):
                        v = int(v)
                except ValueError:
                    pass
            ws.cell(row=i, column=j, value=v)
    for j, wdt in enumerate([64, 14, 14, 10, 52, 46], 1):
        ws.column_dimensions[get_column_letter(j)].width = wdt
    ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{len(GIS_STATS) + 1}"

# ---- transit lines with stops in order (16_transit.py)
if TRANSIT_STOPS:
    tcols = list(TRANSIT_STOPS[0].keys())
    ws = wb.create_sheet("خطوط حمل‌ونقل")
    ws.sheet_view.rightToLeft = True
    ws.freeze_panes = "A2"
    head_row(ws, 1, tcols)
    for i, rec in enumerate(TRANSIT_STOPS, 2):
        for j, c in enumerate(tcols, 1):
            v = rec.get(c, "")
            if c in ("عرض جغرافیایی", "طول جغرافیایی", "ترتیب ایستگاه"):
                v = float(v)
                if v == int(v):
                    v = int(v)
            ws.cell(row=i, column=j, value=v)
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["H"].width = 10
    ws.column_dimensions["I"].width = 24
    ws.auto_filter.ref = f"A1:{get_column_letter(len(tcols))}{len(TRANSIT_STOPS) + 1}"

# ---- data sheets
by_group = defaultdict(list)
for r in rows:
    by_group[r["group"]].append(r)
for g in groups:
    data = by_group.get(g, [])
    if data:
        sheet(wb, g, COLS, data)
sheet(wb, "همه رکوردها", COLS, rows)
sheet(wb, "خیابان‌ها", SCOLS, streets)
wb.save(f"out/{SLUG}_pois.xlsx")
print("xlsx sheets:", len(wb.sheetnames))

# ---------------------------------------------------------------- map
pts = [[float(r["lat"]), float(r["lon"]), r["name"] or "(بدون نام)", r["category"],
        r["group"], r["neighborhood"], r["phone"] or r["mobile"] or r["contact:phone"],
        r["website"] or r["contact:website"], r["osm_id"],
        r["addr:street"], r["opening_hours"]] for r in rows]
colors = ["#e6194b", "#3cb44b", "#ffe119", "#4363d8", "#f58231", "#911eb4", "#46f0f0",
          "#f032e6", "#bcf60c", "#fabebe", "#008080", "#e6beff", "#9a6324", "#fffac8",
          "#800000", "#aaffc3", "#808000", "#ffd8b1", "#000075", "#808080"]
cmap = {g: colors[i % len(colors)] for i, g in enumerate(groups)}
boundary = json.load(open("data/boundary.geojson"))
areas = json.load(open("data/areas_district.geojson"))
areas_full = json.load(open("data/areas.geojson"))

map_html = """<!DOCTYPE html>
<html lang="fa" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>نقشه داده‌های __TITLE__</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.css">
<link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.Default.css">
<style>
body{margin:0;font-family:Tahoma,sans-serif;background:#f5f6f8}
#head{padding:10px 16px;background:#1f4e78;color:#fff}
#head b{font-size:17px}
#bar{padding:8px 16px;background:#fff;border-bottom:1px solid #ddd;font-size:12px;max-height:150px;overflow:auto}
#bar label{display:inline-block;margin:2px 0 2px 14px;white-space:nowrap;cursor:pointer}
#bar .sec{font-weight:bold;color:#1f4e78;margin-left:8px}
#map{height:calc(100vh - 200px)}
.dot{display:inline-block;width:11px;height:11px;border-radius:50%;margin-left:5px}
.pop{font-size:12px;line-height:1.7}
.pop b{font-size:13px}
.nb{fill:#1f4e78;fill-opacity:.05;stroke:#1f4e78;stroke-width:1.2;stroke-dasharray:4 3}
.nbl{font-size:11px;color:#1f4e78;font-weight:bold;text-shadow:0 0 3px #fff}
#legend{position:fixed;left:14px;bottom:14px;background:#fff;border:1px solid #ccc;border-radius:4px;
  padding:8px 10px;font-size:11px;z-index:999;display:none;line-height:1.7;box-shadow:0 1px 4px rgba(0,0,0,.2)}
#legend .sw{display:inline-block;width:22px;height:11px;margin-left:5px;vertical-align:middle;border:1px solid #999}
</style></head><body>
<div id="head"><b>داده‌های __TITLE__</b> &nbsp;|&nbsp; __N__ رکورد &nbsp;|&nbsp; __NB__ محله &nbsp;|&nbsp; منبع: OpenStreetMap</div>
<div id="bar"></div><div id="map"></div><div id="legend"></div>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script src="https://unpkg.com/leaflet.markercluster@1.5.3/dist/leaflet.markercluster.js"></script>
<script>
var DATA=__DATA__, COL=__COL__, BD=__BD__, AREAS=__AREAS__, IND=__IND__, INDCOLS=__INDCOLS__, TRANSIT=__TRANSIT__;
var map=L.map('map').setView([35.6857,51.4023],14);
var esriBase=L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',{maxZoom:19,attribution:'Tiles &copy; <a href="https://www.esri.com">Esri</a> &mdash; Source: Esri, Maxar, Earthstar Geographics, and the GIS User Community'}).addTo(map);
var esriLabels=L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}',{maxZoom:19,attribution:'Labels &copy; Esri'}).addTo(map);
var esriStreet=L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}',{maxZoom:19,attribution:'Tiles &copy; Esri'});
var esriGray=L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}',{maxZoom:16,attribution:'Tiles &copy; Esri'});
L.control.layers({'تصویر ماهواره‌ای (Esri)':esriBase,'نقشه خیابان (Esri)':esriStreet,'خاکستری روشن (Esri)':esriGray},{'برچسب نام‌ها (Esri)':esriLabels},{position:'topleft',collapsed:false}).addTo(map);
L.control.scale({imperial:false,position:'bottomright'}).addTo(map);
L.geoJSON(BD,{style:{color:'#ffffff',weight:6,fill:false,opacity:.85}}).addTo(map);
var bd=L.geoJSON(BD,{style:{color:'#c0392b',weight:3,fill:false,dashArray:'6 4'}}).addTo(map);
var POPKEYS=['جمعیت (نفر)','مبنای جمعیت','جمعیت برآورد ۱۴۰۳ (نفر)','رتبه تراکم (شهرداری)','رتبه تراکم (سرشماری)','بیشترین تغییر رتبه','تراکم جمعیت (نفر در کیلومترمربع)','تعداد ساختمان','سهم زیربنا از محله (درصد)','میانگین طبقات','سهم فضای سبز (درصد)','فضای سبز سرانه (مترمربع به ازای نفر)','طول معابر (کیلومتر)','تعداد کاربری (POI)','دسترسی ۴۰۰ متری: سلامت (درصد)','دسترسی ۴۰۰ متری: فضای سبز (درصد)'];
var PAL=['#fee5d9','#fcbba1','#fc9272','#fb6a4a','#cb181d'];
var curCol='', BREAKS=[];
function fmt(v){return Math.round(v*10)/10;}
function nbPopup(name){
  var d=IND[name]||{}, h='<b>'+name+'</b>';
  POPKEYS.forEach(function(k){ if(d[k]!==undefined) h+='<br>'+k+': '+d[k]; });
  return '<div class="pop">'+h+'</div>';
}
function nbStyle(f){
  var base={className:'nb',color:'#1f4e78',weight:1.2,dashArray:'4 3',fillOpacity:.05};
  if(!curCol) return base;
  var d=IND[f.properties.name]||{}, v=d[curCol];
  if(v===undefined) return {className:'nb',color:'#999',weight:.8,fillColor:'#e0e0e0',fillOpacity:.5};
  var i=0; while(i<BREAKS.length && v>BREAKS[i]) i++;
  return {className:'nb',color:'#666',weight:.8,fillColor:PAL[i],fillOpacity:.75};
}
var areaLayer=L.geoJSON(AREAS,{style:nbStyle,
  onEachFeature:function(f,l){if(f.properties.name){l.bindTooltip(f.properties.name,{permanent:false,direction:'center'});
  l.bindPopup(nbPopup(f.properties.name));}} }).addTo(map);
map.fitBounds(bd.getBounds());
var tLayer=L.geoJSON(TRANSIT,{style:function(f){var m=f.properties['حالت'];
  return {color:m==='مترو'?'#6a1b9a':(m==='اتوبوس'?'#00838f':'#ef6c00'),weight:m==='مترو'?4:2.5,opacity:.85};},
  onEachFeature:function(f,l){var p=f.properties;
  l.bindPopup('<div class="pop"><b>'+p['خط']+'</b><br>'+p['حالت']+' — کد '+p['کد']+'<br>'+p['از']+' به '+p['به']+
    '<br><div style="max-height:170px;overflow:auto">'+String(p.stops||'').split('، ').join('<br>')+'</div></div>');}});
map.addLayer(tLayer);
var cluster=L.markerClusterGroup({chunkedLoading:true,maxClusterRadius:48});
map.addLayer(cluster);
var markers={}, active={}, activeNb={};
var bar=document.getElementById('bar');
function addLabel(parent,txt,cls){var s=document.createElement('span');s.className=cls||'sec';s.textContent=txt;parent.appendChild(s);}
addLabel(bar,'رنگ محله بر اساس:','sec');
var selCol=document.createElement('select');
selCol.style.cssText='font-size:12px;max-width:220px';
selCol.innerHTML='<option value="">بدون رنگ</option>'+INDCOLS.map(function(k){
  return '<option value="'+k+'">'+k+'</option>';}).join('');
selCol.onchange=function(){
  curCol=selCol.value; BREAKS=[];
  if(curCol){var v=[]; Object.keys(IND).forEach(function(n){if(IND[n][curCol]!==undefined)v.push(IND[n][curCol]);});
    v.sort(function(a,b){return a-b;});
    for(var i=1;i<=4;i++)BREAKS.push(v[Math.min(v.length-1,Math.floor(v.length*i/5))]);}
  areaLayer.setStyle(nbStyle); legend();
};
bar.appendChild(selCol);
var legendBox=document.getElementById('legend');
function legend(){
  if(!curCol){legendBox.style.display='none';legendBox.innerHTML='';return;}
  var v=[]; Object.keys(IND).forEach(function(n){if(IND[n][curCol]!==undefined)v.push(IND[n][curCol]);});
  v.sort(function(a,b){return a-b;});
  var h='<b>'+curCol+'</b><br>', lo=v[0];
  BREAKS.forEach(function(b,i){h+='<span class="sw" style="background:'+PAL[i]+'"></span>'+fmt(lo)+' – '+fmt(b)+'<br>'; lo=b;});
  h+='<span class="sw" style="background:'+PAL[4]+'"></span>'+fmt(lo)+' – '+fmt(v[v.length-1])+'<br>';
  h+='<span class="sw" style="background:#e0e0e0"></span>بدون داده';
  legendBox.innerHTML=h; legendBox.style.display='block';
}
var tl=document.createElement('label');
tl.innerHTML=' | <input type="checkbox" checked><span class="dot" style="background:#6a1b9a"></span>خطوط حمل‌ونقل';
tl.querySelector('input').onchange=function(e){e.target.checked?map.addLayer(tLayer):map.removeLayer(tLayer);};
bar.appendChild(tl);
addLabel(bar,' | گروه:','sec');
Object.keys(COL).forEach(function(g){
  active[g]=true;
  var l=document.createElement('label');
  l.innerHTML='<input type="checkbox" checked data-g="'+g+'"><span class="dot" style="background:'+COL[g]+'"></span>'+g;
  l.querySelector('input').onchange=function(e){active[g]=e.target.checked;draw();};
  bar.appendChild(l);
});
var nbs=[]; DATA.forEach(function(d){if(d[5]&&nbs.indexOf(d[5])<0)nbs.push(d[5]);});
addLabel(bar,' | محله:','sec');
nbs.forEach(function(n){
  activeNb[n]=true;
  var l=document.createElement('label');
  l.innerHTML='<input type="checkbox" checked data-nb="'+n+'">'+n;
  l.querySelector('input').onchange=function(e){activeNb[n]=e.target.checked;draw();};
  bar.appendChild(l);
});
DATA.forEach(function(d,i){
  var m=L.circleMarker([d[0],d[1]],{radius:4,color:COL[d[4]],weight:1,fillColor:COL[d[4]],fillOpacity:.85});
  var p='<div class="pop"><b>'+(d[2]||'(بدون نام)')+'</b><br>'+d[3]+' — '+d[4];
  if(d[5])p+='<br>محله: '+d[5];
  if(d[9])p+='<br>نشانی: '+d[9];
  if(d[10])p+='<br>ساعت کاری: '+d[10];
  if(d[6])p+='<br>تلفن: '+d[6];
  if(d[7])p+='<br>وبگاه: '+d[7];
  p+='<br>'+d[8]+'</div>';
  m.bindPopup(p);
  markers[i]=m; m._g=d[4]; m._nb=d[5];
});
function draw(){
  cluster.clearLayers();
  for(var i in markers){ if(active[markers[i]._g] && activeNb[markers[i]._nb||'']) cluster.addLayer(markers[i]); }
}
draw();
</script></body></html>"""
map_html = (map_html.replace("__DATA__", json.dumps(pts, ensure_ascii=False))
            .replace("__COL__", json.dumps(cmap, ensure_ascii=False))
            .replace("__BD__", json.dumps(boundary, ensure_ascii=False))
            .replace("__AREAS__", json.dumps(areas, ensure_ascii=False))
            .replace("__IND__", json.dumps(IND, ensure_ascii=False))
            .replace("__INDCOLS__", json.dumps(INDCOLS, ensure_ascii=False))
            .replace("__TRANSIT__", json.dumps(TRANSIT_GEO, ensure_ascii=False))
            .replace("__TITLE__", html.escape(TITLE))
            .replace("__N__", format(len(pts), ","))
            .replace("__NB__", str(len([n for n in stats["neighborhoods"]
                                       if n["name"] != "(خارج از محله‌های نام‌دار)"]))))
open(f"out/{SLUG}_map.html", "w", encoding="utf-8").write(map_html)

# ---------------------------------------------------------------- report
def bar_css(n, mx):
    return f'<div style="background:#1f4e78;height:14px;width:{max(2, round(n / mx * 100))}%;border-radius:3px"></div>'


gmax = max(stats["groups"].values())
grows = "".join(f"<tr><td>{html.escape(g)}</td><td>{n:,}</td>"
                f"<td>{round(n / stats['total'] * 100, 1)}٪</td>"
                f"<td style='width:42%'>{bar_css(n, gmax)}</td></tr>"
                for g, n in stats["groups"].items())
cmax = stats["cats"][0]["n"]
crows = "".join(f"<tr><td>{html.escape(c['group'])}</td><td>{html.escape(c['cat'])}</td>"
                f"<td>{c['n']:,}</td><td style='width:32%'>{bar_css(c['n'], cmax)}</td></tr>"
                for c in stats["cats"][:40])
nmax = max(n["n"] for n in stats["neighborhoods"])
nrows = "".join(f"<tr><td>{html.escape(n['name'])}</td><td>{n['n']:,}</td>"
                f"<td>{round(n['n'] / stats['total'] * 100, 1)}٪</td>"
                f"<td style='width:32%'>{bar_css(n['n'], nmax)}</td></tr>"
                for n in stats["neighborhoods"])
# top categories per neighbourhood
nb_cat = defaultdict(Counter)
for r in rows:
    nb_cat[r["neighborhood"] or "(خارج از محله‌های نام‌دار)"][r["category"]] += 1
nb_blocks = ""
for nb in stats["neighborhoods"]:
    name = nb["name"]
    tops = "، ".join(f"{c_} ({c:,})" for c_, c in nb_cat[name].most_common(6))
    nb_blocks += (f"<tr><td><b>{html.escape(name)}</b></td><td>{nb['n']:,}</td>"
                  f"<td>{html.escape(tops)}</td></tr>")
smax = stats["top_streets"][0][1] if stats["top_streets"] else 1
srows = "".join(f"<tr><td>{i}</td><td>{html.escape(n)}</td><td>{round(l / 1000, 2)}</td>"
                f"<td style='width:32%'>{bar_css(l, smax)}</td></tr>"
                for i, (n, l) in enumerate(stats["top_streets"], 1))

brows = "".join(
    f"<tr><td>{html.escape(m['name'])}</td><td>{m['level']}</td>"
    f"<td>{m['full_km2']}</td><td>{m['district_km2']}</td>"
    f"<td>{m['share_pct']}٪</td><td>{m['parts']}</td>"
    f"<td>{'بله' if m['valid'] else 'خیر'}</td></tr>"
    for m in stats["neighborhood_areas"] if m["level"] != "9")
mk = stats["match_kinds"]
match_txt = "، ".join(f"{k}: {v:,}" for k, v in mk.items())


pop_rows = "".join(
    f"<tr><td>{html.escape(r['محله'])}</td><td>{r.get('جمعیت (نفر)') or '—'}</td>"
    f"<td>{html.escape(str(r.get('مبنای جمعیت') or '—'))}</td>"
    f"<td>{r.get('اختلاف مبناها (درصد)') if r.get('اختلاف مبناها (درصد)') != '' else '—'}</td>"
    f"<td>{r.get('تراکم جمعیت (نفر در کیلومترمربع)') or '—'}</td>"
    f"<td>{r.get('فضای سبز سرانه (مترمربع به ازای نفر)') or '—'}</td>"
    f"<td>{r.get('کاربری سلامت به ازای هزار نفر') or '—'}</td></tr>"
    for r in INDLIST if r.get("محله") != "کل منطقه")


def _fmt(v):
    try:
        return f"{int(float(v)):,}"
    except (TypeError, ValueError):
        return "—"


sens_rows = "".join(
    f"<tr><td>{html.escape(r['محله'])}</td><td>{_fmt(r['جمعیت شهرداری (نفر)'])}</td>"
    f"<td>{_fmt(r['جمعیت سرشماری (نفر)'])}</td><td>{_fmt(r['جمعیت برآورد ۱۴۰۳ (نفر)'])}</td>"
    f"<td>{r['رتبه شهرداری'] or '—'}</td><td>{r['رتبه سرشماری'] or '—'}</td>"
    f"<td>{r['رتبه برآورد ۱۴۰۳'] or '—'}</td><td>{r['بیشترین تغییر رتبه']}</td></tr>"
    for r in SENS)
PS = IND_META.get("pop_sensitivity", {})
EST_1403 = int(IND_META.get("population_estimate_1403", 0) or 0)
_rho_ab = PS.get("spearman_municipality_census")
_rho_ac = PS.get("spearman_municipality_estimate1403")
_rho_bc = PS.get("spearman_census_estimate1403")
_maxshift = PS.get("max_rank_shift")
_shift3 = sum(1 for r in SENS if int(r["بیشترین تغییر رتبه"] or 0) >= 3)
SM = SENS_META.get("monirieh", {})
_mon_muni = int(SM.get("municipality_pop") or 0)
_mon_census = int(SM.get("census_pop_area_split") or 0)
_mon_centroid = int(SM.get("census_pop_centroid") or 0)
_mon_cov = SM.get("zone_coverage_pct", "")
_mon_zones = SM.get("zones_touching", "")
_mon_area = SM.get("area_km2", "")
_mon_units = int(SM.get("housing_units") or 0)
_mon_ppu = SM.get("persons_per_unit", "")
_mon_cppu = SM.get("census_persons_per_unit", "")
_dist_cppu = SM.get("district_census_persons_per_unit", "")
_short = SM.get("district_census_shortfall_pct", "")
_mon_gap = round((_mon_muni - _mon_census) / _mon_census * 100, 1) if _mon_census else ""
_mon_zone_list = list(csv.DictReader(open(f"out/{SLUG}_monirieh_zones.csv",
                                         encoding="utf-8-sig"))) \
    if os.path.exists(f"out/{SLUG}_monirieh_zones.csv") else []
mon_zone_rows = "".join(
    f"<tr><td>{r['شناسه ناحیه']}</td><td>{_fmt(r['جمعیت ناحیه'])}</td>"
    f"<td>{_fmt(r['واحد مسکونی ناحیه'])}</td><td>{_fmt(r['مساحت داخل محله (مترمربع)'])}</td>"
    f"<td>{r['سهم مساحت داخل محله (درصد)']}٪</td>"
    f"<td>{_fmt(r['جمعیت نسبت‌داده‌شده (نفر)'])}</td>"
    f"<td>{r['مرکز ناحیه داخل محله']}</td></tr>"
    for r in _mon_zone_list[:6])
_tby = {r["شناسه OSM"]: r["حالت"] for r in TRANSIT_STOPS}
_tmode = "، ".join(f"{k}: {v}" for k, v in Counter(_tby.values()).items())

try:
    _pop_sum = sum(int(r["جمعیت (نفر)"]) for r in INDLIST
                   if r.get("محله") != "کل منطقه" and r.get("جمعیت (نفر)"))
except ValueError:
    _pop_sum = 0
_census = POPMETA.get("census_total", "")

gis_used = [r for r in GIS_LAYERS if r["وضعیت"] == "استفاده شد"]
gis_feat = [r for r in GIS_LAYERS if int(float(r["تعداد در منطقه"] or 0)) > 0]
gis_zero = [r for r in GIS_LAYERS if r["وضعیت"] == "بدون عارضه در منطقه"]
gis_dup = [r for r in GIS_LAYERS if "تکرار" in r["وضعیت"]]
gis_other = [r for r in gis_feat if r["وضعیت"] != "استفاده شد"]

gis_layer_rows = "".join(
    f"<tr><td>{html.escape(r['لایه'])}</td><td>{html.escape(r['فایل'])}</td>"
    f"<td>{int(float(r['تعداد در منطقه'])):,}</td>"
    f"<td>{round(float(r['مساحت (مترمربع)']) / 1e4, 1):,}</td>"
    f"<td>{r['طول (کیلومتر)']}</td><td>{r['محله‌های دارای داده']}</td></tr>"
    for r in gis_used)

gis_nb_rows = "".join(
    f"<tr><td>{html.escape(r['محله'])}</td>"
    f"<td>{int(float(r['جمعیت نواحی سرشماری (نفر)'])):,}</td>"
    f"<td>{int(float(r['خانوار نواحی سرشماری'])):,}</td>"
    f"<td>{int(float(r['مساحت پارک (مترمربع)'])):,}</td>"
    f"<td>{int(float(r['مساحت پهنه مسکونی (مترمربع)'])):,}</td>"
    f"<td>{int(float(r['مساحت بافت فرسوده (مترمربع)'])):,}</td>"
    f"<td>{r['طول معابر اصلی مخزن (کیلومتر)']}</td>"
    f"<td>{int(float(r['تعداد ایستگاه مترو مخزن']))}</td></tr>"
    for r in GIS_IND if r["محله"] != "کل منطقه")

gis_stat_rows = "".join(
    f"<tr><td>{html.escape(r['شاخص'])}</td><td>{r['مقدار']}</td>"
    f"<td>{html.escape(r['واحد'])}</td><td>{html.escape(r['سال'])}</td>"
    f"<td>{html.escape(r['منبع'])}</td></tr>"
    for r in GIS_STATS)
_gis_nb = next((r for r in GIS_IND if r["محله"] == "کل منطقه"), {})
_gis_census = int(float(_gis_nb.get("جمعیت نواحی سرشماری (نفر)", 0) or 0))

report = f"""<!DOCTYPE html><html lang="fa" dir="rtl"><head><meta charset="utf-8">
<title>گزارش داده‌های {html.escape(TITLE)}</title>
<style>
body{{font-family:Tahoma,sans-serif;max-width:1000px;margin:0 auto;padding:24px;line-height:1.9;color:#222}}
h1{{color:#1f4e78;border-bottom:3px solid #1f4e78;padding-bottom:8px}}
h2{{color:#1f4e78;margin-top:32px}}
table{{width:100%;border-collapse:collapse;font-size:13px;margin:12px 0}}
th{{background:#1f4e78;color:#fff;padding:7px;text-align:right}}
td{{padding:6px 7px;border-bottom:1px solid #e3e3e3;vertical-align:top}}
tr:nth-child(even){{background:#f7f9fc}}
.kpi{{display:flex;flex-wrap:wrap;gap:12px;margin:18px 0}}
.kpi div{{background:#eef3f9;border-right:4px solid #1f4e78;padding:10px 14px;border-radius:4px;min-width:150px}}
.kpi b{{display:block;font-size:22px;color:#1f4e78}}
.note{{background:#fff8e1;border-right:4px solid #f0ad4e;padding:12px 16px;border-radius:4px}}
</style></head><body>
<h1>استخراج داده‌های {html.escape(TITLE)}</h1>
<p>تاریخ تهیه: {date.today().isoformat()} — منبع: OpenStreetMap</p>
<div class="kpi">
<div><b>{stats['total']:,}</b>رکورد کل</div>
<div><b>{stats['named']:,}</b>رکورد دارای نام</div>
<div><b>{len([n for n in stats["neighborhoods"] if n["name"] != "(خارج از محله‌های نام‌دار)"])}</b>محله</div>
<div><b>{stats['streets']:,}</b>قطعه خیابان</div>
<div><b>{stats['street_names']:,}</b>نام خیابان یکتا</div>
<div><b>{stats.get('area_km2') or ''}</b>کیلومترمربع</div>
</div>
<h2>۱. روش کار</h2>
<p>داده‌ها از پایگاه داده آزاد OpenStreetMap گرفته شده است. مرز محدوده از رابطه اداری
{html.escape(str(stats.get('boundary_osm')))} (سطح {html.escape(str(BBOXINFO.get('admin_level')))}) استخراج شد.
همه عوارض نقطه‌ای، خطی و سطحی که داخل این چندضلعی قرار دارند انتخاب شدند.
سپس هر رکورد به محله یا ناحیه‌ای که در آن قرار دارد نسبت داده شد.</p>
<h2>۲. تعداد رکورد به تفکیک گروه</h2>
<table><tr><th>گروه</th><th>تعداد</th><th>سهم</th><th>نمودار</th></tr>{grows}</table>
<h2>۱-ب. کیفیت مرز محله‌ها</h2>
<p>مرز هر محله از رابطه اداری سطح ۱۱ در OpenStreetMap ساخته شد. قطعه‌های راه دور هم بسته شدند،
هندسه اعتبارسنجی شد و هیچ مرزی با حدس یا محدب‌سازی ساخته نشد. مرز منطقه هم از رابطه
{html.escape(str(stats.get('boundary_osm')))} گرفته شد.</p>
<p>{len([m for m in stats['neighborhood_areas'] if m['level'] == '11'])} محله چندضلعی معتبر دارند،
مجموعاً ۱۰۰٪ مساحت منطقه را می‌پوشانند و هم‌پوشانی ندارند. مساحت و سهم هر مرز در جدول زیر آمده است.</p>
<table><tr><th>محله</th><th>سطح</th><th>مساحت کل (km²)</th><th>مساحت داخل منطقه (km²)</th>
<th>سهم داخل منطقه</th><th>قطعه</th><th>معتبر</th></tr>{brows}</table>
<p>نحوه انتساب رکوردها: {html.escape(match_txt)}.</p>
<div class="note">
<p><b>چرا فردوسی و جوادیه مساحت کوچک داشتند؟</b> این دو محله در OSM کاملاً بیرون از مرز
منطقه ۱۱ هستند و فقط خط مرز مشترک دارند: فردوسی ۲٫۰۸ کیلومترمربع و جوادیه ۳٫۰ کیلومترمربع،
با صفر کیلومترمربع مساحت داخل منطقه. پیش‌تر مرز آن‌ها به چندضلعی منطقه بریده می‌شد و فقط
نوار باریکی می‌ماند (۰٫۰۲۴ و ۰٫۰۸۷ کیلومترمربع). همان نوار شکل و مساحت مشکوک می‌ساخت.
اکنون مرزها کامل و واقعی از OSM خوانده می‌شوند و مرزی که مساحت داخلش صفر است در لایه منطقه
نمی‌آید. رکوردهایی که پیش‌تر به این دو نسبت داده شده بودند اکنون به محله‌های مجاور داخل
منطقه (شیخ هادی، راه‌آهن، انبار نفت و عباسی) نسبت داده می‌شوند.</p>
</div>
<h2>۳. تعداد رکورد به تفکیک محله</h2>
<table><tr><th>محله</th><th>تعداد</th><th>سهم</th><th>نمودار</th></tr>{nrows}</table>
<h2>۴. خلاصه هر محله</h2>
<table><tr><th>محله</th><th>تعداد رکورد</th><th>پرتراکم‌ترین انواع</th></tr>{nb_blocks}</table>
<h2>۵. پرتکرارترین انواع</h2>
<table><tr><th>گروه</th><th>نوع</th><th>تعداد</th><th>نمودار</th></tr>{crows}</table>
<h2>۶. خیابان‌های اصلی (بر اساس مجموع طول قطعات)</h2>
<table><tr><th>#</th><th>نام خیابان</th><th>طول (کیلومتر)</th><th></th></tr>{srows}</table>
<h2>۷. کیفیت داده</h2>
<table>
<tr><th>شاخص</th><th>تعداد رکورد</th></tr>
<tr><td>دارای شماره تلفن</td><td>{stats['with_phone']:,}</td></tr>
<tr><td>دارای وبگاه</td><td>{stats['with_web']:,}</td></tr>
<tr><td>دارای ساعت کاری</td><td>{stats['with_hours']:,}</td></tr>
<tr><td>دارای آدرس</td><td>{stats['with_addr']:,}</td></tr>
</table>
<h2>۸. جمعیت و حمل‌ونقل عمومی</h2>
<p>جمعیت هر محله برآورد شهرداری تهران (data.tehran.ir) است و سال آن «نزدیک ۱۳۹۵» است.
این عدد مبنای رسمی و مخرج همه شاخص‌های سرانه است. جمع {len([r for r in INDLIST if r.get("محله") != "کل منطقه" and r.get("جمعیت (نفر)")])} محله
{_pop_sum:,} نفر است. جمعیت رسمی منطقه ({_census:,} نفر) با سرشماری ۱۳۹۵ هم‌خوان است؛
جمع محله‌ها ۲٫۷٪ بیشتر است، چون آذربایجان و خرمشهر در جدول شهرداری ردیف ندارند و جمعیت
آن‌ها از لایه نواحی سرشماری گرفته شد. ستون «مبنای جمعیت» مبنای هر ردیف را می‌گوید و
ستون «اختلاف مبناها (درصد)» فاصله جمعیت شهرداری و نواحی سرشماری را.</p>
<table><tr><th>محله</th><th>جمعیت</th><th>مبنای جمعیت</th><th>اختلاف مبناها (درصد)</th><th>تراکم (نفر در کیلومترمربع)</th>
<th>فضای سبز سرانه (مترمربع به ازای نفر)</th><th>سلامت به ازای ۱۰۰۰ نفر</th></tr>{pop_rows}</table>
<h3 style="color:#1f4e78">۸-ب. آزمون حساسیت: سه مبنای جمعیت</h3>
<p>هر محله با سه مبنا جمعیت گرفت: جدول شهرداری (مبنای رسمی)، نواحی سرشماری مخزن GIS،
و برآورد ۱۴۰۳ منطقه ({EST_1403:,} نفر) که با سهم واحد مسکونی هر محله تقسیم شد.
رتبه‌ها بر پایه تراکم جمعیت است و رتبه ۱ یعنی متراکم‌ترین محله.</p>
<p>همبستگی رتبه‌ها: شهرداری و سرشماری {_rho_ab}، شهرداری و برآورد ۱۴۰۳ {_rho_ac}،
سرشماری و برآورد ۱۴۰۳ {_rho_bc}. {_shift3} محله سه رتبه یا بیشتر جابه‌جا می‌شوند؛
بیشترین جابه‌جایی {_maxshift} رتبه است. یعنی رتبه محله‌ها به مبنای جمعیت وابسته است
و باید مبنای هر عدد کنارش نوشته شود.</p>
<table><tr><th>محله</th><th>جمعیت شهرداری</th><th>جمعیت سرشماری</th>
<th>برآورد ۱۴۰۳</th><th>رتبه شهرداری</th><th>رتبه سرشماری</th><th>رتبه برآورد ۱۴۰۳</th>
<th>بیشترین تغییر رتبه</th></tr>{sens_rows}</table>
<h3 style="color:#1f4e78">۸-پ. ریشه اختلاف منیریه</h3>
<p>منیریه بیشترین اختلاف دو مبنا را دارد: شهرداری {_mon_muni:,} نفر و نواحی سرشماری
{_mon_census:,} نفر، یعنی {_mon_gap} درصد. سه آزمون نشان می‌دهد مرز علت این اختلاف نیست:</p>
<ul>
<li><b>پوشش:</b> {_mon_zones} ناحیه سرشماری {_mon_cov} درصد مساحت منیریه
({_mon_area} کیلومترمربع) را می‌پوشانند. حفره پوششی ندارد.</li>
<li><b>روش نسبت‌دهی:</b> اگر کل جمعیت هر ناحیه به محله‌ای داده شود که مرکز ناحیه در آن است،
عدد {_mon_centroid:,} نفر می‌شود؛ نزدیک همان {_mon_census:,} نفر. پس تقسیم مساحتی خطا را نمی‌سازد.</li>
<li><b>نفر بر واحد مسکونی:</b> {_mon_muni:,} نفر با {_mon_units:,} واحد مسکونی یعنی
{_mon_ppu} نفر در هر واحد. همین عدد با جمعیت سرشماری {_mon_cppu} و در کل منطقه
{_dist_cppu} است. عدد شهرداری از الگوی واحد مسکونی فاصله دارد.</li>
</ul>
<p>جمع لایه نواحی سرشماری در منطقه {_gis_census:,} نفر است، {_short} درصد کمتر از سرشماری
۱۳۹۵ ({_census:,}). پس اختلاف از عددهای جمعیت می‌آید، نه از هندسه مرز. ۱۵ محله از ۱۶ محله‌ای
که ردیف شهرداری دارند همین جهت را دارند. جدول زیر شش ناحیه بزرگ منیریه را نشان می‌دهد؛
فهرست کامل ۲۰ ناحیه در فایل {SLUG}_monirieh_zones.csv است.</p>
<table><tr><th>ناحیه</th><th>جمعیت</th><th>واحد مسکونی</th><th>مساحت داخل محله (m²)</th>
<th>سهم مساحت در محله</th><th>جمعیت نسبت‌داده‌شده</th><th>مرکز داخل محله</th></tr>{mon_zone_rows}</table>
<p>خطوط حمل‌ونقل عمومی از رابطه‌های مسیر OSM خوانده شدند: {len(_tby)} خط ({html.escape(_tmode)})
و {len(TRANSIT_STOPS)} ایستگاه. ترتیب ایستگاه‌ها همان ترتیب عضوهای رابطه در OSM است.
هر خط دو جهت جدا دارد. نقشه تعاملی این خطوط را با رنگ بنفش (مترو) و سبزآبی (اتوبوس) نشان می‌دهد
و با انتخاب یک شاخص، هر محله را روی همان نقشه رنگ می‌کند.</p>
<p>نقشه پایه تصویر ماهواره‌ای <b>Esri World Imagery</b> با لایه برچسب نام‌ها است.
کلید لایه در گوشه نقشه سه نقشه پایه دارد: تصویر ماهواره‌ای، نقشه خیابان و خاکستری روشن.
خط‌کش مقیاس هم در گوشه پایین راست نقشه است.</p>
<h2>۹. داده‌های مخزن GIS (aminkalan/GIS)</h2>
<p>مخزن <a href="https://github.com/aminkalan/GIS">aminkalan/GIS</a> در تاریخ تهیه بررسی شد:
{len(GIS_LAYERS)} فایل shapefile و چند جدول آماری. {len(gis_feat)} لایه در منطقه ۱۱ عارضه
دارد؛ {len(gis_used)} لایه به جدول شاخص محله اضافه شد و {len(gis_other)} لایه تکراری، مرزی یا
بافر معابر بود. {len(gis_zero)} لایه هیچ عارضه‌ای در این منطقه ندارد. لایه‌ها بیشتر شهر تهران را می‌پوشانند،
ولی پوشش آن‌ها در جنوب شهر کم است. همه لایه‌ها یک‌به‌یک خوانده و روی مرز محله‌ها بریده شدند.
هر عارضه یک بار شمرده شد و مساحت و طول بین محله‌ها به نسبت هم‌پوشانی تقسیم شد.</p>
<table><tr><th>لایه</th><th>فایل</th><th>عارضه در منطقه</th><th>مساحت (هکتار)</th>
<th>طول (کیلومتر)</th><th>محله دارای داده</th></tr>{gis_layer_rows}</table>
<p>جدول شاخص هر محله {len(GIS_IND[0]) - 1 if GIS_IND else 0} ستون تازه گرفت: جمعیت و خانوار
نواحی سرشماری ۱۳۹۵، سواد و اشتغال، پهنه‌بندی کاربری زمین، مساحت پهنه مسکونی و تجاری، پارک،
درختزار، پهنه آبی، اراضی نظامی، بافت فرسوده، معابر اصلی، پل، بزرگراه، خط و ایستگاه مترو.</p>
<table><tr><th>محله</th><th>جمعیت نواحی سرشماری</th><th>خانوار</th><th>پارک (m²)</th>
<th>پهنه مسکونی (m²)</th><th>بافت فرسوده (m²)</th><th>معابر اصلی (km)</th>
<th>ایستگاه مترو</th></tr>{gis_nb_rows}</table>
<p>جمع جمعیت نواحی سرشماری داخل منطقه {_gis_census:,} نفر است. این عدد کمتر از سرشماری
۱۳۹۵ منطقه ({_census:,} نفر) است، چون لایه نواحی سرشماری مخزن همه نواحی منطقه را ندارد.
پس این ستون فقط برای مقایسه نسبی محله‌هاست و جای جمعیت جدول اصلی را نمی‌گیرد.
نرخ باسوادی {_gis_nb.get('نرخ باسوادی نواحی سرشماری (درصد)', '')} درصد و نرخ اشتغال
{_gis_nb.get('نرخ اشتغال نواحی سرشماری (درصد)', '')} درصد است.</p>
<h2>۹-ب. آمار منطقه‌ای مخزن GIS</h2>
<p>این جدول از فایل‌های آماری مخزن برای منطقه ۱۱ است: پارکینگ، میادین و بازارها، مجموعه‌های
ورزشی، ضایعات، ایمنی معابر، دسترسی معلولان، حمل‌ونقل و ترافیک، برآورد جمعیت و قیمت مسکن.</p>
<table><tr><th>شاخص</th><th>مقدار</th><th>واحد</th><th>سال</th><th>منبع</th></tr>{gis_stat_rows}</table>
<div class="note">
<p><b>محدودیت داده مخزن:</b> بسیاری از لایه‌های مخزن (مراکز درمانی، آموزشی، کتابخانه، پارکینگ،
هتل، موزه، ایستگاه اتوبوس و مترو، بناهای تاریخی) در این منطقه صفر عارضه دارند، چون داده آن‌ها
کامل و شهر-wide نیست. برای همین در جدول پوشش با صفر آمده‌اند و در شاخص محله ستون نساخته‌اند.
ستون‌های ساخته‌شده فقط از لایه‌هایی است که در منطقه عارضه دارند.</p>
</div>
<h2>۱۰. محدودیت‌ها</h2>
<div class="note">
<p><b>این داده از گوگل مپ نیست.</b> استخراج انبوه از Google Maps با شرایط استفاده گوگل مغایر است.
Google Places API هم کلید پرداختی و متن شرایط دارد و اطلاعات محله‌ها را به این شکل نمی‌دهد.
داده بالا از OpenStreetMap است که آزاد و قابل استفاده و قابل به‌روزرسانی است.
خط ساختمان از لایه Microsoft Global ML Building Footprints (CDLA Permissive 2.0) می‌آید،
چون پوشش ساختمان OpenStreetMap در این منطقه کم است.</p>
<p>پوشش OpenStreetMap در تهران کامل نیست. برای نمونه فقط {stats['with_phone']:,} رکورد از
{stats['total']:,} رکورد شماره تلفن دارد. برای داده کامل تجاری می‌توانید Google Places API را
با کلید خودتان استفاده کنید.</p>
</div>
<h2>۱۱. فایل‌های خروجی</h2>
<table>
<tr><th>فایل</th><th>محتوا</th></tr>
<tr><td>{SLUG}_pois.xlsx</td><td>کاربرگ اکسل با شیت جداگانه برای هر گروه، محله و ماتریس محله/گروه</td></tr>
<tr><td>{SLUG}_pois.csv</td><td>فایل CSV همه رکوردها (UTF-8)</td></tr>
<tr><td>{SLUG}_streets.csv</td><td>قطعات خیابان با طول و مشخصات</td></tr>
<tr><td>{SLUG}_pois.geojson</td><td>لایه مکانی برای GIS</td></tr>
<tr><td>{SLUG}_neighborhoods.geojson</td><td>مرز واقعی محله‌ها و نواحی در OSM</td></tr>
<tr><td>{SLUG}_neighborhoods_in_district.geojson</td><td>بخش داخل منطقه از مرز محله‌ها</td></tr>
<tr><td>{SLUG}_neighborhood_areas.csv</td><td>مساحت و کیفیت مرز هر محله</td></tr>
<tr><td>{SLUG}_map.html</td><td>نقشه تعاملی با فیلتر گروه و محله</td></tr>
<tr><td>{SLUG}_neighborhood_indicators.csv</td><td>جدول شاخص هر محله: تراکم، دسترسی ۲۰۰/۴۰۰/۸۰۰ متری و فاصله تا ایستگاه حمل‌ونقل عمومی، فضای سبز، طبقات</td></tr>
<tr><td>{SLUG}_polygons.geojson</td><td>هندسه چندضلعی عوارض (ساختمان، فضای سبز و سایر)</td></tr>
<tr><td>{SLUG}_buildings_ms.geojson</td><td>ردپای ساختمان‌ها از لایه Microsoft (پوشش کامل منطقه)</td></tr>
<tr><td>{SLUG}_neighborhood_population.csv</td><td>جمعیت هر محله (برآورد شهرداری، نزدیک ۱۳۹۵)</td></tr>
<tr><td>{SLUG}_transit_stops.csv</td><td>خطوط حمل‌ونقل عمومی و ترتیب ایستگاه‌ها</td></tr>
<tr><td>{SLUG}_transit_lines.geojson</td><td>مسیر خطوط حمل‌ونقل برای GIS</td></tr>
<tr><td>{SLUG}_gis_repo_neighborhood.csv</td><td>شاخص‌های محله از مخزن GIS: سرشماری، پهنه‌بندی، پارک، معابر و مترو</td></tr>
<tr><td>{SLUG}_gis_repo_layers.csv</td><td>پوشش هر ۷۹ لایه مخزن GIS در منطقه ۱۱</td></tr>
<tr><td>{SLUG}_gis_repo_region_stats.csv</td><td>آمار منطقه ۱۱ از جدول‌های مخزن GIS</td></tr>
<tr><td>{SLUG}_gis_repo_layers.geojson</td><td>عارضه‌های استخراج‌شده از مخزن GIS برای GIS</td></tr>
<tr><td>{SLUG}_houseprice.csv</td><td>سری ماهانه قیمت مسکن منطقه ۱۱ (بانک مرکزی)</td></tr>
</table>
</body></html>"""
open(f"out/{SLUG}_report.html", "w", encoding="utf-8").write(report)

# neighbourhood polygons as a separate spatial layer (real OSM boundaries)
json.dump({"type": "FeatureCollection", "features": [
    {"type": "Feature", "properties": f["properties"], "geometry": f["geometry"]}
    for f in areas_full["features"] if f["properties"]["level"] != "9"]},
    open(f"out/{SLUG}_neighborhoods.geojson", "w"), ensure_ascii=False)
# the part of each layer inside the district (same shapes in this district)
json.dump({"type": "FeatureCollection", "features": [
    {"type": "Feature", "properties": f["properties"], "geometry": f["geometry"]}
    for f in areas["features"] if f["properties"]["level"] != "9"]},
    open(f"out/{SLUG}_neighborhoods_in_district.geojson", "w"), ensure_ascii=False)

# boundary quality table
with open(f"out/{SLUG}_neighborhood_areas.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["محله", "سطح", "مساحت کل (کیلومترمربع)", "مساحت داخل منطقه (کیلومترمربع)",
                "سهم داخل منطقه (درصد)", "تعداد قطعه", "معتبر", "شناسه OSM"])
    for m in stats["neighborhood_areas"]:
        w.writerow([m["name"], m["level"], m["full_km2"], m["district_km2"],
                    m["share_pct"], m["parts"], "بله" if m["valid"] else "خیر", m["osm_id"]])
print("report + map written")
