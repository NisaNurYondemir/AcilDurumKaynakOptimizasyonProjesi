"""Etkileşimli simülasyon oturumu: v1'deki menünün karşılığı.

v1 bir komut satırı menüsüyle çalışıyordu: bir adım ilerlet, 15 dakika ileri
sar, enlem/boylamla elle çağrı oluştur, 5 test noktası ekle, algoritma seç,
performans testi, durum raporu, öncelikli kuyruk, sıfırla, çıkış raporu.
``Session`` bunların hepsini arayüze açar. Aynı kod hem tarayıcıdaki Python'da
(Pyodide, GitHub Pages demosu) hem de sunucuda çalışır.

Bütün herkese açık metotlar JSON'a çevrilebilir sözlük döndürür.
"""
from __future__ import annotations

import copy
import math
import random

from ..experiments.metrics import collect_metrics
from ..experiments.routing_benchmark import benchmark
from ..network import graph as netgraph
from ..network import TravelTimeOracle
from ..policies import REGISTRY, make_policy
from ..sim import ScenarioConfig, Simulation, generate_calls
from ..sim.engine import ROUTING_CHOICES
from ..sim.trace import build_trace, network_geometry
from .service import clean

# v1'deki "test koordinatları" (adlar v1'deki gibi). 1 km'lik haritanın dışında
# kalan noktalar en yakın yol düğümüne taşınır; uzaklık rapora yazılır.
V1_TEST_POINTS = [
    (41.0082, 28.9784, "Taksim Meydanı", 4),
    (41.0130, 28.9550, "Şişli", 3),
    (41.0050, 28.9750, "Dolmabahçe", 2),
    (41.0150, 28.9790, "İstiklal Caddesi", 3),
    (40.9929, 29.0244, "Kadıköy", 4),
]

# OSM yol sınıflarının Türkçe adları (yol kapatma mesajı için).
ROAD_KIND = {"motorway": "otoyol", "trunk": "ana yol", "primary": "ana cadde", "secondary": "cadde",
             "tertiary": "cadde", "residential": "sokak", "living_street": "sokak",
             "unclassified": "sokak", "service": "servis yolu"}

# Haritadan bu kadar uzak bir nokta "harita dışında" sayılır (uyarı verilir).
OFF_MAP_M = 150.0


class Session:
    def __init__(self, raw: dict, g=None, policy: str = "p1", routing: str = "dijkstra",
                 seed: int | None = None, auto_calls: bool = True):
        self.raw = copy.deepcopy(raw)
        self.cfg = ScenarioConfig.from_dict(self.raw)
        if g is None:
            from ..sim import build_network
            g = build_network(self.cfg)
        self.g = g
        self.index = {n: i for i, n in enumerate(sorted(g.nodes))}
        self.nodes = sorted(g.nodes)
        self.options = {"policy": policy, "routing": routing,
                        "seed": self.cfg.seed if seed is None else int(seed),
                        "auto_calls": bool(auto_calls)}
        self.notes: list[dict] = []
        self.reset()

    # ------------------------------------------------------------ kurulum
    def reset(self, **options) -> dict:
        """Simülasyonu baştan kurar (v1: "Simülasyonu sıfırla")."""
        for k, v in options.items():
            if v is not None and k in self.options:
                self.options[k] = v
        o = self.options
        if o["policy"] not in REGISTRY:
            raise ValueError(f"Bilinmeyen politika: {o['policy']}")
        if o["routing"] not in ROUTING_CHOICES:
            raise ValueError(f"Bilinmeyen rota algoritması: {o['routing']}")
        calls = generate_calls(self.cfg, self.g, o["seed"]) if o["auto_calls"] else []
        self.sim = Simulation(self.g, self.cfg, calls, make_policy(o["policy"]),
                              oracle=TravelTimeOracle(self.g), record=True, routing=o["routing"],
                              seed=o["seed"])
        self.rng = random.Random(o["seed"] + 7919)
        self.notes = []
        return self.state()

    def set_policy(self, policy: str) -> dict:
        """Atama politikasını sonraki kararlar için değiştirir (simülasyon sürer)."""
        self.sim.policy = make_policy(policy)
        self.options["policy"] = policy
        self._note(f"Atama politikası: {policy.upper()}")
        return self.state()

    def set_routing(self, routing: str) -> dict:
        """Rota algoritmasını sonraki rotalar için değiştirir (v1: "Algoritma seç")."""
        if routing not in ROUTING_CHOICES:
            raise ValueError(f"Bilinmeyen rota algoritması: {routing}")
        self.sim.routing = routing
        self.options["routing"] = routing
        self._note(f"Rota algoritması: {routing}")
        return self.state()

    # ------------------------------------------------------------ zaman
    def step(self) -> dict:
        """Sıradaki tek olayı işler (v1: "Bir adım ilerlet")."""
        if not self.sim.step():
            self._note("İşlenecek olay kalmadı")
        return self.state()

    def advance_to(self, t: float) -> dict:
        self.sim.advance(float(t))
        return self.state()

    def advance_by(self, seconds: float) -> dict:
        """Saati ileri sarar (v1: "15 dakika ileri sar")."""
        n = self.sim.advance(self.sim.now + float(seconds))
        self._note(f"{seconds / 60:.0f} dakika ilerlendi, {n} olay işlendi")
        return self.state()

    # ------------------------------------------------------------ çağrılar
    def add_call(self, lat: float, lon: float, priority: int, type_name: str | None = None,
                 label: str = "") -> dict:
        """Enlem/boylamla elle çağrı (v1: "Elle çağrı oluştur").

        Nokta en yakın yol düğümüne taşınır; olay şu anki simülasyon saatinde
        oluşur ve hemen atama yapılır.
        """
        if not netgraph.has_latlon(self.g):
            raise ValueError("Bu ağda enlem/boylam yok")
        type_name = type_name or self.cfg.incident_types[0].name
        node, dist = netgraph.nearest_node_latlon(self.g, float(lat), float(lon))
        inc = self.sim.add_call(node, type_name, int(priority), rng=self.rng)
        name = f"{label}: " if label else ""
        msg = f"{name}çağrı #{inc.id} oluşturuldu ({lat:.5f}, {lon:.5f})"
        if dist > OFF_MAP_M:
            msg += f"; nokta haritanın dışında, {dist:.0f} m uzaktaki en yakın yola taşındı"
        elif dist > 1:
            msg += f", en yakın yol {dist:.0f} m"
        self._note(msg, incident=inc.id, snapped_m=round(dist, 1))
        return self.state()

    def add_test_points(self) -> dict:
        """v1'deki 5 test noktasını aynı önceliklerle ekler."""
        for lat, lon, name, prio in V1_TEST_POINTS:
            self.add_call(lat, lon, prio, label=name)
        return self.state()

    # ------------------------------------------------------------ yol kapatma
    def close_road(self, lat: float, lon: float, minutes: float | None = None) -> dict:
        """Haritada tıklanan noktaya en yakın yolu (iki yön) kapatır.

        ``minutes`` verilirse yol o kadar sonra kendiliğinden açılır. Kapatma
        bazı noktalara ulaşımı tamamen keserse reddedilir (ValueError).
        """
        if not netgraph.has_latlon(self.g):
            raise ValueError("Bu ağda enlem/boylam yok")
        u, v = self.sim.nearest_edge({"latlon": [float(lat), float(lon)]})
        name = self.g[u][v].get("name") or ""
        if isinstance(name, list):
            name = ", ".join(map(str, name))
        if not name:
            hw = self.g[u][v].get("highway", "")
            hw = hw[0] if isinstance(hw, list) else hw
            name = ROAD_KIND.get(str(hw).replace("_link", ""), "")
        before = self.sim.closure_reroutes
        self.sim.close_road(u, v, minutes=None if minutes in (None, 0) else float(minutes), name=str(name))
        n = self.sim.closure_reroutes - before
        what = name[:1].upper() + name[1:] if name else "Yol"
        dur = f" {float(minutes):.0f} dakikalığına" if minutes else ""
        self._note(f"{what}{dur} kapatıldı" + (f"; {n} araç yeni rotaya geçti" if n else ""))
        return self.state()

    def reopen_road(self, u: int, v: int) -> dict:
        """Kapalı yolu açar. ``u``, ``v`` kayıttaki düğüm indeksleridir."""
        a, b = self.nodes[int(u)], self.nodes[int(v)]
        if not self.sim.reopen_road(a, b):
            raise ValueError("Bu yol zaten açık")
        self._note("Yol yeniden açıldı")
        return self.state()

    # ------------------------------------------------------------ raporlar
    def _note(self, text: str, **extra) -> None:
        self.notes.append({"t": round(self.sim.now, 1), "text": text, **extra})
        self.notes = self.notes[-50:]

    def queue(self) -> list[dict]:
        """Araç bekleyen çağrılar, öncelik sonra geliş sırasıyla (v1: öncelikli kuyruk)."""
        out = []
        for inc in self.sim.open_incidents():
            out.append({"id": inc.id, "type": inc.type_name, "priority": inc.priority,
                        "created": round(inc.created, 1),
                        "missing": {k.value: n for k, n in inc.open_slots().items()}})
        out.sort(key=lambda r: (-r["priority"], r["created"], r["id"]))
        return out

    def vehicles(self) -> list[dict]:
        """Araç başına durum, son rotanın algoritması ve atandığı olay (v1: durum raporu)."""
        last = {}
        for vid, _, _, _, info, *_ in self.sim.recorded_trips:
            last[vid] = info
        out = []
        for v in self.sim.vehicles.values():
            info = last.get(v.id)
            out.append({"id": v.id, "kind": v.kind.value, "state": v.state.name,
                        "incident": v.incident_id,
                        "algorithm": info.algorithm if info else None,
                        "route_ms": round(info.compute_ms, 3) if info else None,
                        "route_m": round(info.length_m) if info else None})
        return out

    def report(self) -> dict:
        """Şu ana kadarki metrikler (v1: "Çıkış ve rapor oluştur")."""
        sim = self.sim
        saved = {v.id: (v.busy_time, v._busy_since) for v in sim.vehicles.values()}
        sim.finish()
        m = collect_metrics(sim, self.options["policy"], self.options["seed"]).as_dict()
        for v in sim.vehicles.values():
            v.busy_time, v._busy_since = saved[v.id]
        infos = [t[4] for t in sim.recorded_trips if t[4] is not None]
        by_algo: dict[str, dict] = {}
        for i in infos:
            d = by_algo.setdefault(i.algorithm, {"trips": 0, "compute_ms": 0.0, "length_m": 0.0})
            d["trips"] += 1
            d["compute_ms"] += i.compute_ms
            d["length_m"] += i.length_m
        return clean({"metrics": m, "routing": by_algo})

    def state(self) -> dict:
        sim = self.sim
        tr = build_trace(sim, self.options["policy"], self.options["seed"], include_network=False)
        open_incs = [i for i in sim.incidents.values() if i.resolved_at is None]
        return clean({
            "now": sim.now,
            "next_event": sim.next_event_time(),
            "end": sim.end_time,
            "duration_s": self.cfg.duration_s,
            "options": dict(self.options),
            "trace": tr,
            "queue": self.queue(),
            "fleet": self.vehicles(),
            "stats": {  # v1'deki get_stats ile aynı alanlar
                "time": sim.now,
                "total_calls": len(sim.incidents),
                "resolved_calls": sum(i.resolved_at is not None for i in sim.incidents.values()),
                "active_calls": len(open_incs),
                "idle_vehicles": sum(v.state.name == "IDLE" for v in sim.vehicles.values()),
                "vehicles": len(sim.vehicles),
                "pending_calls": len(sim.open_incidents()),
            },
            "notes": self.notes[-20:],
            "traffic_now": self._traffic_now(),
        })

    # ------------------------------------------------------------ yardımcılar
    def _traffic_now(self) -> dict | None:
        t = self.sim.traffic
        if t is None:
            return None
        fa, fl = t.factors(self.sim.now)
        return {"hour": (t.start_hour + int(self.sim.now // 3600)) % 24, "arterial": fa, "local": fl}

    def network(self) -> dict:
        return network_geometry(self.g)

    def routing_benchmark(self, pairs: int = 50, seed: int = 0) -> dict:
        """v1: "Performans testi çalıştır" (50 deneme)."""
        if not 1 <= pairs <= 500:
            raise ValueError("deneme sayısı 1..500 olmalı")
        return clean(benchmark(self.g, int(pairs), int(seed)))


