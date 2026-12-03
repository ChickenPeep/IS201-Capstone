"""Every threshold the tool uses, loaded from data/reference/settings.json."""
from __future__ import annotations

import json
from dataclasses import dataclass, fields
from pathlib import Path


@dataclass
class Settings:
    warehouse_zip: str = "54956"
    price_cap_pct: float = 10.0
    ltl_max_lb: int = 12000
    ltl_max_pallets: int = 10
    max_lb_per_pallet: int = 2500
    city_similarity: float = 0.85
    street_similarity: float = 0.90
    name_similarity: float = 0.90
    sku_similarity: float = 0.90
    ratio_tolerance: float = 0.08
    weight_band: float = 0.25
    pallet_round_tolerance: float = 0.10
    max_passes: int = 3
    score_weight_price: float = 0.5
    score_weight_on_time: float = 0.3
    score_weight_lane: float = 0.2
    road_factor: float = 1.2
    transit_miles_per_day: int = 350
    due_days_before_school: int = 3
    tick_minutes: int = 15
    inbox_poll_seconds: int = 3
    coordinator_name: str = "Coordinator"
    default_day: str = "summer_rush_day"
    theme: str = "dispatch"


def load_settings(path: Path) -> Settings:
    """Read settings from a JSON file; missing keys keep their defaults and unknown keys raise ValueError."""
    data = json.loads(Path(path).read_text())
    known = {f.name for f in fields(Settings)}
    unknown = sorted(set(data) - known)
    if unknown:
        raise ValueError(f"Unknown setting(s) in {path}: {', '.join(unknown)}")
    return Settings(**data)
