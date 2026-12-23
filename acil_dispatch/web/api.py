"""FastAPI uygulaması.

Çalıştırma:
    pip install -e .[web]
    uvicorn acil_dispatch.web.api:app --reload

Arayüz (``web/``) geliştirme sunucusu ``/api`` isteklerini buraya yönlendirir.
``web/dist`` derlenmişse aynı sunucu arayüzü de sunar.
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ..policies import REGISTRY
from . import service

app = FastAPI(title="Acil Dispatch API", version="2.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"],
                   allow_headers=["*"])


class Overrides(BaseModel):
    arrival_scale: float | None = None
    duration_h: float | None = None
    stations: list[dict] | None = None
    # Trafik başlangıç saati (0..23); açıkça null verilirse trafik kapanır, hiç
    # verilmezse senaryonun kendi ayarı geçerlidir.
    traffic: int | None = None


class SimulateRequest(BaseModel):
    scenario: str
    policy: str = "p0"
    seed: int | None = None
    overrides: Overrides | None = None


class CompareRequest(BaseModel):
    scenario: str
    policies: list[str] = Field(default_factory=lambda: ["p0", "p1"])
    seeds: int = 10
    overrides: Overrides | None = None


def _check(scenario: str, policies: list[str]) -> None:
    ids = {s["id"]: s for s in service.list_scenarios()}
    if scenario not in ids:
        raise HTTPException(404, f"Senaryo yok: {scenario}")
    if not ids[scenario]["available"]:
        raise HTTPException(409, "Bu senaryonun ağ önbelleği yok (OSM indirmesi gerekiyor)")
    bad = [p for p in policies if p not in REGISTRY]
    if bad:
        raise HTTPException(400, f"Bilinmeyen politika: {', '.join(bad)}")


def _ov(o: Overrides | None) -> dict | None:
    return o.model_dump(exclude_unset=True) if o else None


@app.get("/api/health")
def health():
    return {"ok": True, "mode": "live"}


@app.get("/api/scenarios")
def scenarios():
    return service.list_scenarios()


@app.get("/api/policies")
def policies():
    return service.list_policies()


@app.get("/api/network/{scenario}")
def network(scenario: str):
    _check(scenario, [])
    return service.network(scenario)


@app.post("/api/simulate")
def simulate(req: SimulateRequest):
    _check(req.scenario, [req.policy])
    try:
        return service.simulate(req.scenario, req.policy, req.seed, _ov(req.overrides),
                                include_network=False)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/compare")
def compare(req: CompareRequest):
    _check(req.scenario, req.policies)
    try:
        return service.compare(req.scenario, req.policies, req.seeds, _ov(req.overrides))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


_dist = Path(__file__).resolve().parents[2] / "web" / "dist"
if _dist.is_dir():
    app.mount("/", StaticFiles(directory=_dist, html=True), name="web")
