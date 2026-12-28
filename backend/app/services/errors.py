"""Service-layer exceptions mapped to HTTP responses in the routers."""
from __future__ import annotations


class DeviceActionError(Exception):
    """A user-visible failure with an HTTP status code."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class HostUnreachable(DeviceActionError):
    def __init__(self, detail: str) -> None:
        super().__init__(502, detail)
