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
        attrs = {"x": float(d["x"]), "y": float(d["y"])}
        if "lat" in d:
            attrs.update(lat=float(d["lat"]), lon=float(d["lon"]))
        g.add_node(n, **attrs)
    for u, v, d in multi.edges(data=True):
        tt = float(d["travel_time"])
        if not g.has_edge(u, v) or g[u][v]["travel_time"] > tt:
            attrs = dict(length=float(d["length"]), travel_time=tt, highway=str(d.get("highway", "")))
            if d.get("geom_ll"):
                attrs["geom_ll"] = d["geom_ll"]
            g.add_edge(u, v, **attrs)
    g.graph["crs"] = multi.graph.get("crs")
    g.graph["source"] = "OpenStreetMap"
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
    # Projeksiyondan önce enlem/boylamı sakla: harita ve elle çağrı için.
    for _, d in multi.nodes(data=True):
        d["lat"], d["lon"] = float(d["y"]), float(d["x"])
    # Sadeleştirilmiş ağda bir kenar kıvrımlı bir sokağı temsil eder; çizim ve
    # animasyon gerçek sokağı izlesin diye kıvrımlar (boylam, enlem) saklanır.
    for _, _, d in multi.edges(data=True):
        if "geometry" in d:
            d["geom_ll"] = [(round(x, 7), round(y, 7)) for x, y in d["geometry"].coords]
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


# ------------------------------------------------------------------ JSON ağ
# Tarayıcıdaki Python (Pyodide) ve sunucu aynı ağ dosyasını kullanır. JSON
# biçimi graphml'den küçüktür ve okumak için pyproj/osmnx gerekmez: her
# düğüm hem projeksiyonlu (x, y, metre) hem de enlem/boylam taşır.

def graph_to_json(g: nx.DiGraph) -> dict:
    nodes = sorted(g.nodes)
    return {
        "crs": str(g.graph.get("crs")) if g.graph.get("crs") is not None else None,
        "source": g.graph.get("source", ""),
        "nodes": [[n, round(g.nodes[n]["x"], 2), round(g.nodes[n]["y"], 2),
                   round(g.nodes[n].get("lat", math.nan), 7), round(g.nodes[n].get("lon", math.nan), 7)]
                  for n in nodes],
        "edges": [[u, v, round(d["length"], 2), round(d["travel_time"], 3), d.get("highway", ""),
                   [list(p) for p in d["geom_ll"]] if d.get("geom_ll") else None]
                  for u, v, d in g.edges(data=True)],
    }


def graph_from_json(data: dict) -> nx.DiGraph:
    g = nx.DiGraph()
    for n, x, y, lat, lon in data["nodes"]:
        attrs = {"x": float(x), "y": float(y)}
        if lat is not None and lon is not None and not (math.isnan(lat) or math.isnan(lon)):
            attrs.update(lat=float(lat), lon=float(lon))
        g.add_node(n, **attrs)
    for u, v, length, tt, hw, *rest in data["edges"]:
        attrs = dict(length=float(length), travel_time=float(tt), highway=hw)
        if rest and rest[0]:
            attrs["geom_ll"] = [tuple(p) for p in rest[0]]
        g.add_edge(u, v, **attrs)
    g.graph["crs"] = data.get("crs")
    g.graph["source"] = data.get("source", "")
    g.graph["max_speed_mps"] = _max_speed(g)
    return g


def save_graph_json(g: nx.DiGraph, path: str | Path) -> None:
    import json
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(graph_to_json(g), separators=(",", ":")), encoding="utf-8")


def load_graph_json(path: str | Path) -> nx.DiGraph:
    import json
    return graph_from_json(json.loads(Path(path).read_text(encoding="utf-8")))


def has_latlon(g: nx.DiGraph) -> bool:
    return all("lat" in d and "lon" in d for _, d in g.nodes(data=True))


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def point_segment_sq(ax: float, ay: float, bx: float, by: float) -> float:
    """Başlangıç noktasının (0, 0) A–B doğru parçasına uzaklığının karesi."""
    dx, dy = bx - ax, by - ay
    q = dx * dx + dy * dy
    t = 0.0 if q == 0 else min(1.0, max(0.0, -(ax * dx + ay * dy) / q))
    return (ax + t * dx) ** 2 + (ay + t * dy) ** 2


def nearest_edge_latlon(g: nx.DiGraph, lat: float, lon: float) -> tuple[tuple, float]:
    """Enlem/boylama en yakın yol ve ona uzaklık (m).

    Uzaklık yolun haritada çizilen kıvrımlı çizgisine göre ölçülür; orta
    noktaya göre ölçmek, uzun yolların ucuna dokununca komşu yolu seçerdi.
    """
    my = math.radians(1) * 6_371_000.0
    mx = my * math.cos(math.radians(lat))
    nodes = g.nodes
    best, best_sq = None, math.inf
    for u, v, d in g.edges(data=True):
        pts = d.get("geom_ll") or ((nodes[u]["lon"], nodes[u]["lat"]), (nodes[v]["lon"], nodes[v]["lat"]))
        ax, ay = (pts[0][0] - lon) * mx, (pts[0][1] - lat) * my
        for x, y in pts[1:]:
            bx, by = (x - lon) * mx, (y - lat) * my
            sq = point_segment_sq(ax, ay, bx, by)
            if sq < best_sq:
                best, best_sq = (u, v), sq
            ax, ay = bx, by
    return best, math.sqrt(best_sq)


def nearest_node_latlon(g: nx.DiGraph, lat: float, lon: float) -> tuple[int, float]:
    """Enlem/boylama en yakın düğüm ve ona olan kuş uçuşu mesafe (m)."""
    best = min(g.nodes, key=lambda n: (g.nodes[n]["lat"] - lat) ** 2
               + ((g.nodes[n]["lon"] - lon) * math.cos(math.radians(lat))) ** 2)
    d = g.nodes[best]
    return best, haversine_m(lat, lon, d["lat"], d["lon"])
