"""API ve statik dışa aktarımın ortak kullandığı işlevler."""
from __future__ import annotations

import copy
import math
from functools import lru_cache
from pathlib import Path

from ..experiments.metrics import SUMMARY_FIELDS, RunMetrics, paired_test, summarize
from ..experiments.routing_benchmark import benchmark
from ..experiments.runner import run_once
from ..policies import REGISTRY
from ..sim import ScenarioConfig, build_network
from ..sim.trace import build_trace, network_geometry

CONFIG_DIR = Path(__file__).resolve().parents[2] / "configs"
MAX_SEEDS = 50
MAX_DURATION_H = 24


def clean(x):
    """JSON için NaN/sonsuz değerleri ``None`` yapar (iç içe yapılarda da)."""
    if isinstance(x, float):
        return None if math.isnan(x) or math.isinf(x) else x
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    return x


def _raw(name: str, config_dir: Path = CONFIG_DIR) -> dict:
    import yaml
    path = config_dir / f"{name}.yaml"
    if not path.is_file() or path.parent != config_dir:
        raise KeyError(name)
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _available(raw: dict) -> bool:
    """OSM senaryosu, ağ önbelleği yoksa internet ister; listede pasif gösterilir."""
    net = raw.get("network", {})
    if net.get("kind", "grid") == "grid":
        return True
    if net.get("kind") == "json":
        return (CONFIG_DIR.parent / net["path"]).exists()
    cache = net.get("cache")
    return bool(cache) and (CONFIG_DIR.parent / cache).exists()


def list_scenarios(config_dir: Path = CONFIG_DIR) -> list[dict]:
    out = []
    for p in sorted(config_dir.glob("*.yaml")):
        raw = _raw(p.stem, config_dir)
        out.append({
            "id": p.stem,
            "name": raw.get("name", p.stem),
            "description": _first_comment(p),
            "seed": raw.get("seed", 0),
            "duration_h": raw.get("duration_h"),
            "target_response_min": raw.get("target_response_min", 8),
            "network_kind": raw.get("network", {}).get("kind", "grid"),
            "traffic": _traffic_info(raw.get("traffic")),
            "available": _available(raw),
            "stations": [{"name": s.get("name", ""), "vehicles": s["vehicles"], "source": s.get("source", "")}
                         for s in raw["stations"]],
            "incident_types": [{"name": t["name"], "requirements": t["requirements"]}
                               for t in raw["incident_types"]],
        })
    return out


def _traffic_info(tr) -> dict | None:
    if not tr:
        return None
    tr = {"preset": tr} if isinstance(tr, str) else tr
    return {"preset": tr.get("preset", ""), "start_hour": int(tr.get("start_hour", 0))}


def _first_comment(p: Path) -> str:
    lines = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if not line.startswith("#"):
            break
        lines.append(line.lstrip("# ").strip())
    return " ".join(lines)


def list_policies() -> list[dict]:
    return [{"id": k, "description": cls.description} for k, cls in REGISTRY.items()]


def apply_overrides(raw: dict, overrides: dict | None) -> dict:
    """Arayüzdeki ayarları senaryoya uygular: çağrı yoğunluğu, süre, araç sayıları."""
    raw = copy.deepcopy(raw)
    o = overrides or {}
    scale = o.get("arrival_scale")
    if scale is not None:
        scale = float(scale)
        if not 0 < scale <= 5:
            raise ValueError("Çağrı yoğunluğu 0 ile 5 kat arasında olmalı")
        r = raw.get("arrivals_per_hour", 4.0)
        raw["arrivals_per_hour"] = [x * scale for x in r] if isinstance(r, list) else r * scale
    if o.get("duration_h") is not None:
        d = float(o["duration_h"])
        if not 0 < d <= MAX_DURATION_H:
            raise ValueError(f"Süre 0 ile {MAX_DURATION_H} saat arasında olmalı")
        raw["duration_h"] = d
    if "traffic" in o:
        # None/False: trafik yok; sayı: başlangıç saati (İstanbul profili, ya da senaryonun kendi profili)
        tr = o["traffic"]
        if tr is None or tr is False:
            raw.pop("traffic", None)
        else:
            h = int(tr["start_hour"] if isinstance(tr, dict) else tr)
            if not 0 <= h <= 23:
                raise ValueError("trafik başlangıç saati 0..23 olmalı")
            cur = raw.get("traffic")
            cur = {"preset": cur} if isinstance(cur, str) else dict(cur or {"preset": "istanbul"})
            cur["start_hour"] = h
            raw["traffic"] = cur
    if o.get("stations") is not None:
        if len(o["stations"]) != len(raw["stations"]):
            raise ValueError("stations listesi senaryodaki istasyon sayısıyla aynı olmalı")
        for st, new in zip(raw["stations"], o["stations"]):
            veh = {k: int(v) for k, v in new.get("vehicles", st["vehicles"]).items()}
            if any(v < 0 or v > 20 for v in veh.values()):
                raise ValueError("istasyon başına araç sayısı 0..20 olmalı")
            st["vehicles"] = {k: v for k, v in veh.items() if v > 0}
    return raw


@lru_cache(maxsize=8)
def _network(net_key: str):
    import json
    net = json.loads(net_key)
    return build_network(ScenarioConfig(name="_", duration_h=1, network=net, stations=[],
                                        incident_types=[]))


def _scenario(name: str, overrides: dict | None):
    raw = apply_overrides(_raw(name), overrides)
    cfg = ScenarioConfig.from_dict(raw)
    # Ağ, ayarlardan bağımsızdır: aynı ağ tanımı için önbellekten gelir.
    import json
    return cfg, _network(json.dumps(raw["network"], sort_keys=True))


def simulate(name: str, policy: str, seed: int | None = None, overrides: dict | None = None,
             include_network: bool = True) -> dict:
    cfg, g = _scenario(name, overrides)
    seed = cfg.seed if seed is None else int(seed)
    sim, m = run_once(g, cfg, policy, seed, record=True)
    return clean(build_trace(sim, policy, seed, m.as_dict(), include_network=include_network))


def network(name: str) -> dict:
    _, g = _scenario(name, None)
    return network_geometry(g)


def routing_benchmark(name: str, pairs: int = 50, seed: int = 0) -> dict:
    """v1: "Performans testi çalıştır"."""
    if not 1 <= int(pairs) <= 500:
        raise ValueError("Deneme sayısı 1 ile 500 arasında olmalı")
    _, g = _scenario(name, None)
    return clean(benchmark(g, int(pairs), int(seed)))


def compare(name: str, policies: list[str], n_seeds: int = 10,
            overrides: dict | None = None) -> dict:
    """Aynı tohumlarda politikaları koşar; ortalama ± %95 GA ve eşleştirilmiş testler."""
    if not 1 <= n_seeds <= MAX_SEEDS:
        raise ValueError(f"tohum sayısı 1..{MAX_SEEDS} olmalı")
    if not policies:
        raise ValueError("en az bir politika gerekli")
    runs = [r for i in range(n_seeds) for r in compare_runs(name, policies, i, overrides)]
    return compare_summary(name, policies, runs)


def compare_runs(name: str, policies: list[str], index: int, overrides: dict | None = None) -> list[dict]:
    """``index``. tohumda bütün politikaların koşu metrikleri."""
    if not 0 <= index < MAX_SEEDS:
        raise ValueError(f"tohum sırası 0..{MAX_SEEDS - 1} olmalı")
    cfg, g = _scenario(name, overrides)
    return clean([run_once(g, cfg, p, cfg.seed + index)[1].as_dict() for p in policies])


def compare_summary(name: str, policies: list[str], runs: list[dict]) -> dict:
    """Koşu metriklerinden özet ve eşleştirilmiş testler."""
    runs = [RunMetrics(**{k: math.nan if v is None else v for k, v in r.items()}) for r in runs]
    runs.sort(key=lambda r: r.seed)
    seeds = {r.seed for r in runs}
    summ = summarize(runs)
    tests = []
    for p in policies[1:]:
        for field, _ in SUMMARY_FIELDS[:3]:
            d, pv = paired_test(runs, policies[0], p, field)
            tests.append({"base": policies[0], "other": p, "field": field,
                          "mean_diff": d, "p_value": pv})
    return clean({
        "scenario": name, "policies": policies, "seeds": len(seeds), "first_seed": min(seeds),
        "fields": [{"id": f, "label": label} for f, label in SUMMARY_FIELDS],
        "summary": {p: {f: {"mean": m, "ci": h} for f, (m, h) in s.items()}
                    for p, s in summ.items()},
        "tests": tests,
        "runs": [r.as_dict() for r in runs],
    })
