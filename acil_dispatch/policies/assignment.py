"""Toplu atama problemi: her karar anında bekleyen bütün slotlar ile atanabilir
bütün araçlar arasında en iyi eşleştirme.

Açgözlü politikalar (P0, P1) olayları sırayla ele alır ve her slota o an en
yakın aracı verir; bir aracın başka bir olay için çok daha değerli
olabileceğini görmez. Buradaki politikalar aynı anı tek bir optimizasyon
problemi olarak çözer.

Problem
-------
Her açık olay, eksik gereksinimi kadar *slot* üretir: (olay, araç tipi).
Aracın slota maliyeti, önceliğe göre ağırlıklı varış süresidir:

    c(v, s) = w(öncelik_s) · ETA(v, olay_s)

Araç sayısı yetmezse bazı slotlar boş kalır; boş kalan slotun cezası
``w · BEKLEME_CEZASI_S``tir. Böylece çözücü "en ucuz slotları doldurup kritik
olayı boş bırakmak" yerine önce yüksek öncelikli slotları doldurur.

P2 (Hungarian) ve P3 (min-cost flow) bu toplam maliyeti tam olarak (optimal)
en aza indirir. P4 (koordinasyonlu) ise amaç fonksiyonunu değiştirir: olay
başına *son* aracın varışını (ekibin tamamlanma anını) cezalandırır.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..model import VehicleKind

# Öncelik ağırlıkları: her seviye bir öncekinin iki katı önemli.
PRIORITY_WEIGHT = {1: 1.0, 2: 2.0, 3: 4.0, 4: 8.0}
# Boş bırakılan slotun cezası (saniye cinsinden "eşdeğer bekleme").
UNSERVED_PENALTY_S = 3600.0


@dataclass
class Slot:
    incident_id: int
    kind: VehicleKind
    priority: int
    weight: float


@dataclass
class AssignmentProblem:
    """Bir karar anının anlık görüntüsü."""
    vehicles: list                      # Vehicle nesneleri
    slots: list[Slot]
    eta: list[list[float]]              # eta[i][j]: araç i → slot j olayı (s); tip uymuyorsa inf
    penalty_s: float = UNSERVED_PENALTY_S
    incidents: dict = field(default_factory=dict)   # olay id → Incident
    # Olaya daha önce gönderilmiş, henüz varmamış araçların en geç varışına kalan süre (s).
    # P4 için: ekip en erken bu anda tamamlanabilir; olmayan olay için 0.
    floor: dict = field(default_factory=dict)

    def cost(self, i: int, j: int) -> float:
        e = self.eta[i][j]
        return math.inf if math.isinf(e) else self.slots[j].weight * e

    def unserved_cost(self, j: int) -> float:
        return self.slots[j].weight * self.penalty_s

    def total_cost(self, pairs: list[tuple[int, int]]) -> float:
        """Ağırlıklı varış süreleri toplamı + boş slot cezaları."""
        served = {j for _, j in pairs}
        return (sum(self.cost(i, j) for i, j in pairs)
                + sum(self.unserved_cost(j) for j in range(len(self.slots)) if j not in served))

    def decisions(self, pairs: list[tuple[int, int]]) -> list[tuple[int, int]]:
        return [(self.vehicles[i].id, self.slots[j].incident_id) for i, j in pairs]


def build_problem(sim, penalty_s: float = UNSERVED_PENALTY_S) -> AssignmentProblem:
    incidents = sim.open_incidents()
    slots: list[Slot] = []
    for inc in incidents:
        w = PRIORITY_WEIGHT.get(inc.priority, 1.0)
        for kind, missing in sorted(inc.open_slots().items(), key=lambda kv: kv[0].value):
            slots.extend(Slot(inc.id, kind, inc.priority, w) for _ in range(missing))
    kinds = {s.kind for s in slots}
    vehicles = sorted((v for v in sim.assignable_vehicles() if v.kind in kinds), key=lambda v: v.id)
    node = {inc.id: inc.node for inc in incidents}
    cache: dict = {}
    eta = []
    for v in vehicles:
        row = []
        for s in slots:
            if s.kind != v.kind:
                row.append(math.inf)
                continue
            key = (v.id, s.incident_id)
            if key not in cache:
                cache[key] = sim.eta(v, node[s.incident_id])
            row.append(cache[key])
        eta.append(row)
    floor = {}
    for inc in incidents:
        rem = [sim.vehicles[vid].trip.end_time - sim.now
               for ids in inc.assigned.values() for vid in ids
               if sim.vehicles[vid].state.name == "DISPATCHED" and sim.vehicles[vid].trip is not None]
        if rem:
            floor[inc.id] = max(0.0, max(rem))
    return AssignmentProblem(vehicles, slots, eta, penalty_s, {i.id: i for i in incidents}, floor)
