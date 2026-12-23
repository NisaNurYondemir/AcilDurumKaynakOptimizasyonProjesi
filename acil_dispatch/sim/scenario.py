"""Senaryo tanımı ve çağrı üretimi.

Bir senaryo YAML dosyasıyla tanımlanır (bkz. ``configs/``). Çağrıların tamamı
simülasyon başlamadan, senaryonun tohumundan üretilir. Böylece farklı
politikalar *aynı* çağrı dizisini görür (ortak rastgele sayılar) ve aradaki
fark gürültüden değil politikadan gelir.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from pathlib import Path

import networkx as nx

from ..model import IncidentType, VehicleKind
from ..network import graph as netgraph


@dataclass(frozen=True)
class CallSpec:
    time: float          # s
    node: int
    type_name: str
    priority: int
    service_time: float  # olay yerinde kalış (s)
    transport: bool = False       # hasta hastaneye taşınacak mı
    escalate: bool = False        # ekip varınca olay büyüyecek mi
    handover_time: float = 0.0    # hastanede hasta devri (s)


@dataclass
class StationSpec:
    at: tuple | None     # (fx, fy): ağın sınır kutusunda 0..1 göreli konum
    vehicles: dict       # {VehicleKind: adet}
    name: str = ""
    latlon: tuple | None = None   # (enlem, boylam): gerçek ağda konum (``at`` yerine)
    source: str = ""              # gerçek tesisse kaynağı ("osm:node/123"); boşsa örnek konum
    # Polis devriyesi: görev yokken istasyon çevresinde bu yarıçapta dolaşır.
    patrol_radius_m: float | None = None


@dataclass
class HospitalSpec:
    name: str
    at: tuple | None = None
    latlon: tuple | None = None
    capacity: int = 2
    specialties: tuple = ()
    source: str = ""          # ör. "osm:way/123"; boşsa örnek konum


# Araç tipine göre çıkış (hazırlanma) süresi: istasyonda bekleyen araç
# çağrıyı alınca bu kadar sonra yola çıkar. Yoldaki/devriyedeki araçta yok.
DEFAULT_TURNOUT_S = {VehicleKind.AMBULANCE: 60.0, VehicleKind.FIRE: 90.0, VehicleKind.POLICE: 30.0}


@dataclass
class ScenarioConfig:
    name: str
    duration_h: float
    network: dict
    stations: list[StationSpec]
    incident_types: list[IncidentType]
    arrivals_per_hour: float | list[float] = 4.0
    target_response_min: float = 8.0
    seed: int = 0
    extra: dict = field(default_factory=dict)
    hospitals: list[HospitalSpec] = field(default_factory=list)
    turnout_s: dict = field(default_factory=dict)       # {VehicleKind: s}; boşsa 0
    handover_mean_min: float = 15.0
    handover_sd_min: float = 5.0

    @property
    def duration_s(self) -> float:
        return self.duration_h * 3600.0

    @classmethod
    def from_yaml(cls, path: str | Path) -> "ScenarioConfig":
        import yaml  # tarayıcıdaki Python'da gerekmesin diye burada
        with open(path, encoding="utf-8") as f:
            raw = yaml.safe_load(f)
        return cls.from_dict(raw)

    @classmethod
    def from_dict(cls, raw: dict) -> "ScenarioConfig":
        stations = [
            StationSpec(at=tuple(s["at"]) if "at" in s else None, name=s.get("name", ""),
                        latlon=tuple(s["latlon"]) if "latlon" in s else None,
                        source=str(s.get("source", "")),
                        vehicles={VehicleKind(k): int(v) for k, v in s["vehicles"].items()},
                        patrol_radius_m=(float(s["patrol"]["radius_m"]) if s.get("patrol") else None))
            for s in raw["stations"]
        ]
        hospitals = [
            HospitalSpec(name=h.get("name", f"Hastane {i + 1}"),
                         at=tuple(h["at"]) if "at" in h else None,
                         latlon=tuple(h["latlon"]) if "latlon" in h else None,
                         capacity=int(h.get("capacity", 2)),
                         specialties=tuple(h.get("specialties", ())),
                         source=str(h.get("source", "") or ""))
            for i, h in enumerate(raw.get("hospitals", []) or [])
        ]
        turnout = raw.get("turnout_s")
        if turnout == "default":
            turnout = dict(DEFAULT_TURNOUT_S)
        else:
            turnout = {VehicleKind(k): float(v) for k, v in (turnout or {}).items()}
        types = [
            IncidentType(
                name=t["name"],
                requirements={VehicleKind(k): int(v) for k, v in t["requirements"].items()},
                priority_weights=tuple(t.get("priority_weights", (0.25, 0.25, 0.25, 0.25))),
                weight=float(t.get("weight", 1.0)),
                service_mean_min=float(t.get("service_mean_min", 20.0)),
                service_sd_min=float(t.get("service_sd_min", 8.0)),
                transport_prob=float(t.get("transport_prob", 0.0)),
                specialty=t.get("specialty"),
                escalation_prob=float((t.get("escalation") or {}).get("prob", 0.0)),
                escalation_add=tuple((VehicleKind(k), int(v)) for k, v in
                                     ((t.get("escalation") or {}).get("add") or {}).items()),
            )
            for t in raw["incident_types"]
        ]
        known = {"name", "duration_h", "network", "stations", "incident_types",
                 "arrivals_per_hour", "target_response_min", "seed", "hospitals", "turnout_s",
                 "handover_mean_min", "handover_sd_min"}
        return cls(
            name=raw["name"], duration_h=float(raw["duration_h"]), network=raw["network"],
            stations=stations, incident_types=types,
            arrivals_per_hour=raw.get("arrivals_per_hour", 4.0),
            target_response_min=float(raw.get("target_response_min", 8.0)),
            seed=int(raw.get("seed", 0)),
            extra={k: v for k, v in raw.items() if k not in known},
            hospitals=hospitals, turnout_s=turnout,
            handover_mean_min=float(raw.get("handover_mean_min", 15.0)),
            handover_sd_min=float(raw.get("handover_sd_min", 5.0)),
        )


def build_network(cfg: ScenarioConfig) -> nx.DiGraph:
    net = dict(cfg.network)
    kind = net.pop("kind", "grid")
    if kind == "grid":
        return netgraph.synthetic_grid(**net)
    if kind == "json":
        path = Path(net["path"])
        if not path.is_absolute():
            path = Path(__file__).resolve().parents[2] / path
        return netgraph.load_graph_json(path)
    if kind in ("osm", "file"):
        cache = net.pop("cache", None)
        if cache and Path(cache).exists():
            return netgraph.load_graph(cache)
        if kind == "file":
            raise FileNotFoundError(f"Ağ dosyası yok: {cache}")
        g = netgraph.load_osm_graph(center=tuple(net["center"]), dist_m=net.get("dist_m", 3000),
                                    speed_factor=net.get("speed_factor", 1.0))
        if cache:
            netgraph.save_graph(g, cache)
        return g
    raise ValueError(f"Bilinmeyen ağ türü: {kind}")


def _bbox(g: nx.DiGraph):
    xs = [d["x"] for _, d in g.nodes(data=True)]
    ys = [d["y"] for _, d in g.nodes(data=True)]
    return min(xs), min(ys), max(xs), max(ys)


def place_stations(g: nx.DiGraph, stations: list) -> list[tuple[int, object]]:
    """Göreli konumları en yakın yol düğümüne oturtur."""
    x0, y0, x1, y1 = _bbox(g)
    out = []
    for s in stations:
        if s.latlon is not None:
            if not netgraph.has_latlon(g):
                raise ValueError(f"'{s.name}' enlem/boylamla verilmiş ama ağda enlem/boylam yok")
            out.append((netgraph.nearest_node_latlon(g, *s.latlon)[0], s))
            continue
        fx, fy = s.at
        out.append((netgraph.nearest_node(g, x0 + fx * (x1 - x0), y0 + fy * (y1 - y0)), s))
    return out


def _rate_at(rate: float | list[float], t_s: float) -> float:
    """Saat başına çağrı hızı. Liste verilirse 24 saatlik profil (saat dilimi başına)."""
    if isinstance(rate, (int, float)):
        return float(rate)
    return float(rate[int(t_s // 3600) % len(rate)])


def _lognormal(rng: random.Random, mean: float, sd: float) -> float:
    """Ortalama ve standart sapmasıyla verilen lognormal örnek."""
    sigma2 = math.log(1 + (sd / mean) ** 2)
    mu = math.log(mean) - sigma2 / 2
    return rng.lognormvariate(mu, math.sqrt(sigma2))


def generate_calls(cfg: ScenarioConfig, g: nx.DiGraph, seed: int) -> list[CallSpec]:
    """Zamana bağlı hızlı Poisson süreci, inceltme (thinning) yöntemiyle.

    Lewis-Shedler inceltmesi: en yüksek hız λ_max ile homojen Poisson
    adayları üretilir, t anındaki aday λ(t)/λ_max olasılıkla kabul edilir.
    """
    rng = random.Random(seed)
    extra = random.Random(f"{seed}-davranis")
    nodes = sorted(g.nodes)
    types = cfg.incident_types
    type_weights = [t.weight for t in types]
    rate = cfg.arrivals_per_hour
    lam_max = max(rate) if isinstance(rate, list) else float(rate)
    if lam_max <= 0:
        return []
    calls: list[CallSpec] = []
    t = 0.0
    while True:
        t += rng.expovariate(lam_max / 3600.0)
        if t >= cfg.duration_s:
            break
        if rng.random() > _rate_at(rate, t) / lam_max:
            continue
        itype = rng.choices(types, weights=type_weights)[0]
        priority = rng.choices([1, 2, 3, 4], weights=itype.priority_weights)[0]
        service = 60.0 * _lognormal(rng, itype.service_mean_min, itype.service_sd_min)
        node = rng.choice(nodes)
        # Nakil, büyüme ve devir süresi ayrı bir rastgele akıştan çekilir: eski
        # senaryolardaki çağrı dizisi (zaman, yer, tip, öncelik) aynen kalır.
        transport = itype.transport_prob > 0 and extra.random() < itype.transport_prob
        escalate = itype.escalation_prob > 0 and extra.random() < itype.escalation_prob
        handover = 60.0 * _lognormal(extra, cfg.handover_mean_min, cfg.handover_sd_min) if transport else 0.0
        calls.append(CallSpec(time=t, node=node, type_name=itype.name,
                              priority=priority, service_time=service, transport=transport,
                              escalate=escalate, handover_time=handover))
    return calls
