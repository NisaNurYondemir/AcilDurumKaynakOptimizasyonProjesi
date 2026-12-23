from .base import Policy
from .greedy import NearestVehicle, PriorityNearestVehicle
from .hungarian import HungarianPolicy
from .mincostflow import MinCostFlowPolicy
from .coordinated import CoordinatedPolicy

REGISTRY = {
    "p0": NearestVehicle,
    "p1": PriorityNearestVehicle,
    "p2": HungarianPolicy,
    "p3": MinCostFlowPolicy,
    "p4": CoordinatedPolicy,
}


def make_policy(name: str) -> Policy:
    try:
        return REGISTRY[name.lower()]()
    except KeyError:
        raise ValueError(f"Bilinmeyen politika '{name}'. Seçenekler: {sorted(REGISTRY)}") from None


__all__ = ["Policy", "NearestVehicle", "PriorityNearestVehicle", "HungarianPolicy",
           "MinCostFlowPolicy", "CoordinatedPolicy", "REGISTRY", "make_policy"]
