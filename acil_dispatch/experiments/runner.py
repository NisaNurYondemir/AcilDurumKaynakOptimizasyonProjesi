"""Tohumlu deney koşucusu.

Örnek:
    python -m acil_dispatch.experiments --config configs/ornek_grid.yaml \
        --policies p0 p1 --seeds 30 --out results/ornek.csv
"""
from __future__ import annotations

import argparse
import csv
import math
from pathlib import Path

from ..network import TravelTimeOracle
from ..policies import make_policy
from ..sim import ScenarioConfig, Simulation, build_network, generate_calls
from .metrics import SUMMARY_FIELDS, RunMetrics, collect_metrics, paired_test, summarize


def run_once(g, cfg: ScenarioConfig, policy_name: str, seed: int, log: bool = False,
             record: bool = False):
    calls = generate_calls(cfg, g, seed)
    # Her koşuya taze kahin: karar süreleri politikalar arasında adil kalsın.
    sim = Simulation(g, cfg, calls, make_policy(policy_name), oracle=TravelTimeOracle(g), log=log,
                     record=record, seed=seed)
    sim.run()
    return sim, collect_metrics(sim, policy_name, seed)


def run_experiment(cfg: ScenarioConfig, policies: list[str], n_seeds: int, g=None,
                   progress: bool = False) -> list[RunMetrics]:
    g = g if g is not None else build_network(cfg)
    runs = []
    for i in range(n_seeds):
        seed = cfg.seed + i
        for p in policies:
            runs.append(run_once(g, cfg, p, seed)[1])
        if progress:
            print(f"  tohum {i + 1}/{n_seeds} tamam", flush=True)
    return runs


def _fmt(m: float, h: float) -> str:
    if math.isnan(m):
        return "-"
    return f"{m:.2f}" if math.isnan(h) else f"{m:.2f} ± {h:.2f}"


def format_summary(runs: list[RunMetrics], policies: list[str]) -> str:
    summ = summarize(runs)
    header = ["Metrik"] + policies
    rows = [[label] + [_fmt(*summ[p][f]) for p in policies] for f, label in SUMMARY_FIELDS]
    widths = [max(len(r[i]) for r in rows + [header]) for i in range(len(header))]
    line = lambda r: "  ".join(c.ljust(w) for c, w in zip(r, widths))
    out = [line(header), line(["-" * w for w in widths])] + [line(r) for r in rows]
    if len(policies) > 1:
        base = policies[0]
        out.append("")
        for p in policies[1:]:
            d, pv = paired_test(runs, base, p)
            out.append(f"{p} − {base}: ilk varış farkı {d:+.2f} dk (Wilcoxon p = {pv:.3g})")
    return "\n".join(out)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Acil araç gönderimi deneyleri")
    ap.add_argument("--config", required=True)
    ap.add_argument("--policies", nargs="+", default=["p0"])
    ap.add_argument("--seeds", type=int, default=10)
    ap.add_argument("--out", help="Koşu bazında sonuçların yazılacağı CSV")
    args = ap.parse_args(argv)

    cfg = ScenarioConfig.from_yaml(args.config)
    print(f"Senaryo: {cfg.name} | politikalar: {', '.join(args.policies)} | tohum: {args.seeds}")
    g = build_network(cfg)
    print(f"Ağ: {g.number_of_nodes()} düğüm, {g.number_of_edges()} kenar")
    runs = run_experiment(cfg, args.policies, args.seeds, g=g, progress=True)
    print()
    print(format_summary(runs, args.policies))
    print("\n± değerleri %95 güven aralığının yarı genişliğidir.")
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        with open(args.out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(runs[0].as_dict()))
            w.writeheader()
            for r in runs:
                w.writerow(r.as_dict())
        print(f"Koşu bazında sonuçlar: {args.out}")
