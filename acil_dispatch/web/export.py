"""Önceden hesaplanan demo verisi (GitHub Pages).

    python -m acil_dispatch.web.export --out web/public/data

Simülasyon tarayıcıdaki Python'da çalışır. Burada yalnızca politika
karşılaştırması 30 tohumda önceden hesaplanır; arayüz bunu hemen gösterir,
istenirse tarayıcıda yeniden hesaplar.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import service


def _dump(obj, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def export(out: Path, compare_seeds: int = 30, scenarios: list[str] | None = None) -> list[str]:
    """Simülasyon tarayıcıda çalışır; burada yalnızca uzun süren politika
    karşılaştırması (SciPy'li kesin Wilcoxon testiyle) önceden hesaplanır."""
    policies = [p["id"] for p in service.list_policies()]
    done = []
    for sc in service.list_scenarios():
        if not sc["available"] or (scenarios and sc["id"] not in scenarios):
            continue
        _dump(service.compare(sc["id"], policies, compare_seeds), out / sc["id"] / "compare.json")
        done.append(sc["id"])
        print(f"{sc['id']}: {len(policies)} politika × {compare_seeds} tohum")
    return done


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Statik demo verisini dışa aktar")
    ap.add_argument("--out", default="web/public/data")
    ap.add_argument("--compare-seeds", type=int, default=30)
    ap.add_argument("--scenarios", nargs="*")
    a = ap.parse_args(argv)
    export(Path(a.out), a.compare_seeds, a.scenarios)


if __name__ == "__main__":
    main()
