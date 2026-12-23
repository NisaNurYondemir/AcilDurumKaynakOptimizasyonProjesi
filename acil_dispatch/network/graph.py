"""Yol ağı oluşturma.

Tüm algoritmalar aynı graf biçimini kullanır: ``networkx.DiGraph``,
düğümlerde metre cinsinden ``x``/``y`` (projeksiyonlu koordinat),
kenarlarda ``length`` (m) ve ``travel_time`` (s).

v1'de kenar ağırlığı metre idi ve bütün araçlar sabit 40 km/s ile gidiyordu.
v2'de ağırlık saniyedir: hız yol tipine göre (OSM ``highway`` etiketi) atanır.
"""
from __future__ import annotations

import math
import random
from pathlib import Path

import networkx as nx

# Yol tipine göre varsayılan serbest akış hızları (km/s). OSM'de maxspeed
# etiketi varsa osmnx onu kullanır, yoksa bu tablo devreye girer.
DEFAULT_SPEEDS_KMH = {
    "motorway": 90, "trunk": 70, "primary": 50, "secondary": 45,
    "tertiary": 40, "residential": 30, "unclassified": 30, "living_street": 15,
}


def _to_simple_digraph(multi: nx.MultiDiGraph) -> nx.DiGraph:
    """osmnx MultiDiGraph'ını, paralel kenarlardan en hızlısını tutarak DiGraph'a çevirir."""
    g = nx.DiGraph()
    for n, d in multi.nodes(data=True):
        g.add_node(n, x=float(d["x"]), y=float(d["y"]))
    for u, v, d in multi.edges(data=True):
        tt = float(d["travel_time"])
        if not g.has_edge(u, v) or g[u][v]["travel_time"] > tt:
            g.add_edge(u, v, length=float(d["length"]), travel_time=tt,
                       highway=str(d.get("highway", "")))
    g.graph["crs"] = multi.graph.get("crs")
    return g


def load_osm_graph(center: tuple[float, float], dist_m: float = 3000,
                   speed_factor: float = 1.0) -> nx.DiGraph:
    """OSM'den sürüş ağını indirir, projekte eder, süre ağırlıklarını ekler.

    ``speed_factor``: acil araçların serbest akış hızına göre çarpanı
    (ör. siren etkisi için 1.2, yoğun trafik için 0.6).
    İnternet ve ``osmnx`` gerekir: ``pip install -e .[osm]``.
    """
    try:
        import osmnx as ox
    except ImportError as e:  # pragma: no cover - ortam bağımlı
        raise ImportError("OSM ağı için osmnx gerekli: pip install -e .[osm]") from e

    multi = ox.graph_from_point(center, dist=dist_m, network_type="drive", simplify=True)
    multi = ox.add_edge_speeds(multi, hwy_speeds=DEFAULT_SPEEDS_KMH)
    multi = ox.add_edge_travel_times(multi)
    multi = ox.project_graph(multi)
    # En büyük güçlü bağlantılı bileşen: her düğümden her düğüme yol olsun.
    multi = ox.truncate.largest_component(multi, strongly=True)
    g = _to_simple_digraph(multi)
    if speed_factor != 1.0:
        for _, _, d in g.edges(data=True):
            d["travel_time"] /= speed_factor
    g.graph["max_speed_mps"] = _max_speed(g)
    return g


def synthetic_grid(rows: int = 12, cols: int = 12, spacing_m: float = 200.0,
                   arterial_every: int = 4, seed: int = 0,
                   drop_fraction: float = 0.05) -> nx.DiGraph:
    """İnternetsiz deney ve testler için ızgara biçiminde şehir ağı.

    Her ``arterial_every`` satır/sütun ana caddedir (50 km/s), diğerleri ara
    sokaktır (30 km/s). ``drop_fraction`` kadar sokak tek yönlü yapılır;
    ağ yine de güçlü bağlantılı kalır.
    """
    rng = random.Random(seed)
    g = nx.DiGraph()
    for r in range(rows):
        for c in range(cols):
            g.add_node(r * cols + c, x=c * spacing_m, y=r * spacing_m)

    def speed(r1, c1, r2, c2):
        arterial = (r1 == r2 and r1 % arterial_every == 0) or (c1 == c2 and c1 % arterial_every == 0)
        return (50 if arterial else 30) / 3.6

    for r in range(rows):
        for c in range(cols):
            for dr, dc in ((0, 1), (1, 0)):
                r2, c2 = r + dr, c + dc
                if r2 >= rows or c2 >= cols:
                    continue
                u, v = r * cols + c, r2 * cols + c2
                # Yol, iki kavşak arasındaki düz çizgiden kısa olamaz.
                length = spacing_m * rng.uniform(1.0, 1.15)
                tt = length / speed(r, c, r2, c2)
                g.add_edge(u, v, length=length, travel_time=tt)
                g.add_edge(v, u, length=length, travel_time=tt)

    # Bazı sokakları tek yönlü yap, bağlantı bozulursa geri al.
    edges = [(u, v) for u, v in g.edges() if u < v]
    rng.shuffle(edges)
    for u, v in edges[: int(len(edges) * drop_fraction)]:
        data = g[v][u]
        g.remove_edge(v, u)
        if not nx.is_strongly_connected(g):
            g.add_edge(v, u, **data)
    g.graph["max_speed_mps"] = _max_speed(g)
    return g


def _max_speed(g: nx.DiGraph) -> float:
    """Kenarlar üzerindeki en yüksek "kuş uçuşu hız": öklid uzunluk / süre.

    A* sezgiseli bu hızı kullanır. Yol uzunluğu yerine öklid mesafe
    kullanmak, OSM'deki ölçüm/projeksiyon küçük hatalarında bile sezgiselin
    kabul edilebilir (gerçek süreyi aşmayan) kalmasını garanti eder.
    """
    return max(euclid(g, u, v) / d["travel_time"] for u, v, d in g.edges(data=True)
               if d["travel_time"] > 0)


def nearest_node(g: nx.DiGraph, x: float, y: float) -> int:
    """Projeksiyonlu (x, y) noktasına en yakın düğüm (doğrusal tarama, O(n))."""
    return min(g.nodes, key=lambda n: (g.nodes[n]["x"] - x) ** 2 + (g.nodes[n]["y"] - y) ** 2)


def euclid(g: nx.DiGraph, a, b) -> float:
    na, nb = g.nodes[a], g.nodes[b]
    return math.hypot(na["x"] - nb["x"], na["y"] - nb["y"])


def save_graph(g: nx.DiGraph, path: str | Path) -> None:
    """İndirilen ağı diske yazar; sonraki deneyler internetsiz ve aynı ağla çalışır."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    h = g.copy()
    h.graph = {k: str(v) if k == "crs" else v for k, v in g.graph.items() if v is not None}
    nx.write_graphml(h, path)


def load_graph(path: str | Path) -> nx.DiGraph:
    g = nx.read_graphml(path, node_type=int)
    for _, d in g.nodes(data=True):
        d["x"], d["y"] = float(d["x"]), float(d["y"])
    for _, _, d in g.edges(data=True):
        d["length"], d["travel_time"] = float(d["length"]), float(d["travel_time"])
    g = nx.DiGraph(g)
    g.graph["max_speed_mps"] = _max_speed(g)
    return g
