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
    coordinator_name: str = "Jordan Reyes"
    default_day: str = "summer_rush_day"
    theme: str = "dispatch"


class SettingsError(ValueError):
    """The settings file can't be used; the message says why in plain words."""


def load_settings(path: Path) -> Settings:
    """Read settings from a JSON file; missing keys keep their defaults.

    A missing or unreadable file, broken JSON, or an unknown key raises SettingsError with a plain message."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise SettingsError(f"The settings file {path} is missing.") from None
    except (OSError, UnicodeDecodeError) as error:
        raise SettingsError(f"The settings file {path} can't be read ({error}).") from None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise SettingsError(f"The settings file {path} isn't valid JSON: line {error.lineno}, column {error.colno}: "
                            f"{error.msg.lower()}. Fix it, or put back the copy from the project.") from None
    if not isinstance(data, dict):
        raise SettingsError(f"The settings file {path} should hold one {{...}} block of settings.")
    known = {f.name for f in fields(Settings)}
    unknown = sorted(set(data) - known)
    if unknown:
        raise SettingsError(f"Unknown setting(s) in {path}: {', '.join(unknown)}")
    return Settings(**data)
