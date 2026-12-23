"""Tarayıcıdaki Python (Pyodide) için uygulama paketi.

    python -m acil_dispatch.web.bundle --out web/public/py/app.zip

Zip; ``acil_dispatch`` paketini, ``configs/`` senaryolarını, ``data/networks/``
yol ağlarını ve saf Python bağımlılıkları (networkx, PyYAML) içerir. Pyodide
çekirdeği dışında hiçbir şey internetten indirilmez; demo tek bir statik
siteden çalışır ve PWA olarak çevrimdışı da açılır.
"""
from __future__ import annotations

import argparse
import importlib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKIP_DIRS = {"__pycache__", "tests", "testing"}
SKIP_SUFFIX = {".pyc", ".so", ".pyd", ".c", ".h"}


def _add_tree(z: zipfile.ZipFile, src: Path, arc_root: str) -> int:
    n = 0
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src)
        if any(part in SKIP_DIRS for part in rel.parts) or p.is_dir() or p.suffix in SKIP_SUFFIX:
            continue
        z.write(p, f"{arc_root}/{rel.as_posix()}")
        n += 1
    return n


def build(out: Path) -> dict:
    out.parent.mkdir(parents=True, exist_ok=True)
    counts = {}
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        counts["acil_dispatch"] = _add_tree(z, ROOT / "acil_dispatch", "acil_dispatch")
        counts["configs"] = _add_tree(z, ROOT / "configs", "configs")
        if (ROOT / "data" / "networks").is_dir():
            counts["data"] = _add_tree(z, ROOT / "data" / "networks", "data/networks")
        for mod in ("networkx", "yaml"):
            pkg = Path(importlib.import_module(mod).__file__).parent
            counts[mod] = _add_tree(z, pkg, mod)
    return counts


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Pyodide için uygulama zip'i")
    ap.add_argument("--out", default=str(ROOT / "web" / "public" / "py" / "app.zip"))
    a = ap.parse_args(argv)
    counts = build(Path(a.out))
    size = Path(a.out).stat().st_size / 1e6
    print(f"{a.out}: {size:.1f} MB, " + ", ".join(f"{k} {v} dosya" for k, v in counts.items()))


if __name__ == "__main__":
    main()
