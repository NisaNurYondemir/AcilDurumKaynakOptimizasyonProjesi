"""Kayıt (trace) ve API testleri."""
import math

import pytest

from acil_dispatch.experiments.runner import run_once
from acil_dispatch.sim import ScenarioConfig, build_network
from acil_dispatch.sim.trace import build_trace
from acil_dispatch.web import service

DEMO = "demo_cok_tipli"


def _trace(policy="p0"):
    cfg = ScenarioConfig.from_yaml(service.CONFIG_DIR / f"{DEMO}.yaml")
    g = build_network(cfg)
    sim, m = run_once(g, cfg, policy, cfg.seed, record=True)
    return sim, build_trace(sim, policy, cfg.seed, m.as_dict())


def test_record_does_not_change_results():
    cfg = ScenarioConfig.from_yaml(service.CONFIG_DIR / f"{DEMO}.yaml")
    g = build_network(cfg)
    _, a = run_once(g, cfg, "p1", cfg.seed)
    _, b = run_once(g, cfg, "p1", cfg.seed, record=True)
    da, db = a.as_dict(), b.as_dict()
    da.pop("decision_ms_mean"), db.pop("decision_ms_mean")
    assert da == db


def test_trace_is_consistent():
    sim, tr = _trace()
    n_nodes = len(tr["network"]["nodes"])
    assert len(tr["vehicles"]) == len(sim.vehicles)
    assert len(tr["incidents"]) == len(sim.incidents)
    for vid, iid, path, times, *_ in tr["trips"]:
        assert len(path) == len(times) and len(path) >= 1
        assert all(0 <= n < n_nodes for n in path)
        assert all(t2 >= t1 for t1, t2 in zip(times, times[1:]))
    # Her varış, o araca o olay için kaydedilmiş bir yolculuğun sonunda olur.
    ends = {(vid, iid): times[-1] for vid, iid, _, times, *_ in tr["trips"] if iid is not None}
    for inc in tr["incidents"]:
        for vid, t in inc["arrivals"].items():
            assert math.isclose(ends[(int(vid), inc["id"])], t, abs_tol=0.11)
    kinds = {e[1] for e in tr["events"]}
    assert {"CALL", "ASSIGN", "ARRIVE", "CLEAR", "HOME"} <= kinds


def test_overrides():
    raw = service._raw(DEMO)
    out = service.apply_overrides(raw, {"arrival_scale": 2, "duration_h": 2,
                                        "stations": [{"vehicles": {"ambulance": 1}}] * len(raw["stations"])})
    assert out["duration_h"] == 2
    assert out["arrivals_per_hour"][0] == raw["arrivals_per_hour"][0] * 2
    assert all(s["vehicles"] == {"ambulance": 1} for s in out["stations"])
    with pytest.raises(ValueError):
        service.apply_overrides(raw, {"arrival_scale": 0})


def test_api():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from acil_dispatch.web.api import app

    c = TestClient(app)
    assert c.get("/api/health").json()["ok"]
    ids = [s["id"] for s in c.get("/api/scenarios").json()]
    assert DEMO in ids
    r = c.post("/api/simulate", json={"scenario": DEMO, "policy": "p1", "seed": 5,
                                      "overrides": {"duration_h": 1}})
    assert r.status_code == 200 and r.json()["meta"]["seed"] == 5
    r = c.post("/api/compare", json={"scenario": DEMO, "policies": ["p0", "p1"], "seeds": 3,
                                     "overrides": {"duration_h": 1}})
    body = r.json()
    assert r.status_code == 200 and set(body["summary"]) == {"p0", "p1"}
    assert len(body["runs"]) == 6
    assert c.post("/api/simulate", json={"scenario": "yok", "policy": "p0"}).status_code == 404
    assert c.post("/api/simulate", json={"scenario": DEMO, "policy": "p9"}).status_code == 400
    assert c.post("/api/compare", json={"scenario": DEMO, "seeds": 999}).status_code == 400
