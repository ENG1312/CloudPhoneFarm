from datetime import datetime

import pytest

from app.workflow_spec import (WorkflowSpecError, next_cron_time, validate_cron,
                               validate_steps)


def test_valid_workflow_is_normalised():
    raw = [
        {"action": "wait", "params": {"seconds": 1.5}},
        {"action": "tap", "params": {"x": 540, "y": 1200, "retries": 2, "description": "tap search"}},
        {"action": "swipe", "params": {"x1": 540, "y1": 1500, "x2": 540, "y2": 500}},
        {"action": "start_app", "params": {"package": "com.android.settings"}},
        {"action": "appium_click", "params": {"using": "accessibility id", "value": "Search"}},
    ]
    out = validate_steps(raw)
    assert len(out) == 5
    assert out[1]["action"] == "tap"
    assert out[1]["params"]["retries"] == 2


def test_rejects_unknown_action():
    with pytest.raises(WorkflowSpecError) as err:
        validate_steps([{"action": "rm_rf", "params": {}}])
    assert "unknown action" in str(err.value)


def test_rejects_missing_required_param():
    with pytest.raises(WorkflowSpecError) as err:
        validate_steps([{"action": "tap", "params": {"x": 1}}])
    assert "missing required parameter 'y'" in str(err.value)


def test_rejects_unexpected_param():
    with pytest.raises(WorkflowSpecError):
        validate_steps([{"action": "wait", "params": {"seconds": 1, "shell": "reboot"}}])


def test_rejects_wrong_type_and_bool_as_number():
    with pytest.raises(WorkflowSpecError):
        validate_steps([{"action": "wait", "params": {"seconds": "5"}}])
    with pytest.raises(WorkflowSpecError):
        validate_steps([{"action": "tap", "params": {"x": True, "y": 10}}])


def test_retries_bounds_and_appium_locator_strategy():
    with pytest.raises(WorkflowSpecError):
        validate_steps([{"action": "wait", "params": {"seconds": 1, "retries": 6}}])
    with pytest.raises(WorkflowSpecError):
        validate_steps([{"action": "appium_click", "params": {"using": "css selector", "value": "#x"}}])


def test_empty_steps_rejected():
    with pytest.raises(WorkflowSpecError):
        validate_steps([])


def test_cron_validation_and_next_time():
    assert validate_cron(" 0 3 * * * ") == "0 3 * * *"
    for bad in ("every day", "* * *", "61 * * * *", ""):
        with pytest.raises(WorkflowSpecError):
            validate_cron(bad)
    start = datetime(2026, 1, 1, 2, 30, 0)
    nxt = next_cron_time("0 3 * * *", start)
    assert nxt == datetime(2026, 1, 1, 3, 0, 0)
