"""Host adapters: one uniform runtime interface over the local machine or a remote agent."""
from __future__ import annotations

import asyncio
import os
import socket
from typing import Any
from urllib.parse import quote

import httpx
from sqlalchemy.orm import Session

from cpf_runtime import AdbClient, AdbError, AvdDriver, DEFAULT_AVD_IMAGE, RedroidDriver, collect_metrics
from cpf_runtime.control import ControlError, execute_control
from cpf_runtime.metrics import parse_wm_size

from ..config import Settings
from ..models import Device, Host
from .errors import DeviceActionError, HostUnreachable


class LocalAdapter:
    """Runs Android instances on the same machine as the control plane."""

    is_local = True

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.adb = AdbClient(settings.adb_path)
        self.avd = AvdDriver(settings.emulator_path, settings.avdmanager_path, self.adb, settings.log_dir)
        self.redroid = RedroidDriver(settings.docker_path, self.adb)
        self.appium_url: str | None = settings.appium_url
        self.host_name = "local"

    async def aclose(self) -> None:
        return None

    async def _t(self, fn, *args, **kwargs):
        return await asyncio.to_thread(fn, *args, **kwargs)

    async def health(self) -> dict[str, Any]:
        return await self._t(self._health_sync)

    def _health_sync(self) -> dict[str, Any]:
        return {
            "hostname": socket.gethostname(),
            "adb_available": self.adb.is_available(),
            "emulator_available": self.avd.is_available(),
            "docker_available": self.redroid.is_available(),
            "cpu_count": os.cpu_count() or 0,
            "appium_url": self.appium_url,
        }

    async def list_devices(self) -> list[dict[str, Any]]:
        devices = await self._t(self.adb.list_devices)
        return [d.to_dict() for d in devices]

    async def get_state(self, serial: str) -> dict[str, Any]:
        return await self._t(self._get_state_sync, serial)

    def _get_state_sync(self, serial: str) -> dict[str, Any]:
        devs = {d.serial: d for d in self.adb.list_devices()}
        state = devs[serial].state if serial in devs else None
        out: dict[str, Any] = {"state": state, "boot_completed": False,
                               "android_version": None, "resolution": None}
        if state == "device":
            try:
                out["boot_completed"] = self.adb.shell(serial, "getprop sys.boot_completed", timeout=8).strip() == "1"
            except AdbError:
                pass
            try:
                out["android_version"] = self.adb.shell(serial, "getprop ro.build.version.release", timeout=8).strip() or None
            except AdbError:
                pass
            try:
                out["resolution"] = parse_wm_size(self.adb.shell(serial, "wm size", timeout=8))
            except AdbError:
                pass
        return out

    async def provision(self, *, name: str, engine: str, port: int,
                        config: dict[str, Any], device_id: str) -> dict[str, Any]:
        cfg = dict(config)
        if engine == "avd":
            avd_name = str(cfg.get("avd_name") or f"cpf_{device_id[:8]}")
            image = str(cfg.get("system_image") or DEFAULT_AVD_IMAGE)
            try:
                await self._t(self.avd.create_avd, avd_name, image, cfg.get("device_profile") or "pixel_6")
            except RuntimeError as exc:
                raise DeviceActionError(502, f"AVD provisioning failed: {exc}")
            cfg.update({"avd_name": avd_name, "system_image": image, "port": port})
            return {"serial": f"emulator-{port}", "config": cfg}
        if engine == "redroid":
            if not await self._t(self.redroid.is_available):
                raise DeviceActionError(409, "Docker is not available on this host; Redroid cannot be provisioned")
            container = str(cfg.get("container_name") or f"dev-{device_id[:8]}")
            cfg.update({"container_name": container, "port": port,
                        "image": str(cfg.get("image") or "redroid/redroid:11.0.0-latest")})
            return {"serial": f"127.0.0.1:{port}", "config": cfg}
        if engine == "external":
            serial = str(cfg.get("serial", "")).strip()
            if ":" in serial:
                try:
                    await self._t(self.adb.connect, serial)
                except AdbError as exc:
                    raise DeviceActionError(502, f"adb connect {serial} failed: {exc}")
            state = await self._t(self.adb.state_of, serial)
            if state is None:
                raise DeviceActionError(409, f"ADB cannot see a device with serial '{serial}' on this host")
            cfg["serial"] = serial
            return {"serial": serial, "config": cfg}
        raise DeviceActionError(400, f"Unsupported engine: {engine}")

    async def start(self, serial: str, engine: str, config: dict[str, Any]) -> dict[str, Any]:
        cfg = config
        port = cfg.get("port")
        if engine == "avd":
            try:
                pid = await self._t(self.avd.start_avd, str(cfg.get("avd_name", "")), int(port), True,
                                    str(cfg.get("gpu", "swiftshader_indirect")), None, None)
            except Exception as exc:
                raise DeviceActionError(502, f"Emulator start failed: {exc}")
            return {"detail": f"emulator process started (pid {pid})"}
        if engine == "redroid":
            try:
                await self._t(self.redroid.start, str(cfg.get("container_name", "")), int(port),
                              str(cfg.get("image") or "redroid/redroid:11.0.0-latest"),
                              int(cfg.get("width", 720)), int(cfg.get("height", 1280)), int(cfg.get("dpi", 320)))
            except Exception as exc:
                raise DeviceActionError(502, f"Redroid start failed: {exc}")
            return {"detail": "redroid container started"}
        if engine == "external":
            state = await self._t(self.adb.state_of, serial)
            if state != "device" and ":" in serial:
                try:
                    await self._t(self.adb.connect, serial)
                except AdbError as exc:
                    raise DeviceActionError(502, f"adb connect failed: {exc}")
                state = await self._t(self.adb.state_of, serial)
            if state != "device":
                raise DeviceActionError(409, f"External device {serial} is not available (ADB state: {state})")
            return {"detail": "external device reachable"}
        raise DeviceActionError(400, f"Unsupported engine: {engine}")

    async def stop(self, serial: str, engine: str, config: dict[str, Any]) -> dict[str, Any]:
        cfg = config
        if engine == "avd":
            try:
                await self._t(self.avd.stop_avd, serial)
            except Exception as exc:
                raise DeviceActionError(502, f"Emulator stop failed: {exc}")
            return {"detail": "emulator stop requested"}
        if engine == "redroid":
            try:
                await self._t(self.redroid.stop, str(cfg.get("container_name", "")))
            except Exception as exc:
                raise DeviceActionError(502, f"Redroid stop failed: {exc}")
            return {"detail": "redroid container stop requested"}
        if engine == "external":
            raise DeviceActionError(409, "External devices are not started or stopped by CloudPhoneFarm; only ADB-connected devices can be controlled")
        raise DeviceActionError(400, f"Unsupported engine: {engine}")

    async def remove(self, serial: str, engine: str, config: dict[str, Any]) -> dict[str, Any]:
        cfg = config
        if engine == "avd":
            try:
                await self._t(self.avd.stop_avd, serial)
            except Exception:
                pass
            try:
                await self._t(self.avd.delete_avd, str(cfg.get("avd_name", "")))
            except Exception as exc:
                raise DeviceActionError(502, f"AVD deletion failed: {exc}")
            return {"detail": "AVD deleted"}
        if engine == "redroid":
            try:
                await self._t(self.redroid.remove, str(cfg.get("container_name", "")))
            except Exception as exc:
                raise DeviceActionError(502, f"Redroid removal failed: {exc}")
            return {"detail": "redroid container removed"}
        if engine == "external":
            return {"detail": "external device unlinked (device itself is untouched)"}
        raise DeviceActionError(400, f"Unsupported engine: {engine}")

    async def connect(self, serial: str) -> dict[str, Any]:
        try:
            await self._t(self.adb.connect, serial)
        except AdbError as exc:
            raise DeviceActionError(502, f"adb connect failed: {exc}")
        st = await self.get_state(serial)
        return {"state": st.get("state")}

    async def metrics(self, serial: str) -> dict[str, Any]:
        return await self._t(collect_metrics, self.adb, serial)

    async def screenshot(self, serial: str) -> bytes:
        try:
            return await self._t(self.adb.screencap, serial)
        except AdbError as exc:
            raise DeviceActionError(409, f"Could not capture screenshot: {exc}")

    async def control(self, serial: str, ctype: str, params: dict[str, Any]) -> dict[str, Any]:
        try:
            return await self._t(execute_control, self.adb, serial, ctype, params, self.settings.shell_allowlist)
        except ControlError as exc:
            raise DeviceActionError(400, str(exc))
        except AdbError as exc:
            raise DeviceActionError(502, f"ADB command failed: {exc}")

    async def shell(self, serial: str, command: str) -> str:
        try:
            return await self._t(self.adb.shell, serial, command, 25)
        except AdbError as exc:
            raise DeviceActionError(502, f"ADB command failed: {exc}")


class HttpHostAdapter:
    """Talks to a CloudPhoneFarm host agent over HTTP."""

    is_local = False

    def __init__(self, base_url: str, token: str, timeout: float = 30.0,
                 appium_url: str | None = None, host_name: str = "") -> None:
        self.base_url = base_url.rstrip("/")
        self.host_name = host_name or base_url
        self.appium_url = appium_url
        self._client = httpx.AsyncClient(base_url=self.base_url, timeout=timeout,
                                         headers={"X-Agent-Token": token})

    async def aclose(self) -> None:
        await self._client.aclose()

    @staticmethod
    def _quote(serial: str) -> str:
        return quote(serial, safe="")

    async def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> httpx.Response:
        try:
            return await self._client.request(method, path, json=payload)
        except httpx.HTTPError as exc:
            raise HostUnreachable(f"Host '{self.host_name}' is unreachable: {exc}") from exc

    async def _json(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        resp = await self._request(method, path, payload)
        detail = ""
        if resp.status_code >= 400:
            try:
                body = resp.json()
                detail = str(body.get("detail", body))
            except Exception:
                detail = resp.text[:300]
            if resp.status_code < 500:
                raise DeviceActionError(resp.status_code if resp.status_code in (400, 404, 409, 422) else 409, detail)
            raise HostUnreachable(f"Host '{self.host_name}' error ({resp.status_code}): {detail}")
        try:
            data = resp.json()
        except ValueError:
            raise HostUnreachable(f"Host '{self.host_name}' returned a non-JSON response")
        if not isinstance(data, dict):
            raise HostUnreachable(f"Host '{self.host_name}' returned an unexpected response")
        return data

    async def health(self) -> dict[str, Any]:
        data = await self._json("GET", "/api/v1/health")
        data["appium_url"] = self.appium_url or data.get("appium_url")
        return data

    async def list_devices(self) -> list[dict[str, Any]]:
        data = await self._json("GET", "/api/v1/devices")
        devices = data.get("devices", [])
        if not isinstance(devices, list):
            raise HostUnreachable(f"Host '{self.host_name}' returned an invalid device list")
        return devices

    async def get_state(self, serial: str) -> dict[str, Any]:
        return await self._json("GET", f"/api/v1/devices/{self._quote(serial)}/state")

    async def provision(self, *, name: str, engine: str, port: int,
                        config: dict[str, Any], device_id: str) -> dict[str, Any]:
        return await self._json("POST", "/api/v1/provision", {
            "name": name, "engine": engine, "port": port, "config": config, "device_id": device_id})

    async def start(self, serial: str, engine: str, config: dict[str, Any]) -> dict[str, Any]:
        return await self._json("POST", f"/api/v1/devices/{self._quote(serial)}/start", {
            "engine": engine, "port": config.get("port"), "config": config})

    async def stop(self, serial: str, engine: str, config: dict[str, Any]) -> dict[str, Any]:
        return await self._json("POST", f"/api/v1/devices/{self._quote(serial)}/stop", {
            "engine": engine, "config": config})

    async def remove(self, serial: str, engine: str, config: dict[str, Any]) -> dict[str, Any]:
        return await self._json("POST", f"/api/v1/devices/{self._quote(serial)}/remove", {
            "engine": engine, "config": config})

    async def connect(self, serial: str) -> dict[str, Any]:
        return await self._json("POST", f"/api/v1/devices/{self._quote(serial)}/connect", {})

    async def metrics(self, serial: str) -> dict[str, Any]:
        return await self._json("GET", f"/api/v1/devices/{self._quote(serial)}/metrics")

    async def screenshot(self, serial: str) -> bytes:
        resp = await self._request("GET", f"/api/v1/devices/{self._quote(serial)}/screenshot")
        if resp.status_code >= 400:
            try:
                detail = str(resp.json().get("detail", ""))
            except Exception:
                detail = resp.text[:200]
            if resp.status_code < 500:
                raise DeviceActionError(409, detail or "Could not capture screenshot")
            raise HostUnreachable(f"Host '{self.host_name}' error ({resp.status_code}): {detail}")
        if not resp.content.startswith(b"\x89PNG\r\n\x1a\n"):
            raise DeviceActionError(502, "Host returned an invalid screenshot")
        return resp.content

    async def control(self, serial: str, ctype: str, params: dict[str, Any]) -> dict[str, Any]:
        return await self._json("POST", f"/api/v1/devices/{self._quote(serial)}/control", {
            "type": ctype, "params": params})

    async def shell(self, serial: str, command: str) -> str:
        data = await self._json("POST", f"/api/v1/devices/{self._quote(serial)}/shell", {"command": command})
        return str(data.get("output", ""))


def get_adapter(db: Session, device: Device, settings: Settings):
    """Return the runtime adapter responsible for a device."""
    if device.host_id is None:
        if not settings.local_runtime_enabled:
            raise DeviceActionError(
                409,
                "Local runtime is disabled on this control plane. Register a host agent and "
                "create devices on that host.",
            )
        return LocalAdapter(settings)
    host = db.get(Host, device.host_id)
    if host is None:
        raise DeviceActionError(409, "Device is not attached to a valid host")
    return HttpHostAdapter(host.base_url, host.token, settings.agent_timeout_seconds,
                           host.appium_url, host.name)


def adapter_for_host(host: Host, settings: Settings) -> HttpHostAdapter:
    return HttpHostAdapter(host.base_url, host.token, settings.agent_timeout_seconds,
                           host.appium_url, host.name)
