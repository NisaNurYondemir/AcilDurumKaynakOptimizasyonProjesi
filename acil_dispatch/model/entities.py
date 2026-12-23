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
    TRANSPORTING = "Hastaneye nakil"   # ambulans: hasta araçta, hastaneye gidiyor
    AT_HOSPITAL = "Hastanede"          # ambulans: hasta devri (veya devir sırası)
    PATROLLING = "Devriyede"           # polis: görev yokken bölgesinde dolaşıyor

    @property
    def assignable(self) -> bool:
        # v1'de yalnızca IDLE araç atanabiliyordu ve kuyruk ancak araç
        # merkeze varınca boşalıyordu. v2'de dönüş yolundaki ve devriyedeki
        # araç da atanır; hasta taşıyan ambulans atanamaz.
        return self in (VehicleState.IDLE, VehicleState.RETURNING, VehicleState.PATROLLING)

    @property
    def busy(self) -> bool:
        """Kullanım oranına sayılan durum: görevde (boşta ve devriye hariç)."""
        return self not in (VehicleState.IDLE, VehicleState.PATROLLING)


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
    # Aracın ``path[0]`` düğümünde olacağı (en erken yola çıkabileceği) an. Hareket
    # saatinden önce olabilir: çıkış hazırlığı ve devriye molası bu arada geçer.
    ready: float | None = None

    @classmethod
    def build(cls, path: list, start_time: float, edge_time, ready: float | None = None) -> "Trip":
        times = [start_time]
        for u, v in zip(path, path[1:]):
            times.append(times[-1] + edge_time(u, v))
        return cls(path=path, times=times, ready=start_time if ready is None else ready)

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
    _trip_end: tuple | None = None   # (olay türü, amaç, veri): yolculuk bitince ne olacak

    def position(self, now: float) -> tuple[int, float]:
        """(rota başlangıç düğümü, o düğümde olunacak zaman)."""
        if self.trip is None or self.state in (VehicleState.IDLE, VehicleState.ON_SCENE,
                                               VehicleState.AT_HOSPITAL):
            return self.node, now
        if now <= self.trip.times[0]:
            # Yolculuk henüz başlamadı. Araç ya başlangıç düğümünde bekliyor (devriye
            # molası, çıkış hazırlığı) ve hemen çıkabilir, ya da önceki kenarın
            # üstünde ve o düğüme ``ready`` anında varacak.
            ready = self.trip.ready if self.trip.ready is not None else self.trip.times[0]
            return self.trip.path[0], max(now, ready)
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
    # Gerçekçi davranışlar (Faz 2). Varsayılanlar eski senaryoları değiştirmez.
    transport_prob: float = 0.0   # hastanın hastaneye taşınma olasılığı
    specialty: str | None = None  # gereken hastane birimi (travma, yanik, ...)
    escalation_prob: float = 0.0  # ekip varınca olayın büyüme olasılığı
    escalation_add: tuple = ()    # büyürse eklenen araçlar: ((VehicleKind, adet), ...)


@dataclass
class Hospital:
    """Acil servis. ``capacity`` aynı anda hasta devralabilen ambulans sayısıdır.

    Kapasite doluysa ambulans sırada bekler (gerçek hayattaki "hasta devir
    gecikmesi"). Bu süre boyunca ambulans başka çağrıya gidemez.
    """
    id: int
    name: str
    node: int
    capacity: int = 2
    specialties: tuple = ()
    busy: int = 0
    queue: list = field(default_factory=list)   # devir için bekleyen araç id'leri
    handovers: int = 0
    wait_total: float = 0.0

    def treats(self, specialty: str | None) -> bool:
        return specialty is None or specialty in self.specialties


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
    transport: bool = False                              # hasta hastaneye taşınacak mı
    specialty: str | None = None
    escalates: bool = False                              # ekip varınca olay büyüyecek mi
    escalated_at: float | None = None
    hospital_id: int | None = None
    hospital_arrival: float | None = None                # hastanın hastaneye vardığı an
    work_started: float | None = None                    # olay yerindeki işin başladığı an
    partial: bool = False                                # iş eksik ekiple başladı
    partial_due: float | None = None                     # eksik ekiple başlama süresinin dolacağı an
    req_log: list = field(default_factory=list)          # [(zaman, gereksinimler)]: büyüme/eksik ekip geçmişi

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
        """Gereken araç kümesinin tamamının olay yerine vardığı an.

        Eksik ekiple başlanan olayda ekip hiç tamamlanmamıştır: sonsuz.
        """
        if self.partial or len(self.arrivals) < self.total_required:
            return math.inf
        return max(self.arrivals.values())

    def __str__(self) -> str:
        return f"Olay#{self.id} {self.type_name} ({PRIORITY_NAMES.get(self.priority, '?')})"
