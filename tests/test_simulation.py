import math

import pytest

from acil_dispatch.experiments import run_once
from acil_dispatch.model import Trip, VehicleKind, VehicleState
from acil_dispatch.network import TravelTimeOracle, synthetic_grid
from acil_dispatch.policies import NearestVehicle, make_policy
from acil_dispatch.sim import CallSpec, ScenarioConfig, Simulation, generate_calls

BASE = {
    "name": "test",
    "seed": 0,
    "duration_h": 4,
    "target_response_min": 8,
    "network": {"kind": "grid", "rows": 10, "cols": 10, "spacing_m": 150, "seed": 3},
    "stations": [
        {"at": [0.0, 0.0], "vehicles": {"ambulance": 2}},
        {"at": [1.0, 1.0], "vehicles": {"ambulance": 2}},
    ],
    "arrivals_per_hour": 8,
    "incident_types": [{"name": "tibbi", "requirements": {"ambulance": 1},
                        "service_mean_min": 15, "service_sd_min": 5}],
}


def cfg(**over):
    raw = {**BASE, **over}
    return ScenarioConfig.from_dict(raw)


def test_calls_are_reproducible_and_seed_dependent(grid):
    c = cfg()
    assert generate_calls(c, grid, 5) == generate_calls(c, grid, 5)
    assert generate_calls(c, grid, 5) != generate_calls(c, grid, 6)


def test_time_varying_rate_respected(grid):
    # İlk saat sıfır çağrı, sonraki saatler yoğun.
    c = cfg(duration_h=3, arrivals_per_hour=[0, 30, 30])
    calls = generate_calls(c, grid, 1)
    assert calls and all(call.time >= 3600 for call in calls)


def test_run_is_deterministic(grid):
    c = cfg()
    _, m1 = run_once(grid, c, "p0", 11)
    _, m2 = run_once(grid, c, "p0", 11)
    d1, d2 = m1.as_dict(), m2.as_dict()
    d1.pop("decision_ms_mean"); d2.pop("decision_ms_mean")
    assert d1 == d2


@pytest.mark.parametrize("policy", ["p0", "p1"])
def test_all_calls_served_and_vehicles_home(grid, policy):
    sim, m = run_once(grid, cfg(), policy, 3)
    assert m.calls > 0 and m.unserved == 0
    for inc in sim.incidents.values():
        assert inc.first_arrival >= inc.created
        assert inc.resolved_at >= inc.full_team_arrival
        assert len(inc.arrivals) == inc.total_required
    for v in sim.vehicles.values():
        assert v.state == VehicleState.IDLE and v.node == v.home_node


def test_nearest_vehicle_is_chosen_by_travel_time(grid):
    """v1 hatasının regresyon testi: seçim varış süresine göre yapılmalı."""
    c = cfg()
    call = CallSpec(time=10.0, node=1, type_name="tibbi", priority=4, service_time=60)
    sim = Simulation(grid, c, [call], NearestVehicle(), oracle=TravelTimeOracle(grid), log=True)
    sim.run()
    inc = sim.incidents[1]
    chosen = sim.vehicles[inc.assigned[VehicleKind.AMBULANCE][0]]
    best = min(sim.oracle.time(v.home_node, call.node) for v in sim.vehicles.values())
    assert sim.oracle.time(chosen.home_node, call.node) == pytest.approx(best)
    assert inc.first_arrival - inc.created == pytest.approx(best)


def test_returning_vehicle_can_be_rerouted(grid):
    """Tek ambulans: ikinci çağrı, araç merkeze dönerken gelirse yoldan yönlendirilir."""
    c = cfg(stations=[{"at": [0.0, 0.0], "vehicles": {"ambulance": 1}}])
    far = max(grid.nodes)
    calls = [CallSpec(time=0.0, node=far, type_name="tibbi", priority=3, service_time=60),
             CallSpec(time=0.0, node=far - 1, type_name="tibbi", priority=3, service_time=60)]
    sim = Simulation(grid, c, calls, NearestVehicle(), oracle=TravelTimeOracle(grid))
    sim.run()
    assert all(i.resolved_at is not None for i in sim.incidents.values())
    # İkinci çağrı birincinin hemen yanında; araç eve dönmeden alınmalı.
    assert sim.reroute_count == 1


def test_trip_next_stop():
    trip = Trip(path=[1, 2, 3], times=[0.0, 10.0, 25.0])
    assert trip.next_stop(0.0) == (1, 0.0)
    assert trip.next_stop(4.0) == (2, 10.0)
    assert trip.next_stop(10.0) == (2, 10.0)
    assert trip.next_stop(30.0) == (3, 25.0)


def test_multi_type_requirements_wait_for_full_team(grid):
    """Faz 2'ye hazırlık: bir olay birden çok tip araç isteyebilir."""
    c = cfg(stations=[{"at": [0.0, 0.0], "vehicles": {"ambulance": 1}},
                      {"at": [1.0, 1.0], "vehicles": {"fire": 2}}],
            incident_types=[{"name": "yangin", "requirements": {"fire": 2, "ambulance": 1},
                             "service_mean_min": 30, "service_sd_min": 5}])
    call = CallSpec(time=0.0, node=5, type_name="yangin", priority=4, service_time=600)
    sim = Simulation(grid, c, [call], make_policy("p0"), oracle=TravelTimeOracle(grid))
    sim.run()
    inc = sim.incidents[1]
    assert len(inc.arrivals) == 3
    assert inc.full_team_arrival >= inc.first_arrival
    assert inc.resolved_at == pytest.approx(inc.full_team_arrival + 600)


def test_unknown_policy():
    with pytest.raises(ValueError):
        make_policy("p9")
