"""Registered, one-factor configurations. Physical times inside plans are 0.1 ms ticks."""
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Setting:
    window: int = 10_000
    information: int = 10_000
    quota_cap: int = 10
    initial_width: int = 4
    heat_step: int = 2500
    maps: int = 4
    split: int = 55


DEFAULT = Setting()
SETTINGS = {
    "Default": DEFAULT,
    "Window-1000-Control": replace(DEFAULT, information=2500),
    "Window-500-Control": replace(DEFAULT, information=2500, window=5000),
    "Window-250-Control": replace(DEFAULT, information=2500, window=2500),
    "Quota-4": replace(DEFAULT, quota_cap=4),
    "Quota-6": replace(DEFAULT, quota_cap=6),
    "Beam-8": replace(DEFAULT, initial_width=8),
    "Beam-16": replace(DEFAULT, initial_width=16),
    "Heat-125": replace(DEFAULT, heat_step=1250),
    "Heat-500": replace(DEFAULT, heat_step=5000),
    "Map-2": replace(DEFAULT, maps=2),
    "Map-6": replace(DEFAULT, maps=6),
    "Time-57-3": replace(DEFAULT, split=57),
    "Time-50-10": replace(DEFAULT, split=50),
}
GROUPS = {
    "window": ("Window-250-Control", "Window-500-Control", "Window-1000-Control", "Default"),
    "quota": ("Quota-4", "Quota-6", "Default"),
    "beam": ("Default", "Beam-8", "Beam-16"),
    "heat": ("Heat-125", "Default", "Heat-500"),
    "maps": ("Map-2", "Default", "Map-6"),
    "time": ("Time-57-3", "Default", "Time-50-10"),
}
