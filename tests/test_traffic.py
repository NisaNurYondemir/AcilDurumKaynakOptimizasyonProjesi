"""Trafik (saate bağlı, yol sınıfına göre) ve yol kapatma."""
import math

import networkx as nx
import pytest

from acil_dispatch.model import VehicleState
from acil_dispatch.network import TravelTimeOracle
from acil_dispatch.network.traffic import TrafficModel, is_arterial
from acil_dispatch.policies import make_policy
from acil_dispatch.sim import CallSpec, ScenarioConfig, Simulation, build_network

BASE = {
    "name": "trafik", "seed": 0, "duration_h": 3,
    "network": {"kind": "grid", "rows": 9, "cols": 9, "spacing_m": 200, "seed": 1, "drop_fraction": 0},
    "stations": [{"at": [0.0, 0.0], "vehicles": {"ambulance": 1}}],
    "arrivals_per_hour": 0,
    "incident_types": [{"name": "tibbi", "requirements": {"ambulance": 1}}],
}


def make(over=None, calls=(), routing="oracle"):
    cfg = ScenarioConfig.from_dict({**BASE, **(over or {})})
    g = build_network(cfg)
    return Simulation(g, cfg, list(calls), make_policy("p0"), oracle=TravelTimeOracle(g),
                      record=True, routing=routing)


def call(t, node):
    return CallSpec(time=t, node=node, type_name="tibbi", priority=4, service_time=300)


def test_rush_hour_slows_arterials_more_and_changes_eta():
    traffic = {"arterial": [1.0, 0.3], "local": [1.0, 0.9]}
    far = 80
    sim = make({"traffic": traffic}, calls=[call(10, far), call(3600 + 10, far)]).run()
    i1, i2 = sim.incidents[1], sim.incidents[2]
    assert i2.first_arrival - i2.created > i1.first_arrival - i1.created
    # Yoğun saatte ana cadde payı azalır: rota ara sokaklara kayar.
    g = sim.g
    trips = [t for t in sim.recorded_trips if t[5] == "scene"]
    share = []
    for t in trips:
        path = t[2]
        art = sum(g[a][b]["length"] for a, b in zip(path, path[1:]) if is_arterial(g[a][b]))
        share.append(art / sum(g[a][b]["length"] for a, b in zip(path, path[1:])))
    assert share[1] < share[0]


@pytest.mark.parametrize("routing", ["dijkstra", "astar"])
def test_routers_use_traffic_weights_and_stay_optimal(routing):
    traffic = {"arterial": [0.4], "local": [0.9]}
    sim = make({"traffic": traffic}, calls=[call(0, 80)], routing=routing).run()
    key = sim.weight
    assert key != "travel_time"
    t = [t for t in sim.recorded_trips if t[5] == "scene"][0]
    ref = nx.shortest_path_length(sim.g, t[2][0], 80, weight=key)
    assert t[3][-1] - t[3][0] == pytest.approx(ref)


def test_closing_road_detours_moving_vehicle():
    sim = make(calls=[call(0, 80)])
    sim.advance(20.0)
    v = sim.vehicles[1]
    assert v.state == VehicleState.DISPATCHED
    path = list(v.trip.path)
    start, _ = v.position(sim.now)
    k = path.index(start)
    a, b = path[k + 2], path[k + 3]          # ileride, rotadaki bir yol
    sim.close_road(a, b)
    assert sim.closure_reroutes == 1
    new = v.trip.path
    assert not any((x, y) in {(a, b), (b, a)} for x, y in zip(new, new[1:]))
    sim.run()
    assert sim.incidents[1].resolved_at is not None
    assert "DETOUR" in {e[1] for e in sim.event_log}


def test_closure_that_disconnects_is_rejected():
    sim = make()
    corner = 0
    nbrs = list(sim.g.successors(corner))
    sim.close_road(corner, nbrs[0])
    with pytest.raises(ValueError):
        sim.close_road(corner, nbrs[1])     # köşe tamamen kopardı
    assert sim.g.has_edge(corner, nbrs[1])


def test_timed_closure_reopens_and_shared_graph_untouched():
    sim = make()
    base_edges = sim.base_g.number_of_edges()
    sim.close_road(40, 41, minutes=10)
    assert not sim.g.has_edge(40, 41) and not sim.g.has_edge(41, 40)
    assert sim.base_g.number_of_edges() == base_edges     # paylaşılan ağ değişmedi
    sim.advance(11 * 60)
    assert sim.g.has_edge(40, 41) and sim.g.has_edge(41, 40)
    assert sim.closure_log[0][3] == pytest.approx(600)


def test_scheduled_closure_from_config():
    sim = make({"closures": [{"at": [0.5, 0.5], "start_min": 5, "duration_min": 30, "name": "Kaza"}]})
    sim.advance(6 * 60)
    assert len(sim.closed) == 2
    assert sim.closure_log[0][4] == "Kaza"
    sim.advance(40 * 60)
    assert not sim.closed


def test_traffic_presets():
    m = TrafficModel.from_config("istanbul")
    fa, fl = m.factors(18 * 3600)
    assert fa < fl < 1.0
    assert m.factors(3 * 3600) == (1.0, 1.0)
    with pytest.raises(ValueError):
        TrafficModel([1.0], [0.0])
