import json, pickle, osmium
from shapely import wkt
from shapely.geometry import Point
poly = wkt.loads(open("data/boundary.wkt").read())
coords = pickle.load(open("data/node_coords.pkl","rb"))
MINX,MINY,MAXX,MAXY = poly.bounds
B=json.load(open("data/bbox.json")); M=0.03
BIG=(B["minlon"]-M,B["minlat"]-M,B["maxlon"]+M,B["maxlat"]+M)

rels={}
class RH(osmium.SimpleHandler):
    def relation(self,r):
        t=dict(r.tags)
        if t.get("boundary")=="administrative" and t.get("admin_level") in ("10","11"):
            rels[r.id]=(t,[m.ref for m in r.members if m.type=="w"])
        elif t.get("place") in ("neighbourhood","quarter","suburb","city_district","borough"):
            rels[r.id]=(t,[m.ref for m in r.members if m.type=="w"])
RH().apply_file("data/iran.osm.pbf", locations=False)
print("candidate relations:",len(rels))
need={w for _,ws in rels.values() for w in ws}
wp={}
class WH(osmium.SimpleHandler):
    def way(self,w):
        if w.id in need:
            pts=[coords[n.ref] for n in w.nodes if n.ref in coords]
            if len(pts)>=2: wp[w.id]=pts
WH().apply_file("data/iran.osm.pbf", locations=False)
out=[]
for rid,(t,ws) in rels.items():
    pts=[p for w in ws if w in wp for p in wp[w]]
    if not pts: continue
    lon=sum(p[0] for p in pts)/len(pts); lat=sum(p[1] for p in pts)/len(pts)
    if not poly.contains(Point(lon,lat)): continue
    out.append((rid,t.get("admin_level"),t.get("place"),t.get("name"),len(ws),round(lon,4),round(lat,4)))
for o in sorted(out,key=lambda x:(x[1] or "zz", x[3] or "")): print(o)
print("== place nodes inside")
class NH(osmium.SimpleHandler):
    def node(self,n):
        t=dict(n.tags)
        if t.get("place") in ("neighbourhood","quarter","suburb","city_district","borough","locality","isolated_dwelling","hamlet"):
            lon,lat=n.location.lon,n.location.lat
            if poly.contains(Point(lon,lat)):
                print(t.get("place"),"|",t.get("name"),"|",t.get("name:en"),"|",round(lon,5),round(lat,5))
NH().apply_file("data/iran.osm.pbf", locations=False)
