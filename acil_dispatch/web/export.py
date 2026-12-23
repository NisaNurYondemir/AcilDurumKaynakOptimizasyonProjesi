"""Statik demo verisi: GitHub Pages'te sunucusuz çalışan arayüz için.

    python -m acil_dispatch.web.export --out web/public/data

Her uygun senaryo için ağ geometrisi, birkaç tohumda her politikanın kaydı
ve politika karşılaştırması yazılır. Arayüz API'ye ulaşamazsa bu dosyaları
kullanır (salt okunur demo modu).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import service


def _dump(obj, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def export(out: Path, trace_seeds: int = 3, compare_seeds: int = 30,
           scenarios: list[str] | None = None) -> dict:
    policies = [p["id"] for p in service.list_policies()]
    index = {"mode": "static", "policies": service.list_policies(), "scenarios": []}
    for sc in service.list_scenarios():
        if not sc["available"] or (scenarios and sc["id"] not in scenarios):
            continue
        sid = sc["id"]
        seeds = [sc["seed"] + i for i in range(trace_seeds)]
        _dump(service.network(sid), out / sid / "network.json")
        for seed in seeds:
            for p in policies:
                tr = service.simulate(sid, p, seed, include_network=False)
                _dump(tr, out / sid / f"trace_{p}_{seed}.json")
        _dump(service.compare(sid, policies, compare_seeds), out / sid / "compare.json")
        index["scenarios"].append({**sc, "trace_seeds": seeds, "compare_seeds": compare_seeds})
        print(f"{sid}: {len(seeds)} tohum × {len(policies)} politika, karşılaştırma {compare_seeds} tohum")
    _dump(index, out / "index.json")
    return index


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Statik demo verisini dışa aktar")
    ap.add_argument("--out", default="web/public/data")
    ap.add_argument("--trace-seeds", type=int, default=3)
    ap.add_argument("--compare-seeds", type=int, default=30)
    ap.add_argument("--scenarios", nargs="*")
    a = ap.parse_args(argv)
    export(Path(a.out), a.trace_seeds, a.compare_seeds, a.scenarios)


if __name__ == "__main__":
    main()
