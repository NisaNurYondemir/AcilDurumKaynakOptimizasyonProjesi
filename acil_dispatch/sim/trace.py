"""Simülasyon kaydı (trace): arayüzün koşuyu yeniden oynatması için.

Motor ``record=True`` ile çalıştırıldığında her yolculuğu (düğüm listesi ve
düğümlere varış zamanları), her durum değişikliğini ve olay günlüğünü
tutar. ``build_trace`` bunları, ağın enlem/boylam geometrisiyle birlikte
JSON'a hazır bir sözlüğe çevirir.

Oynatıcı, t anında bir aracın konumunu şöyle bulur: başlangıç zamanı t'den
küçük ya da eşit olan son yolculuğu alır ve iki düğüm arasında doğrusal
enterpolasyon yapar. Yolculuk bitmişse araç son düğümde bekliyordur.
Yeniden yönlendirmede yeni yolculuk aracın bir sonraki düğüme varacağı
anda başlar, bu yüzden eski yolculuk o ana kadar geçerli kalır.
"""
from __future__ import annotations

import math

import networkx as nx

# Sentetik ağlar metre cinsinden (x, y) taşır; haritada gösterebilmek için
# Kadıköy çevresine yerleştirilir. Yalnızca görselleştirme içindir.
DEFAULT_ANCHOR = (40.9900, 29.0290)  # (enlem, boylam)
TRACE_VERSION = 1


def node_lonlat(g: nx.DiGraph, anchor: tuple[float, float] = DEFAULT_ANCHOR) -> dict:
    """Düğüm → (boylam, enlem).

    Gerçek ağ düğümlerinde indirme sırasında saklanan enlem/boylam kullanılır
    (tarayıcıda pyproj yok). Yoksa projeksiyonlu ağda pyproj, sentetik ağda
    yerel düzlem.
    """
    if g.number_of_nodes() and all("lat" in d and "lon" in d for _, d in g.nodes(data=True)):
        return {n: (d["lon"], d["lat"]) for n, d in g.nodes(data=True)}
    crs = g.graph.get("crs")
    xs = {n: d["x"] for n, d in g.nodes(data=True)}
    ys = {n: d["y"] for n, d in g.nodes(data=True)}
    if crs and str(crs).lower() not in ("none", "epsg:4326"):
        try:
            from pyproj import Transformer
            tf = Transformer.from_crs(str(crs), "EPSG:4326", always_xy=True)
            return {n: tf.transform(xs[n], ys[n]) for n in g.nodes}
        except Exception:  # pragma: no cover - pyproj yoksa yerel düzleme düş
            pass
    cx = (min(xs.values()) + max(xs.values())) / 2
    cy = (min(ys.values()) + max(ys.values())) / 2
    lat0, lon0 = anchor
    m_per_deg_lat = 111_320.0
    m_per_deg_lon = 111_320.0 * math.cos(math.radians(lat0))
    return {n: (lon0 + (xs[n] - cx) / m_per_deg_lon, lat0 + (ys[n] - cy) / m_per_deg_lat)
            for n in g.nodes}


def _r(x: float, nd: int = 1):
    if x is None or (isinstance(x, float) and (math.isinf(x) or math.isnan(x))):
        return None
    return round(float(x), nd)


def network_geometry(g: nx.DiGraph) -> dict:
    """Ağın düğümleri ve (yönsüz tekilleştirilmiş) kenarları; oynatıcı ve harita için.

    Kenar: [u, v, ana cadde mi, kıvrımlar]. Kıvrımlar (varsa) u'dan v'ye
    [boylam, enlem] listesidir; gerçek ağda sokağın şeklini verir.
    """
    ll = node_lonlat(g)
    nodes = sorted(g.nodes)
    index = {n: i for i, n in enumerate(nodes)}
    seen, edges = set(), []
    for u, v, d in g.edges(data=True):
        key = (min(index[u], index[v]), max(index[u], index[v]))
        if key in seen:
            continue
        seen.add(key)
        fast = d["length"] / d["travel_time"] > 40 / 3.6 if d["travel_time"] > 0 else False
        geom = d.get("geom_ll")
        if geom is None and g.has_edge(v, u):
            rg = g[v][u].get("geom_ll")
            geom = list(reversed(rg)) if rg else None
        if geom is not None and index[u] != key[0]:
            geom = list(reversed(geom))
        edges.append([key[0], key[1], 1 if fast else 0,
                      [[round(x, 6), round(y, 6)] for x, y in geom] if geom else None])
    return {
        "nodes": [[round(ll[n][0], 6), round(ll[n][1], 6)] for n in nodes],
        "node_ids": nodes,
        "edges": edges,
    }


def _traffic_hours(sim) -> list | None:
    """Saatlik [ana cadde, ara sokak] hız çarpanları (trafik yoksa None)."""
    t = getattr(sim, "traffic", None)
    if t is None:
        return None
    hours = int(math.ceil(max(sim.now, sim.cfg.duration_s) / 3600.0)) or 1
    return [list(t.factors(h * 3600.0)) for h in range(hours)]


def build_trace(sim, policy_name: str, seed: int, metrics: dict | None = None,
                include_network: bool = True) -> dict:
    """Bir ``Simulation`` koşusunu JSON'a hazır sözlüğe çevirir.

    Düğümler ağ geometrisindeki sıra numarasıyla (``nodes`` dizisindeki
    indeks) gösterilir; bu, büyük ağlarda dosyayı küçültür.
    """
    if not sim.record:
        raise ValueError("Simulation(record=True) ile çalıştırılmalı")
    index = {n: i for i, n in enumerate(sorted(sim.g.nodes))}
    stations = {}
    for v in sim.vehicles.values():
        st = stations.setdefault(v.home_node, {"node": index[v.home_node], "vehicles": {}})
        st["vehicles"][v.kind.value] = st["vehicles"].get(v.kind.value, 0) + 1
    names, sources = {}, {}
    from .scenario import place_stations
    for node, spec in place_stations(sim.g, sim.cfg.stations):
        names.setdefault(node, spec.name)
        sources.setdefault(node, spec.source)
    out = {
        "version": TRACE_VERSION,
        "meta": {
            "scenario": sim.cfg.name,
            "policy": policy_name,
            "policy_description": getattr(sim.policy, "description", ""),
            "seed": seed,
            "duration_s": sim.cfg.duration_s,
            "end_s": _r(sim.now),
            "target_response_min": sim.cfg.target_response_min,
            "synthetic_network": not all("lat" in d for _, d in sim.g.nodes(data=True)),
        },
        "stations": [{"name": names.get(n, ""), "source": sources.get(n, ""), **st}
                     for n, st in stations.items()],
        "vehicles": [{"id": v.id, "kind": v.kind.value, "home": index[v.home_node]}
                     for v in sim.vehicles.values()],
        "incidents": [{
            "id": i.id, "type": i.type_name, "node": index[i.node], "priority": i.priority,
            "created": _r(i.created), "first_dispatch": _r(i.first_dispatch),
            "resolved": _r(i.resolved_at), "service": _r(i.service_time),
            "requirements": {k.value: n for k, n in i.requirements.items()},
            # Gereksinimin geçmişi (büyüme, eksik ekip): oynatıcı geri sarınca doğru sayıyı gösterir.
            "req_log": [[_r(t), {k.value: n for k, n in req.items()}] for t, req in i.req_log],
            "assigned": {k.value: ids for k, ids in i.assigned.items()},
            "arrivals": {str(vid): _r(t) for vid, t in i.arrivals.items()},
            "transport": i.transport,
            "hospital": i.hospital_id,
            "hospital_arrival": _r(i.hospital_arrival),
            "escalated": _r(i.escalated_at),
        } for i in sim.incidents.values()],
        "hospitals": [{"id": h.id, "name": h.name, "node": index[h.node], "capacity": h.capacity,
                       "specialties": list(h.specialties),
                       "source": (sim.cfg.hospitals[h.id - 1].source if h.id - 1 < len(sim.cfg.hospitals) else "")}
                      for h in getattr(sim, "hospitals", {}).values()],
        # Yol kapatmaları: [u, v (düğüm indeksi), başlangıç, bitiş veya null, ad]
        "closures": [[index[u], index[v], _r(t0), _r(t1), name]
                     for u, v, t0, t1, name in getattr(sim, "closure_log", [])],
        "traffic": _traffic_hours(sim),
        # Devriye alanı olan araçlar (polis): oynatıcı "Devriyede" durumunu gösterir.
        "patrol_vehicles": sorted(getattr(sim, "_patrol_nodes", {})),
        # Her yolculuk: [araç id, olay id veya null, [düğüm indeksleri], [zamanlar],
        #                rota algoritması, hesap süresi (ms), genişletilen düğüm, uzunluk (m),
        #                amaç: scene | hospital | return | patrol]
        "trips": [[vid, iid, [index[n] for n in path], [_r(t) for t in times],
                   info.algorithm if info else None, _r(info.compute_ms, 3) if info else None,
                   info.expanded if info else None, _r(info.length_m) if info else None, purpose]
                  for vid, iid, path, times, info, purpose in sim.recorded_trips],
        # Durum değişimleri: [zaman, araç id, durum kodu]
        "states": [[_r(t), vid, s] for t, vid, s in sim.state_log],
        # Günlük: [zaman, tür, araç id veya null, olay id veya null]
        "events": [[_r(t), k, vid, iid] for t, k, vid, iid in sim.event_log],
        "metrics": metrics or {},
    }
    if include_network:
        out["network"] = network_geometry(sim.g)
    return out
