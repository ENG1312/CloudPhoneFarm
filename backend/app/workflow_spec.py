"""Declarative specification of automation workflow steps.

Only legitimate device automation actions are supported: UI interaction,
app lifecycle, waits, screenshots and allow-listed shell queries.
"""
from __future__ import annotations

from typing import Any

from croniter import croniter

# param name -> required?  type: number | int | string | bool
ACTION_SPECS: dict[str, dict[str, str]] = {
    "tap": {"x": "number", "y": "number"},
    "swipe": {"x1": "number", "y1": "number", "x2": "number", "y2": "number", "duration_ms": "number?"},
    "text": {"text": "string"},
    "key": {"keycode": "int"},
    "wait": {"seconds": "number"},
    "start_app": {"package": "string", "activity": "string?"},
    "stop_app": {"package": "string"},
    "shell": {"command": "string"},
    "screenshot": {},
    "appium_click": {"using": "string", "value": "string"},
    "appium_type": {"using": "string", "value": "string", "text": "string", "clear": "bool?"},
    "appium_assert_text": {"text": "string", "timeout_s": "number?"},
}

ALLOWED_APPIUM_USING = {"accessibility id", "id", "xpath", "class name", "-android uiautomator"}


class WorkflowSpecError(ValueError):
    pass


def _check_type(name: str, value: Any, expected: str, where: str) -> None:
    kind = expected.rstrip("?")
    if kind == "number":
        ok = isinstance(value, (int, float)) and not isinstance(value, bool)
    elif kind == "int":
        ok = isinstance(value, int) and not isinstance(value, bool)
    elif kind == "bool":
        ok = isinstance(value, bool)
    else:
        ok = isinstance(value, str)
    if not ok:
        raise WorkflowSpecError(f"{where}: parameter '{name}' must be of type {kind}")


def validate_steps(raw: list[Any]) -> list[dict[str, Any]]:
    """Validate and normalise steps. Raises WorkflowSpecError with a clear message."""
    if not isinstance(raw, list) or not raw:
        raise WorkflowSpecError("A workflow needs at least one step")
    if len(raw) > 200:
        raise WorkflowSpecError("A workflow may contain at most 200 steps")
    normalized: list[dict[str, Any]] = []
    for i, step in enumerate(raw, start=1):
        where = f"step {i}"
        if not isinstance(step, dict):
            raise WorkflowSpecError(f"{where}: must be an object with 'action' and 'params'")
        action = step.get("action")
        params = step.get("params") or {}
        if action not in ACTION_SPECS:
            allowed = ", ".join(sorted(ACTION_SPECS))
            raise WorkflowSpecError(f"{where}: unknown action {action!r}. Allowed: {allowed}")
        if not isinstance(params, dict):
            raise WorkflowSpecError(f"{where}: 'params' must be an object")
        spec = ACTION_SPECS[action]
        for key in params:
            if key not in spec and key not in ("retries", "description"):
                raise WorkflowSpecError(f"{where}: unexpected parameter '{key}' for action '{action}'")
        for key, expected in spec.items():
            optional = expected.endswith("?")
            if key not in params or params[key] is None:
                if not optional:
                    raise WorkflowSpecError(f"{where}: missing required parameter '{key}' for action '{action}'")
                continue
            _check_type(key, params[key], expected, where)
        if "retries" in params:
            r = params["retries"]
            if not isinstance(r, int) or isinstance(r, bool) or not (0 <= r <= 5):
                raise WorkflowSpecError(f"{where}: 'retries' must be an integer between 0 and 5")
        if "using" in params and params["using"] not in ALLOWED_APPIUM_USING:
            raise WorkflowSpecError(f"{where}: unsupported locator strategy {params['using']!r}")
        if action == "key" and not (0 <= int(params["keycode"]) <= 400):
            raise WorkflowSpecError(f"{where}: keycode out of range")
        if action == "wait" and not (0 <= float(params["seconds"]) <= 3600):
            raise WorkflowSpecError(f"{where}: wait seconds must be between 0 and 3600")
        if action == "swipe":
            d = params.get("duration_ms", 300)
            if not (0 <= float(d) <= 10000):
                raise WorkflowSpecError(f"{where}: swipe duration_ms must be between 0 and 10000")
        if action in ("tap", "swipe"):
            for k in ("x", "y", "x1", "y1", "x2", "y2"):
                if k in params and (float(params[k]) < 0 or float(params[k]) > 20000):
                    raise WorkflowSpecError(f"{where}: coordinate '{k}' is out of range")
        if action in ("start_app", "stop_app") and not str(params["package"]).strip():
            raise WorkflowSpecError(f"{where}: package must not be empty")
        if action == "text" and not str(params["text"]):
            raise WorkflowSpecError(f"{where}: text must not be empty")
        normalized.append({"action": action, "params": params})
    return normalized


def validate_cron(expr: str) -> str:
    expr = expr.strip()
    if len(expr.split()) != 5 or not croniter.is_valid(expr):
        raise WorkflowSpecError("schedule_cron must be a valid 5-field cron expression (e.g. '0 3 * * *')")
    return expr


def next_cron_time(expr: str, after: Any) -> Any:
    """Next fire time strictly after the given naive UTC datetime."""
    return croniter(expr, after).get_next(type(after))
