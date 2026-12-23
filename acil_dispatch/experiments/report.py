"""Deney raporu: bütün politikaları, yük düzeylerini, trafiği, yol kapatmayı ve
rota algoritmalarını aynı tohumlarla koşar; sonuçları, grafikleri ve tabloları
``docs/deney/`` altına yazar.

    python -m acil_dispatch.experiments.report --seeds 20 --out docs/deney

Her deney eşleştirilmiş tasarımdır: aynı tohum = aynı çağrı dizisi, yalnızca
politika (veya incelenen ayar) değişir. Farklar eşleştirilmiş Wilcoxon işaretli
sıra testiyle sınanır; ortalamalar %95 güven aralığıyla verilir.

Grafikler için matplotlib, testler için SciPy gerekir (``pip install -e .[rapor]``).
"""
from __future__ import annotations

import argparse
import json
import math
import random
import statistics
import time
from collections import Counter
from multiprocessing import get_context
from pathlib import Path

import networkx as nx

from ..network import TravelTimeOracle
from ..policies import make_policy
from ..policies.assignment import build_problem
from ..policies.coordinated import CoordinatedSolver
from ..policies.hungarian import HungarianPolicy
from ..sim import ScenarioConfig, Simulation, generate_calls
from ..web import service
from .metrics import mean_ci, paired_test
from .routing_benchmark import benchmark
from .runner import run_once

SCENARIO = "istanbul_cok_tipli"
POLICIES = ["p0", "p1", "p2", "p3", "p4"]
LOADS = [0.5, 1.0, 1.5, 2.0]
TRAFFIC_HOURS = [None, 2, 7, 12, 17]
INTERVALS = [0, 30, 60, 120]
CLOSURES = [0, 2, 4, 8]
FIELDS = ["first_resp_mean_min", "first_resp_p90_min", "full_resp_mean_min", "partial_pct", "within_target_pct",
          "critical_within_target_pct", "queue_wait_mean_min", "utilization_pct", "decision_ms_mean",
          "closure_reroutes", "unserved"]

# --------------------------------------------------------------------- koşular
_NET_CACHE: dict = {}


def _cfg_g(raw: dict):
    key = json.dumps(raw["network"], sort_keys=True)
    if key not in _NET_CACHE:
        _NET_CACHE[key] = service._network(key)
    return ScenarioConfig.from_dict(raw), _NET_CACHE[key]


def _run(job):
    tag, raw, policy, seed = job
    cfg, g = _cfg_g(raw)
    m = run_once(g, cfg, policy, seed)[1]
    return tag, m


def run_jobs(jobs, workers: int):
    out: dict = {}
    t0 = time.time()
    with get_context("fork").Pool(workers) as pool:
        for k, (tag, m) in enumerate(pool.imap_unordered(_run, jobs, chunksize=2), 1):
            out.setdefault(tag, []).append(m)
            if k % 50 == 0 or k == len(jobs):
                print(f"  {k}/{len(jobs)} koşu ({time.time() - t0:.0f} s)", flush=True)
    return out


def scenario_raw(overrides: dict | None = None, **extra) -> dict:
    raw = service.apply_overrides(service._raw(SCENARIO), overrides or {})
    raw.update(extra)
    return raw


def _summ(runs, field):
    m, h = mean_ci([getattr(r, field) for r in runs])
    return {"mean": m, "ci": h}


def summarize_group(runs) -> dict:
    return {f: _summ(runs, f) for f in FIELDS}


def _wilcoxon(runs_a, runs_b, field):
    both = [*runs_a, *runs_b]
    a, b = runs_a[0].policy, runs_b[0].policy
    if a == b:   # aynı politika, farklı ayar: etiketle ayır
        xa = {r.seed: getattr(r, field) for r in runs_a}
        xb = {r.seed: getattr(r, field) for r in runs_b}
        diffs = [xb[s] - xa[s] for s in sorted(set(xa) & set(xb))
                 if not (math.isnan(xa[s]) or math.isnan(xb[s]))]
        if not diffs:
            return math.nan, math.nan
        from scipy import stats
        p = float(stats.wilcoxon(diffs).pvalue) if any(d != 0 for d in diffs) else 1.0
        return statistics.fmean(diffs), p
    return paired_test(both, a, b, field)


# ------------------------------------------------------------- koordinasyon teşhisi
class _Probe(HungarianPolicy):
    """P2 gibi karar verir; her karar anında P4'ün çözümünü de hesaplayıp sayar."""

    def __init__(self):
        super().__init__()
        self.c = Counter()

    def decide(self, sim):
        prob = build_problem(sim)
        d = super().decide(sim)
        c = self.c
        c["decisions"] += 1
        c["vehicles"] += len(prob.vehicles)
        c["slots"] += len(prob.slots)
        c["multi_incident"] += len({s.incident_id for s in prob.slots}) > 1
        contention = False
        for k in {s.kind for s in prob.slots}:
            nv = sum(v.kind == k for v in prob.vehicles)
            if nv >= 2 and len({s.incident_id for s in prob.slots if s.kind == k}) >= 2:
                contention = True
        c["contention"] += contention
        p4 = prob.decisions(CoordinatedSolver(prob).solve())
        c["differ"] += set(p4) != set(d)
        return d


def coordination_diagnostic(seeds: int) -> list[dict]:
    out = []
    for load in LOADS:
        for dt in (0, 60):
            raw = scenario_raw({"arrival_scale": load}, decision_interval_s=dt)
            cfg, g = _cfg_g(raw)
            c = Counter()
            for i in range(seeds):
                probe = _Probe()
                sim = Simulation(g, cfg, generate_calls(cfg, g, cfg.seed + i), probe,
                                 oracle=TravelTimeOracle(g), seed=cfg.seed + i)
                sim.run()
                c.update(probe.c)
            n = max(1, c["decisions"])
            out.append({"load": load, "interval_s": dt, "decisions": c["decisions"],
                        "vehicles_per_decision": c["vehicles"] / n, "slots_per_decision": c["slots"] / n,
                        "multi_incident_pct": 100 * c["multi_incident"] / n,
                        "contention_pct": 100 * c["contention"] / n,
                        "p4_differs_pct": 100 * c["differ"] / n})
            print(f"  teşhis yük {load}× Δ={dt}s: {out[-1]['p4_differs_pct']:.2f}% farklı", flush=True)
    return out


def closable_arterials(k_max: int, seed: int = 7) -> list[list]:
    """Ağı bölmeden birlikte kapatılabilen ``k_max`` ana cadde (iki yön)."""
    _, g = _cfg_g(scenario_raw())
    rng = random.Random(seed)
    cand = sorted({tuple(sorted((u, v))) for u, v, d in g.edges(data=True)
                   if d["travel_time"] > 0 and d["length"] / d["travel_time"] > 40 / 3.6 and g.has_edge(v, u)})
    rng.shuffle(cand)
    h = g.copy()
    chosen = []
    for u, v in cand:
        h.remove_edges_from([(u, v), (v, u)])
        if nx.is_strongly_connected(h):
            chosen.append([u, v])
            if len(chosen) == k_max:
                break
        else:
            h.add_edge(u, v, **g[u][v])
            h.add_edge(v, u, **g[v][u])
    return chosen


# ------------------------------------------------------------------- grafikler
COLORS = {"p0": "#257de0", "p1": "#f47230", "p2": "#00b894", "p3": "#f2a600", "p4": "#ee7fac"}
MARKERS = {"p0": "o", "p1": "s", "p2": "D", "p3": "^", "p4": "v"}
NAMES = {"p0": "P0 Açgözlü", "p1": "P1 Öncelikli", "p2": "P2 Hungarian", "p3": "P3 Min-cost flow",
         "p4": "P4 ILP"}
INK, MUTED, GRID = "#191919", "#6b6b6b", "#e6e6e6"


def _style(ax, title, ylabel, xlabel=None):
    ax.set_title(title, loc="left", fontsize=11, color=INK, fontweight="bold")
    ax.set_ylabel(ylabel, color=MUTED, fontsize=9)
    if xlabel:
        ax.set_xlabel(xlabel, color=MUTED, fontsize=9)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#bdbdbd")
    ax.tick_params(colors=MUTED, labelsize=8)


def plot_all(res: dict, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": "DejaVu Sans", "figure.dpi": 150})

    # 1) Yük: 2×2 küçük çoklu
    load = res["load"]
    panels = [("critical_within_target_pct", "Kritik çağrılarda hedefte", "%"),
              ("within_target_pct", "Tüm çağrılarda hedefte", "%"),
              ("first_resp_mean_min", "İlk araç varışı (ortalama)", "dakika"),
              ("full_resp_mean_min", "Tam ekip varışı (tamamlananlar)", "dakika")]
    fig, axes = plt.subplots(2, 2, figsize=(10, 7.2), sharex=True)
    off = {p: (k - 2) * 0.025 for k, p in enumerate(POLICIES)}
    for ax, (f, title, unit) in zip(axes.flat, panels):
        for p in POLICIES:
            xs = [L + off[p] for L in LOADS]
            ys = [load[str(L)][p][f]["mean"] for L in LOADS]
            es = [load[str(L)][p][f]["ci"] for L in LOADS]
            ax.errorbar(xs, ys, yerr=es, color=COLORS[p], marker=MARKERS[p], markersize=5, linewidth=2,
                        capsize=2, elinewidth=1, label=NAMES[p])
        _style(ax, title, unit)
        ax.set_xticks(LOADS, [f"{L:g}×" for L in LOADS])
        if unit == "%":
            ax.set_ylim(0, 100)
    for ax in axes[1]:
        ax.set_xlabel("Çağrı yoğunluğu (senaryonun katı)", color=MUTED, fontsize=9)
    h, lab = axes[0][0].get_legend_handles_labels()
    fig.legend(h, lab, loc="upper center", ncol=5, frameon=False, fontsize=9)
    fig.text(0.01, 0.005, f"İstanbul 2 km, öğlen trafiği. {res['seeds']} tohum, hata çubuğu = %95 GA. "
             "P2 ve P3 aynı amaç değerini bulur; çizgileri neredeyse üst üste biner.", fontsize=8, color=MUTED)
    fig.tight_layout(rect=(0, 0.02, 1, 0.95))
    fig.savefig(out / "1_yuk.png")
    plt.close(fig)

    # 2) Trafik
    tr = res["traffic"]
    labels = ["Trafik yok" if h is None else f"{h:02d}:00" for h in TRAFFIC_HOURS]
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8))
    for ax, (f, title, unit) in zip(axes, [("first_resp_mean_min", "İlk araç varışı", "dakika"),
                                           ("within_target_pct", "Hedefte (8 dk)", "%")]):
        for k, p in enumerate(["p0", "p2"]):
            xs = [i + (k - 0.5) * 0.18 for i in range(len(TRAFFIC_HOURS))]
            ys = [tr[str(h)][p][f]["mean"] for h in TRAFFIC_HOURS]
            es = [tr[str(h)][p][f]["ci"] for h in TRAFFIC_HOURS]
            ax.errorbar(xs, ys, yerr=es, fmt=MARKERS[p], color=COLORS[p], markersize=7, capsize=2,
                        label=NAMES[p])
        _style(ax, title, unit, "Simülasyonun başladığı saat (3 saatlik koşu)")
        ax.set_xticks(range(len(TRAFFIC_HOURS)), labels)
    axes[0].legend(frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(out / "2_trafik.png")
    plt.close(fig)

    # 3) Karar penceresi
    bt = res["batch"]
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8), sharey=False)
    for ax, L in zip(axes, sorted({float(k.split('|')[0]) for k in bt})):
        for p in ["p2", "p4"]:
            ys = [bt[f"{L}|{d}"][p]["critical_within_target_pct"]["mean"] for d in INTERVALS]
            es = [bt[f"{L}|{d}"][p]["critical_within_target_pct"]["ci"] for d in INTERVALS]
            xs = [d + (3 if p == "p4" else -3) for d in INTERVALS]
            ax.errorbar(xs, ys, yerr=es, color=COLORS[p], marker=MARKERS[p], linewidth=2, capsize=2,
                        label=NAMES[p])
        _style(ax, f"Kritik çağrılarda hedefte, yük {L:g}×", "%", "Karar penceresi Δ (saniye)")
        ax.set_xticks(INTERVALS)
    axes[0].legend(frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(out / "3_karar_penceresi.png")
    plt.close(fig)

    # 4) Koordinasyon teşhisi
    dg = [d for d in res["diagnostic"] if d["interval_s"] == 0]
    dg60 = [d for d in res["diagnostic"] if d["interval_s"] == 60]
    fig, ax = plt.subplots(figsize=(10, 3.6))
    w = 0.2
    series = [("multi_incident_pct", "Birden çok olay bekliyor", "#9aa5b1", dg),
              ("contention_pct", "Aynı tip için ≥2 boş araç ve ≥2 olay", "#257de0", dg),
              ("p4_differs_pct", "P4 kararı P2'den farklı", "#ee7fac", dg),
              ("p4_differs_pct", "P4 ≠ P2, Δ = 60 s", "#c2255c", dg60)]
    for k, (f, lab, col, rows) in enumerate(series):
        xs = [i + (k - 1.5) * w for i in range(len(rows))]
        ys = [r[f] for r in rows]
        ax.bar(xs, ys, width=w - 0.02, color=col, label=lab)
        for x, y in zip(xs, ys):
            ax.text(x, y + 1, f"{y:.0f}" if y >= 1 else f"{y:.1f}", ha="center", fontsize=7, color=INK)
    _style(ax, "Karar anlarının yüzdesi", "%", "Çağrı yoğunluğu")
    ax.set_xticks(range(len(dg)), [f"{d['load']:g}×" for d in dg])
    ax.legend(frameon=False, fontsize=8, ncol=2)
    fig.tight_layout()
    fig.savefig(out / "4_koordinasyon_teshis.png")
    plt.close(fig)

    # 5) Yol kapatma
    cl = res["closures"]
    fig, ax = plt.subplots(figsize=(5.5, 3.6))
    ys = [cl[str(k)]["p2"]["first_resp_mean_min"]["mean"] for k in CLOSURES]
    es = [cl[str(k)]["p2"]["first_resp_mean_min"]["ci"] for k in CLOSURES]
    ax.errorbar(CLOSURES, ys, yerr=es, color=COLORS["p2"], marker="D", linewidth=2, capsize=2)
    _style(ax, "Kapalı ana cadde sayısı ve ilk varış (P2)", "dakika", "Kapalı ana cadde (iki yön)")
    ax.set_xticks(CLOSURES)
    fig.tight_layout()
    fig.savefig(out / "5_yol_kapatma.png")
    plt.close(fig)

    # 6) Rota algoritmaları
    rb = res["routing"]["algorithms"]
    algos = [a for a in ("dijkstra", "astar", "greedy") if a in rb]
    lab = {"dijkstra": "Dijkstra", "astar": "A*", "greedy": "Greedy"}
    col = {"dijkstra": "#257de0", "astar": "#00b894", "greedy": "#f47230"}
    fig, axes = plt.subplots(1, 3, figsize=(10, 3.4))
    for ax, (f, title, unit) in zip(axes, [("expanded", "Genişletilen düğüm", "düğüm"),
                                           ("ms", "Hesap süresi", "ms"),
                                           ("ratio", "Süre / optimal", "oran")]):
        ys = [rb[a][f]["mean"] for a in algos]
        es = [rb[a][f]["ci"] for a in algos]
        ax.bar(range(len(algos)), ys, yerr=es, color=[col[a] for a in algos], width=0.6, capsize=2,
               ecolor="#555555", error_kw={"elinewidth": 1})
        top = max(y + (e or 0) for y, e in zip(ys, es))
        for i, (y, e) in enumerate(zip(ys, es)):
            ax.text(i, y + (e or 0) + top * 0.02, f"{y:.2f}" if f != "expanded" else f"{y:.0f}",
                    ha="center", va="bottom", fontsize=8, color=INK)
        ax.set_ylim(0, top * 1.15)
        _style(ax, title, unit)
        ax.set_xticks(range(len(algos)), [lab[a] for a in algos])
    fig.tight_layout()
    fig.savefig(out / "6_rota.png")
    plt.close(fig)


# ---------------------------------------------------------------------- tablolar
def _f(x, nd=2):
    return "–" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.{nd}f}"


def _p(x):
    return "–" if x is None or math.isnan(x) else ("<0.001" if x < 0.001 else f"{x:.3f}")


def tables_md(res: dict) -> str:
    L = []
    L.append("## Tablo 1. Politikalar ve yük (ortalama ± %95 GA)\n")
    L.append("| Yük | Politika | İlk varış (dk) | p90 (dk) | Tam ekip (dk) | Eksik ekip (%) | Hedefte (%) | Kritik hedefte (%) | Karar (ms) |")
    L.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for Lo in LOADS:
        for p in POLICIES:
            s = res["load"][str(Lo)][p]
            L.append(f"| {Lo:g}× | {NAMES[p]} | " + " | ".join(
                f"{_f(s[f]['mean'])} ± {_f(s[f]['ci'])}" for f in
                ("first_resp_mean_min", "first_resp_p90_min", "full_resp_mean_min", "partial_pct",
                 "within_target_pct", "critical_within_target_pct")) + f" | {_f(s['decision_ms_mean']['mean'], 2)} |")
    L.append("\n## Tablo 2. Eşleştirilmiş Wilcoxon testleri (fark = ikinci − birinci)\n")
    L.append("| Yük | Karşılaştırma | Ölçüt | Ortalama fark | p |")
    L.append("| --- | --- | --- | --- | --- |")
    for t in res["tests"]:
        L.append(f"| {t['load']:g}× | {NAMES[t['a']]} → {NAMES[t['b']]} | {t['label']} | {_f(t['diff'])} | {_p(t['p'])} |")
    L.append("\n## Tablo 3. Trafik (başlangıç saati), P0 ve P2\n")
    L.append("| Başlangıç | Politika | İlk varış (dk) | Hedefte (%) | Tam ekip (dk) |")
    L.append("| --- | --- | --- | --- | --- |")
    for h in TRAFFIC_HOURS:
        for p in ("p0", "p2"):
            s = res["traffic"][str(h)][p]
            L.append(f"| {'trafik yok' if h is None else f'{h:02d}:00'} | {NAMES[p]} | "
                     f"{_f(s['first_resp_mean_min']['mean'])} ± {_f(s['first_resp_mean_min']['ci'])} | "
                     f"{_f(s['within_target_pct']['mean'])} ± {_f(s['within_target_pct']['ci'])} | "
                     f"{_f(s['full_resp_mean_min']['mean'])} |")
    L.append("\n## Tablo 4. Karar penceresi Δ (P2 ve P4)\n")
    L.append("| Yük | Δ (s) | Politika | Kritik hedefte (%) | Tam ekip (dk) | Kuyrukta bekleme (dk) |")
    L.append("| --- | --- | --- | --- | --- | --- |")
    for key in sorted(res["batch"], key=lambda k: (float(k.split("|")[0]), int(k.split("|")[1]))):
        Lo, d = key.split("|")
        for p in ("p2", "p4"):
            s = res["batch"][key][p]
            L.append(f"| {float(Lo):g}× | {d} | {NAMES[p]} | "
                     f"{_f(s['critical_within_target_pct']['mean'])} ± {_f(s['critical_within_target_pct']['ci'])} | "
                     f"{_f(s['full_resp_mean_min']['mean'])} | {_f(s['queue_wait_mean_min']['mean'])} |")
    L.append("\n## Tablo 5. Koordinasyon teşhisi (P2 ile koşulup her kararda P4 de çözüldü)\n")
    L.append("| Yük | Δ (s) | Karar | Araç/karar | Slot/karar | Çok olaylı (%) | Çekişme (%) | P4 ≠ P2 (%) |")
    L.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for d in res["diagnostic"]:
        L.append(f"| {d['load']:g}× | {d['interval_s']} | {d['decisions']} | {_f(d['vehicles_per_decision'], 1)} | "
                 f"{_f(d['slots_per_decision'], 1)} | {_f(d['multi_incident_pct'], 1)} | "
                 f"{_f(d['contention_pct'], 1)} | {_f(d['p4_differs_pct'], 2)} |")
    L.append("\n## Tablo 6. Yol kapatma (P2, kapatma simülasyon boyunca sürer)\n")
    L.append("| Kapalı ana cadde | İlk varış (dk) | Hedefte (%) | Yeni rotaya geçen araç (koşu başına) |")
    L.append("| --- | --- | --- | --- |")
    for k in CLOSURES:
        s = res["closures"][str(k)]["p2"]
        L.append(f"| {k} | {_f(s['first_resp_mean_min']['mean'])} ± {_f(s['first_resp_mean_min']['ci'])} | "
                 f"{_f(s['within_target_pct']['mean'])} | {_f(s['closure_reroutes']['mean'], 1)} |")
    rb = res["routing"]
    L.append(f"\n## Tablo 7. Rota algoritmaları ({rb['pairs']} rastgele çift, {rb['nodes']} düğüm)\n")
    L.append("| Algoritma | Genişletilen düğüm | Süre (ms) | Süre / optimal (ort.) | En kötü oran | Bellek (KB) |")
    L.append("| --- | --- | --- | --- | --- | --- |")
    for a, nm in (("dijkstra", "Dijkstra"), ("astar", "A*"), ("greedy", "Greedy")):
        s = rb["algorithms"][a]
        L.append(f"| {nm} | {_f(s['expanded']['mean'], 0)} | {_f(s['ms']['mean'], 3)} | {_f(s['ratio']['mean'], 3)} | "
                 f"{_f(s['ratio_max'], 2)} | {_f(s['mem_kb']['mean'], 1)} |")
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------- ana
def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--diag-seeds", type=int, default=5)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", default="docs/deney")
    ap.add_argument("--plot-only", action="store_true", help="koşmadan, sonuclar.json'dan grafik ve tablo üret")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.plot_only:
        res = json.loads((out / "sonuclar.json").read_text(encoding="utf-8"))
        (out / "tablolar.md").write_text(tables_md(res), encoding="utf-8")
        plot_all(res, out)
        return
    base_seed = ScenarioConfig.from_dict(service._raw(SCENARIO)).seed
    seeds = [base_seed + i for i in range(a.seeds)]
    t0 = time.time()

    jobs = []
    for L in LOADS:
        raw = scenario_raw({"arrival_scale": L})
        jobs += [(("load", L, p), raw, p, s) for p in POLICIES for s in seeds]
    for h in TRAFFIC_HOURS:
        raw = scenario_raw({"traffic": h})
        jobs += [(("traffic", h, p), raw, p, s) for p in ("p0", "p2") for s in seeds]
    for L in (1.0, 1.5):
        for d in INTERVALS:
            raw = scenario_raw({"arrival_scale": L}, decision_interval_s=d)
            jobs += [(("batch", f"{L}|{d}", p), raw, p, s) for p in ("p2", "p4") for s in seeds]
    arts = closable_arterials(max(CLOSURES))
    for k in CLOSURES:
        raw = scenario_raw(closures=[{"nodes": e, "start_min": 0} for e in arts[:k]])
        jobs += [(("closures", k, "p2"), raw, "p2", s) for s in seeds]
    print(f"{len(jobs)} simülasyon koşusu, {a.workers} süreç", flush=True)
    runs = run_jobs(jobs, a.workers)

    res: dict = {"scenario": SCENARIO, "seeds": a.seeds, "first_seed": base_seed}
    for exp in ("load", "traffic", "batch", "closures"):
        res[exp] = {}
    for (exp, key, p), rs in runs.items():
        rs.sort(key=lambda r: r.seed)
        res[exp].setdefault(str(key), {})[p] = summarize_group(rs)

    tests = []
    labels = {"critical_within_target_pct": "Kritik hedefte (%)", "full_resp_mean_min": "Tam ekip (dk)",
              "partial_pct": "Eksik ekip (%)", "first_resp_mean_min": "İlk varış (dk)"}
    for L in LOADS:
        for a_, b_ in (("p0", "p1"), ("p0", "p2"), ("p1", "p2"), ("p2", "p4")):
            for f, lab in labels.items():
                d, pv = _wilcoxon(runs[("load", L, a_)], runs[("load", L, b_)], f)
                tests.append({"load": L, "a": a_, "b": b_, "field": f, "label": lab, "diff": d, "p": pv})
    res["tests"] = tests
    # P2 ve P3 her koşuda aynı mı?
    res["p2_equals_p3"] = all(
        {r.seed: r.comparable() | {"policy": ""} for r in runs[("load", L, "p2")]} ==
        {r.seed: r.comparable() | {"policy": ""} for r in runs[("load", L, "p3")]} for L in LOADS)

    print("Koordinasyon teşhisi…", flush=True)
    res["diagnostic"] = coordination_diagnostic(a.diag_seeds)
    print("Rota algoritmaları…", flush=True)
    _, g = _cfg_g(scenario_raw())
    rb = benchmark(g, 300, 0)
    for v in rb["algorithms"].values():
        v.pop("samples", None)
    res["routing"] = rb
    res["closed_edges"] = arts
    res["elapsed_s"] = round(time.time() - t0)

    (out / "sonuclar.json").write_text(json.dumps(service.clean(res), ensure_ascii=False, indent=1),
                                       encoding="utf-8")
    (out / "tablolar.md").write_text(tables_md(res), encoding="utf-8")
    plot_all(res, out)
    print(f"Bitti: {out}/ ({res['elapsed_s']} s)")


if __name__ == "__main__":
    main()
