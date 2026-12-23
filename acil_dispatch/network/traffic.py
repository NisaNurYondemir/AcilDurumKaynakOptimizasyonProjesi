"""Saate bağlı trafik modeli.

Trafik bütün yolları aynı oranda yavaşlatsaydı en kısa yollar hiç
değişmezdi (her kenar aynı çarpanla ölçeklenir). Gerçekte yoğun saatte ana
caddeler ara sokaklardan çok daha fazla yavaşlar; bu yüzden iki yol sınıfı
için ayrı saatlik hız çarpanları kullanılır. Akşam trafiğinde ana cadde
yerine ara sokaklardan gitmek daha hızlı olabilir ve rota algoritmaları
bunu kendiliğinden bulur.

Çarpan = o saatteki hız / serbest akış hızı (1.0 = trafik yok).
Model, her saat dilimi için ayrı bir kenar ağırlığı (``tt@...``) üretir;
aynı çarpanlara sahip saatler aynı ağırlığı paylaşır.
"""
from __future__ import annotations

import math

import networkx as nx

from .graph import euclid

# Ana cadde sayılma eşiği: serbest akış hızı (km/s).
ARTERIAL_KMH = 40.0

# İstanbul için örnek profil (saat 0..23). Sabah 07–10 ve akşam 17–20 zirve.
PRESETS = {
    "istanbul": {
        "arterial": [1.0, 1.0, 1.0, 1.0, 1.0, 0.95, 0.8, 0.6, 0.45, 0.55, 0.7, 0.75,
                     0.75, 0.75, 0.7, 0.65, 0.55, 0.4, 0.35, 0.45, 0.6, 0.75, 0.85, 0.95],
        "local":    [1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 0.95, 0.85, 0.75, 0.8, 0.85, 0.9,
                     0.9, 0.9, 0.85, 0.85, 0.8, 0.7, 0.65, 0.75, 0.85, 0.9, 0.95, 1.0],
    },
}


class TrafficModel:
    def __init__(self, arterial: list[float], local: list[float], start_hour: int = 0):
        if len(arterial) != len(local) or not arterial:
            raise ValueError("arterial ve local aynı uzunlukta saatlik listeler olmalı")
        if any(f <= 0 for f in arterial + local):
            raise ValueError("hız çarpanları pozitif olmalı")
        self.arterial = [float(f) for f in arterial]
        self.local = [float(f) for f in local]
        self.start_hour = int(start_hour)

    @classmethod
    def from_config(cls, raw) -> "TrafficModel | None":
        if not raw:
            return None
        if isinstance(raw, str):
            raw = {"preset": raw}
        base = dict(PRESETS[raw["preset"]]) if "preset" in raw else {}
        base.update({k: v for k, v in raw.items() if k in ("arterial", "local")})
        return cls(base["arterial"], base["local"], raw.get("start_hour", 0))

    def factors(self, t_s: float) -> tuple[float, float]:
        h = (self.start_hour + int(t_s // 3600)) % len(self.arterial)
        return self.arterial[h], self.local[h]

    @staticmethod
    def key(fa: float, fl: float) -> str:
        if fa == 1.0 and fl == 1.0:
            return "travel_time"
        return f"tt@{fa:.3f}/{fl:.3f}"

    def weight_at(self, g: nx.DiGraph, t_s: float) -> str:
        """``t_s`` anındaki ağırlık adı; gerekiyorsa grafa o ağırlığı ekler."""
        fa, fl = self.factors(t_s)
        k = self.key(fa, fl)
        ensure_weight(g, k, fa, fl)
        return k


def is_arterial(d: dict) -> bool:
    return d["travel_time"] > 0 and d["length"] / d["travel_time"] > ARTERIAL_KMH / 3.6


def ensure_weight(g: nx.DiGraph, key: str, fa: float, fl: float) -> None:
    if key == "travel_time" or g.graph.get(f"vmax:{key}"):
        return
    vmax = 0.0
    for u, v, d in g.edges(data=True):
        tt = d["travel_time"] / (fa if is_arterial(d) else fl)
        d[key] = tt
        if tt > 0:
            vmax = max(vmax, euclid(g, u, v) / tt)
    g.graph[f"vmax:{key}"] = vmax or g.graph["max_speed_mps"]
    g.graph[f"factors:{key}"] = (fa, fl)


def restore_edge(g: nx.DiGraph, u, v, data: dict) -> None:
    """Kapalı yolu ağa geri ekler.

    Yol kapalıyken trafik saati değiştiyse o saatin ağırlığı bu kenara hiç
    yazılmamıştır; ağda tanımlı bütün saat ağırlıkları burada tamamlanır.
    A* sezgiselinin en yüksek hızı da bu kenarı kapsayacak biçimde güncellenir.
    """
    g.add_edge(u, v, **data)
    d = g[u][v]
    for name in [k for k in g.graph if isinstance(k, str) and k.startswith("factors:")]:
        key = name[len("factors:"):]
        fa, fl = g.graph[name]
        d[key] = d["travel_time"] / (fa if is_arterial(d) else fl)
        if d[key] > 0:
            g.graph[f"vmax:{key}"] = max(g.graph[f"vmax:{key}"], euclid(g, u, v) / d[key])


def vmax_for(g: nx.DiGraph, key: str) -> float:
    return g.graph["max_speed_mps"] if key == "travel_time" else g.graph[f"vmax:{key}"]


def heuristic_for(g: nx.DiGraph, key: str, target):
    """A* için kabul edilebilir süre sezgiseli, verilen ağırlığa göre."""
    vmax = vmax_for(g, key)
    tx, ty = g.nodes[target]["x"], g.nodes[target]["y"]
    nodes = g.nodes
    return lambda n: math.hypot(nodes[n]["x"] - tx, nodes[n]["y"] - ty) / vmax
