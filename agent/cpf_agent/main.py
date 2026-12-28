"""CloudPhoneFarm host agent.

Runs on every machine that hosts Android instances.  The control plane calls
this service over HTTP (X-Agent-Token) to provision, start, stop and observe
real AVD / Redroid instances through ADB.  The agent never fabricates device
state: every response comes from adb, the emulator or docker.
"""
from __future__ import annotations

import logging
import os
import secrets
import socket
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from cpf_runtime import (AdbClient, AdbError, AvdDriver, ControlError, DEFAULT_AVD_IMAGE, RedroidDriver,
                         collect_metrics, execute_control)
from cpf_runtime.control import validate_shell_command
from cpf_runtime.metrics import parse_wm_size

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("cpf.agent")

AGENT_TOKEN = os.environ.get("AGENT_TOKEN", "").strip()
if not AGENT_TOKEN:
    raise RuntimeError("AGENT_TOKEN must be set for the host agent (same value the control plane stores for this host)")
APPIUM_URL = (os.environ.get("AGENT_APPIUM_URL") or "").strip() or None
ADB_PATH = os.environ.get("ADB_PATH", "adb")
EMULATOR_PATH = os.environ.get("EMULATOR_PATH", "emulator")
AVDMANAGER_PATH = os.environ.get("AVDMANAGER_PATH", "avdmanager")
DOCKER_PATH = os.environ.get("DOCKER_PATH", "docker")
LOG_DIR = os.environ.get("AGENT_LOG_DIR", "/tmp/cpf-logs")
SHELL_ALLOWLIST = [p.strip() for p in os.environ.get(
    "ADB_SHELL_ALLOWLIST",
    "getprop,dumpsys,pm list,pm path,settings get,wm,am start,am force-stop,input,ls").split(",") if p.strip()]

adb = AdbClient(ADB_PATH)
avd = AvdDriver(EMULATOR_PATH, AVDMANAGER_PATH, adb, LOG_DIR)
redroid = RedroidDriver(DOCKER_PATH, adb)

app = FastAPI(title="CloudPhoneFarm Host Agent", version="0.1.0", docs_url=None, redoc_url=None, openapi_url=None)


def require_token(x_agent_token: str | None = Header(default=None)) -> None:
    if not x_agent_token or not secrets.compare_digest(x_agent_token, AGENT_TOKEN):
        raise HTTPException(status_code=401, detail="Invalid agent token")


class ProvisionRequest(BaseModel):
    name: str
    engine: str
    port: int = 0
    config: dict[str, Any] = Field(default_factory=dict)
    device_id: str


class StartRequest(BaseModel):
    engine: str
    port: int | None = None
    config: dict[str, Any] = Field(default_factory=dict)


class StopRequest(BaseModel):
    engine: str
    config: dict[str, Any] = Field(default_factory=dict)


class ControlBody(BaseModel):
    type: str
    params: dict[str, Any] = Field(default_factory=dict)


class ShellBody(BaseModel):
    command: str


@app.get("/api/v1/health")
def health(_: None = Depends(require_token)) -> dict[str, Any]:
    return {
        "ok": True, "hostname": socket.gethostname(), "cpu_count": os.cpu_count() or 0,
        "adb_available": adb.is_available(), "emulator_available": avd.is_available(),
        "docker_available": redroid.is_available(), "appium_url": APPIUM_URL, "version": "0.1.0",
    }


@app.get("/api/v1/devices")
def list_devices(_: None = Depends(require_token)) -> dict[str, Any]:
    try:
        return {"devices": [d.to_dict() for d in adb.list_devices()]}
    except AdbError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


def _state(serial: str) -> dict[str, Any]:
    try:
        found = {d.serial: d for d in adb.list_devices()}
    except AdbError:
        found = {}
    state = found[serial].state if serial in found else None
    out: dict[str, Any] = {"state": state, "boot_completed": False, "android_version": None, "resolution": None}
    if state == "device":
        try:
            out["boot_completed"] = adb.shell(serial, "getprop sys.boot_completed", timeout=8).strip() == "1"
        except AdbError:
            pass
        try:
            out["android_version"] = adb.shell(serial, "getprop ro.build.version.release", timeout=8).strip() or None
        except AdbError:
            pass
        try:
            out["resolution"] = parse_wm_size(adb.shell(serial, "wm size", timeout=8))
        except AdbError:
            pass
    return out


@app.get("/api/v1/devices/{serial}/state")
def device_state(serial: str, _: None = Depends(require_token)) -> dict[str, Any]:
    return _state(serial)


@app.post("/api/v1/provision")
def provision(p: ProvisionRequest, _: None = Depends(require_token)) -> dict[str, Any]:
    cfg = dict(p.config)
    if p.engine == "avd":
        avd_name = str(cfg.get("avd_name") or f"cpf_{p.device_id[:8]}")
        image = str(cfg.get("system_image") or DEFAULT_AVD_IMAGE)
        try:
            avd.create_avd(avd_name, image, str(cfg.get("device_profile") or "pixel_6"))
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=f"AVD provisioning failed: {exc}")
        cfg.update({"avd_name": avd_name, "system_image": image, "port": p.port})
        return {"serial": f"emulator-{p.port}", "config": cfg}
    if p.engine == "redroid":
        if not redroid.is_available():
            raise HTTPException(status_code=409, detail="Docker is not available on this host; Redroid cannot be provisioned")
        container = str(cfg.get("container_name") or f"dev-{p.device_id[:8]}")
        cfg.update({"container_name": container, "port": p.port,
                    "image": str(cfg.get("image") or "redroid/redroid:11.0.0-latest")})
        return {"serial": f"127.0.0.1:{p.port}", "config": cfg}
    if p.engine == "external":
        serial = str(cfg.get("serial", "")).strip()
        if ":" in serial:
            try:
                adb.connect(serial)
            except AdbError as exc:
                raise HTTPException(status_code=502, detail=f"adb connect {serial} failed: {exc}")
        if adb.state_of(serial) is None:
            raise HTTPException(status_code=409, detail=f"ADB cannot see a device with serial '{serial}' on this host")
        cfg["serial"] = serial
        return {"serial": serial, "config": cfg}
    raise HTTPException(status_code=400, detail=f"Unsupported engine: {p.engine}")


@app.post("/api/v1/devices/{serial}/start")
def start_device(serial: str, p: StartRequest, _: None = Depends(require_token)) -> dict[str, Any]:
    cfg = dict(p.config)
    port = p.port if p.port is not None else cfg.get("port")
    if p.engine == "avd":
        try:
            pid = avd.start_avd(str(cfg.get("avd_name", "")), int(port), True,
                                str(cfg.get("gpu", "swiftshader_indirect")), None, None)
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=f"Emulator start failed: {exc}")
        return {"detail": f"emulator process started (pid {pid})"}
    if p.engine == "redroid":
        try:
            redroid.start(str(cfg.get("container_name", "")), int(port),
                          str(cfg.get("image") or "redroid/redroid:11.0.0-latest"),
                          int(cfg.get("width", 720)), int(cfg.get("height", 1280)), int(cfg.get("dpi", 320)))
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=f"Redroid start failed: {exc}")
        return {"detail": "redroid container started"}
    if p.engine == "external":
        if ":" in serial and adb.state_of(serial) != "device":
            try:
                adb.connect(serial)
            except AdbError as exc:
                raise HTTPException(status_code=502, detail=f"adb connect failed: {exc}")
        state = adb.state_of(serial)
        if state != "device":
            raise HTTPException(status_code=409, detail=f"External device {serial} is not available (ADB state: {state})")
        return {"detail": "external device reachable"}
    raise HTTPException(status_code=400, detail=f"Unsupported engine: {p.engine}")


@app.post("/api/v1/devices/{serial}/stop")
def stop_device(serial: str, p: StopRequest, _: None = Depends(require_token)) -> dict[str, Any]:
    cfg = dict(p.config)
    if p.engine == "avd":
        try:
            avd.stop_avd(serial)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Emulator stop failed: {exc}")
        return {"detail": "emulator stop requested"}
    if p.engine == "redroid":
        try:
            redroid.stop(str(cfg.get("container_name", "")))
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=f"Redroid stop failed: {exc}")
        return {"detail": "redroid container stop requested"}
    if p.engine == "external":
        raise HTTPException(status_code=409, detail="External devices are not started or stopped by CloudPhoneFarm")
    raise HTTPException(status_code=400, detail=f"Unsupported engine: {p.engine}")


@app.post("/api/v1/devices/{serial}/remove")
def remove_device(serial: str, p: StopRequest, _: None = Depends(require_token)) -> dict[str, Any]:
    cfg = dict(p.config)
    if p.engine == "avd":
        try:
            avd.stop_avd(serial)
        except Exception:
            pass
        try:
            avd.delete_avd(str(cfg.get("avd_name", "")))
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=f"AVD deletion failed: {exc}")
        return {"detail": "AVD deleted"}
    if p.engine == "redroid":
        try:
            redroid.remove(str(cfg.get("container_name", "")))
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=f"Redroid removal failed: {exc}")
        return {"detail": "redroid container removed"}
    if p.engine == "external":
        return {"detail": "external device unlinked (device itself is untouched)"}
    raise HTTPException(status_code=400, detail=f"Unsupported engine: {p.engine}")


@app.post("/api/v1/devices/{serial}/connect")
def connect_device(serial: str, _: None = Depends(require_token)) -> dict[str, Any]:
    try:
        adb.connect(serial)
    except AdbError as exc:
        raise HTTPException(status_code=502, detail=f"adb connect failed: {exc}")
    return {"state": _state(serial).get("state")}


@app.get("/api/v1/devices/{serial}/metrics")
def metrics(serial: str, _: None = Depends(require_token)) -> dict[str, Any]:
    return collect_metrics(adb, serial)


@app.get("/api/v1/devices/{serial}/screenshot")
def screenshot(serial: str, _: None = Depends(require_token)) -> Response:
    try:
        png = adb.screencap(serial)
    except AdbError as exc:
        raise HTTPException(status_code=409, detail=f"Could not capture screenshot: {exc}")
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.post("/api/v1/devices/{serial}/control")
def control(serial: str, body: ControlBody, _: None = Depends(require_token)) -> dict[str, Any]:
    try:
        return execute_control(adb, serial, body.type, body.params, SHELL_ALLOWLIST)
    except ControlError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except AdbError as exc:
        raise HTTPException(status_code=502, detail=f"ADB command failed: {exc}")


@app.post("/api/v1/devices/{serial}/shell")
def shell(serial: str, body: ShellBody, _: None = Depends(require_token)) -> dict[str, Any]:
    try:
        cmd = validate_shell_command(body.command, SHELL_ALLOWLIST)
    except ControlError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    try:
        return {"output": adb.shell(serial, cmd, timeout=25)}
    except AdbError as exc:
        raise HTTPException(status_code=502, detail=f"ADB command failed: {exc}")
