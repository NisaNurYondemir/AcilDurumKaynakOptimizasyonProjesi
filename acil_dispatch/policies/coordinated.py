"""P4: Koordinasyonlu atama, tamsayılı doğrusal program (ILP) ve kendi
dal-sınır (branch and bound) çözücümüz.

P2 ve P3 her slotu ayrı ayrı değerlendirir: yangına itfaiyeyi 3 dakikada,
ambulansı 15 dakikada gönderip toplamda iyi görünebilir. Oysa olay yerindeki
iş, ekibin tamamı varınca başlar; ekibin tamamlanma anını *son* gelen araç
belirler. P4 bunu amaç fonksiyonuna koyar.

ILP formülasyonu
----------------
    x[v,s] ∈ {0,1}   araç v slot s'ye atanır
    y[s]   ∈ {0,1}   slot s boş kalır
    T[i]   ≥ 0       olay i'nin ekibinin tamamlanma süresi

    min  Σ_i W_i·T_i  +  λ·Σ_{v,s} w_s·ETA[v,s]·x[v,s]  +  Σ_s w_s·CEZA·y[s]
    öyle ki
         Σ_v x[v,s] + y[s] = 1                 her slot ya dolar ya boş kalır
         Σ_s x[v,s] ≤ 1                        her araç en fazla bir slota
         T_i ≥ ETA[v,s]·x[v,s]   (s ∈ i)       T_i = olaya son varan aracın süresi
         T_i ≥ F_i                             olaya önceden gönderilmiş, yoldaki araçların varışı
         x[v,s] = 0   tip uyumsuzsa

``max`` içeren amaç doğrusal değildir; T_i yardımcı değişkeni ve üçüncü
kısıt onu doğrusallaştırır. λ küçük bir ikincil ağırlıktır: darboğaz aynı
kaldığında toplam yolu kısaltan çözümü seçer.

Çözücü
------
Tarayıcıda (Pyodide) genel bir ILP çözücüsü yok ve atama her olayda birkaç
milisaniyede yapılmalı. Bu yüzden probleme özel bir dal-sınır yazdık:

* Dallanma: olaylar öncelik sırasıyla ele alınır; her olay için her araç
  tipinden "hangi araç alt kümesi gitsin" seçenekleri üretilir (en yakın K
  aday arasından, eksik kalma dahil) ve ucuzdan pahalıya denenir.
* Sınır: kalan her olay için, araç çakışması yok sayılarak hesaplanan en
  iyi maliyet (gevşetme) toplanır; bu alt sınır gerçek maliyeti asla aşmaz.
  Mevcut maliyet + alt sınır ≥ en iyi çözüm ise dal budanır.
* Başlangıç çözümü: P2 (Hungarian) sonucu; böylece budama ilk andan güçlü.
* Düğüm sınırı aşılırsa o ana kadarki en iyi çözüm kullanılır (her zaman
  geçerli bir atama) ve bu durum sayılır.

Testler, küçük rastgele örneklerde bu çözücünün SciPy'nin MILP çözücüsüyle
(HiGHS) aynı optimum değeri bulduğunu doğrular.
"""
from __future__ import annotations

import itertools
import math

from .assignment import AssignmentProblem, build_problem
from .base import Policy
from .hungarian import solve_hungarian

LAMBDA = 0.1


class _Incident:
    __slots__ = ("id", "weight", "groups")

    def __init__(self, iid, weight):
        self.id = iid
        self.weight = weight
        self.groups: list[tuple[list[int], list[int]]] = []   # (slot indeksleri, aday araçlar)


def objective(prob: AssignmentProblem, pairs: list[tuple[int, int]], lam: float = LAMBDA) -> float:
    """ILP amaç fonksiyonu (darboğaz + λ·toplam + boş slot cezası)."""
    served = {j: i for i, j in pairs}
    by_inc: dict[int, list[int]] = {}
    for j, s in enumerate(prob.slots):
        by_inc.setdefault(s.incident_id, []).append(j)
    total = 0.0
    for iid, js in by_inc.items():
        w = prob.slots[js[0]].weight
        etas = [prob.eta[served[j]][j] for j in js if j in served]
        total += w * max(etas + [prob.floor.get(iid, 0.0)])
        total += sum(lam * w * prob.eta[served[j]][j] for j in js if j in served)
        total += sum(prob.unserved_cost(j) for j in js if j not in served)
    return total


class CoordinatedSolver:
    def __init__(self, prob: AssignmentProblem, lam: float = LAMBDA, extra_candidates: int = 3,
                 node_limit: int = 20000):
        self.prob = prob
        self.lam = lam
        self.extra = extra_candidates      # K = eksik + extra (None: bütün adaylar, tam arama)
        self.node_limit = node_limit
        self.nodes = 0
        self.hit_limit = False

    def _incidents(self) -> list[_Incident]:
        prob = self.prob
        by: dict[int, _Incident] = {}
        groups: dict[tuple, list[int]] = {}
        for j, s in enumerate(prob.slots):
            by.setdefault(s.incident_id, _Incident(s.incident_id, s.weight))
            groups.setdefault((s.incident_id, s.kind), []).append(j)
        for (iid, _), js in groups.items():
            cands = [i for i in range(len(prob.vehicles)) if not math.isinf(prob.eta[i][js[0]])]
            cands.sort(key=lambda i: (prob.eta[i][js[0]], i))
            if self.extra is not None:
                cands = cands[: len(js) + self.extra]
            by[iid].groups.append((js, cands))
        order = sorted(by.values(), key=lambda x: (-x.weight, x.id))
        return order

    def _options(self, inc: _Incident, used: set) -> list[tuple[float, list[tuple[int, int]]]]:
        """Olayın bütün geçerli seçenekleri: (maliyet, [(araç, slot)])."""
        prob = self.prob
        per_group = []
        for js, cands in inc.groups:
            free = [i for i in cands if i not in used]
            opts = []
            for m in range(min(len(js), len(free)), -1, -1):
                for combo in itertools.combinations(free, m):
                    opts.append(combo)
            per_group.append((js, opts))
        out = []
        for choice in itertools.product(*(opts for _, opts in per_group)):
            vehicles = [i for combo in choice for i in combo]
            if len(vehicles) != len(set(vehicles)):
                continue
            pairs, etas, cost = [], [], 0.0
            for (js, _), combo in zip(per_group, choice):
                for k, i in enumerate(combo):
                    pairs.append((i, js[k]))
                    e = prob.eta[i][js[k]]
                    etas.append(e)
                    cost += self.lam * inc.weight * e
                cost += (len(js) - len(combo)) * inc.weight * prob.penalty_s
            cost += inc.weight * max(etas + [prob.floor.get(inc.id, 0.0)])
            out.append((cost, pairs))
        out.sort(key=lambda x: x[0])
        return out

    def solve(self) -> list[tuple[int, int]]:
        prob = self.prob
        if not prob.slots or not prob.vehicles:
            return []
        incs = self._incidents()
        # Alt sınır: her olay tek başına, çakışma yok sayılarak (gevşetme).
        lb = [self._options(inc, set())[0][0] for inc in incs]
        suffix = [0.0] * (len(incs) + 1)
        for k in range(len(incs) - 1, -1, -1):
            suffix[k] = suffix[k + 1] + lb[k]
        start = solve_hungarian(prob)
        self.best_pairs = start
        self.best = objective(prob, start, self.lam)
        self._dfs(incs, 0, set(), [], 0.0, suffix)
        return self.best_pairs

    def _dfs(self, incs, k, used, pairs, cost, suffix) -> None:
        if self.nodes >= self.node_limit:
            self.hit_limit = True
            return
        self.nodes += 1
        if cost + suffix[k] >= self.best - 1e-9:
            return                                    # budama
        if k == len(incs):
            self.best, self.best_pairs = cost, list(pairs)
            return
        for c, opt in self._options(incs[k], used):
            if cost + c + suffix[k + 1] >= self.best - 1e-9:
                break                                 # seçenekler sıralı: kalanlar da kötü
            for i, _ in opt:
                used.add(i)
            pairs.extend(opt)
            self._dfs(incs, k + 1, used, pairs, cost + c, suffix)
            del pairs[len(pairs) - len(opt):]
            for i, _ in opt:
                used.discard(i)


class CoordinatedPolicy(Policy):
    """P4: Olay başına ekibin tamamlanma süresini en aza indiren koordinasyonlu atama."""
    name = "p4"
    description = "ILP (dal-sınır): ekibin tamamlanma süresini en aza indiren koordinasyonlu atama"

    def __init__(self):
        self.limit_hits = 0
        self.nodes = 0

    def decide(self, sim) -> list[tuple[int, int]]:
        prob = build_problem(sim)
        solver = CoordinatedSolver(prob)
        pairs = solver.solve()
        self.nodes += solver.nodes
        self.limit_hits += solver.hit_limit
        return prob.decisions(pairs)
