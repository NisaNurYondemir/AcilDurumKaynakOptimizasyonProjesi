"""Olay güdümlü (discrete-event) simülasyon motoru.

Motor yalnızca olayları işler ve durumu tutar; "hangi araç hangi olaya"
kararını her seferinde dışarıdan verilen bir politikaya sorar. Böylece
P0..P4 politikaları aynı çağrı dizisinde birebir karşılaştırılabilir.

Olay türleri:
    CALL       yeni çağrı gelir
    ARRIVE     araç olay yerine varır
    CLEAR      olay yerindeki iş biter, araçlar serbest kalır
    HOSPITAL   ambulans hastayla hastaneye varır (devir başlar ya da sıraya girer)
    HANDOVER   hastanede hasta devri biter, ambulans istasyona döner
    PATROL     devriyedeki polis bir devriye noktasına varır, sonrakine geçer
    HOME       araç istasyonuna döner

Araç tiplerinin yaşam döngüsü (gerçekçi davranışlar):
    ambulans  istasyon → olay → (hasta taşınacaksa) uygun hastane → devir → istasyon
    itfaiye   istasyon → olay → istasyon
    polis     devriye → olay → devriyeye devam (istasyona dönmez)

İstasyonda bekleyen araç çağrıyı alınca ``turnout_s`` kadar sonra yola
çıkar; yoldaki veya devriyedeki araç hemen yönelir. Hastanenin devir
kapasitesi doluysa ambulans sırada bekler ve bu sürede atanamaz.
Bazı olaylar ekip varınca büyür (ör. yangın yayılır) ve ek araç ister.

Trafik ve yol kapatma: ``traffic`` verilirse kenar süreleri saate göre
değişir (ana caddeler yoğun saatte ara sokaklardan çok yavaşlar); kararlar
ve rotalar o anın trafiğine göre verilir. ``close_road`` bir yolu kapatır:
rotası o yoldan geçen araçlar bir sonraki kavşakta yeni rotaya geçer.

Eksik ekip kuralı: ilk araç vardıktan (olay büyürse büyüdükten) sonra ekip ``partial_start_min``
dakika içinde tamamlanmazsa olay yerindekiler işe başlar, yoldaki diğer
araçlar geri çağrılır. Bu kural olmadan basit politikalar kilitlenebilir:
her itfaiye, ekibi eksik başka bir olayda beklerken hiçbir olay bitmez
(beklerken tutma, "hold and wait" kilitlenmesi).

Yeniden yönlendirilen bir aracın eski ARRIVE/HOME olayı kuyrukta kalır;
olaylar aracın yolculuk sıra numarasını (``seq``) taşır, eskiyenler atlanır.

Olay yerindeki iş kuralı: iş, gereken araç kümesinin *tamamı* varınca
başlar ve ``service_time`` sürer. Bu kural koordinasyonu ölçülebilir kılar:
bir aracın geç kalması bütün ekibi meşgul tutar.
"""
from __future__ import annotations

import heapq
import math
import random
import time
from collections import defaultdict
from dataclasses import dataclass, field

import networkx as nx

from ..model import Hospital, Incident, Trip, Vehicle, VehicleKind, VehicleState
from ..network import TravelTimeOracle
from ..network.shortest_path import astar, greedy_best_first, shortest_path_dijkstra
from ..network.traffic import TrafficModel, heuristic_for, restore_edge
from .scenario import CallSpec, ScenarioConfig, place_stations


# Araçların izlediği rotayı hesaplayan algoritma (v1'deki seçim menüsü).
# Atama kararı her zaman kesin varış süresiyle (kahin) verilir; seçilen
# algoritma yalnızca aracın gerçekten sürdüğü yolu belirler. Açgözlü arama
# optimal olmayan yol bulabilir: araç geç varır ve bu, metriklerde görünür.
ROUTERS = {
    "dijkstra": shortest_path_dijkstra,
    "astar": astar,
    "greedy": greedy_best_first,
}
ROUTING_CHOICES = ("oracle", "dijkstra", "astar", "greedy", "auto")


@dataclass
class TripInfo:
    """Bir yolculuğun rota hesabı: hangi algoritma, ne kadar sürdü, kaç düğüm açtı."""
    algorithm: str
    compute_ms: float
    expanded: int
    length_m: float


@dataclass(order=True)
class _Event:
    time: float
    seq: int
    kind: str = field(compare=False)
    data: dict = field(compare=False, default_factory=dict)


class Simulation:
    def __init__(self, g: nx.DiGraph, cfg: ScenarioConfig, calls: list[CallSpec], policy,
                 oracle: TravelTimeOracle | None = None, horizon_extra_h: float = 6.0,
                 log: bool = False, record: bool = False, routing: str = "oracle",
                 seed: int = 0):
        self.g = g
        self.base_g = g
        self.cfg = cfg
        self.policy = policy
        self.traffic = TrafficModel.from_config(cfg.extra.get("traffic"))
        self.weight = "travel_time"
        self._oracles: dict[str, TravelTimeOracle] = {"travel_time": oracle or TravelTimeOracle(g)}
        self._retired_searches = 0
        self.closed: dict[tuple, dict] = {}      # kapalı kenar → özgün kenar verisi
        self._closure_id: dict[tuple, int] = {}  # kapalı kenar → onu kapatan kapatmanın numarası
        self.closure_log: list[list] = []        # [u, v, başlangıç, bitiş|None, ad]
        self.closure_reroutes = 0
        # 0: her değişiklikte hemen karar (varsayılan); > 0: karar penceresi (s).
        self.decision_interval = float(cfg.extra.get("decision_interval_s", 0) or 0)
        self._decide_pending = False
        self.now = 0.0
        self.end_time = cfg.duration_s + horizon_extra_h * 3600.0
        self.types = {t.name: t for t in cfg.incident_types}
        self.vehicles: dict[int, Vehicle] = {}
        self.incidents: dict[int, Incident] = {}
        self._queue: list[_Event] = []
        self._eseq = 0
        self.processed = 0           # işlenen olay sayısı (geri sarma aynı noktayı bulsun diye)
        self._trip_seq: dict[int, int] = defaultdict(int)
        self.log_enabled = log
        self.log: list[str] = []
        self.decision_times: list[float] = []   # politikanın her kararı (s)
        self.dispatch_count = 0
        self.reroute_count = 0
        if routing not in ROUTING_CHOICES:
            raise ValueError(f"Bilinmeyen rota algoritması '{routing}'. Seçenekler: {ROUTING_CHOICES}")
        self.routing = routing
        self.trip_infos: list[TripInfo] = []
        # Arayüz için kayıt (bkz. sim/trace.py). Kapalıyken maliyeti yok.
        self.record = record
        self.trips_log: list = []    # (araç, olay|None, yol, zamanlar, TripInfo, amaç) veya None
        self._last_trip: dict[int, int] = {}
        self.state_log: list[tuple] = []    # (zaman, araç, durum adı)
        self.event_log: list[tuple] = []    # (zaman, tür, araç|None, olay|None)

        self.hospitals: dict[int, Hospital] = {}
        for node, spec in place_stations(g, cfg.hospitals):
            hid = len(self.hospitals) + 1
            self.hospitals[hid] = Hospital(id=hid, name=spec.name, node=node,
                                           capacity=spec.capacity, specialties=spec.specialties)
        self.turnout_s = dict(cfg.turnout_s)
        self.escalations = 0
        self.partial_starts = 0
        self.partial_start_s = float(cfg.extra.get("partial_start_min", 20.0)) * 60.0
        self.patrol_dispatches = 0
        self._patrol_nodes: dict[int, list] = {}
        self._patrol_rng: dict[int, random.Random] = {}
        self._calls = {}

        for node, spec in place_stations(g, cfg.stations):
            area = None
            if spec.patrol_radius_m:
                area = self._nodes_within(node, spec.patrol_radius_m)
            for kind, n in spec.vehicles.items():
                for _ in range(n):
                    vid = len(self.vehicles) + 1
                    self.vehicles[vid] = Vehicle(id=vid, kind=kind, home_node=node, node=node)
                    if area and kind == VehicleKind.POLICE:
                        self._patrol_nodes[vid] = area
                        self._patrol_rng[vid] = random.Random(f"{seed}-devriye-{vid}")
        for vid in self._patrol_nodes:
            self._start_patrol(self.vehicles[vid])
        for c in calls:
            self._push(c.time, "CALL", call=c)
        for k, c in enumerate(cfg.extra.get("closures", []) or []):
            self._push(float(c.get("start_min", 0)) * 60.0, "SCHEDULED_CLOSE", index=k)

    # ------------------------------------------------------------ ağ durumu
    @property
    def oracle(self) -> TravelTimeOracle:
        o = self._oracles.get(self.weight)
        if o is None:
            o = self._oracles[self.weight] = TravelTimeOracle(self.g, weight=self.weight)
        return o

    @property
    def oracle_searches(self) -> int:
        return self._retired_searches + sum(o.searches for o in self._oracles.values())

    def _update_traffic(self) -> None:
        if self.traffic is not None:
            self.weight = self.traffic.weight_at(self.g, self.now)

    def _reset_oracles(self) -> None:
        self._retired_searches += sum(o.searches for o in self._oracles.values())
        self._oracles = {}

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

    def _rec_trip(self, v: Vehicle, purpose: str) -> None:
        """Yolculuk kaydı. ``purpose``: scene (olaya), hospital (hastaneye nakil),
        return (istasyona dönüş) veya patrol (devriye)."""
        if self.record and v.trip is not None:
            # Henüz başlamadan iptal edilen yolculuk (ör. devriye molasındayken
            # gelen atama) kayıttan çıkarılır; oynatıcı onu hiç göstermesin.
            last = self._last_trip.get(v.id)
            if last is not None and self.trips_log[last][3][0] >= v.trip.times[0]:
                self.trips_log[last] = None
            self._last_trip[v.id] = len(self.trips_log)
            self.trips_log.append((v.id, v.incident_id, list(v.trip.path), list(v.trip.times),
                                   self.trip_infos[-1] if self.trip_infos else None, purpose))

    def _nodes_within(self, center, radius_m: float) -> list:
        cx, cy = self.g.nodes[center]["x"], self.g.nodes[center]["y"]
        r2 = radius_m * radius_m
        out = [n for n, d in self.g.nodes(data=True)
               if (d["x"] - cx) ** 2 + (d["y"] - cy) ** 2 <= r2 and n != center]
        return sorted(out) or [center]

    @property
    def recorded_trips(self) -> list[tuple]:
        """Kaydedilen yolculuklar (iptal edilenler hariç)."""
        return [t for t in self.trips_log if t is not None]

    def _set_state(self, v: Vehicle, state: VehicleState) -> None:
        busy_before = v.state.busy
        busy_after = state.busy
        if busy_after and not busy_before:
            v._busy_since = self.now
        elif busy_before and not busy_after and v._busy_since is not None:
            v.busy_time += self.now - v._busy_since
            v._busy_since = None
        v.state = state
        if self.record:
            self.state_log.append((self.now, v.id, state.name))

    def _route(self, start, goal) -> list:
        """Aracın süreceği yol, seçilen rota algoritmasıyla.

        ``oracle``: atama için zaten hesaplanmış ters Dijkstra ağacından (ek
        arama yok). ``auto``: üç algoritma da çalıştırılır, en kısa süreli yol
        seçilir. v1'deki "auto" en hızlı *hesaplanan* rotayı seçiyordu; bu,
        aracın değil bilgisayarın hızını ölçtüğü için düzeltildi.
        """
        if start == goal:
            path, algo, ms, expanded = [start], self.routing, 0.0, 0
        elif self.routing == "oracle":
            t0 = time.perf_counter()
            path = self.oracle.path(start, goal)
            path, algo, ms, expanded = path, "oracle", 1000 * (time.perf_counter() - t0), 0
        else:
            names = list(ROUTERS) if self.routing == "auto" else [self.routing]
            best = None
            for name in names:
                t0 = time.perf_counter()
                if name == "dijkstra":
                    res = ROUTERS[name](self.g, start, goal, weight=self.weight)
                else:
                    res = ROUTERS[name](self.g, start, goal, weight=self.weight,
                                        heuristic=heuristic_for(self.g, self.weight, goal))
                ms = 1000 * (time.perf_counter() - t0)
                if res.found and (best is None or res.cost < best[0].cost):
                    best = (res, name, ms)
            if best is None:
                return []
            res, algo, ms = best
            path, expanded = res.path, res.expanded
        length = sum(self.g[a][b].get("length", 0.0) for a, b in zip(path, path[1:]))
        self.trip_infos.append(TripInfo(algo, ms, expanded, length))
        return path

    def _schedule_trip(self, v: Vehicle, kind: str, purpose: str, **data) -> None:
        """Yolculuğun bitiş olayını kuyruğa koyar; eski olaylar sıra numarasıyla geçersizleşir."""
        self._trip_seq[v.id] += 1
        v._trip_end = (kind, purpose, data)
        self._push(v.trip.end_time, kind, vid=v.id, seq=self._trip_seq[v.id], **data)

    # ------------------------------------------------------------ yol kapatma
    def close_road(self, u, v, minutes: float | None = None, both: bool = True,
                   name: str = "") -> list[tuple]:
        """u–v yolunu kapatır (varsayılan: iki yön). ``minutes`` sonra yeniden açar.

        Kapatma ağı ikiye bölecekse (bir noktaya hiç ulaşılamayacaksa) reddedilir.
        Rotası kapanan yoldan geçen araçlar bulundukları kenarın sonunda yeni
        rotaya geçer. Kapatılan kenarları döndürür.
        """
        edges = [(u, v)] + ([(v, u)] if both else [])
        edges = list(dict.fromkeys(edges))       # iki ucu aynı kavşak olan yol tek kenardır
        edges = [e for e in edges if self.g.has_edge(*e) and e not in self.closed]
        if not edges:
            raise ValueError("Bu yol zaten kapalı")
        trial = self.g.copy() if self.g is self.base_g else self.g
        saved = {e: dict(trial[e[0]][e[1]]) for e in edges}
        trial.remove_edges_from(edges)
        if not nx.is_strongly_connected(trial):
            if trial is self.g:
                for e, d in saved.items():
                    restore_edge(trial, *e, d)
            raise ValueError("Bu yol kapatılırsa bazı noktalara hiç ulaşılamaz; kapatılmadı")
        self.g = trial
        self.closed.update(saved)
        closure = len(self.closure_log) + 1
        self._closure_id.update({e: closure for e in edges})
        self._reset_oracles()
        self._update_traffic()
        until = None if minutes is None else self.now + float(minutes) * 60.0
        self.closure_log.append([u, v, self.now, until, name])
        self._rec("CLOSE")
        self._say(f"Yol kapatıldı: {u}–{v}" + (f" ({minutes:.0f} dk)" if minutes else ""))
        if until is not None:
            self._push(until, "REOPEN", edges=edges, closure=closure)
        self._reroute_around(set(edges))
        self._dispatch()
        return edges

    def _on_scheduled_close(self, index: int) -> bool:
        c = self.cfg.extra["closures"][index]
        u, v = self.nearest_edge(c)
        try:
            self.close_road(u, v, minutes=c.get("duration_min"), name=c.get("name", ""))
        except ValueError as e:
            self._say(f"Planlı kapatma yapılamadı: {e}")
        return False

    def nearest_edge(self, spec: dict) -> tuple:
        """Verilen konuma en yakın yol (yolun çizgisine olan uzaklığa göre).

        ``latlon: [enlem, boylam]`` (gerçek ağ), ``at: [fx, fy]`` (göreli konum)
        veya doğrudan ``nodes: [u, v]``.
        """
        g = self.base_g
        if "nodes" in spec:
            u, v = spec["nodes"]
            return u, v
        from ..network import graph as netgraph
        if "latlon" in spec:
            return netgraph.nearest_edge_latlon(g, *spec["latlon"])[0]
        xs = [d["x"] for _, d in g.nodes(data=True)]
        ys = [d["y"] for _, d in g.nodes(data=True)]
        fx, fy = spec["at"]
        px = min(xs) + fx * (max(xs) - min(xs))
        py = min(ys) + fy * (max(ys) - min(ys))
        nodes = g.nodes
        return min(g.edges(), key=lambda e: netgraph.point_segment_sq(
            nodes[e[0]]["x"] - px, nodes[e[0]]["y"] - py, nodes[e[1]]["x"] - px, nodes[e[1]]["y"] - py))

    def reopen_road(self, u, v) -> list[tuple]:
        edges = [e for e in dict.fromkeys(((u, v), (v, u))) if e in self.closed]
        return self._reopen(edges)

    def _on_reopen(self, edges, closure: int) -> bool:
        # Yol bu arada elle açılıp yeniden kapatılmış olabilir: yalnızca bu
        # zamanlayıcıyı kuran kapatma hâlâ geçerliyse aç.
        self._reopen([e for e in edges if self._closure_id.get(e) == closure])
        return False

    def _reopen(self, edges) -> list[tuple]:
        if not edges:
            return []
        for e in edges:
            restore_edge(self.g, *e, self.closed.pop(e))
            self._closure_id.pop(e, None)
        for rec in self.closure_log:
            if rec[3] is None or rec[3] > self.now:
                if (rec[0], rec[1]) in edges or (rec[1], rec[0]) in edges:
                    rec[3] = self.now
        self._reset_oracles()
        self._update_traffic()
        self._rec("REOPEN")
        self._say(f"Yol yeniden açıldı: {edges[0][0]}–{edges[0][1]}")
        return edges

    def _reroute_around(self, closed: set) -> None:
        for v in self.vehicles.values():
            if v.trip is None or getattr(v, "_trip_end", None) is None:
                continue
            if v.state in (VehicleState.IDLE, VehicleState.ON_SCENE, VehicleState.AT_HOSPITAL):
                continue
            if v.trip.end_time <= self.now:
                continue
            if self.now < v.trip.times[0]:
                # Henüz yola çıkmadı: hareket saati (çıkış hazırlığı dahil) değişmez.
                start, t_start, ready = v.trip.path[0], v.trip.times[0], v.trip.ready
            else:
                start, t_start = v.position(self.now)
                ready = None
            path = v.trip.path
            k = path.index(start) if start in path else 0
            if not any((a, b) in closed for a, b in zip(path[k:], path[k + 1:])):
                continue
            goal = path[-1]
            new_path = self._route(start, goal)
            v.trip = Trip.build(new_path, t_start, self.oracle.edge_time, ready=ready)
            kind, purpose, data = v._trip_end
            self._rec_trip(v, purpose)
            self._schedule_trip(v, kind, purpose, **data)
            self.closure_reroutes += 1
            self._rec("DETOUR", v.id, v.incident_id)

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
        if v.state == VehicleState.IDLE:
            t_start += self.turnout_s.get(v.kind, 0.0)
        return (t_start - self.now) + self.oracle.time(start, node)

    # ------------------------------------------------------------- ana döngü
    def run(self) -> "Simulation":
        self.advance(self.end_time, set_clock=False)
        self.finish()
        return self

    def _process(self, ev: _Event) -> None:
        self.now = ev.time
        self.processed += 1
        self._update_traffic()
        changed = getattr(self, f"_on_{ev.kind.lower()}")(**ev.data)
        if changed:
            self._dispatch()

    def process_next(self) -> None:
        """Kuyruktaki tek olayı, görünür olup olmadığına bakmadan işler."""
        self._process(heapq.heappop(self._queue))

    def set_clock(self, t: float) -> None:
        """Saati, arada olay işlemeden ``t``'ye getirir (geri sarmada kayıtlı ana dönmek için)."""
        self.now = max(self.now, t)

    def next_event_time(self) -> float:
        return self._queue[0].time if self._queue else math.inf

    def step(self) -> bool:
        """Sıradaki olaya ilerler (v1'deki "bir adım ilerlet"). Olay yoksa False.

        Kullanıcının göremeyeceği iç olaylar (polisin bir devriye noktasından
        ötekine geçmesi, geçersizleşmiş zamanlayıcılar) atlanır. Kuyrukta
        devriyeden başka bir şey kalmadıysa tek devriye olayı işlenir.
        """
        while self._queue and self._queue[0].time <= self.end_time:
            only_patrol = all(e.kind == "PATROL" for e in self._queue)
            before = len(self.event_log)
            ev = heapq.heappop(self._queue)
            self._process(ev)
            visible = len(self.event_log) > before if self.record else ev.kind != "PATROL"
            if visible or only_patrol:
                return True
        return False

    def advance(self, until: float, set_clock: bool = True) -> int:
        """``until`` anına kadarki bütün olayları işler ve saati oraya getirir.

        Etkileşimli kullanım içindir: arayüz saati ilerletir, kullanıcı araya
        elle çağrı ekleyebilir (``add_call``). İşlenen olay sayısını döndürür.
        """
        until = min(until, self.end_time)
        n = 0
        while self._queue and self._queue[0].time <= until:
            self._process(heapq.heappop(self._queue))
            n += 1
        if set_clock:
            self.now = max(self.now, until)
        return n

    def add_call(self, node, type_name: str, priority: int, service_time: float | None = None,
                 rng=None) -> Incident:
        """Şu anda (``self.now``) elle çağrı oluşturur ve hemen atama yapar."""
        if type_name not in self.types:
            raise ValueError(f"Bilinmeyen olay tipi: {type_name}")
        if node not in self.g:
            raise ValueError(f"Ağda olmayan düğüm: {node}")
        if priority not in (1, 2, 3, 4):
            raise ValueError("Öncelik 1..4 olmalı")
        if service_time is None:
            from .scenario import _lognormal
            import random
            itype = self.types[type_name]
            service_time = 60.0 * _lognormal(rng or random.Random(), itype.service_mean_min,
                                             itype.service_sd_min)
        import random as _random
        r = rng or _random.Random()
        itype = self.types[type_name]
        transport = itype.transport_prob > 0 and r.random() < itype.transport_prob
        escalate = itype.escalation_prob > 0 and r.random() < itype.escalation_prob
        handover = 0.0
        if transport:
            from .scenario import _lognormal
            handover = 60.0 * _lognormal(r, self.cfg.handover_mean_min, self.cfg.handover_sd_min)
        call = CallSpec(time=self.now, node=node, type_name=type_name, priority=priority,
                        service_time=service_time, transport=transport, escalate=escalate,
                        handover_time=handover)
        self._on_call(call, manual=True)
        self._dispatch()
        return self.incidents[max(self.incidents)]

    def finish(self) -> None:
        """Açık kalan meşguliyet sürelerini kapatır (metrikler için)."""
        for v in self.vehicles.values():
            if v._busy_since is not None:
                v.busy_time += self.now - v._busy_since
                v._busy_since = None

    def _dispatch(self, force: bool = False) -> None:
        if not self.open_incidents() or not self.assignable_vehicles():
            return
        if self.decision_interval > 0 and not force:
            # Toplu karar: ilk tetiklemeden ``decision_interval_s`` sonra, o ana kadar
            # biriken bütün olaylar ve boşalan araçlar için tek karar.
            if not self._decide_pending:
                self._decide_pending = True
                self._push(self.now + self.decision_interval, "DECIDE")
            return
        t0 = time.perf_counter()
        decisions = self.policy.decide(self)
        self.decision_times.append(time.perf_counter() - t0)
        for vid, iid in decisions:
            self._assign(self.vehicles[vid], self.incidents[iid])

    def _on_decide(self) -> bool:
        self._decide_pending = False
        self._dispatch(force=True)
        return False

    def _assign(self, v: Vehicle, inc: Incident) -> None:
        if not v.state.assignable:
            raise ValueError(f"{v} atanabilir değil")
        if inc.open_slots().get(v.kind, 0) <= 0:
            raise ValueError(f"{inc} için {v.kind.value} gereksinimi yok")
        rerouted = v.state == VehicleState.RETURNING
        if rerouted:
            self.reroute_count += 1
        if v.state == VehicleState.PATROLLING:
            self.patrol_dispatches += 1
        start, ready = v.position(self.now)
        t_start = ready
        if v.state == VehicleState.IDLE:
            t_start += self.turnout_s.get(v.kind, 0.0)   # istasyondan çıkış hazırlığı
        path = self._route(start, inc.node)
        if not path:
            raise RuntimeError(f"{start} → {inc.node} yolu yok")
        v.trip = Trip.build(path, t_start, self.oracle.edge_time, ready=ready)
        v.incident_id = inc.id
        self._set_state(v, VehicleState.DISPATCHED)
        self._rec_trip(v, "scene")
        self._rec("REROUTE" if rerouted else "ASSIGN", v.id, inc.id)
        inc.assigned.setdefault(v.kind, []).append(v.id)
        if inc.first_dispatch is None:
            inc.first_dispatch = self.now
        self._schedule_trip(v, "ARRIVE", "scene", iid=inc.id)
        self.dispatch_count += 1
        self._say(f"{v} → {inc}, tahmini varış {(v.trip.end_time - self.now) / 60:.1f} dk")

    # --------------------------------------------------------- olay işleyiciler
    def _on_call(self, call: CallSpec, manual: bool = False) -> bool:
        itype = self.types[call.type_name]
        iid = len(self.incidents) + 1
        inc = Incident(id=iid, type_name=call.type_name, node=call.node, priority=call.priority,
                       created=self.now, requirements=dict(itype.requirements),
                       service_time=call.service_time, manual=manual,
                       transport=call.transport and bool(self.hospitals),
                       specialty=itype.specialty, escalates=call.escalate)
        inc.req_log.append((self.now, dict(inc.requirements)))
        self.incidents[iid] = inc
        self._calls[iid] = call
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
            itype = self.types[inc.type_name]
            if inc.escalates and inc.escalated_at is None and itype.escalation_add:
                # Olay büyüdü: ekip ek araç istiyor, iş ek araçlar gelince başlar.
                inc.escalated_at = self.now
                self.escalations += 1
                for kind, n in itype.escalation_add:
                    inc.requirements[kind] = inc.requirements.get(kind, 0) + n
                inc.req_log.append((self.now, dict(inc.requirements)))
                self._rec("ESCALATE", vid, iid)
                self._say(f"{inc} büyüdü, ek araç isteniyor")
                self._start_partial_timer(inc)      # ek araç için süre baştan başlar
                return True
            self._start_work(inc)
        elif len(inc.arrivals) == 1 and inc.work_started is None:
            self._start_partial_timer(inc)
        return False

    def _start_partial_timer(self, inc: Incident) -> None:
        inc.partial_due = self.now + self.partial_start_s
        self._push(inc.partial_due, "PARTIAL", iid=inc.id, due=inc.partial_due)

    def _start_work(self, inc: Incident) -> None:
        if inc.work_started is not None:
            return
        inc.work_started = self.now
        self._push(self.now + inc.service_time, "CLEAR", iid=inc.id)

    def _on_partial(self, iid: int, due: float) -> bool:
        """Ekip zamanında tamamlanmadı: olay yerindekiler işe başlar."""
        inc = self.incidents[iid]
        if inc.work_started is not None or due != inc.partial_due:
            return False      # iş başladı ya da olay büyüdüğü için süre yenilendi
        self.partial_starts += 1
        inc.partial = True
        changed = False
        for kind, ids in inc.assigned.items():
            for vid in list(ids):
                if vid not in inc.arrivals:      # yoldaki araç geri çağrılır
                    ids.remove(vid)
                    v = self.vehicles[vid]
                    v.incident_id = None
                    self._rec("RECALL", vid, iid)
                    self._release(v)
                    changed = True
        inc.requirements = {k: len(ids) for k, ids in inc.assigned.items() if ids}
        inc.req_log.append((self.now, dict(inc.requirements)))
        self._rec("PARTIAL", None, iid)
        self._say(f"{inc}: ekip tamamlanmadı, olay yerindekiler işe başladı")
        self._start_work(inc)
        return changed

    def _on_clear(self, iid: int) -> bool:
        inc = self.incidents[iid]
        inc.resolved_at = self.now
        self._rec("CLEAR", None, iid)
        self._say(f"Olay kapandı: {inc}")
        carrier = None
        if inc.transport:
            # Hastayı ilk varan ambulans taşır.
            ambs = [vid for vid in sorted(inc.arrivals, key=lambda x: (inc.arrivals[x], x))
                    if self.vehicles[vid].kind == VehicleKind.AMBULANCE]
            carrier = ambs[0] if ambs else None
        for vid in inc.arrivals:
            v = self.vehicles[vid]
            if vid == carrier:
                self._start_transport(v, inc)
            else:
                v.incident_id = None
                self._release(v)
        return True  # serbest kalan araçlar artık atanabilir

    def _release(self, v: Vehicle) -> None:
        """Görevi biten araç: polis devriyeye, diğerleri istasyona döner."""
        if v.id in self._patrol_nodes:
            self._start_patrol(v)
            return
        start, t_start = v.position(self.now)
        path = self._route(start, v.home_node)
        v.trip = Trip.build(path, t_start, self.oracle.edge_time)
        self._set_state(v, VehicleState.RETURNING)
        self._rec_trip(v, "return")
        self._schedule_trip(v, "HOME", "return")

    # -------------------------------------------------------------- hastane
    def choose_hospital(self, node, specialty: str | None) -> Hospital:
        """Gereken birimi olan hastaneler içinde beklenen devir başlangıcı en erken olan.

        Maliyet = sürüş süresi + beklenen sıra bekleme süresi. Sıra tahmini:
        kapasitenin üstündeki her araç, ortalama devir süresinin kapasiteye
        bölümü kadar bekletir. Böylece en yakın ama dolu hastane yerine biraz
        uzak ama boş hastane seçilebilir.
        """
        cands = [h for h in self.hospitals.values() if h.treats(specialty)] or list(self.hospitals.values())
        mean_s = self.cfg.handover_mean_min * 60.0

        def cost(h: Hospital) -> tuple:
            ahead = h.busy + len(h.queue) - h.capacity + 1
            wait = max(0, ahead) * mean_s / max(h.capacity, 1)
            return (self.oracle.time(node, h.node) + wait, h.id)

        return min(cands, key=cost)

    def _start_transport(self, v: Vehicle, inc: Incident) -> None:
        h = self.choose_hospital(inc.node, inc.specialty)
        inc.hospital_id = h.id
        path = self._route(v.node, h.node)
        v.trip = Trip.build(path, self.now, self.oracle.edge_time)
        self._set_state(v, VehicleState.TRANSPORTING)
        self._rec_trip(v, "hospital")
        self._rec("TRANSPORT", v.id, inc.id)
        self._schedule_trip(v, "HOSPITAL", "hospital", iid=inc.id, hid=h.id)
        self._say(f"{v} hastayı {h.name} hastanesine götürüyor")

    def _on_hospital(self, vid: int, iid: int, hid: int, seq: int) -> bool:
        if seq != self._trip_seq[vid]:
            return False
        v, inc, h = self.vehicles[vid], self.incidents[iid], self.hospitals[hid]
        v.node = h.node
        v.trip = None
        inc.hospital_arrival = self.now
        self._set_state(v, VehicleState.AT_HOSPITAL)
        self._rec("HOSPITAL", vid, iid)
        if h.busy < h.capacity:
            self._begin_handover(h, vid, self.now)
        else:
            h.queue.append((vid, self.now))
            self._say(f"{h.name} dolu, {v} devir sırasında")
        return False

    def _begin_handover(self, h: Hospital, vid: int, queued_since: float) -> None:
        h.busy += 1
        h.wait_total += self.now - queued_since
        iid = self.vehicles[vid].incident_id
        call = self._calls.get(iid)
        handover = call.handover_time if call and call.handover_time > 0 else self.cfg.handover_mean_min * 60.0
        self._push(self.now + handover, "HANDOVER", vid=vid, hid=h.id)

    def _on_handover(self, vid: int, hid: int) -> bool:
        v, h = self.vehicles[vid], self.hospitals[hid]
        h.busy -= 1
        h.handovers += 1
        self._rec("HANDOVER", vid, v.incident_id)
        v.incident_id = None
        if h.queue:
            nxt, since = h.queue.pop(0)
            self._begin_handover(h, nxt, since)
        self._release(v)
        return True

    # -------------------------------------------------------------- devriye
    def _start_patrol(self, v: Vehicle) -> None:
        """Sıradaki devriye noktasına yola çık (kısa bir duraklamadan sonra)."""
        rng = self._patrol_rng[v.id]
        start, t_start = v.position(self.now)
        target = rng.choice(self._patrol_nodes[v.id])
        if target == start and len(self._patrol_nodes[v.id]) > 1:
            target = rng.choice([n for n in self._patrol_nodes[v.id] if n != start])
        dwell = rng.uniform(0.0, 120.0) if v.state == VehicleState.PATROLLING else 0.0
        path = self._route(start, target)
        v.trip = Trip.build(path, t_start + dwell, self.oracle.edge_time, ready=t_start)
        self._set_state(v, VehicleState.PATROLLING)
        self._rec_trip(v, "patrol")
        self._schedule_trip(v, "PATROL", "patrol")

    def _on_patrol(self, vid: int, seq: int) -> bool:
        if seq != self._trip_seq[vid]:
            return False
        v = self.vehicles[vid]
        v.node = v.trip.path[-1]
        if self.now + 1e-9 >= self.cfg.duration_s:
            # Senaryo bitti: devriye sonlanır, araç karakola döner.
            path = self._route(v.node, v.home_node)
            v.trip = Trip.build(path, self.now, self.oracle.edge_time)
            self._set_state(v, VehicleState.RETURNING)
            self._rec_trip(v, "return")
            self._schedule_trip(v, "HOME", "return")
            return False
        self._start_patrol(v)
        return False

    def _on_home(self, vid: int, seq: int) -> bool:
        if seq != self._trip_seq[vid]:
            return False
        v = self.vehicles[vid]
        v.node = v.home_node
        v.trip = None
        self._set_state(v, VehicleState.IDLE)
        self._rec("HOME", vid, None)
        return False  # zaten RETURNING iken atanabilirdi; yeni bir fırsat yok
