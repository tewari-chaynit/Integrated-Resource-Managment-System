from app.algorithms import bankers_algorithm, find_deadlock_cycles, schedule_bookings


def test_bankers_algorithm_returns_safe_sequence():
    result = bankers_algorithm(
        [3, 3, 2],
        [[0, 1, 0], [2, 0, 0], [3, 0, 2], [2, 1, 1], [0, 0, 2]],
        [[7, 5, 3], [3, 2, 2], [9, 0, 2], [2, 2, 2], [4, 3, 3]],
    )
    assert result["safe"] is True
    assert sorted(result["safe_sequence"]) == [0, 1, 2, 3, 4]


def test_deadlock_cycle_is_found():
    cycles = find_deadlock_cycles({"1": ["2"], "2": ["3"], "3": ["1"]})
    assert cycles == [["1", "2", "3", "1"]]


def test_priority_scheduler_places_lower_number_first():
    bookings = [
        {"id": 1, "priority": 3, "created_at": "2026-01-01T09:00:00"},
        {"id": 2, "priority": 1, "created_at": "2026-01-01T10:00:00"},
    ]
    assert [item["id"] for item in schedule_bookings(bookings, "priority")] == [2, 1]
