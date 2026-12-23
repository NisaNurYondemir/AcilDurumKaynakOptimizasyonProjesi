"""P2–P4 atama çözücülerinin doğruluğu: kaba kuvvet ve SciPy ile karşılaştırma."""
import itertools
import math
import random

import pytest

from acil_dispatch.model import VehicleKind
from acil_dispatch.policies.assignment import AssignmentProblem, PRIORITY_WEIGHT, Slot
from acil_dispatch.policies.coordinated import CoordinatedSolver, objective
from acil_dispatch.policies.hungarian import hungarian, solve_hungarian
from acil_dispatch.policies.mincostflow import solve_mincostflow

KINDS = [VehicleKind.AMBULANCE, VehicleKind.FIRE, VehicleKind.POLICE]


class _V:
    def __init__(self, vid, kind):
        self.id, self.kind = vid, kind


def random_problem(rng, n_veh=None, n_inc=None, penalty_s=1800.0):
    n_veh = n_veh or rng.randint(1, 6)
    n_inc = n_inc or rng.randint(1, 3)
    vehicles = [_V(i + 1, rng.choice(KINDS[:2])) for i in range(n_veh)]
    slots = []
    for iid in range(1, n_inc + 1):
        p = rng.randint(1, 4)
        for kind in rng.sample(KINDS[:2], rng.randint(1, 2)):
            for _ in range(rng.randint(1, 2)):
                slots.append(Slot(iid, kind, p, PRIORITY_WEIGHT[p]))
    # Varış süresi araca ve olaya bağlıdır (aynı olayın slotları için aynı).
    base = {(v.id, iid): rng.uniform(30, 900) for v in vehicles for iid in range(1, n_inc + 1)}
    eta = [[base[(v.id, s.incident_id)] if v.kind == s.kind else math.inf for s in slots]
           for v in vehicles]
    # Bazı olaylara daha önce gönderilmiş, yoldaki araçlar (ekip en erken o anda tamamlanır).
    floor = {iid: rng.uniform(0, 900) for iid in range(1, n_inc + 1) if rng.random() < 0.4}
    return AssignmentProblem(vehicles, slots, eta, penalty_s, floor=floor)


def brute_force(prob, score):
    """Bütün geçerli atamaları dener (küçük örnekler için)."""
    A, S = len(prob.vehicles), len(prob.slots)
    best = math.inf
    for choice in itertools.product(range(-1, S), repeat=A):   # -1: araç boşta
        used = [j for j in choice if j >= 0]
        if len(used) != len(set(used)):
            continue
        pairs = [(i, j) for i, j in enumerate(choice) if j >= 0]
        if any(math.isinf(prob.eta[i][j]) for i, j in pairs):
            continue
        best = min(best, score(prob, pairs))
    return best


def test_hungarian_square_against_brute_force():
    rng = random.Random(0)
    for _ in range(30):
        n = rng.randint(1, 6)
        c = [[rng.randint(0, 50) for _ in range(n)] for _ in range(n)]
        a = hungarian(c)
        assert sorted(a) == list(range(n))
        best = min(sum(c[i][p[i]] for i in range(n)) for p in itertools.permutations(range(n)))
        assert sum(c[i][a[i]] for i in range(n)) == best


@pytest.mark.parametrize("seed", range(40))
def test_hungarian_and_mincostflow_are_optimal(seed):
    prob = random_problem(random.Random(seed))
    best = brute_force(prob, lambda p, pairs: p.total_cost(pairs))
    h = solve_hungarian(prob)
    f = solve_mincostflow(prob)
    for pairs in (h, f):
        assert len({i for i, _ in pairs}) == len(pairs)
        assert len({j for _, j in pairs}) == len(pairs)
        assert all(prob.vehicles[i].kind == prob.slots[j].kind for i, j in pairs)
        assert prob.total_cost(pairs) == pytest.approx(best)


@pytest.mark.parametrize("seed", range(40))
def test_coordinated_bnb_is_optimal_against_brute_force(seed):
    prob = random_problem(random.Random(100 + seed))
    best = brute_force(prob, objective)
    solver = CoordinatedSolver(prob, extra_candidates=None)   # bütün adaylar: tam arama
    pairs = solver.solve()
    assert not solver.hit_limit
    assert objective(prob, pairs) == pytest.approx(best)


@pytest.mark.parametrize("seed", range(15))
def test_coordinated_matches_scipy_milp(seed):
    """Aynı ILP'yi SciPy/HiGHS ile çöz; dal-sınır aynı optimumu bulmalı."""
    sp = pytest.importorskip("scipy.optimize")
    import numpy as np
    from scipy.sparse import lil_matrix

    prob = random_problem(random.Random(500 + seed), n_veh=7, n_inc=3)
    A, S = len(prob.vehicles), len(prob.slots)
    incs = sorted({s.incident_id for s in prob.slots})
    pairs_idx = [(i, j) for i in range(A) for j in range(S) if not math.isinf(prob.eta[i][j])]
    nx_, ny, nt = len(pairs_idx), S, len(incs)
    n = nx_ + ny + nt
    lam = 0.1
    c = np.zeros(n)
    for k, (i, j) in enumerate(pairs_idx):
        c[k] = lam * prob.slots[j].weight * prob.eta[i][j]
    for j in range(S):
        c[nx_ + j] = prob.unserved_cost(j)
    for t, iid in enumerate(incs):
        c[nx_ + ny + t] = next(s.weight for s in prob.slots if s.incident_id == iid)
    rows, lo, hi = [], [], []
    M = lil_matrix((S + A + nx_, n))
    r = 0
    for j in range(S):                                  # Σ_v x + y = 1
        for k, (_, jj) in enumerate(pairs_idx):
            if jj == j:
                M[r, k] = 1
        M[r, nx_ + j] = 1
        lo.append(1); hi.append(1); r += 1
    for i in range(A):                                  # Σ_s x ≤ 1
        for k, (ii, _) in enumerate(pairs_idx):
            if ii == i:
                M[r, k] = 1
        lo.append(0); hi.append(1); r += 1
    for k, (i, j) in enumerate(pairs_idx):              # T_i − ETA·x ≥ 0
        t = incs.index(prob.slots[j].incident_id)
        M[r, nx_ + ny + t] = 1
        M[r, k] = -prob.eta[i][j]
        lo.append(0); hi.append(np.inf); r += 1
    integrality = np.r_[np.ones(nx_ + ny), np.zeros(nt)]
    # T_i ≥ F_i: olaya önceden gönderilmiş araçların varışı (alt sınır).
    t_lo = [prob.floor.get(iid, 0.0) for iid in incs]
    bounds = sp.Bounds(np.r_[np.zeros(nx_ + ny), t_lo], np.r_[np.ones(nx_ + ny), np.full(nt, np.inf)])
    res = sp.milp(c, constraints=sp.LinearConstraint(M.tocsr(), lo, hi),
                  integrality=integrality, bounds=bounds)
    assert res.success
    pairs = CoordinatedSolver(prob, extra_candidates=None).solve()
    assert objective(prob, pairs) == pytest.approx(res.fun, rel=1e-6)


def test_coordinated_prefers_balanced_team():
    """Yangın: 1 itfaiye + 1 ambulans. Hungarian toplamı, P4 ekibin tamamlanmasını önemser."""
    vehicles = [_V(1, VehicleKind.FIRE), _V(2, VehicleKind.FIRE),
                _V(3, VehicleKind.AMBULANCE)]
    w = PRIORITY_WEIGHT[4]
    slots = [Slot(1, VehicleKind.FIRE, 4, w), Slot(1, VehicleKind.AMBULANCE, 4, w),
             Slot(2, VehicleKind.FIRE, 1, PRIORITY_WEIGHT[1])]
    inf = math.inf
    # Ambulans yangına 600 s'de ulaşır: ekip en erken 600'de tamamlanır.
    eta = [[100, inf, 500],
           [550, inf, 900],
           [inf, 600, inf]]
    prob = AssignmentProblem(vehicles, slots, eta, 3600.0)
    h = dict((j, i) for i, j in solve_hungarian(prob))
    p4 = dict((j, i) for i, j in CoordinatedSolver(prob).solve())
    # P4: yangın ekibi zaten 600'de tamamlanacağı için uzak itfaiyeyi (550) yangına,
    # yakın olanı (100) ikinci olaya gönderir; Hungarian toplamda başka seçebilir.
    assert p4[0] == 1 and p4[2] == 0
    assert objective(prob, [(i, j) for j, i in p4.items()]) <= objective(prob, [(i, j) for j, i in h.items()])


def test_coordinated_uses_vehicles_already_en_route():
    """Rapordaki örnek: yangının itfaiyesi zaten yolda (10 dk). P2 yakın ambulansı yangına,
    P4 uzak olanı yangına (ekip yine 10. dakikada tamam), yakını tıbbi çağrıya gönderir."""
    vehicles = [_V(1, VehicleKind.AMBULANCE), _V(2, VehicleKind.AMBULANCE)]
    w = PRIORITY_WEIGHT[4]
    slots = [Slot(1, VehicleKind.AMBULANCE, 4, w), Slot(2, VehicleKind.AMBULANCE, 4, w)]
    eta = [[120, 180],
           [540, 480]]
    prob = AssignmentProblem(vehicles, slots, eta, 3600.0, floor={1: 600})
    assert sorted(prob.decisions(solve_hungarian(prob))) == [(1, 1), (2, 2)]
    assert sorted(prob.decisions(CoordinatedSolver(prob).solve())) == [(1, 2), (2, 1)]
    # Yoldaki araç bilinmeseydi P4 de P2 gibi karar verirdi.
    prob.floor = {}
    assert sorted(prob.decisions(CoordinatedSolver(prob).solve())) == [(1, 1), (2, 2)]
