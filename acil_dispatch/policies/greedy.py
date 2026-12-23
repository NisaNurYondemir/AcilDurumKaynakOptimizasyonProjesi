"""Açgözlü (greedy) temel politikalar.

v1'deki seçim kuralı hatalıydı: araç adayları arasından rotası en hızlı
*hesaplanan* (``execution_time``) araç seçiliyordu; yani seçimi araca olan
uzaklık değil, bilgisayarın o anki zamanlama gürültüsü belirliyordu.
P0 aynı fikrin doğru hali: tahmini varış süresi en kısa olan araç.
"""
from __future__ import annotations

import math

from .base import Policy


class NearestVehicle(Policy):
    """P0: Olayları geliş sırasıyla ele al, her eksik slota en yakın uygun aracı ata.

    Karmaşıklık: O(S · A) varış süresi sorgusu (S slot, A araç).
    """
    name = "p0"
    description = "Geliş sırasıyla, en kısa varış süreli araç"

    def order(self, incidents):
        return incidents  # sim.open_incidents() zaten geliş sırasında

    def decide(self, sim) -> list[tuple[int, int]]:
        used: set[int] = set()
        decisions = []
        for inc in self.order(sim.open_incidents()):
            for kind, missing in inc.open_slots().items():
                candidates = [v for v in sim.assignable_vehicles(kind) if v.id not in used]
                ranked = sorted(candidates, key=lambda v: (sim.eta(v, inc.node), v.id))
                for v in ranked[:missing]:
                    if math.isinf(sim.eta(v, inc.node)):
                        break
                    used.add(v.id)
                    decisions.append((v.id, inc.id))
        return decisions


class PriorityNearestVehicle(NearestVehicle):
    """P1: Önce yüksek öncelikli olaylar, eşitlikte önce gelen; slot başına en yakın araç."""
    name = "p1"
    description = "Öncelik sırasıyla, en kısa varış süreli araç"

    def order(self, incidents):
        return sorted(incidents, key=lambda i: (-i.priority, i.created, i.id))
