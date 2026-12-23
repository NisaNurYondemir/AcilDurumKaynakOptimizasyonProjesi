"""Simülasyonun veri yapıları.

v1'de tek tip araç ve "bir çağrıya bir araç" vardı. v2'de her olay bir
*gereksinim vektörü* taşır (ör. yangın = {"fire": 2, "ambulance": 1}) ve
bir olaya birden çok araç atanabilir. Faz 1'de yalnızca ambulans tanımlı
olsa da yapı çok tipli çalışacak şekilde kuruldu.
"""
from __future__ import annotations

import bisect
import math
from dataclasses import dataclass, field
from enum import Enum


class VehicleKind(str, Enum):
    AMBULANCE = "ambulance"
    FIRE = "fire"
    POLICE = "police"


class VehicleState(str, Enum):
    IDLE = "Boşta"
    DISPATCHED = "Yolda"
    ON_SCENE = "Olay yerinde"
    RETURNING = "Dönüyor"

    @property
    def assignable(self) -> bool:
        # v1'de yalnızca IDLE araç atanabiliyordu ve kuyruk ancak araç
        # merkeze varınca boşalıyordu. v2'de dönüş yolundaki araç da atanır.
        return self in (VehicleState.IDLE, VehicleState.RETURNING)


PRIORITY_NAMES = {1: "Düşük", 2: "Orta", 3: "Yüksek", 4: "Kritik"}


@dataclass
class Trip:
    """Bir aracın düğüm düğüm ilerlediği yolculuk.

    ``times[i]`` aracın ``path[i]`` düğümüne vardığı mutlak simülasyon
    zamanıdır (s). Yolculuk ortasında yeniden yönlendirme için aracın
    "bir sonraki düğümü" ve oraya varış zamanı buradan okunur.
    """
    path: list
    times: list[float]

    @classmethod
    def build(cls, path: list, start_time: float, edge_time) -> "Trip":
        times = [start_time]
        for u, v in zip(path, path[1:]):
            times.append(times[-1] + edge_time(u, v))
        return cls(path=path, times=times)

    @property
    def end_time(self) -> float:
        return self.times[-1]

    def next_stop(self, now: float) -> tuple:
        """``now`` anında aracın ulaşacağı ilk düğüm ve oraya varış zamanı.

        Araç kenar ortasında geri dönemez (U dönüşü yok sayılır); önce
        bulunduğu kenarın ucuna gider, yeni rota oradan başlar.
        """
        i = bisect.bisect_left(self.times, now)
        if i >= len(self.path):
            return self.path[-1], self.times[-1]
        return self.path[i], self.times[i]


@dataclass
class Vehicle:
    id: int
    kind: VehicleKind
    home_node: int
    node: int                      # son bilinen düğüm (durağan iken konum)
    state: VehicleState = VehicleState.IDLE
    trip: Trip | None = None
    incident_id: int | None = None
    busy_time: float = 0.0         # kullanım oranı için: görevde geçen süre
    _busy_since: float | None = None

    def position(self, now: float) -> tuple[int, float]:
        """(rota başlangıç düğümü, o düğümde olunacak zaman)."""
        if self.trip is None or self.state in (VehicleState.IDLE, VehicleState.ON_SCENE):
            return self.node, now
        return self.trip.next_stop(now)

    def __str__(self) -> str:
        return f"{self.kind.value}#{self.id} [{self.state.value}]"


@dataclass(frozen=True)
class IncidentType:
    name: str
    requirements: dict            # {VehicleKind: adet}
    priority_weights: tuple       # öncelik 1..4 için olasılıklar
    weight: float = 1.0           # olay karışımındaki payı
    service_mean_min: float = 20.0
    service_sd_min: float = 8.0


@dataclass
class Incident:
    id: int
    type_name: str
    node: int
    priority: int
    created: float
    requirements: dict                                   # {VehicleKind: adet}
    assigned: dict = field(default_factory=dict)         # {VehicleKind: [araç id]}
    arrivals: dict = field(default_factory=dict)         # {araç id: varış zamanı}
    first_dispatch: float | None = None
    resolved_at: float | None = None
    service_time: float = 0.0                            # olay yerinde süre (s)
    manual: bool = False                                 # kullanıcının elle eklediği çağrı

    def open_slots(self) -> dict:
        """Henüz araç atanmamış gereksinimler: {tip: eksik adet}."""
        out = {}
        for kind, need in self.requirements.items():
            missing = need - len(self.assigned.get(kind, []))
            if missing > 0:
                out[kind] = missing
        return out

    @property
    def fully_assigned(self) -> bool:
        return not self.open_slots()

    @property
    def total_required(self) -> int:
        return sum(self.requirements.values())

    @property
    def first_arrival(self) -> float:
        return min(self.arrivals.values(), default=math.inf)

    @property
    def full_team_arrival(self) -> float:
        """Gereken araç kümesinin tamamının olay yerine vardığı an."""
        if len(self.arrivals) < self.total_required:
            return math.inf
        return max(self.arrivals.values())

    def __str__(self) -> str:
        return f"Olay#{self.id} {self.type_name} ({PRIORITY_NAMES.get(self.priority, '?')})"
