"""One deep interface for Matchup-specific coaching policy."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


Identity = Callable[[list[dict[str, Any]]], tuple[tuple[str, ...], dict[str, Any]]]
Extension = Callable[[dict[str, Any]], list[tuple]]


@dataclass(frozen=True)
class MatchupProfile:
    """Own every strategic choice that varies by opponent race."""

    matchup: str
    identity: Identity
    minimum_minutes: float
    maximum_minutes: float
    response_actions: tuple[str, ...]
    key_extension: Extension
    benchmark_extension: Extension

    def milestone_keys(
        self, signature: dict[str, Any], *, air_units: tuple[str, ...]
    ) -> list[tuple[str, int]]:
        keys = [
            ("Barracks", 1), ("Refinery", 1), ("Reaper", 1),
            ("CommandCenter", 1), ("Factory", 1), ("Starport", 1),
            ("CommandCenter", 2),
        ]
        support = signature.get("factory_support")
        if support in {"WidowMine", "SiegeTank", "Cyclone", "Hellion"}:
            keys.append((support, 1))
        first_air = signature["first_air"].removesuffix(" first")
        if first_air in air_units:
            keys.append((first_air, 1))
        keys.extend(self.key_extension(signature))
        return list(dict.fromkeys(keys))

    def milestone_specs(
        self, signature: dict[str, Any], *, air_units: tuple[str, ...]
    ) -> list[tuple[str, int, str]]:
        specs = [
            ("CommandCenter", 1, "Natural Command Center starts"),
            ("Factory", 1, "Factory starts"),
        ]
        specs.extend(self.benchmark_extension(signature))
        return list(dict.fromkeys(specs))

    def horizon(self, observed_loops: list[int | float], loops_per_second: float) -> int:
        endpoint = max(
            observed_loops,
            default=self.minimum_minutes * 60 * loops_per_second,
        )
        return round(max(
            self.minimum_minutes * 60 * loops_per_second,
            min(
                endpoint + 45 * loops_per_second,
                self.maximum_minutes * 60 * loops_per_second,
            ),
        ))
