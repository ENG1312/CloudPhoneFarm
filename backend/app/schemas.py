"""Pydantic request/response models (API contract)."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .workflow_spec import WorkflowSpecError, validate_cron, validate_steps

Role = Literal["admin", "operator", "viewer"]
Engine = Literal["avd", "redroid", "external"]
ActionName = Literal["start", "stop", "restart", "delete"]
ControlType = Literal["tap", "swipe", "text", "key", "open_app", "close_app", "shell", "key_enter", "key_back", "key_home", "key_recents"]


# --------------------------------------------------------------------------
# Auth / users
# --------------------------------------------------------------------------
class LoginRequest(BaseModel):
    email: str
    password: str


class UserOut(BaseModel):
    id: int
    email: str
    role: str
    is_active: bool
    created_at: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class UserCreate(BaseModel):
    email: str
    password: str = Field(min_length=8, max_length=128)
    role: Role = "operator"

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if "@" not in v or len(v) < 5 or len(v) > 254:
            raise ValueError("A valid email address is required")
        return v


class UserUpdate(BaseModel):
    role: Role | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)


# --------------------------------------------------------------------------
# Hosts
# --------------------------------------------------------------------------
class HostCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    base_url: str
    token: str = Field(min_length=8, max_length=255)
    appium_url: str | None = None

    @field_validator("name", "base_url", "token")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()

    @field_validator("base_url")
    @classmethod
    def _url(cls, v: str) -> str:
        if not (v.startswith("http://") or v.startswith("https://")):
            raise ValueError("base_url must start with http:// or https://")
        return v.rstrip("/")

    @field_validator("appium_url")
    @classmethod
    def _appium(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        v = v.strip().rstrip("/")
        if not (v.startswith("http://") or v.startswith("https://")):
            raise ValueError("appium_url must start with http:// or https://")
        return v


class HostUpdate(BaseModel):
    appium_url: str | None = None

    @field_validator("appium_url")
    @classmethod
    def _appium_opt(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        v = v.strip().rstrip("/")
        if not (v.startswith("http://") or v.startswith("https://")):
            raise ValueError("appium_url must start with http:// or https://")
        return v


class ShellRequest(BaseModel):
    command: str = Field(min_length=1, max_length=500)


class HostOut(BaseModel):
    id: int
    name: str
    base_url: str
    appium_url: str | None
    status: str
    info: dict[str, Any]
    last_seen: str | None
    created_at: str
    device_count: int = 0


# --------------------------------------------------------------------------
# Devices
# --------------------------------------------------------------------------
class DeviceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    host_id: int | None = None
    engine: Engine = "avd"
    android_version: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    cpu_cores: int | None = Field(default=None, ge=1, le=64)
    memory_mb: int | None = Field(default=None, ge=256, le=65536)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name must not be empty")
        return v

    @model_validator(mode="after")
    def _check(self) -> "DeviceCreate":
        if self.engine == "external":
            serial = str(self.config.get("serial", "")).strip()
            if not serial:
                raise ValueError("For an external device, config.serial (ADB serial or host:port) is required")
        return self


class DeviceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)


class DeviceOut(BaseModel):
    id: str
    name: str
    host_id: int | None
    host_name: str | None
    engine: str
    adb_serial: str
    android_version: str
    status: str
    status_detail: str | None
    desired_state: str
    config: dict[str, Any]
    cpu_cores: int | None
    memory_mb: int | None
    resolution: str | None
    last_seen: str | None
    last_error: str | None
    last_action_at: str | None
    created_at: str
    updated_at: str


class ActionRequest(BaseModel):
    action: ActionName


class BulkActionRequest(BaseModel):
    device_ids: list[str] = Field(min_length=1, max_length=500)
    action: ActionName


class ControlRequest(BaseModel):
    type: ControlType
    params: dict[str, Any] = Field(default_factory=dict)


class ActionResult(BaseModel):
    ok: bool
    message: str = ""
    results: list[dict[str, Any]] | None = None


class MetricOut(BaseModel):
    ts: str
    cpu_percent: float | None
    mem_used_mb: float | None
    mem_total_mb: float | None
    storage_used_mb: float | None
    storage_total_mb: float | None
    battery_level: int | None
    online: bool


# --------------------------------------------------------------------------
# Groups
# --------------------------------------------------------------------------
class GroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=255)
    device_ids: list[str] = Field(default_factory=list, max_length=500)


class GroupUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=255)
    device_ids: list[str] | None = None


class GroupOut(BaseModel):
    id: int
    name: str
    description: str
    device_ids: list[str]
    device_count: int
    created_at: str


# --------------------------------------------------------------------------
# Workflows & runs
# --------------------------------------------------------------------------
class WorkflowStep(BaseModel):
    action: str
    params: dict[str, Any] = Field(default_factory=dict)


class WorkflowCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    steps: list[WorkflowStep] = Field(min_length=1, max_length=200)
    schedule_cron: str | None = None
    enabled: bool = True
    target_group_id: int | None = None

    @model_validator(mode="after")
    def _validate(self) -> "WorkflowCreate":
        try:
            validate_steps([s.model_dump() for s in self.steps])
            if self.schedule_cron:
                self.schedule_cron = validate_cron(self.schedule_cron)
        except WorkflowSpecError as exc:
            raise ValueError(str(exc)) from exc
        return self


class WorkflowUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    steps: list[WorkflowStep] | None = Field(default=None, min_length=1, max_length=200)
    schedule_cron: str | None = None
    clear_schedule: bool = False
    enabled: bool | None = None
    target_group_id: int | None = None

    @model_validator(mode="after")
    def _validate(self) -> "WorkflowUpdate":
        try:
            if self.steps is not None:
                validate_steps([s.model_dump() for s in self.steps])
            if self.schedule_cron:
                self.schedule_cron = validate_cron(self.schedule_cron)
        except WorkflowSpecError as exc:
            raise ValueError(str(exc)) from exc
        return self


class WorkflowOut(BaseModel):
    id: int
    name: str
    description: str
    steps: list[WorkflowStep]
    schedule_cron: str | None
    enabled: bool
    target_group_id: int | None
    next_run_at: str | None
    created_by: int | None
    created_at: str
    updated_at: str


class WorkflowRunRequest(BaseModel):
    device_ids: list[str] | None = None
    group_id: int | None = None


class RunOut(BaseModel):
    id: str
    workflow_id: int | None
    workflow_name: str
    device_id: str | None
    device_name: str
    status: str
    trigger: str
    started_at: str | None
    finished_at: str | None
    error: str | None
    created_at: str


class RunDetailOut(RunOut):
    log: str


# --------------------------------------------------------------------------
# Audit / dashboard
# --------------------------------------------------------------------------
class AuditOut(BaseModel):
    id: int
    ts: str
    user_email: str
    action: str
    target_type: str
    target_id: str
    detail: dict[str, Any]
    ip: str


class DashboardSummary(BaseModel):
    total_devices: int
    running: int
    stopped: int
    starting: int
    offline: int
    error: int
    total_hosts: int
    hosts_online: int
    running_tasks: int
    failed_tasks_today: int
    passed_tasks_today: int
    avg_cpu_percent: float | None
    avg_mem_percent: float | None
    total_storage_used_mb: float | None
