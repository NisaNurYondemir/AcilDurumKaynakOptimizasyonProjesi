"""Varış süresi kahini (oracle).

Atama politikaları her karar anında "araç i, olay j'ye kaç saniyede varır"
sorusunu sorar. Araç sayısı A ve olay sayısı O iken her çift için ayrı A*
çalıştırmak A·O arama demektir. Bunun yerine her hedef düğümden ters
yönde tek Dijkstra çalıştırılır ve sonuç önbelleğe alınır: O arama yeter,
ve aynı hedefe (istasyon, hastane) tekrar tekrar gidildiğinde maliyet sıfırdır.
"""
from __future__ import annotations

import math
from collections import OrderedDict

import networkx as nx

from .shortest_path import SearchTree, dijkstra, reconstruct_path


class TravelTimeOracle:
    def __init__(self, g: nx.DiGraph, weight: str = "travel_time", cache_size: int = 512):
        self.g = g
        self.weight = weight
        self.cache_size = cache_size
        self._trees: OrderedDict = OrderedDict()
        self.searches = 0        # çalıştırılan Dijkstra sayısı
        self.expanded = 0        # toplam genişletilen düğüm

    def _tree_to(self, target) -> SearchTree:
        tree = self._trees.get(target)
        if tree is not None:
            self._trees.move_to_end(target)
            return tree
        tree = dijkstra(self.g, target, weight=self.weight, reverse=True)
        self.searches += 1
        self.expanded += tree.expanded
        self._trees[target] = tree
        if len(self._trees) > self.cache_size:
            self._trees.popitem(last=False)
        return tree

    def time(self, source, target) -> float:
        """source → target en kısa süre (s); yol yoksa inf."""
        if source == target:
            return 0.0
        return self._tree_to(target).dist.get(source, math.inf)

    def path(self, source, target) -> list:
        """source → target düğüm listesi (ters ağaçtan, ekstra arama yok)."""
        if source == target:
            return [source]
        return reconstruct_path(self._tree_to(target), source)

    def edge_time(self, u, v) -> float:
        return self.g[u][v][self.weight]
