"""Faz 2: gerçekçi araç davranışları (hastaneye nakil, devriye, çıkış süresi, büyüme)."""
import pytest

from acil_dispatch.experiments import run_once
from acil_dispatch.model import VehicleKind, VehicleState
from acil_dispatch.network import TravelTimeOracle
from acil_dispatch.policies import make_policy
from acil_dispatch.sim import CallSpec, ScenarioConfig, Simulation

BASE = {
    "name": "davranis",
    "seed": 0,
    "duration_h": 2,
    "network": {"kind": "grid", "rows": 10, "cols": 10, "spacing_m": 150, "seed": 3},
    "stations": [{"name": "112", "at": [0.0, 0.0], "vehicles": {"ambulance": 1}}],
    "arrivals_per_hour": 0,
    "incident_types": [{"name": "tibbi", "requirements": {"ambulance": 1}, "transport_prob": 1.0,
                        "specialty": "kardiyoloji"}],
    "hospitals": [
        {"name": "Yakın ama birimsiz", "at": [0.1, 0.1], "capacity": 1, "specialties": ["travma"]},
        {"name": "Uzak kardiyoloji", "at": [1.0, 1.0], "capacity": 1, "specialties": ["kardiyoloji"]},
    ],
}


def make(raw_over=None, calls=(), policy="p0", record=True, seed=0, grid=None):
    raw = {**BASE, **(raw_over or {})}
    cfg = ScenarioConfig.from_dict(raw)
    from acil_dispatch.sim import build_network
    g = grid if grid is not None else build_network(cfg)
    sim = Simulation(g, cfg, list(calls), make_policy(policy), oracle=TravelTimeOracle(g),
                     record=record, seed=seed)
    return sim


def call(t=0.0, node=55, transport=True, handover=300.0, escalate=False, type_name="tibbi"):
    return CallSpec(time=t, node=node, type_name=type_name, priority=4, service_time=600,
                    transport=transport, escalate=escalate, handover_time=handover)


def test_ambulance_goes_to_hospital_with_required_specialty_then_home():
    sim = make(calls=[call()]).run()
    inc = sim.incidents[1]
    h = sim.hospitals[inc.hospital_id]
    assert h.name == "Uzak kardiyoloji"
    assert inc.hospital_arrival > inc.resolved_at
    states = [s for _, vid, s in sim.state_log if vid == 1]
    assert states == ["DISPATCHED", "ON_SCENE", "TRANSPORTING", "AT_HOSPITAL", "RETURNING", "IDLE"]
    assert sim.vehicles[1].node == sim.vehicles[1].home_node
    assert {t[5] for t in sim.recorded_trips} == {"scene", "hospital", "return"}


def test_full_hospital_makes_ambulances_wait_in_queue():
    raw = {"stations": [{"at": [0.0, 0.0], "vehicles": {"ambulance": 2}}],
           "hospitals": [{"name": "Tek yatak", "at": [0.5, 0.5], "capacity": 1}],
           "incident_types": [{"name": "tibbi", "requirements": {"ambulance": 1}, "transport_prob": 1.0}]}
    sim = make(raw, calls=[call(node=11, handover=1200.0), call(node=12, handover=1200.0)]).run()
    h = sim.hospitals[1]
    assert h.handovers == 2
    assert h.wait_total > 0              # ikinci ambulans sırada bekledi
    for v in sim.vehicles.values():
        assert v.state == VehicleState.IDLE


def test_ambulance_at_hospital_is_not_assignable():
    first = make(calls=[call()]).run()
    at_hosp = first.incidents[1].hospital_arrival
    handover_end = at_hosp + 300.0
    sim = make(calls=[call(), call(t=at_hosp + 10.0, node=20, transport=False)])
    sim.advance(at_hosp + 20.0)
    v = sim.vehicles[1]
    assert v.state == VehicleState.AT_HOSPITAL
    assert v not in sim.assignable_vehicles()
    sim.run()
    second = sim.incidents[2]
    assert second.first_dispatch == pytest.approx(handover_end)   # devir bitince atandı
    assert second.resolved_at is not None


def test_no_hospital_configured_means_no_transport():
    sim = make({"hospitals": []}, calls=[call()]).run()
    assert sim.incidents[1].hospital_id is None
    assert "TRANSPORTING" not in {s for _, _, s in sim.state_log}


def test_police_patrols_takes_calls_from_patrol_and_resumes():
    raw = {"stations": [{"at": [0.5, 0.5], "vehicles": {"police": 1}, "patrol": {"radius_m": 500}}],
           "incident_types": [{"name": "asayis", "requirements": {"police": 1}}], "hospitals": []}
    sim = make(raw, calls=[call(t=900.0, node=0, transport=False, type_name="asayis")])
    sim.advance(600.0)
    v = sim.vehicles[1]
    assert v.state == VehicleState.PATROLLING
    assert v in sim.assignable_vehicles(VehicleKind.POLICE)
    sim.run()
    assert sim.patrol_dispatches == 1
    states = [s for _, vid, s in sim.state_log]
    i = states.index("ON_SCENE")
    assert states[i + 1] == "PATROLLING"      # olaydan sonra karakola değil devriyeye
    assert v.state == VehicleState.IDLE and v.node == v.home_node   # senaryo bitince karakolda
    # Devriye kullanım oranına sayılmaz: yalnızca görevde geçen süre sayılır.
    assert v.busy_time < 0.5 * sim.now


def test_turnout_delay_applies_only_from_station():
    raw = {"turnout_s": {"ambulance": 90}, "hospitals": []}
    sim0 = make({"hospitals": []}, calls=[call(transport=False)]).run()
    sim1 = make(raw, calls=[call(transport=False)]).run()
    d0 = sim0.incidents[1].first_arrival
    d1 = sim1.incidents[1].first_arrival
    assert d1 == pytest.approx(d0 + 90)


def test_escalation_requests_extra_vehicle():
    raw = {"stations": [{"at": [0.0, 0.0], "vehicles": {"fire": 3, "ambulance": 1}}], "hospitals": [],
           "incident_types": [{"name": "yangin", "requirements": {"fire": 1, "ambulance": 1},
                               "escalation": {"prob": 1.0, "add": {"fire": 1}}}]}
    sim = make(raw, calls=[call(transport=False, escalate=True, type_name="yangin")]).run()
    inc = sim.incidents[1]
    assert sim.escalations == 1 and inc.escalated_at is not None
    assert len(inc.assigned[VehicleKind.FIRE]) == 2
    assert inc.resolved_at == pytest.approx(inc.full_team_arrival + 600)


def test_partial_team_starts_work_and_prevents_deadlock():
    """İki yangın, iki itfaiye; ikisi de büyüyüp ikinci itfaiye ister.

    Her itfaiye kendi olayında öbürünü bekler (beklerken tutma kilitlenmesi).
    Eksik ekip kuralı olmadan hiçbir olay bitmezdi.
    """
    raw = {"stations": [{"at": [0.0, 0.0], "vehicles": {"fire": 1}},
                        {"at": [1.0, 1.0], "vehicles": {"fire": 1}}], "hospitals": [],
           "incident_types": [{"name": "yangin", "requirements": {"fire": 1},
                               "escalation": {"prob": 1.0, "add": {"fire": 1}}}],
           "partial_start_min": 10}
    calls = [call(t=0.0, node=1, transport=False, escalate=True, type_name="yangin"),
             call(t=0.0, node=98, transport=False, escalate=True, type_name="yangin")]
    sim = make(raw, calls=calls).run()
    assert all(i.resolved_at is not None for i in sim.incidents.values())
    assert sim.partial_starts == 2
    assert all(i.partial for i in sim.incidents.values())
    assert all(v.state == VehicleState.IDLE for v in sim.vehicles.values())


@pytest.mark.parametrize("policy", ["p0", "p1"])
def test_demo_scenario_runs_to_completion(policy):
    cfg = ScenarioConfig.from_yaml("configs/demo_cok_tipli.yaml")
    from acil_dispatch.sim import build_network
    g = build_network(cfg)
    sim, m = run_once(g, cfg, policy, cfg.seed)
    assert m.unserved == 0
    assert m.transports > 0 and m.patrol_dispatches > 0
    assert all(v.state == VehicleState.IDLE for v in sim.vehicles.values())


def test_old_scenario_call_sequence_unchanged():
    """Yeni rastgele çekilişler ayrı akıştan: eski senaryonun çağrıları değişmez."""
    from acil_dispatch.sim import build_network, generate_calls
    cfg = ScenarioConfig.from_yaml("configs/ornek_grid.yaml")
    g = build_network(cfg)
    calls = generate_calls(cfg, g, 1000)
    assert not any(c.transport or c.escalate for c in calls)
    assert [(round(c.time, 3), c.node) for c in calls[:3]] == [(round(c.time, 3), c.node) for c in
                                                                 generate_calls(cfg, g, 1000)[:3]]


def test_trace_has_no_overlapping_trips_per_vehicle():
    """Oynatıcı her araç için başlangıca göre sıralı, çakışmayan yolculuk bekler."""
    cfg = ScenarioConfig.from_yaml("configs/demo_cok_tipli.yaml")
    from acil_dispatch.sim import build_network
    from acil_dispatch.sim.trace import build_trace
    g = build_network(cfg)
    sim, _ = run_once(g, cfg, "p1", cfg.seed, record=True)
    tr = build_trace(sim, "p1", cfg.seed)
    by_vehicle = {}
    for t in tr["trips"]:
        by_vehicle.setdefault(t[0], []).append(t)
    for trips in by_vehicle.values():
        starts = [t[3][0] for t in trips]
        assert starts == sorted(starts)
        for a, b in zip(trips, trips[1:]):
            # yeni yolculuk, öncekinin bir düğümünde ve o düğüme varış anında başlar
            assert b[3][0] >= a[3][0]
            assert b[2][0] in a[2]
    assert {t[8] for t in tr["trips"]} == {"scene", "hospital", "return", "patrol"}
    assert tr["hospitals"] and all("name" in h for h in tr["hospitals"])


def test_decision_interval_batches_assignments():
    """Karar penceresi: ilk çağrıdan Δ sonra, biriken çağrılar için tek karar."""
    calls = [call(t=0.0, transport=False), call(t=20.0, node=44, transport=False)]
    raw = {"hospitals": [], "stations": [{"name": "112", "at": [0.0, 0.0], "vehicles": {"ambulance": 2}}],
           "decision_interval_s": 60}
    sim = make(raw, calls=calls, policy="p2").run()
    assigns = [t for t, kind, *_ in sim.event_log if kind == "ASSIGN"]
    assert assigns == [60.0, 60.0]
    assert sim.incidents[1].resolved_at is not None and sim.incidents[2].resolved_at is not None
    # Varsayılan (Δ = 0): hemen
    sim = make({**raw, "decision_interval_s": 0}, calls=calls, policy="p2").run()
    assert [t for t, kind, *_ in sim.event_log if kind == "ASSIGN"] == [0.0, 20.0]


def test_problem_floor_is_remaining_time_of_dispatched_vehicles():
    """P4 için: olaya önceden gönderilmiş, yoldaki aracın varışına kalan süre."""
    from acil_dispatch.policies.assignment import build_problem
    raw = {"hospitals": [], "stations": [{"name": "112", "at": [0.0, 0.0], "vehicles": {"ambulance": 1}}],
           "incident_types": [{"name": "tibbi", "requirements": {"ambulance": 2}}]}
    sim = make(raw, calls=[call(transport=False)])
    sim.advance(10.0)
    inc = sim.incidents[1]
    v = sim.vehicles[inc.assigned[VehicleKind.AMBULANCE][0]]
    assert v.state == VehicleState.DISPATCHED
    prob = build_problem(sim)
    assert prob.floor[1] == pytest.approx(v.trip.end_time - sim.now)
