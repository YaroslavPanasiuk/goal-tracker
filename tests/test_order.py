import pytest

from goal_tracker.order import insertion_slot, move_to


def test_move_down():
    items = [1, 2, 3, 4]
    assert move_to(items, 0, 3)
    assert items == [2, 3, 1, 4]


def test_move_to_end():
    items = [1, 2, 3]
    assert move_to(items, 0, 3)
    assert items == [2, 3, 1]


def test_move_up():
    items = [1, 2, 3, 4]
    assert move_to(items, 3, 1)
    assert items == [1, 4, 2, 3]


@pytest.mark.parametrize("slot", [1, 2])
def test_noop_slots(slot):
    items = [1, 2, 3]
    assert not move_to(items, 1, slot)
    assert items == [1, 2, 3]


def test_bad_index():
    with pytest.raises(IndexError):
        move_to([1], 3, 0)


def test_insertion_slot():
    midpoints = [10.0, 30.0, 50.0]
    assert [insertion_slot(y, midpoints) for y in (0, 10.0, 11, 49, 99)] == [0, 0, 1, 2, 3]
