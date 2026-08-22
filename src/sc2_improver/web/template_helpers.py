"""Small presentation helpers shared by the local coaching templates."""

from __future__ import annotations

from django import template


register = template.Library()


@register.filter
def observed_range(values: list[int | float] | tuple[int | float, int | float]) -> str:
    """Show equal bounds as one value and distinct bounds as a real range."""
    if not values:
        return "—"
    low, high = values
    return str(low) if low == high else f"{low}–{high}"
