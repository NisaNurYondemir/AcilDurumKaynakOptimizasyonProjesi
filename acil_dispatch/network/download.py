"""OSM yol ağını indirip depoya konacak JSON dosyasına yazar.

    pip install -e .[osm]
    python -m acil_dispatch.network.download --center 41.0082 28.9784 --dist 1000 \
        --out data/networks/istanbul_1km.json

v1 ile aynı bölge: İstanbul (41.0082, 28.9784), 1 km yarıçap, sürüş ağı.
Ağ bir kez indirilip depoya konur; deneyler ve tarayıcıdaki demo internetsiz
ve hep aynı ağla çalışır. GitHub Actions'ta ``network-data.yml`` bunu yapar.
"""
from __future__ import annotations

import argparse
from datetime import date

from .graph import load_osm_graph, save_graph_json


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="OSM sürüş ağını JSON olarak indir")
    ap.add_argument("--center", nargs=2, type=float, required=True, metavar=("ENLEM", "BOYLAM"))
    ap.add_argument("--dist", type=float, default=1000)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    g = load_osm_graph(center=tuple(a.center), dist_m=a.dist)
    g.graph["source"] = f"OpenStreetMap katkıcıları, {date.today().isoformat()} (ODbL)"
    save_graph_json(g, a.out)
    print(f"{a.out}: {g.number_of_nodes()} düğüm, {g.number_of_edges()} kenar")


if __name__ == "__main__":
    main()
