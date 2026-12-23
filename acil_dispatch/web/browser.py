"""Tarayıcı köprüsü: Web Worker'daki Pyodide bu modülün ``call`` işlevini çağırır.

Arayüz ``call("yontem", json_argumanlar)`` gönderir, JSON metni geri alır.
Tek bir etkileşimli oturum tutulur (v1'deki gibi tek simülasyon).
"""
from __future__ import annotations

import json

from . import service
from .session import Session

_session: Session | None = None
_scenario: str | None = None


def _get_session() -> Session:
    if _session is None:
        raise RuntimeError("Önce bir oturum başlatılmalı (session_new)")
    return _session


def session_new(scenario: str, policy: str = "p1", routing: str = "dijkstra",
                seed: int | None = None, auto_calls: bool = True, overrides: dict | None = None):
    global _session, _scenario
    raw = service.apply_overrides(service._raw(scenario), overrides)
    _, g = service._scenario(scenario, None)
    _session = Session(raw, g, policy=policy, routing=routing, seed=seed, auto_calls=auto_calls)
    _scenario = scenario
    return _session.state()


SESSION_METHODS = {"state", "step", "advance_to", "advance_by", "add_call", "add_test_points",
                   "set_policy", "set_routing", "reset", "report", "queue", "vehicles",
                   "close_road", "reopen_road", "rewind_to"}


def call(method: str, args_json: str = "{}") -> str:
    args = json.loads(args_json or "{}")
    if method == "scenarios":
        out = service.list_scenarios()
    elif method == "policies":
        out = service.list_policies()
    elif method == "network":
        out = service.network(args["scenario"])
    elif method == "simulate":
        out = service.simulate(args["scenario"], args["policy"], args.get("seed"),
                               args.get("overrides"), include_network=False)
    elif method == "compare":
        out = service.compare(args["scenario"], args["policies"], int(args.get("seeds", 10)),
                              args.get("overrides"))
    elif method == "benchmark":
        out = service.routing_benchmark(args["scenario"], args.get("pairs", 50), args.get("seed", 0))
    elif method == "compare_runs":      # tek tohum: arayüz ilerlemeyi gösterip iptal edebilsin
        out = service.compare_runs(args["scenario"], args["policies"], int(args["index"]),
                                   args.get("overrides"))
    elif method == "compare_summary":
        out = service.compare_summary(args["scenario"], args["policies"], args["runs"])
    elif method == "session_new":
        out = session_new(**args)
    elif method in SESSION_METHODS:
        out = getattr(_get_session(), method)(**args)
    else:
        raise ValueError(f"Bilinmeyen yöntem: {method}")
    return json.dumps(out, ensure_ascii=False, separators=(",", ":"))
