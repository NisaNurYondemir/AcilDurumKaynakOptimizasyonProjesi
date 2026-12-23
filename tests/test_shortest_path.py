import math
import random

import networkx as nx
import pytest

from acil_dispatch.network import TravelTimeOracle, astar, dijkstra, greedy_best_first, synthetic_grid
from acil_dispatch.network.shortest_path import reconstruct_path, shortest_path_dijkstra


def path_cost(g, path):
    return sum(g[a][b]["travel_time"] for a, b in zip(path, path[1:]))


@pytest.mark.parametrize("seed", range(5))
def test_dijkstra_and_astar_match_networkx(seed):
    g = synthetic_grid(rows=8, cols=9, seed=seed, drop_fraction=0.15)
    rng = random.Random(seed)
    nodes = list(g.nodes)
    for _ in range(40):
        s, t = rng.sample(nodes, 2)
        ref = nx.shortest_path_length(g, s, t, weight="travel_time")
        d = shortest_path_dijkstra(g, s, t)
        a = astar(g, s, t)
        assert d.cost == pytest.approx(ref)
        assert a.cost == pytest.approx(ref)
        assert path_cost(g, d.path) == pytest.approx(ref)
        assert path_cost(g, a.path) == pytest.approx(ref)
        assert d.path[0] == s and d.path[-1] == t


def test_astar_expands_no_more_than_dijkstra(grid):
    rng = random.Random(1)
    nodes = list(grid.nodes)
    total_a = total_d = 0
    for _ in range(50):
        s, t = rng.sample(nodes, 2)
        total_a += astar(grid, s, t).expanded
        total_d += shortest_path_dijkstra(grid, s, t).expanded
    assert total_a < total_d


def test_greedy_finds_valid_but_not_necessarily_optimal_path(grid):
    rng = random.Random(2)
    nodes = list(grid.nodes)
    for _ in range(30):
        s, t = rng.sample(nodes, 2)
        r = greedy_best_first(grid, s, t)
        assert r.found
        assert r.path[0] == s and r.path[-1] == t
        assert all(grid.has_edge(a, b) for a, b in zip(r.path, r.path[1:]))
        assert r.cost >= nx.shortest_path_length(grid, s, t, weight="travel_time") - 1e-9


def test_reverse_dijkstra_gives_times_to_target(grid):
    t = 37
    tree = dijkstra(grid, t, reverse=True)
    ref = nx.single_source_dijkstra_path_length(grid.reverse(copy=False), t, weight="travel_time")
    assert set(tree.dist) == set(ref)
    for n, d in ref.items():
        assert tree.dist[n] == pytest.approx(d)
    path = reconstruct_path(tree, 0)
    assert path[0] == 0 and path[-1] == t
    assert path_cost(grid, path) == pytest.approx(ref[0])


def test_unreachable_target():
    g = nx.DiGraph()
    g.add_node(0, x=0, y=0)
    g.add_node(1, x=100, y=0)
    g.add_edge(1, 0, length=100, travel_time=10)
    g.graph["max_speed_mps"] = 10
    assert not shortest_path_dijkstra(g, 0, 1).found
    assert not astar(g, 0, 1).found
    assert math.isinf(TravelTimeOracle(g).time(0, 1))


def test_oracle_caches_one_search_per_target(grid):
    o = TravelTimeOracle(grid)
    for s in range(20):
        o.time(s, 55)
    assert o.searches == 1
    assert o.time(3, 55) == pytest.approx(nx.shortest_path_length(grid, 3, 55, weight="travel_time"))
    assert o.path(3, 55)[0] == 3 and o.path(3, 55)[-1] == 55


def test_graph_save_load_roundtrip(tmp_path, grid):
    from acil_dispatch.network import load_graph, save_graph
    p = tmp_path / "g.graphml"
    save_graph(grid, p)
    h = load_graph(p)
    assert set(h.nodes) == set(grid.nodes)
    assert h.number_of_edges() == grid.number_of_edges()
    assert h[0][1]["travel_time"] == pytest.approx(grid[0][1]["travel_time"])
    assert h.graph["max_speed_mps"] == pytest.approx(grid.graph["max_speed_mps"])
