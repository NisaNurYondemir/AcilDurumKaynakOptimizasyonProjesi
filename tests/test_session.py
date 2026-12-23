"""Etkileşimli oturum (v1 menüsü) ve rota algoritması seçimi testleri."""
import math

import pytest

from acil_dispatch.experiments.routing_benchmark import benchmark
from acil_dispatch.network.graph import graph_from_json, graph_to_json, nearest_node_latlon, synthetic_grid
from acil_dispatch.sim.trace import node_lonlat
from acil_dispatch.web import service
from acil_dispatch.web.session import Session


def _latlon_grid():
    """Enlem/boylamlı küçük ağ: elle çağrı testleri için."""
    g = synthetic_grid(8, 8, 150, seed=1)
    for n, (lon, lat) in node_lonlat(g, (41.0082, 28.9784)).items():
        g.nodes[n]["lat"], g.nodes[n]["lon"] = lat, lon
    return g


RAW = {
    "name": "t", "seed": 5, "duration_h": 2, "target_response_min": 8,
    "network": {"kind": "grid", "rows": 8, "cols": 8, "spacing_m": 150, "seed": 1},
    "stations": [{"name": "Merkez", "latlon": [41.0082, 28.9784], "vehicles": {"ambulance": 3}}],
    "arrivals_per_hour": 4,
    "incident_types": [{"name": "tibbi_acil", "requirements": {"ambulance": 1}}],
}


def test_json_network_roundtrip():
    g = _latlon_grid()
    h = graph_from_json(graph_to_json(g))
    assert h.number_of_nodes() == g.number_of_nodes() and h.number_of_edges() == g.number_of_edges()
    n = next(iter(g.nodes))
    assert math.isclose(h.nodes[n]["lat"], g.nodes[n]["lat"], abs_tol=1e-6)


def test_station_by_latlon_and_manual_call():
    g = _latlon_grid()
    s = Session(RAW, g, auto_calls=False)
    home = next(iter(s.sim.vehicles.values())).home_node
    assert home == nearest_node_latlon(g, 41.0082, 28.9784)[0]
    st = s.add_call(41.0090, 28.9790, 4)
    assert st["stats"]["total_calls"] == 1
    inc = s.sim.incidents[1]
    assert inc.manual and inc.priority == 4 and inc.created == 0
    assert inc.assigned  # hemen araç atandı
    # Harita dışındaki nokta en yakın yola taşınır ve not düşülür.
    st = s.add_call(40.9929, 29.0244, 3, label="Kadıköy")
    assert "haritanın dışında" in st["notes"][-1]["text"]


def test_step_advance_and_queue():
    g = _latlon_grid()
    s = Session(RAW, g, auto_calls=False)
    for _ in range(5):  # 3 araç, 5 kritik/düşük çağrı: 2'si kuyrukta beklemeli
        s.add_call(41.0090, 28.9790, 1)
    s.add_call(41.0075, 28.9770, 4)
    q = s.queue()
    assert len(q) == 3 and q[0]["priority"] == 4  # kuyruk önce önceliğe göre
    t0 = s.sim.now
    s.step()
    assert s.sim.now > t0
    s.advance_by(900)
    assert s.sim.now >= t0 + 900
    s.advance_by(6 * 3600)
    assert all(i.resolved_at is not None for i in s.sim.incidents.values())
    rep = s.report()
    assert rep["metrics"]["calls"] == 6 and rep["metrics"]["unserved"] == 0


@pytest.mark.parametrize("routing", ["dijkstra", "astar", "greedy", "auto"])
def test_routing_choice(routing):
    g = _latlon_grid()
    s = Session(RAW, g, routing=routing, seed=9)
    s.advance_by(2 * 3600)
    algos = {t[4].algorithm for t in s.sim.recorded_trips if t[4]}
    assert algos and (algos <= {"dijkstra", "astar", "greedy"} if routing == "auto" else algos <= {routing})


def test_greedy_never_beats_dijkstra_on_route_time():
    g = _latlon_grid()
    res = benchmark(g, pairs=30, seed=1, memory=False)["algorithms"]
    assert res["dijkstra"]["ratio"]["mean"] == pytest.approx(1.0)
    assert res["astar"]["ratio"]["mean"] == pytest.approx(1.0)
    assert res["greedy"]["ratio"]["mean"] >= 1.0


def test_reset_and_switches():
    g = _latlon_grid()
    s = Session(RAW, g)
    s.advance_by(1800)
    s.set_routing("greedy")
    s.set_policy("p0")
    st = s.reset()
    assert st["now"] == 0 and st["options"]["routing"] == "greedy" and st["options"]["policy"] == "p0"


def test_browser_bridge():
    from acil_dispatch.web import browser
    import json
    st = json.loads(browser.call("session_new", json.dumps({"scenario": "demo_cok_tipli"})))
    assert st["now"] == 0
    st = json.loads(browser.call("advance_by", json.dumps({"seconds": 900})))
    assert st["now"] == 900
    with pytest.raises(ValueError):
        browser.call("yok")


def test_real_network_geometry_uses_stored_latlon():
    """Tarayıcıda pyproj yok: harita koordinatları düğümdeki enlem/boylamdan gelmeli."""
    from pathlib import Path
    from acil_dispatch.network.graph import load_graph_json
    from acil_dispatch.sim.trace import network_geometry
    path = Path(__file__).resolve().parents[1] / "data/networks/istanbul_1km.json"
    if not path.exists():
        pytest.skip("İstanbul ağı yok")
    g = load_graph_json(path)
    geo = network_geometry(g)
    lons = [p[0] for p in geo["nodes"]]
    lats = [p[1] for p in geo["nodes"]]
    # v1 merkezi (41.0082, 28.9784) ağın içinde olmalı
    assert min(lats) < 41.0082 < max(lats) and min(lons) < 28.9784 < max(lons)


def test_close_and_reopen_road_from_map():
    """Haritadan yol kapatma: süreli kapatma kayda düşer, kendiliğinden ya da elle açılır."""
    g = _latlon_grid()
    s = Session(RAW, g, auto_calls=False)
    st = s.close_road(41.0090, 28.9790, 10)
    (u, v, t0, t1, _), = st["trace"]["closures"]
    assert t0 == 0 and t1 == 600
    assert any(e[1] == "CLOSE" for e in st["trace"]["events"])
    assert "kapatıldı" in st["notes"][-1]["text"]
    assert g.has_edge(s.nodes[u], s.nodes[v])           # paylaşılan ağ değişmez
    assert not s.sim.g.has_edge(s.nodes[u], s.nodes[v])
    st = s.advance_by(900)
    assert s.sim.g.has_edge(s.nodes[u], s.nodes[v])       # süre dolunca açıldı
    st = s.close_road(41.0090, 28.9790)                  # süresiz
    u, v = st["trace"]["closures"][-1][:2]
    assert st["trace"]["closures"][-1][3] is None
    st = s.reopen_road(u, v)
    assert st["trace"]["closures"][-1][3] == st["now"]
    with pytest.raises(ValueError):
        s.reopen_road(u, v)


def test_traffic_override_and_state():
    raw = service.apply_overrides({**RAW, "traffic": {"preset": "istanbul", "start_hour": 3}}, {"traffic": 17})
    assert raw["traffic"] == {"preset": "istanbul", "start_hour": 17}
    assert "traffic" not in service.apply_overrides(raw, {"traffic": None})
    assert service.apply_overrides(RAW, {"traffic": 8})["traffic"] == {"preset": "istanbul", "start_hour": 8}
    with pytest.raises(ValueError):
        service.apply_overrides(RAW, {"traffic": 24})
    s = Session(raw, _latlon_grid(), auto_calls=False)
    tn = s.state()["traffic_now"]
    assert tn["hour"] == 17 and tn["arterial"] < tn["local"] <= 1
    assert Session(RAW, _latlon_grid(), auto_calls=False).state()["traffic_now"] is None
