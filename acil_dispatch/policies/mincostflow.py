"""P3: Minimum maliyetli akış (min-cost flow) ile toplu atama.

Ağ (tüm araç tipleri tek ağda):

    kaynak ──(1, 0)──▶ araç ──(1, w·ETA)──▶ talep(olay, tip) ──(eksik, 0)──▶ havuz
       │                                         ▲
       └────────────(eksik, w·ceza)──────────────┘   "karşılanamadı" kenarı

Kaynaktan toplam talep D kadar akış gönderilir. Her talep düğümünün eksik
araç sayısı kadar kapasitesi olduğu için çok araçlı gereksinim (ör. yangına
2 itfaiye) tek düğümle ifade edilir; Hungarian'daki gibi slotları
çoğaltmak gerekmez.

Algoritma: ardışık en kısa yollar (successive shortest paths). Her turda
artık (residual) ağda kaynaktan havuza en ucuz yol bulunur ve o yol boyunca
akış artırılır. Düğüm potansiyelleriyle (Johnson) indirgenmiş maliyetler
negatif olmaz, bu yüzden her tur Dijkstra ile yapılabilir. (Bir düğüm bir
turda erişilemezse potansiyeli eskir; arama, kesinleşmiş düğüm kümesi
tutmadan etiket düzelterek çalıştığı için bu durumda da doğru sonuç verir.)
Karmaşıklık
O(D · E log V). P2 ile aynı problemi çözer ve aynı optimum maliyeti bulur;
testler bunu doğrular.
"""
from __future__ import annotations

import heapq
import math

from .assignment import AssignmentProblem, build_problem
from .base import Policy


class MinCostFlow:
    def __init__(self, n: int):
        self.n = n
        self.graph: list[list[int]] = [[] for _ in range(n)]
        # Kenar dizileri: hedef, kapasite, maliyet (ters kenar e ^ 1)
        self.to: list[int] = []
        self.cap: list[int] = []
        self.cost: list[float] = []

    def add_edge(self, u: int, v: int, cap: int, cost: float) -> int:
        e = len(self.to)
        self.to += [v, u]
        self.cap += [cap, 0]
        self.cost += [cost, -cost]
        self.graph[u].append(e)
        self.graph[v].append(e + 1)
        return e

    def solve(self, s: int, t: int, maxflow: int) -> tuple[int, float]:
        """En fazla ``maxflow`` birim akışı en düşük maliyetle gönderir."""
        n = self.n
        h = [0.0] * n                     # potansiyeller (başta tüm maliyetler ≥ 0)
        flow, total = 0, 0.0
        while flow < maxflow:
            dist = [math.inf] * n
            prev_e = [-1] * n
            dist[s] = 0.0
            pq = [(0.0, s)]
            while pq:
                d, u = heapq.heappop(pq)
                if d > dist[u]:
                    continue
                for e in self.graph[u]:
                    if self.cap[e] <= 0:
                        continue
                    v = self.to[e]
                    nd = d + self.cost[e] + h[u] - h[v]
                    if nd < dist[v] - 1e-9:
                        dist[v] = nd
                        prev_e[v] = e
                        heapq.heappush(pq, (nd, v))
            if math.isinf(dist[t]):
                break
            for v in range(n):
                if not math.isinf(dist[v]):
                    h[v] += dist[v]
            # yol boyunca darboğaz kapasite
            push = maxflow - flow
            v = t
            while v != s:
                e = prev_e[v]
                push = min(push, self.cap[e])
                v = self.to[e ^ 1]
            v = t
            while v != s:
                e = prev_e[v]
                self.cap[e] -= push
                self.cap[e ^ 1] += push
                total += push * self.cost[e]
                v = self.to[e ^ 1]
            flow += push
        return flow, total


def solve_mincostflow(prob: AssignmentProblem) -> list[tuple[int, int]]:
    """(araç indeksi, slot indeksi) çiftleri. Slotlar talep düğümlerinde gruplanır."""
    A, S = len(prob.vehicles), len(prob.slots)
    if A == 0 or S == 0:
        return []
    groups: dict[tuple, list[int]] = {}
    for j, s in enumerate(prob.slots):
        groups.setdefault((s.incident_id, s.kind), []).append(j)
    keys = list(groups)
    src, sink = 0, 1
    veh0 = 2
    dem0 = veh0 + A
    g = MinCostFlow(dem0 + len(keys))
    for i in range(A):
        g.add_edge(src, veh0 + i, 1, 0.0)
    edge_of: dict[int, tuple[int, int]] = {}
    for k, key in enumerate(keys):
        j0 = groups[key][0]
        need = len(groups[key])
        for i in range(A):
            c = prob.cost(i, j0)
            if not math.isinf(c):
                edge_of[g.add_edge(veh0 + i, dem0 + k, 1, c)] = (i, k)
        g.add_edge(src, dem0 + k, need, prob.unserved_cost(j0))   # karşılanamadı
        g.add_edge(dem0 + k, sink, need, 0.0)
    g.solve(src, sink, S)
    pairs = []
    filled = {k: 0 for k in range(len(keys))}
    for e, (i, k) in sorted(edge_of.items()):
        if g.cap[e] == 0:                 # akış geçmiş: araç i bu talebe atandı
            pairs.append((i, groups[keys[k]][filled[k]]))
            filled[k] += 1
    return pairs


class MinCostFlowPolicy(Policy):
    """P3: Bütün araç tipleri tek akış ağında; çok araçlı talepler kapasiteli düğüm."""
    name = "p3"
    description = "Min-cost flow: ardışık en kısa yollarla optimal toplu atama"

    def decide(self, sim) -> list[tuple[int, int]]:
        prob = build_problem(sim)
        return prob.decisions(solve_mincostflow(prob))
