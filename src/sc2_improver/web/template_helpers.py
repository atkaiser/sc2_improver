"""Small presentation helpers shared by the local coaching templates."""

from __future__ import annotations

from django import template


register = template.Library()


@register.filter
def observed_range(
    values: int | float | list[int | float] | tuple[int | float, int | float],
) -> str:
    """Show equal bounds as one value and distinct bounds as a real range."""
    if not values:
        return "0" if values == 0 else "—"
    if isinstance(values, (int, float)):
        return str(values)
    low, high = values
    return str(low) if low == high else f"{low}–{high}"
