"""Kendi yazdığımız en kısa yol algoritmaları.

v1'de Dijkstra ve A* için ``networkx`` çağrılıyor, "keşfedilen düğüm" sayısı
tahmin ediliyordu (Dijkstra için tüm graf, A* için ``len(route) * 2``).
Burada her algoritma kendi öncelik kuyruğunu yönetir ve kuyruktan çıkarılıp
genişletilen düğüm sayısını (``expanded``) gerçekten sayar.

Kenar ağırlığı varsayılan olarak ``travel_time`` (saniye).
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field
from typing import Callable, Hashable, Iterable

import networkx as nx

Node = Hashable


@dataclass
class PathResult:
    path: list[Node]
    cost: float
    expanded: int
    found: bool = True

    @classmethod
    def not_found(cls, expanded: int) -> "PathResult":
        return cls(path=[], cost=math.inf, expanded=expanded, found=False)


@dataclass
class SearchTree:
    """Tek kaynaklı (veya ters yönde tek hedefli) Dijkstra çıktısı."""
    dist: dict[Node, float]
    pred: dict[Node, Node]
    expanded: int
    reverse: bool = False
    root: Node = None
    settled: set = field(default_factory=set)


def _neighbors(g: nx.DiGraph, u: Node, reverse: bool) -> Iterable[tuple[Node, dict]]:
    # Komşuluk sözlüğü doğrudan okunur: in_edges/out_edges görünümleri aynı sırayı
    # verir ama her düğümde nesne kurduğu için aramayı belirgin yavaşlatır.
    return (g._pred if reverse else g._succ)[u].items()


def dijkstra(g: nx.DiGraph, source: Node, target: Node | None = None,
             weight: str = "travel_time", reverse: bool = False) -> SearchTree:
    """İkili yığın (binary heap) ile Dijkstra, tembel silme ile.

    ``reverse=True`` kenarları ters çevirir: ``dist[v]`` = v'den ``source``'a
    olan süre olur. Atama katmanı bunu kullanır: bir olaydan geriye tek
    arama, bütün araçların o olaya varış süresini O((V+E) log V)'de verir.

    ``target`` verilirse hedef kesinleşince durur. Karmaşıklık O((V+E) log V).
    """
    dist = {source: 0.0}
    pred: dict[Node, Node] = {}
    settled: set = set()
    heap = [(0.0, 0, source)]
    counter = 1  # eşit maliyetlerde karşılaştırmayı deterministik yapar
    expanded = 0
    while heap:
        d, _, u = heapq.heappop(heap)
        if u in settled:
            continue  # eski (tembel silinmiş) kayıt
        settled.add(u)
        expanded += 1
        if u == target:
            break
        for v, data in _neighbors(g, u, reverse):
            nd = d + data[weight]
            if nd < dist.get(v, math.inf):
                dist[v] = nd
                pred[v] = u
                heapq.heappush(heap, (nd, counter, v))
                counter += 1
    # Kesinleşmemiş düğümlerin mesafesi yalnızca üst sınırdır; döndürmeyiz.
    dist = {n: dist[n] for n in settled}
    return SearchTree(dist=dist, pred=pred, expanded=expanded, reverse=reverse,
                      root=source, settled=settled)


def reconstruct_path(tree: SearchTree, node: Node) -> list[Node]:
    """Ağaçtan yolu çıkarır. Ters ağaçta yol ``node``'dan köke doğrudur."""
    if node not in tree.dist:
        return []
    path = [node]
    while path[-1] != tree.root:
        path.append(tree.pred[path[-1]])
    return path if tree.reverse else path[::-1]


def shortest_path_dijkstra(g: nx.DiGraph, s: Node, t: Node,
                           weight: str = "travel_time") -> PathResult:
    tree = dijkstra(g, s, t, weight)
    if t not in tree.dist:
        return PathResult.not_found(tree.expanded)
    return PathResult(reconstruct_path(tree, t), tree.dist[t], tree.expanded)


def time_heuristic(g: nx.DiGraph, target: Node) -> Callable[[Node], float]:
    """Kuş uçuşu mesafe / ağdaki en yüksek hız.

    Hiçbir yol bu hızdan hızlı gidilemeyeceği için tahmin gerçek süreyi
    asla aşmaz (kabul edilebilir, admissible) ve üçgen eşitsizliğinden
    dolayı tutarlıdır (consistent). Bu yüzden A* optimal kalır.
    """
    vmax = g.graph["max_speed_mps"]
    tx, ty = g.nodes[target]["x"], g.nodes[target]["y"]
    nodes = g.nodes
    return lambda n: math.hypot(nodes[n]["x"] - tx, nodes[n]["y"] - ty) / vmax


def astar(g: nx.DiGraph, s: Node, t: Node, weight: str = "travel_time",
          heuristic: Callable[[Node], float] | None = None) -> PathResult:
    """A*: f = g + h. Tutarlı sezgiselle her düğüm en fazla bir kez genişletilir."""
    h = heuristic or time_heuristic(g, t)
    gscore = {s: 0.0}
    pred: dict[Node, Node] = {}
    closed: set = set()
    heap = [(h(s), 0, s)]
    counter = 1
    expanded = 0
    while heap:
        _, _, u = heapq.heappop(heap)
        if u in closed:
            continue
        closed.add(u)
        expanded += 1
        if u == t:
            path = [t]
            while path[-1] != s:
                path.append(pred[path[-1]])
            return PathResult(path[::-1], gscore[t], expanded)
        gu = gscore[u]
        for v, data in _neighbors(g, u, False):
            ng = gu + data[weight]
            if ng < gscore.get(v, math.inf):
                gscore[v] = ng
                pred[v] = u
                heapq.heappush(heap, (ng + h(v), counter, v))
                counter += 1
    return PathResult.not_found(expanded)


def greedy_best_first(g: nx.DiGraph, s: Node, t: Node, weight: str = "travel_time",
                      heuristic: Callable[[Node], float] | None = None) -> PathResult:
    """Açgözlü en iyi ilk arama: yalnızca h'ye bakar (f = h).

    Sonlu grafta hedefi bulur (tamdır) ama optimal değildir. v1'deki yerel
    yürüyüş sürümü çıkmaza girip hedefe ulaşamayabiliyordu; bu sürüm
    geri dönebildiği için o sorunu yaşamaz, ama yol yine uzun olabilir.
    """
    h = heuristic or time_heuristic(g, t)
    pred: dict[Node, Node] = {}
    seen = {s}
    heap = [(h(s), 0, s)]
    counter = 1
    expanded = 0
    while heap:
        _, _, u = heapq.heappop(heap)
        expanded += 1
        if u == t:
            path = [t]
            while path[-1] != s:
                path.append(pred[path[-1]])
            path.reverse()
            cost = sum(g[a][b][weight] for a, b in zip(path, path[1:]))
            return PathResult(path, cost, expanded)
        for v, _ in _neighbors(g, u, False):
            if v not in seen:
                seen.add(v)
                pred[v] = u
                heapq.heappush(heap, (h(v), counter, v))
                counter += 1
    return PathResult.not_found(expanded)
