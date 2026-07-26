from telemetry_checker.core.events import QueryEvent
from telemetry_checker.core.recorder import (
    RecordingSession,
    active_recorder,
    record,
)


def _ev(sql="SELECT 1"):
    return QueryEvent.create(sql)


def test_recording_session_collects_events():
    with RecordingSession() as rec:
        record(_ev("SELECT 1"))
        record(_ev("SELECT 2"))
    assert rec.count == 2
    assert [e.sql for e in rec.events] == ["SELECT 1", "SELECT 2"]


def test_active_recorder_is_set_inside_and_cleared_after():
    assert active_recorder() is None
    with RecordingSession() as rec:
        assert active_recorder() is rec
    assert active_recorder() is None


def test_record_outside_session_is_noop():
    record(_ev())  # não deve levantar
    assert active_recorder() is None


def test_nested_sessions_restore_previous():
    with RecordingSession() as outer:
        record(_ev("a"))
        with RecordingSession() as inner:
            record(_ev("b"))
        assert active_recorder() is outer
        record(_ev("c"))
    assert outer.count == 2
    assert inner.count == 1
