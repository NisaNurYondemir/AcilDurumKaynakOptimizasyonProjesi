"""OSM yol ağını indirip depoya konacak JSON dosyasına yazar.

    pip install -e .[osm]
    python -m acil_dispatch.network.download --center 41.0082 28.9784 --dist 1000 \
        --out data/networks/istanbul_1km.json

v1 ile aynı bölge: İstanbul (41.0082, 28.9784), 1 km yarıçap, sürüş ağı.
Ayrıca 3 km içindeki gerçek karakol, itfaiye, hastane ve 112 istasyonlarını
``<out>_tesisler.json`` dosyasına yazar.
Ağ bir kez indirilip depoya konur; deneyler ve tarayıcıdaki demo internetsiz
ve hep aynı ağla çalışır. GitHub Actions'ta ``network-data.yml`` bunu yapar.
"""
from __future__ import annotations

import argparse
import json
import math
from datetime import date
from pathlib import Path

from .graph import load_osm_graph, save_graph_json


FACILITY_TAGS = {
    "amenity": ["police", "fire_station", "hospital"],
    "emergency": ["ambulance_station"],
}


def facility_kind(row) -> str | None:
    em = row.get("emergency")
    am = row.get("amenity")
    if isinstance(em, str) and em == "ambulance_station":
        return "ambulance_station"
    if isinstance(am, str) and am in ("police", "fire_station", "hospital"):
        return am
    return None


def download_facilities(center: tuple[float, float], dist_m: float) -> list[dict]:
    """Merkezin çevresindeki gerçek karakol, itfaiye, hastane ve 112 istasyonları.

    Her kayıt: tip, ad, enlem, boylam, merkeze uzaklık (m), OSM kimliği.
    """
    import osmnx as ox

    gdf = ox.features_from_point(center, tags=FACILITY_TAGS, dist=dist_m)
    out = []
    for idx, row in gdf.iterrows():
        kind = facility_kind(row)
        if kind is None:
            continue
        pt = row.geometry.representative_point()
        lat, lon = float(pt.y), float(pt.x)
        name = row.get("name")
        name = name if isinstance(name, str) else ""
        dy = (lat - center[0]) * 111_320
        dx = (lon - center[1]) * 111_320 * math.cos(math.radians(center[0]))
        osm_type, osm_id = idx if isinstance(idx, tuple) else ("", idx)
        out.append({
            "kind": kind, "name": name, "lat": round(lat, 7), "lon": round(lon, 7),
            "dist_m": round(math.hypot(dx, dy)), "osm": f"{osm_type}/{osm_id}",
        })
    out.sort(key=lambda r: (r["kind"], r["dist_m"]))
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="OSM sürüş ağını JSON olarak indir")
    ap.add_argument("--center", nargs=2, type=float, required=True, metavar=("ENLEM", "BOYLAM"))
    ap.add_argument("--dist", type=float, default=1000)
    ap.add_argument("--out", required=True)
    ap.add_argument("--facility-dist", type=float, default=3000,
                    help="tesis (karakol, itfaiye, hastane, 112) arama yarıçapı, m")
    a = ap.parse_args(argv)
    g = load_osm_graph(center=tuple(a.center), dist_m=a.dist)
    g.graph["source"] = f"OpenStreetMap katkıcıları, {date.today().isoformat()} (ODbL)"
    save_graph_json(g, a.out)
    print(f"{a.out}: {g.number_of_nodes()} düğüm, {g.number_of_edges()} kenar")

    # Gerçek acil durum tesisleri: istasyon konumu olarak kullanılmak üzere.
    fac = download_facilities(tuple(a.center), a.facility_dist)
    fac_out = Path(a.out).with_name(Path(a.out).stem + "_tesisler.json")
    fac_out.write_text(json.dumps({
        "center": list(a.center), "network_dist_m": a.dist, "search_dist_m": a.facility_dist,
        "source": g.graph["source"], "facilities": fac,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{fac_out}: {len(fac)} tesis")
    for f in fac:
        print(f"  {f['kind']:18} {f['dist_m']:5} m  {f['name']}")


if __name__ == "__main__":
    main()
