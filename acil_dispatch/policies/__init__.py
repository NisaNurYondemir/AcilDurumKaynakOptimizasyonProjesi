from .base import Policy
from .greedy import NearestVehicle, PriorityNearestVehicle

REGISTRY = {
    "p0": NearestVehicle,
    "p1": PriorityNearestVehicle,
}


def make_policy(name: str) -> Policy:
    try:
        return REGISTRY[name.lower()]()
    except KeyError:
        raise ValueError(f"Bilinmeyen politika '{name}'. Seçenekler: {sorted(REGISTRY)}") from None


__all__ = ["Policy", "NearestVehicle", "PriorityNearestVehicle", "REGISTRY", "make_policy"]
