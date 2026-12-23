"""v1'deki rota algoritması performans testinin düzeltilmiş hali.

Rastgele düğüm çiftlerinde Dijkstra, A* ve açgözlü en iyi ilk aramayı kıyaslar.
v1'deki üç ölçü korunur (ortalama süre, ortalama rota mesafesi, bellek) ve iki
ölçü eklenir: gerçekten genişletilen düğüm sayısı ve optimal yola göre süre oranı.

Bellek, süreyle aynı koşuda ölçülmez: ``tracemalloc`` açıkken Python her
bellek ayırmayı izlediği için süre ölçümü bozulur. Bu yüzden önce süre, sonra
aynı çiftlerde ayrı bir geçişte en yüksek bellek (KB) ölçülür.

    python -m acil_dispatch.experiments.routing_benchmark --config configs/istanbul_v1.yaml --pairs 50
"""
from __future__ import annotations

import argparse
import math
import random
import statistics
import time
import tracemalloc

from ..network.shortest_path import astar, greedy_best_first, shortest_path_dijkstra
from ..sim import ScenarioConfig, build_network

ALGORITHMS = {
    "dijkstra": shortest_path_dijkstra,
    "astar": astar,
    "greedy": greedy_best_first,
}


def _length(g, path) -> float:
    return sum(g[a][b].get("length", 0.0) for a, b in zip(path, path[1:]))


def _summ(xs: list[float]) -> dict:
    xs = [x for x in xs if not math.isnan(x)]
    if not xs:
        return {"mean": math.nan, "ci": math.nan}
    m = statistics.fmean(xs)
    ci = 1.96 * statistics.stdev(xs) / math.sqrt(len(xs)) if len(xs) > 1 else math.nan
    return {"mean": m, "ci": ci}


def benchmark(g, pairs: int = 50, seed: int = 0, memory: bool = True) -> dict:
    """Her algoritma için: süre (ms), mesafe (m), bellek (KB), genişletilen düğüm,
    süre/optimal oranı, başarı yüzdesi. Değerler ortalama ve %95 GA olarak döner;
    ``samples`` her deneme için ham değerleri içerir (grafik için)."""
    rng = random.Random(seed)
    nodes = sorted(g.nodes)
    od = [tuple(rng.sample(nodes, 2)) for _ in range(pairs)]
    raw = {a: {"ms": [], "dist_m": [], "mem_kb": [], "expanded": [], "ratio": [], "found": 0}
           for a in ALGORITHMS}
    for s, t in od:
        optimal = None
        for name, fn in ALGORITHMS.items():
            t0 = time.perf_counter()
            res = fn(g, s, t)
            raw[name]["ms"].append(1000 * (time.perf_counter() - t0))
            if name == "dijkstra":
                optimal = res.cost
            st = raw[name]
            st["expanded"].append(res.expanded)
            if res.found:
                st["found"] += 1
                st["dist_m"].append(_length(g, res.path))
                st["ratio"].append(res.cost / optimal if optimal else 1.0)
            else:
                st["dist_m"].append(math.nan)
                st["ratio"].append(math.nan)
    if memory:
        for s, t in od:
            for name, fn in ALGORITHMS.items():
                tracemalloc.start()
                fn(g, s, t)
                _, peak = tracemalloc.get_traced_memory()
                tracemalloc.stop()
                raw[name]["mem_kb"].append(peak / 1024)
    out = {}
    for a, st in raw.items():
        out[a] = {
            "ms": _summ(st["ms"]),
            "dist_m": _summ(st["dist_m"]),
            "mem_kb": _summ(st["mem_kb"]) if memory else {"mean": math.nan, "ci": math.nan},
            "expanded": _summ(st["expanded"]),
            "ratio": _summ(st["ratio"]),
            "ratio_max": max((r for r in st["ratio"] if not math.isnan(r)), default=math.nan),
            "success_pct": 100.0 * st["found"] / pairs if pairs else math.nan,
            "samples": {k: st[k] for k in ("ms", "dist_m", "mem_kb", "expanded", "ratio")},
        }
    return {"pairs": pairs, "seed": seed, "nodes": g.number_of_nodes(),
            "edges": g.number_of_edges(), "algorithms": out}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--pairs", type=int, default=50)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args(argv)
    g = build_network(ScenarioConfig.from_yaml(args.config))
    res = benchmark(g, args.pairs, args.seed)
    print(f"{res['nodes']} düğüm, {args.pairs} rastgele çift\n")
    print(f"{'Algoritma':10} {'Süre (ms)':>10} {'Mesafe (m)':>11} {'Bellek (KB)':>12} "
          f"{'Genişletilen':>13} {'Süre/optimal':>13} {'En kötü':>8} {'Başarı %':>9}")
    for a, r in res["algorithms"].items():
        print(f"{a:10} {r['ms']['mean']:10.3f} {r['dist_m']['mean']:11.0f} {r['mem_kb']['mean']:12.1f} "
              f"{r['expanded']['mean']:13.1f} {r['ratio']['mean']:13.3f} {r['ratio_max']:8.3f} "
              f"{r['success_pct']:9.1f}")


if __name__ == "__main__":
    main()
