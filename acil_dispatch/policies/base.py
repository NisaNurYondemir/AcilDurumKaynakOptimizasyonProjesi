"""Atama politikası arayüzü.

Bir politika, simülasyonun anlık durumuna bakıp ``(araç id, olay id)``
çiftlerinden oluşan bir liste döndürür. Motor her durum değişikliğinde
(yeni çağrı, araçların serbest kalması) politikayı çağırır.

Politika şunları kullanabilir:
    sim.now                       şimdiki zaman (s)
    sim.open_incidents()          eksik gereksinimi olan olaylar
    sim.assignable_vehicles(kind) boşta veya dönüş yolundaki araçlar
    sim.eta(vehicle, node)        varış süresi tahmini (s)
"""
from __future__ import annotations

from abc import ABC, abstractmethod


class Policy(ABC):
    name: str = "base"
    description: str = ""

    @abstractmethod
    def decide(self, sim) -> list[tuple[int, int]]:
        ...
