"""Static PNG overview map (matplotlib) for quick visual checking."""
import csv
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from shapely import wkt
from shapely.geometry import shape

CFG = json.load(open("data/config.json"))
SLUG = CFG["slug"]
rows = list(csv.DictReader(open(f"out/{SLUG}_pois.csv", encoding="utf-8-sig")))
poly = wkt.loads(open("data/boundary.wkt").read())
areas = json.load(open("data/areas.geojson"))
stats = json.load(open("out/stats.json"))

EN = {
    "معابر و علائم ترافیکی": "streets/signs", "ساختمان و عارضه": "buildings",
    "خرید و تجارت": "shops", "حمل‌ونقل": "transport", "اداری و عمومی": "public",
    "خدمات شهری و مالی": "services", "فضای سبز و کاربری زمین": "green/landuse",
    "سایر": "other", "خوراک و نوشیدنی": "food", "آموزش": "education",
    "ورزش، تفریح و فرهنگ": "sport/culture", "سلامت و درمان": "health",
    "مذهبی": "religious", "اقامت": "lodging", "گردشگری": "tourism",
    "سایر خدمات": "other services",
}
# drop the always-present, noisy group from the picture so real POIs are visible
HIDE = {"معابر و علائم ترافیکی", "ساختمان و عارضه"}
groups = [g for g in stats["groups"] if g not in HIDE]
colors = plt.cm.tab20.colors
cmap = {g: colors[i % len(colors)] for i, g in enumerate(groups)}

fig, ax = plt.subplots(figsize=(11, 13), dpi=130)
for f in areas["features"]:
    g = shape(f["geometry"])
    for part in getattr(g, "geoms", [g]):
        xs, ys = part.exterior.xy
        ax.plot(xs, ys, color="#8899aa", lw=0.7, ls=(0, (3, 2)))
for part in getattr(poly, "geoms", [poly]):
    xs, ys = part.exterior.xy
    ax.plot(xs, ys, color="#c0392b", lw=2.2)

for g in groups:
    pts = [(float(r["lon"]), float(r["lat"])) for r in rows if r["group"] == g]
    if pts:
        ax.scatter([p[0] for p in pts], [p[1] for p in pts], s=5, lw=0,
                   color=cmap[g], alpha=.75, label=f"{EN.get(g, g)} ({len(pts):,})")

ax.set_aspect(1 / 0.81)
ax.set_xlim(poly.bounds[0] - .002, poly.bounds[2] + .002)
ax.set_ylim(poly.bounds[1] - .002, poly.bounds[3] + .002)
ax.set_title(f"Tehran District 11 - OpenStreetMap POIs\n"
             f"{stats['total']:,} records, {len(stats['neighborhoods'])} neighbourhoods, "
             f"area {stats['area_km2']} km2 (no streets/buildings layer)",
             fontsize=12)
ax.set_xlabel("longitude")
ax.set_ylabel("latitude")
leg = ax.legend(loc="lower left", fontsize=8, markerscale=2.2, framealpha=.9)
for h in leg.legend_handles:
    h.set_alpha(1)
ax.grid(alpha=.15)
fig.tight_layout()
fig.savefig(f"out/{SLUG}_map_static.png", bbox_inches="tight")
print("saved", f"out/{SLUG}_map_static.png")
