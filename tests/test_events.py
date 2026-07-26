from telemetry_checker.core.events import QueryEvent
from telemetry_checker.core.fingerprint import fingerprint


def test_create_computes_fingerprint_from_sql():
    sql = "SELECT * FROM t WHERE id = 1"
    ev = QueryEvent.create(sql, params=(1,))
    assert ev.sql == sql
    assert ev.fingerprint == fingerprint(sql)


def test_params_count_counts_sequence():
    assert QueryEvent.create("x", params=(1, 2, 3)).params_count == 3


def test_params_count_handles_none_and_dict():
    assert QueryEvent.create("x", params=None).params_count == 0
    assert QueryEvent.create("x", params={"a": 1, "b": 2}).params_count == 2


def test_create_carries_duration_and_callsite():
    ev = QueryEvent.create("x", duration=0.25, callsite="svc.py:10 in load")
    assert ev.duration == 0.25
    assert ev.callsite == "svc.py:10 in load"
