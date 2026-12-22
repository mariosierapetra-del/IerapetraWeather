"""Build directional terrain features from public Copernicus GLO-30."""
import json, math
from pathlib import Path
from urllib.request import urlopen
from collections import defaultdict
import numpy as np
import rasterio
from pyproj import Geod

LAT,LON=35.0119,25.7423
BASE="https://copernicus-dem-30m.s3.amazonaws.com"
GEOD=Geod(ellps="WGS84")
def build():
    with urlopen(BASE+"/tileList.txt",timeout=60) as f:
        tiles=set(f.read().decode().split())
    points=defaultdict(list)
    for bearing in range(0,360,5):
        for d in range(250,50001,250):
            lon,lat,_=GEOD.fwd(LON,LAT,bearing,d)
            points[(math.floor(lat),math.floor(lon))].append((bearing,d,lon,lat))
    points[(math.floor(LAT),math.floor(LON))].append((-1,0,LON,LAT))
    # Natural Earth land polygons independently verify missing ocean samples.
    import geopandas as gpd
    from shapely.geometry import Point
    land=gpd.read_file("https://naturalearth.s3.amazonaws.com/10m_physical/ne_10m_land.zip").to_crs("EPSG:4326")
    land_index=land.sindex
    def ocean(lon,lat):
        return len(land_index.query(Point(lon,lat).buffer(0.005),predicate="intersects"))==0
    rays=defaultdict(list)
    ocean_filled=0
    for (lat,lon),group in points.items():
        name=f"Copernicus_DSM_COG_10_{'N' if lat>=0 else 'S'}{abs(lat):02d}_00_{'E' if lon>=0 else 'W'}{abs(lon):03d}_00_DEM"
        if name not in tiles and name+".tif" not in tiles:
            for b,d,x,y in group:
                if b>=0 and ocean(x,y):
                    rays[b].append((d,0.0))
                    ocean_filled+=1
            continue
        with rasterio.open(f"{BASE}/{name}/{name}.tif") as src:
            for (b,d,x,y),value in zip(group,src.sample([(p[2],p[3]) for p in group],masked=True)):
                if not np.ma.is_masked(value[0]) and np.isfinite(value[0]):
                    rays[b].append((d,float(value[0])))
                elif b>=0 and ocean(x,y):
                    rays[b].append((d,0.0))
                    ocean_filled+=1
    # Recover isolated raster-edge gaps using adjacent valid DEM samples.
    interpolated=[]
    for b in range(0,360,5):
        known=dict(rays[b])
        for d in range(500,50000,250):
            if d not in known and d-250 in known and d+250 in known:
                z=(known[d-250]+known[d+250])/2
                rays[b].append((d,z))
                interpolated.append({"bearing":b,"distance_m":d,"method":"linear_between_valid_neighbors","elevation_m":z})
    if not rays[-1]: raise RuntimeError("Missing site elevation")
    site=rays[-1][0][1]
    sectors={}
    for b in range(0,360,5):
        ray=sorted(rays[b])
        if len(ray)<200: continue
        z=np.array([v for d,v in ray]); d=np.array([d for d,v in ray])
        sectors[str(b)]={"barrier_m":float(max(0,z.max()-site)),"mean_relief_m":float(z.mean()-site),"horizon_deg":float(max(0,np.degrees(np.arctan2(z-site,d)).max())),"near_slope":float((z[3]-site)/d[3]),"positive_fraction":float(np.mean(z>2))}
    if len(sectors)<72:
        for b in range(0,360,5):
            if str(b) in sectors: continue
            present={d for d,z in rays[b]}
            for d in range(250,50001,250):
                if d not in present:
                    lon,lat,_=GEOD.fwd(LON,LAT,b,d)
                    print(f"Missing DEM: bearing={b} distance={d} lat={lat:.6f} lon={lon:.6f}",flush=True)
        raise RuntimeError(f"Incomplete DEM coverage: {len(sectors)}/72 rays; verify missing ocean tiles before proceeding")
    Path("terrain_profile.json").write_text(json.dumps({"source":"Copernicus DEM GLO-30, DLR/Airbus, EU/ESA; AWS public 2021 release","site":[LAT,LON],"radius_m":50000,"sample_spacing_m":250,"site_elevation_m":site,"interpolated_samples":interpolated,"ocean_filled_samples":ocean_filled,"sectors":sectors},indent=2,allow_nan=False))
def features(profile,u,v):
    speed=math.hypot(u,v)
    if speed<0.1: return [0.0]*5
    bearing=math.degrees(math.atan2(-u,-v))%360
    a=int(bearing//5)*5; w=(bearing-a)/5
    s=profile["sectors"]
    keys=("barrier_m","mean_relief_m","horizon_deg","near_slope","positive_fraction")
    return [speed*((1-w)*s[str(a)][k]+w*s[str((a+5)%360)][k]) for k in keys]
if __name__=="__main__": build()
