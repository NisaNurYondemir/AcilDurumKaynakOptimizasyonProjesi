"""P2: Hungarian (Kuhn-Munkres) algoritması ile optimal toplu atama.

Uygulama: Jonker-Volgenant tarzı en kısa artıran yol sürümü, O(n³).
Satır potansiyelleri u ve sütun potansiyelleri v tutulur; her satır için
indirgenmiş maliyetler (c - u - v ≥ 0) üzerinde Dijkstra benzeri bir arama
yapılıp eşleşme bir artıran yol boyunca büyütülür. Potansiyeller her adımda
indirgenmiş maliyetleri negatif olmayan tutar; bu, algoritmanın doğruluğunun
özüdür (LP ikilliği: u, v ikil değişkenlerdir).

Dikdörtgen ve "boş kalabilir" problem, kare bir matrise genişletilir:

                 slotlar (S)          araç boşta (A)
    araçlar (A)  [ w·ETA          |   0 ... 0        ]
    sahte (S)    [ ceza (köşegen) |   0 ... 0        ]

Sahte satır j yalnızca slot j'ye, slotun boş kalma cezasıyla bağlanır.
"""
from __future__ import annotations

import math

from .assignment import AssignmentProblem, build_problem
from .base import Policy

BIG = 1e15  # "bağlantı yok" (inf) yerine; aritmetik taşmasın diye sonlu


def hungarian(cost: list[list[float]]) -> list[int]:
    """Kare maliyet matrisi için en küçük toplamlı eşleşme.

    Döndürür: ``assign[i]`` = i. satıra atanan sütun.
    """
    n = len(cost)
    if n == 0:
        return []
    INF = math.inf
    u = [0.0] * (n + 1)          # satır potansiyelleri (1 tabanlı)
    v = [0.0] * (n + 1)          # sütun potansiyelleri
    p = [0] * (n + 1)            # p[j]: sütun j'ye eşlenmiş satır (0 = yok)
    way = [0] * (n + 1)
    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = [INF] * (n + 1)
        used = [False] * (n + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = INF
            j1 = 0
            row = cost[i0 - 1]
            ui0 = u[i0]
            for j in range(1, n + 1):
                if not used[j]:
                    cur = row[j - 1] - ui0 - v[j]
                    if cur < minv[j]:
                        minv[j] = cur
                        way[j] = j0
                    if minv[j] < delta:
                        delta = minv[j]
                        j1 = j
            for j in range(n + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:                      # artıran yol boyunca eşleşmeyi çevir
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    assign = [0] * n
    for j in range(1, n + 1):
        if p[j]:
            assign[p[j] - 1] = j - 1
    return assign


def solve_hungarian(prob: AssignmentProblem) -> list[tuple[int, int]]:
    """(araç indeksi, slot indeksi) çiftleri; optimal toplam maliyet."""
    A, S = len(prob.vehicles), len(prob.slots)
    if A == 0 or S == 0:
        return []
    n = A + S
    cost = [[0.0] * n for _ in range(n)]
    for i in range(A):
        for j in range(S):
            c = prob.cost(i, j)
            cost[i][j] = BIG if math.isinf(c) else c
    for k in range(S):
        row = cost[A + k]
        for j in range(S):
            row[j] = prob.unserved_cost(k) if j == k else BIG
    assign = hungarian(cost)
    return [(i, assign[i]) for i in range(A)
            if assign[i] < S and cost[i][assign[i]] < BIG]


class HungarianPolicy(Policy):
    """P2: Her karar anında bekleyen slotlar ile araçlar arasında optimal eşleşme."""
    name = "p2"
    description = "Hungarian: ağırlıklı toplam varış süresi en küçük toplu atama"

    def decide(self, sim) -> list[tuple[int, int]]:
        prob = build_problem(sim)
        return prob.decisions(solve_hungarian(prob))
