"""Olay güdümlü (discrete-event) simülasyon motoru.

Motor yalnızca olayları işler ve durumu tutar; "hangi araç hangi olaya"
kararını her seferinde dışarıdan verilen bir politikaya sorar. Böylece
P0..P4 politikaları aynı çağrı dizisinde birebir karşılaştırılabilir.

Olay türleri:
    CALL       yeni çağrı gelir
    ARRIVE     araç olay yerine varır
    CLEAR      olay yerindeki iş biter, araçlar serbest kalır
    HOME       araç istasyonuna döner

Yeniden yönlendirilen bir aracın eski ARRIVE/HOME olayı kuyrukta kalır;
olaylar aracın yolculuk sıra numarasını (``seq``) taşır, eskiyenler atlanır.

Olay yerindeki iş kuralı: iş, gereken araç kümesinin *tamamı* varınca
başlar ve ``service_time`` sürer. Bu kural koordinasyonu ölçülebilir kılar:
bir aracın geç kalması bütün ekibi meşgul tutar.
"""
from __future__ import annotations

import heapq
import math
import time
from collections import defaultdict
from dataclasses import dataclass, field

import networkx as nx

from ..model import Incident, Trip, Vehicle, VehicleKind, VehicleState
from ..network import TravelTimeOracle
from .scenario import CallSpec, ScenarioConfig, place_stations


@dataclass(order=True)
class _Event:
    time: float
    seq: int
    kind: str = field(compare=False)
    data: dict = field(compare=False, default_factory=dict)


class Simulation:
    def __init__(self, g: nx.DiGraph, cfg: ScenarioConfig, calls: list[CallSpec], policy,
                 oracle: TravelTimeOracle | None = None, horizon_extra_h: float = 6.0,
                 log: bool = False, record: bool = False):
        self.g = g
        self.cfg = cfg
        self.policy = policy
        self.oracle = oracle or TravelTimeOracle(g)
        self.now = 0.0
        self.end_time = cfg.duration_s + horizon_extra_h * 3600.0
        self.types = {t.name: t for t in cfg.incident_types}
        self.vehicles: dict[int, Vehicle] = {}
        self.incidents: dict[int, Incident] = {}
        self._queue: list[_Event] = []
        self._eseq = 0
        self._trip_seq: dict[int, int] = defaultdict(int)
        self.log_enabled = log
        self.log: list[str] = []
        self.decision_times: list[float] = []   # politikanın her kararı (s)
        self.dispatch_count = 0
        self.reroute_count = 0
        # Arayüz için kayıt (bkz. sim/trace.py). Kapalıyken maliyeti yok.
        self.record = record
        self.trips_log: list[tuple] = []    # (araç, olay|None, yol, zamanlar)
        self.state_log: list[tuple] = []    # (zaman, araç, durum adı)
        self.event_log: list[tuple] = []    # (zaman, tür, araç|None, olay|None)

        for node, spec in place_stations(g, cfg.stations):
            for kind, n in spec.vehicles.items():
                for _ in range(n):
                    vid = len(self.vehicles) + 1
                    self.vehicles[vid] = Vehicle(id=vid, kind=kind, home_node=node, node=node)
        for c in calls:
            self._push(c.time, "CALL", call=c)

    # ------------------------------------------------------------ yardımcılar
    def _push(self, t: float, kind: str, **data) -> None:
        heapq.heappush(self._queue, _Event(t, self._eseq, kind, data))
        self._eseq += 1

    def _say(self, msg: str) -> None:
        if self.log_enabled:
            self.log.append(f"[{self.now / 60:7.2f} dk] {msg}")

    def _rec(self, kind: str, vid: int | None = None, iid: int | None = None) -> None:
        if self.record:
            self.event_log.append((self.now, kind, vid, iid))

    def _rec_trip(self, v: Vehicle) -> None:
        if self.record and v.trip is not None:
            self.trips_log.append((v.id, v.incident_id, list(v.trip.path), list(v.trip.times)))

    def _set_state(self, v: Vehicle, state: VehicleState) -> None:
        busy_before = v.state != VehicleState.IDLE
        busy_after = state != VehicleState.IDLE
        if busy_after and not busy_before:
            v._busy_since = self.now
        elif busy_before and not busy_after and v._busy_since is not None:
            v.busy_time += self.now - v._busy_since
            v._busy_since = None
        v.state = state
        if self.record:
            self.state_log.append((self.now, v.id, state.name))

    # --------------------------------------------- politikaların kullandığı API
    def open_incidents(self) -> list[Incident]:
        """Eksik gereksinimi olan olaylar, geliş sırasına göre."""
        return sorted((i for i in self.incidents.values()
                       if i.resolved_at is None and not i.fully_assigned),
                      key=lambda i: (i.created, i.id))

    def assignable_vehicles(self, kind: VehicleKind | None = None) -> list[Vehicle]:
        return [v for v in self.vehicles.values()
                if v.state.assignable and (kind is None or v.kind == kind)]

    def eta(self, v: Vehicle, node) -> float:
        """Aracın şu andan itibaren ``node``'a varış süresi (s)."""
        start, t_start = v.position(self.now)
        return (t_start - self.now) + self.oracle.time(start, node)

    # ------------------------------------------------------------- ana döngü
    def run(self) -> "Simulation":
        while self._queue:
            ev = heapq.heappop(self._queue)
            if ev.time > self.end_time:
                break
            self.now = ev.time
            changed = getattr(self, f"_on_{ev.kind.lower()}")(**ev.data)
            if changed:
                self._dispatch()
        # Simülasyon bitişinde açık kalan meşguliyet sürelerini kapat.
        for v in self.vehicles.values():
            if v._busy_since is not None:
                v.busy_time += self.now - v._busy_since
                v._busy_since = None
        return self

    def _dispatch(self) -> None:
        if not self.open_incidents() or not self.assignable_vehicles():
            return
        t0 = time.perf_counter()
        decisions = self.policy.decide(self)
        self.decision_times.append(time.perf_counter() - t0)
        for vid, iid in decisions:
            self._assign(self.vehicles[vid], self.incidents[iid])

    def _assign(self, v: Vehicle, inc: Incident) -> None:
        if not v.state.assignable:
            raise ValueError(f"{v} atanabilir değil")
        if inc.open_slots().get(v.kind, 0) <= 0:
            raise ValueError(f"{inc} için {v.kind.value} gereksinimi yok")
        rerouted = v.state == VehicleState.RETURNING
        if rerouted:
            self.reroute_count += 1
        start, t_start = v.position(self.now)
        path = self.oracle.path(start, inc.node)
        if not path:
            raise RuntimeError(f"{start} → {inc.node} yolu yok")
        v.trip = Trip.build(path, t_start, self.oracle.edge_time)
        v.incident_id = inc.id
        self._set_state(v, VehicleState.DISPATCHED)
        self._rec_trip(v)
        self._rec("REROUTE" if rerouted else "ASSIGN", v.id, inc.id)
        inc.assigned.setdefault(v.kind, []).append(v.id)
        if inc.first_dispatch is None:
            inc.first_dispatch = self.now
        self._trip_seq[v.id] += 1
        self._push(v.trip.end_time, "ARRIVE", vid=v.id, iid=inc.id, seq=self._trip_seq[v.id])
        self.dispatch_count += 1
        self._say(f"{v} → {inc}, tahmini varış {(v.trip.end_time - self.now) / 60:.1f} dk")

    # --------------------------------------------------------- olay işleyiciler
    def _on_call(self, call: CallSpec) -> bool:
        itype = self.types[call.type_name]
        iid = len(self.incidents) + 1
        inc = Incident(id=iid, type_name=call.type_name, node=call.node, priority=call.priority,
                       created=self.now, requirements=dict(itype.requirements),
                       service_time=call.service_time)
        self.incidents[iid] = inc
        self._rec("CALL", None, iid)
        self._say(f"Yeni çağrı: {inc}")
        return True

    def _on_arrive(self, vid: int, iid: int, seq: int) -> bool:
        if seq != self._trip_seq[vid]:
            return False  # araç yolda başka bir göreve yönlendirilmiş
        v, inc = self.vehicles[vid], self.incidents[iid]
        v.node = inc.node
        v.trip = None
        self._set_state(v, VehicleState.ON_SCENE)
        inc.arrivals[vid] = self.now
        self._rec("ARRIVE", vid, iid)
        self._say(f"{v} olay yerinde: {inc}")
        if len(inc.arrivals) == inc.total_required:
            self._push(self.now + inc.service_time, "CLEAR", iid=iid)
        return False

    def _on_clear(self, iid: int) -> bool:
        inc = self.incidents[iid]
        inc.resolved_at = self.now
        self._rec("CLEAR", None, iid)
        self._say(f"Olay kapandı: {inc}")
        for vid in inc.arrivals:
            v = self.vehicles[vid]
            v.incident_id = None
            path = self.oracle.path(v.node, v.home_node)
            v.trip = Trip.build(path, self.now, self.oracle.edge_time)
            self._set_state(v, VehicleState.RETURNING)
            self._rec_trip(v)
            self._trip_seq[vid] += 1
            self._push(v.trip.end_time, "HOME", vid=vid, seq=self._trip_seq[vid])
        return True  # dönen araçlar artık atanabilir

    def _on_home(self, vid: int, seq: int) -> bool:
        if seq != self._trip_seq[vid]:
            return False
        v = self.vehicles[vid]
        v.node = v.home_node
        v.trip = None
        self._set_state(v, VehicleState.IDLE)
        self._rec("HOME", vid, None)
        return False  # zaten RETURNING iken atanabilirdi; yeni bir fırsat yok
