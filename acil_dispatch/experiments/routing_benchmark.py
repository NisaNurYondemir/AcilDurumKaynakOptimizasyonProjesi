"""v1'deki rota algoritması karşılaştırmasının düzeltilmiş hali.

Rastgele düğüm çiftlerinde Dijkstra, A* ve açgözlü en iyi ilk aramayı
kıyaslar: süre, gerçekten genişletilen düğüm sayısı ve optimal yola göre
maliyet oranı. Bellek ölçümü (tracemalloc) ölçtüğü şeyi bozduğu için çıkarıldı.

    python -m acil_dispatch.experiments.routing_benchmark --config configs/ornek_grid.yaml --pairs 200
"""
from __future__ import annotations

import argparse
import random
import time

import numpy as np

from ..network.shortest_path import astar, greedy_best_first, shortest_path_dijkstra
from ..sim import ScenarioConfig, build_network

ALGORITHMS = {
    "dijkstra": shortest_path_dijkstra,
    "astar": astar,
    "greedy": greedy_best_first,
}


def benchmark(g, pairs: int, seed: int = 0) -> dict[str, dict[str, float]]:
    rng = random.Random(seed)
    nodes = sorted(g.nodes)
    stats = {a: {"ms": [], "expanded": [], "ratio": [], "found": 0} for a in ALGORITHMS}
    for _ in range(pairs):
        s, t = rng.sample(nodes, 2)
        optimal = None
        for name, fn in ALGORITHMS.items():
            t0 = time.perf_counter()
            res = fn(g, s, t)
            ms = 1000 * (time.perf_counter() - t0)
            if name == "dijkstra":
                optimal = res.cost
            st = stats[name]
            st["ms"].append(ms)
            st["expanded"].append(res.expanded)
            if res.found:
                st["found"] += 1
                st["ratio"].append(res.cost / optimal if optimal else 1.0)
    return {a: {"ms_mean": float(np.mean(s["ms"])),
                "expanded_mean": float(np.mean(s["expanded"])),
                "cost_ratio_mean": float(np.mean(s["ratio"])),
                "cost_ratio_max": float(np.max(s["ratio"])),
                "success_pct": 100.0 * s["found"] / pairs}
            for a, s in stats.items()}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--pairs", type=int, default=200)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args(argv)
    g = build_network(ScenarioConfig.from_yaml(args.config))
    res = benchmark(g, args.pairs, args.seed)
    print(f"{g.number_of_nodes()} düğüm, {args.pairs} rastgele çift\n")
    print(f"{'Algoritma':10} {'Süre (ms)':>10} {'Genişletilen':>13} {'Maliyet/optimal':>16} {'En kötü':>8} {'Başarı %':>9}")
    for a, r in res.items():
        print(f"{a:10} {r['ms_mean']:10.3f} {r['expanded_mean']:13.1f} "
              f"{r['cost_ratio_mean']:16.3f} {r['cost_ratio_max']:8.3f} {r['success_pct']:9.1f}")


if __name__ == "__main__":
    main()
