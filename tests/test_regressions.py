"""23 Aralık 2026 hata taramasında bulunan sorunların testleri."""
import json
import math
import random

import networkx as nx
import pytest

from acil_dispatch.experiments.metrics import collect_metrics, mean_ci, paired_test, t_quantile, wilcoxon_p
from acil_dispatch.model import VehicleState
from acil_dispatch.network import TravelTimeOracle
from acil_dispatch.network.graph import nearest_edge_latlon
from acil_dispatch.network.shortest_path import astar, shortest_path_dijkstra
from acil_dispatch.network.traffic import heuristic_for
from acil_dispatch.policies import make_policy
from acil_dispatch.sim import CallSpec, ScenarioConfig, Simulation, build_network
from acil_dispatch.web import browser, service
from acil_dispatch.web.session import Session

ISTANBUL = "istanbul_cok_tipli"


def istanbul(overrides=None, **kw):
    service._network.cache_clear()       # saat ağırlıkları önceki oturumdan kalmasın
    raw = service.apply_overrides(service._raw(ISTANBUL), overrides)
    return Session(raw, service._scenario(ISTANBUL, None)[1], **kw)


def closable(g, k=0):
    edges = [e for e in g.edges() if e[0] != e[1]]
    random.Random(k).shuffle(edges)
    for u, v in edges:
        h = g.copy()
        h.remove_edges_from([(u, v), (v, u)])
        if nx.is_strongly_connected(h):
            return u, v


def grid_sim(calls=(), types=None, stations=None, **over):
    cfg = ScenarioConfig.from_dict({
        "name": "t", "seed": 0, "duration_h": 3,
        "network": {"kind": "grid", "rows": 10, "cols": 10, "spacing_m": 200, "seed": 1, "drop_fraction": 0},
        "stations": stations or [{"at": [0.0, 0.0], "vehicles": {"ambulance": 1}}],
        "arrivals_per_hour": 0,
        "incident_types": types or [{"name": "tibbi", "requirements": {"ambulance": 1}}], **over})
    g = build_network(cfg)
    return Simulation(g, cfg, list(calls), make_policy("p0"), oracle=TravelTimeOracle(g), record=True)


# ------------------------------------------------------------------ yol kapatma
@pytest.mark.parametrize("start,k", [(0, 0), (0, 1), (6300, 0), (6300, 1)])
def test_timed_closure_survives_traffic_change(start, k):
    s = istanbul()
    s.advance_to(start)
    u, v = closable(s.g, k)
    s.sim.close_road(u, v, minutes=30)
    s.advance_to(s.sim.end_time)          # eskiden KeyError 'tt@...'
    assert not s.sim.closed
    assert all(i.resolved_at is not None for i in s.sim.incidents.values())
    key = s.sim.traffic.weight_at(s.sim.g, 2.5 * 3600)
    assert all(key in d for *_, d in s.sim.g.edges(data=True))


def test_astar_optimal_after_reopening_fastest_road():
    sim = grid_sim(traffic={"arterial": [1.0, 0.5], "local": [1.0, 0.9]})
    g = sim.g
    a, b = max(g.edges(), key=lambda e: g[e[0]][e[1]]["length"] / g[e[0]][e[1]]["travel_time"])
    sim.close_road(a, b, minutes=90)
    sim.advance(2 * 3600)
    for t in (99, 55, 7):
        d = shortest_path_dijkstra(sim.g, 0, t, sim.weight)
        assert astar(sim.g, 0, t, sim.weight, heuristic_for(sim.g, sim.weight, t)).cost == pytest.approx(d.cost)


def test_indefinite_closure_not_reopened_by_old_timer():
    sim = grid_sim()
    sim.close_road(44, 45, minutes=30)
    sim.advance(600)
    sim.reopen_road(44, 45)
    sim.advance(900)
    sim.close_road(44, 45)
    sim.advance(3 * 3600)
    assert (44, 45) in sim.closed and (45, 44) in sim.closed
    assert sim.closure_log[-1][3] is None


def test_loop_road_can_be_closed_and_reopened():
    s = istanbul(auto_calls=False)
    u = next(u for u, v in s.g.edges() if u == v)
    s.sim.close_road(u, u, minutes=5)
    assert len(s.sim.closed) == 1
    s.advance_to(400)
    assert not s.sim.closed and s.sim.g.has_edge(u, u)
    s.sim.close_road(u, u)
    assert s.sim.reopen_road(u, u) == [(u, u)]


def test_touching_a_road_selects_that_road():
    g = service._scenario(ISTANBUL, None)[1]
    r = random.Random(1)
    edges = list(g.edges(data=True))
    for _ in range(100):
        u, v, d = r.choice(edges)
        ll = lambda n: (g.nodes[n]["lon"], g.nodes[n]["lat"])
        pts = d.get("geom_ll") or [ll(u), ll(v)]
        k, f = r.randrange(len(pts) - 1), r.uniform(0.05, 0.95)
        lon, lat = (pts[k][i] + (pts[k + 1][i] - pts[k][i]) * f for i in (0, 1))
        (a, b), dist = nearest_edge_latlon(g, lat, lon)
        assert dist < 0.5
        if {a, b} != {u, v}:              # yalnızca üst üste çizilen yollarda (ör. kesişim noktası)
            geo = g[a][b].get("geom_ll") or [ll(a), ll(b)]
            assert nearest_edge_latlon(g.edge_subgraph([(a, b)]), lat, lon)[1] < 0.5 and geo


def test_closing_far_from_any_road_is_refused():
    s = istanbul(auto_calls=False)
    with pytest.raises(ValueError, match="yakınında yol yok"):
        s.close_road(39.92, 32.85)


def test_detour_keeps_turnout_time():
    call = CallSpec(time=0, node=99, type_name="tibbi", priority=4, service_time=60)
    sim = grid_sim([call], turnout_s={"ambulance": 60})
    sim.advance(10)
    v = sim.vehicles[1]
    a, b = v.trip.path[3:5]
    sim.close_road(a, b)
    assert sim.closure_reroutes == 1
    assert v.trip.times[0] == 60          # hazırlık süresi atlanmaz
    assert sim.eta(v, 99) >= sim.oracle.time(0, 99)


def test_vehicle_never_starts_from_a_node_it_has_not_reached():
    """Bir kenarın ortasında yönlendirilen araç, o kenar bitmeden ikinci kez yönlendirilirse."""
    sim = grid_sim([CallSpec(time=0, node=99, type_name="tibbi", priority=4, service_time=60)])
    sim.advance(5)
    v = sim.vehicles[1]
    nxt, at = v.position(sim.now)
    assert at > sim.now
    v.incident_id = None
    sim._release(v)                       # geri çağrıldı: kenarın sonundan dönecek
    assert v.state == VehicleState.RETURNING and v.trip.times[0] == at
    assert v.position(sim.now) == (nxt, at)


# ------------------------------------------------------------- ekip ve metrikler

def test_escalation_restarts_partial_timer_and_partial_is_not_full_team():
    """İki araçlı ekip geç tamamlanıp olay büyüyünce ek araç için tam süre beklenir."""
    types = [{"name": "yangin", "requirements": {"fire": 2}, "escalation": {"prob": 1.0, "add": {"fire": 1}}}]
    calls = [CallSpec(time=0, node=1, type_name="yangin", priority=4, service_time=60, escalate=True)]
    sim = grid_sim(calls, types, [{"at": [0, 0], "vehicles": {"fire": 1}}, {"at": [1, 1], "vehicles": {"fire": 1}}],
                   partial_start_min=6)
    sim.run()
    i = sim.incidents[1]
    assert i.escalated_at > i.first_arrival + 60          # eski sayaç büyümeden önce başlamıştı
    assert i.partial and i.work_started == pytest.approx(i.escalated_at + 360)
    assert math.isinf(i.full_team_arrival)
    m = collect_metrics(sim, "p0", 0)
    assert math.isnan(m.full_resp_mean_min) and m.partial_pct == 100 and m.first_resp_mean_min > 0
    assert [sum(r.values()) for _, r in i.req_log] == [2, 3, 2]


def test_report_separates_waiting_from_ongoing():
    s = istanbul(seed=3000)
    st = s.advance_to(5400)
    m = s.report()["metrics"]
    assert m["pending"] == st["stats"]["pending_calls"] < m["unserved"] == st["stats"]["active_calls"]


def test_statistics_without_scipy_match_scipy(monkeypatch):
    from scipy import stats
    for df in (3, 5, 9, 29):
        assert t_quantile(0.975, df) == pytest.approx(stats.t.ppf(0.975, df), rel=0.01)
    r = random.Random(4)
    for n in (6, 12, 30, 80):
        d = [r.gauss(0.3, 1) for _ in range(n)]
        assert wilcoxon_p(d) == pytest.approx(stats.wilcoxon(d).pvalue, abs=1e-3)
    assert wilcoxon_p([0.0, 0.0]) == 1.0
    import sys
    monkeypatch.setitem(sys.modules, "scipy", None)
    runs = [type("R", (), {"policy": p, "seed": k, "first_resp_mean_min": k + (p == "b") * (k + 1)})() for k in range(8)
            for p in "ab"]
    assert paired_test(runs, "a", "b")[1] == pytest.approx(2 / 2**8)
    assert mean_ci([1.0, 2.0, 3.0])[1] == pytest.approx(4.303 / math.sqrt(3), rel=0.01)


# --------------------------------------------------------------------- oturum
def test_step_skips_patrol_moves_but_not_to_the_end():
    s = istanbul()
    n = len(s.sim.event_log)
    s.step()
    assert len(s.sim.event_log) > n       # her adımda görünür bir olay
    s = istanbul(auto_calls=False)
    s.step()
    assert s.sim.now < 3600               # yalnızca devriye varken sona atlamaz


def _fingerprint(s, t):
    log = lambda rows: [r for r in rows if r[0] <= t]
    return log(s.sim.event_log), log(s.sim.state_log)


def test_rewind_replays_the_same_past_then_branches():
    s = istanbul()
    s.advance_to(700)
    s.add_call(41.0082, 28.9784, 4, "yangin")
    s.step()
    s.set_policy("p2")
    s.advance_to(1500)
    s.add_call(41.0130, 28.9550, 3)
    s.advance_to(4000)
    before = _fingerprint(s, 2000)
    total = len(s.sim.incidents)
    st = s.rewind_to(2000)
    assert st["now"] == 2000 and _fingerprint(s, 2000) == before
    assert len(s.sim.incidents) <= total and s.options["policy"] == "p2"
    s.add_call(41.0082, 28.9784, 4)
    assert s.sim.incidents[max(s.sim.incidents)].created == 2000
    s.rewind_to(100)                      # politika değişikliğinden de önce
    assert s.options["policy"] == "p1" and not any(i.manual for i in s.sim.incidents.values())


def test_rewind_restores_closures():
    s = istanbul(auto_calls=False)
    u, v = closable(s.g, 2)
    pts = s.g[u][v].get("geom_ll") or [(s.g.nodes[n]["lon"], s.g.nodes[n]["lat"]) for n in (u, v)]
    lon, lat = ((pts[0][i] + pts[1][i]) / 2 for i in (0, 1))
    s.close_road(lat, lon, 30)
    with pytest.raises(ValueError):
        s.close_road(39.0, 28.0)          # reddedilen işlem geri sarmada tekrarlanmaz
    s.advance_to(3000)
    assert not s.sim.closed
    s.rewind_to(600)
    assert s.sim.closed


@pytest.mark.parametrize("lat,lon", [(math.nan, 28.9), (999, 28.9), (41.0, 400)])
def test_invalid_coordinates_are_refused(lat, lon):
    s = istanbul(auto_calls=False)
    with pytest.raises(ValueError, match="koordinat"):
        s.add_call(lat, lon, 4)
    assert not s.sim.incidents


# ------------------------------------------------------------- köprü ve sunucu
def test_browser_benchmark_and_chunked_compare():
    with pytest.raises(ValueError):
        browser.call("benchmark", json.dumps({"scenario": "ornek_grid", "pairs": 0}))
    ps = ["p0", "p1"]
    ov = {"duration_h": 1}
    runs = []
    for i in (1, 0):                      # sıra karışık gelebilir
        runs += json.loads(browser.call("compare_runs", json.dumps(
            {"scenario": "ornek_grid", "policies": ps, "index": i, "overrides": ov})))
    out = json.loads(browser.call("compare_summary", json.dumps({"scenario": "ornek_grid", "policies": ps, "runs": runs})))
    ref = service.compare("ornek_grid", ps, 2, ov)
    assert out["seeds"] == 2 and out["first_seed"] == ref["first_seed"]
    for p in ps:
        for f in ("first_resp_mean_min", "within_target_pct"):
            assert out["summary"][p][f] == pytest.approx(ref["summary"][p][f])


def test_api_applies_traffic_override():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from acil_dispatch.web.api import app
    c = TestClient(app)

    def traffic(ov):
        r = c.post("/api/simulate", json={"scenario": ISTANBUL, "policy": "p0", "overrides": {"duration_h": 1, **ov}})
        assert r.status_code == 200
        return r.json()["traffic"]
    assert traffic({})[0] == [0.75, 0.9]
    assert traffic({"traffic": 17})[0] == [0.4, 0.7]
    assert traffic({"traffic": None}) is None
    assert c.post("/api/simulate", json={"scenario": ISTANBUL, "overrides": {"traffic": 24}}).status_code == 400
