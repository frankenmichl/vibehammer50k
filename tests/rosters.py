"""Shared roster fixtures (Necrons, 2000 pts)."""
import copy

# A fully legal 1980-point Awakened Dynasty list.
VALID_NECRONS = {
    "detachments": ["Awakened Dynasty"],
    "strategy": "Hold the middle with Warriors, trade with Destroyers.",
    "units": [
        {"unit_id": "overlord", "models": 1, "is_warlord": True,
         "attached_to": "necron-warriors", "enhancement": "Enaegic Dermal Bond"},
        {"unit_id": "necron-warriors", "models": 20, "loadout": "Gauss flayer"},
        {"unit_id": "necron-warriors", "models": 20},
        {"unit_id": "necron-warriors", "models": 20},
        {"unit_id": "lokhust-destroyers", "models": 6},
        {"unit_id": "lokhust-lord", "models": 1, "attached_to": "lokhust-destroyers"},
        {"unit_id": "canoptek-wraiths", "models": 6},
        {"unit_id": "technomancer", "models": 1, "attached_to": "canoptek-wraiths"},
        {"unit_id": "doomsday-ark", "models": 1},
        {"unit_id": "monolith", "models": 1},
        {"unit_id": "ghost-ark", "models": 1},
    ],
}
VALID_NECRONS_POINTS = 1980


def valid_necrons():
    return copy.deepcopy(VALID_NECRONS)
