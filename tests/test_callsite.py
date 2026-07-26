from telemetry_checker.core.callsite import Frame, capture


def test_capture_returns_calling_frame_in_app_code():
    frame = capture()
    assert isinstance(frame, Frame)
    assert frame.filename.endswith("test_callsite.py")
    assert frame.function == "test_capture_returns_calling_frame_in_app_code"


def test_capture_returns_nearest_app_frame_through_helper():
    def helper():
        return capture()

    frame = helper()
    assert frame.function == "helper"


def test_frame_str_is_file_line_func():
    frame = Frame(filename="/app/svc.py", lineno=42, function="load")
    assert str(frame) == "/app/svc.py:42 in load"
