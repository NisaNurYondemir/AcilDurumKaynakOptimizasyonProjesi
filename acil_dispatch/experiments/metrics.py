"""Tek bir simülasyon koşusundan metrik çıkarma ve tohumlar üzerinden özetleme."""
from __future__ import annotations

import math
import statistics
from dataclasses import asdict, dataclass


@dataclass
class RunMetrics:
    policy: str
    seed: int
    calls: int
    resolved: int
    unserved: int
    first_resp_mean_min: float      # ilk aracın varış süresi
    first_resp_p90_min: float
    full_resp_mean_min: float       # gereken ekibin tamamının varış süresi
    full_resp_p90_min: float
    within_target_pct: float        # ilk araç hedef sürede (tüm çağrılar)
    critical_within_target_pct: float
    queue_wait_mean_min: float      # çağrı → ilk atama
    utilization_pct: float          # araçların görevde geçen zaman oranı
    reroutes: int                   # dönüş yolundan yeniden atama sayısı
    decision_ms_mean: float
    shortest_path_searches: int
    # Gerçekçi davranışlar (varsayılanlar eski koşularla uyumlu)
    transports: int = 0                     # hastaneye taşınan hasta
    call_to_hospital_mean_min: float = math.nan   # çağrı → hastanın hastaneye varışı
    hospital_wait_mean_min: float = math.nan      # hastanede devir sırası beklemesi
    escalations: int = 0                    # ekip varınca büyüyen olay
    patrol_dispatches: int = 0              # devriyeden doğrudan atama
    partial_starts: int = 0                 # ekip tamamlanmadan işe başlanan olay
    closure_reroutes: int = 0               # kapanan yol yüzünden rotası değişen araç

    def as_dict(self) -> dict:
        return asdict(self)

    def comparable(self) -> dict:
        """Karşılaştırma için: ölçülen süreler çıkarılmış, NaN → None (NaN != NaN)."""
        d = self.as_dict()
        d.pop("decision_ms_mean", None)
        return {k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in d.items()}


def _pct(xs, q):
    """Doğrusal enterpolasyonlu yüzdelik (numpy.percentile varsayılanıyla aynı)."""
    if not xs:
        return math.nan
    ys = sorted(xs)
    k = (len(ys) - 1) * q / 100.0
    lo, hi = math.floor(k), math.ceil(k)
    return float(ys[lo] + (ys[hi] - ys[lo]) * (k - lo))


def _mean(xs):
    return float(statistics.fmean(xs)) if xs else math.nan


def collect_metrics(sim, policy_name: str, seed: int) -> RunMetrics:
    incs = list(sim.incidents.values())
    target_s = sim.cfg.target_response_min * 60.0
    first = [i.first_arrival - i.created for i in incs if not math.isinf(i.first_arrival)]
    full = [i.full_team_arrival - i.created for i in incs if not math.isinf(i.full_team_arrival)]
    waits = [i.first_dispatch - i.created for i in incs if i.first_dispatch is not None]
    within = [i for i in incs if i.first_arrival - i.created <= target_s]
    critical = [i for i in incs if i.priority == 4]
    crit_within = [i for i in critical if i.first_arrival - i.created <= target_s]
    horizon = sim.now if sim.now > 0 else 1.0
    util = _mean([v.busy_time / horizon for v in sim.vehicles.values()])
    hospitals = list(getattr(sim, "hospitals", {}).values())
    handovers = sum(h.handovers for h in hospitals)
    return RunMetrics(
        policy=policy_name, seed=seed, calls=len(incs),
        resolved=sum(i.resolved_at is not None for i in incs),
        unserved=sum(i.resolved_at is None for i in incs),
        first_resp_mean_min=_mean(first) / 60, first_resp_p90_min=_pct(first, 90) / 60,
        full_resp_mean_min=_mean(full) / 60, full_resp_p90_min=_pct(full, 90) / 60,
        within_target_pct=100.0 * len(within) / len(incs) if incs else math.nan,
        critical_within_target_pct=100.0 * len(crit_within) / len(critical) if critical else math.nan,
        queue_wait_mean_min=_mean(waits) / 60,
        utilization_pct=100.0 * util,
        reroutes=sim.reroute_count,
        decision_ms_mean=1000.0 * _mean(sim.decision_times),
        shortest_path_searches=getattr(sim, "oracle_searches", sim.oracle.searches),
        transports=sum(i.hospital_arrival is not None for i in incs),
        call_to_hospital_mean_min=_mean([i.hospital_arrival - i.created for i in incs
                                         if i.hospital_arrival is not None]) / 60,
        hospital_wait_mean_min=(sum(h.wait_total for h in hospitals) / handovers / 60
                                if handovers else math.nan),
        escalations=getattr(sim, "escalations", 0),
        patrol_dispatches=getattr(sim, "patrol_dispatches", 0),
        partial_starts=getattr(sim, "partial_starts", 0),
        closure_reroutes=getattr(sim, "closure_reroutes", 0),
    )


SUMMARY_FIELDS = [
    ("first_resp_mean_min", "İlk varış ort. (dk)"),
    ("first_resp_p90_min", "İlk varış p90 (dk)"),
    ("full_resp_mean_min", "Tam ekip ort. (dk)"),
    ("within_target_pct", "Hedefte (%)"),
    ("critical_within_target_pct", "Kritik hedefte (%)"),
    ("queue_wait_mean_min", "Kuyruk bekleme (dk)"),
    ("utilization_pct", "Kullanım (%)"),
    ("call_to_hospital_mean_min", "Çağrı→hastane (dk)"),
    ("hospital_wait_mean_min", "Hastanede sıra (dk)"),
    ("decision_ms_mean", "Karar süresi (ms)"),
]


def mean_ci(xs: list[float], level: float = 0.95) -> tuple[float, float]:
    """Ortalama ve güven aralığı yarı genişliği (t dağılımı; SciPy yoksa normal)."""
    xs = [x for x in xs if not math.isnan(x)]
    n = len(xs)
    if n == 0:
        return math.nan, math.nan
    m = float(statistics.fmean(xs))
    if n == 1:
        return m, math.nan
    try:
        from scipy import stats
        q = float(stats.t.ppf(0.5 + level / 2, n - 1))
    except ImportError:  # pragma: no cover
        q = 1.96
    return m, q * float(statistics.stdev(xs)) / math.sqrt(n)


def summarize(runs: list[RunMetrics]) -> dict[str, dict[str, tuple[float, float]]]:
    by_policy: dict[str, list[RunMetrics]] = {}
    for r in runs:
        by_policy.setdefault(r.policy, []).append(r)
    return {p: {f: mean_ci([getattr(r, f) for r in rs]) for f, _ in SUMMARY_FIELDS}
            for p, rs in by_policy.items()}


def paired_test(runs: list[RunMetrics], a: str, b: str, field: str = "first_resp_mean_min"):
    """Aynı tohumlar üzerinde iki politikanın eşleştirilmiş Wilcoxon testi.

    Döndürür: (ortalama fark b − a, p değeri). SciPy yoksa p = nan.
    """
    xa = {r.seed: getattr(r, field) for r in runs if r.policy == a}
    xb = {r.seed: getattr(r, field) for r in runs if r.policy == b}
    seeds = sorted(set(xa) & set(xb))
    diffs = [xb[s] - xa[s] for s in seeds if not (math.isnan(xa[s]) or math.isnan(xb[s]))]
    if not diffs:
        return math.nan, math.nan
    try:
        from scipy import stats
        p = float(stats.wilcoxon(diffs).pvalue) if any(d != 0 for d in diffs) else 1.0
    except (ImportError, ValueError):
        p = math.nan
    return float(statistics.fmean(diffs)), p
