"""Pure helpers for drag-reordering a list. No GTK imports."""

from __future__ import annotations


def move_to(items: list, from_index: int, slot: int) -> bool:
    """Move ``items[from_index]`` into the insertion gap ``slot``.

    ``slot`` is a gap in the ORIGINAL list (0..len). Moving an item into the
    gap directly before or after itself is a no-op. Returns True if the order
    changed. Raises IndexError if ``from_index`` is out of range.
    """
    if not 0 <= from_index < len(items):
        raise IndexError(f"from_index {from_index} out of range")
    if slot in (from_index, from_index + 1):
        return False
    item = items.pop(from_index)
    dest = slot if slot < from_index else slot - 1
    items.insert(dest, item)
    return True


def insertion_slot(y: float, midpoints: list[float]) -> int:
    """Return the gap index for ``y``: the count of midpoints strictly below it."""
    return sum(1 for m in midpoints if m < y)
