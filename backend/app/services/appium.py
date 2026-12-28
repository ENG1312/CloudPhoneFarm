"""Minimal W3C WebDriver client for Appium + the UiAutomator2 driver."""
from __future__ import annotations

from typing import Any

import httpx

ELEMENT_KEYS = ("element-6066-11e4-a52e-4f735466cecf", "ELEMENT")


class AppiumError(RuntimeError):
    pass


class AppiumClient:
    def __init__(self, base_url: str, timeout: float = 30.0) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = httpx.AsyncClient(base_url=self.base_url, timeout=timeout)
        self.session_id: str | None = None

    async def start_session(self, udid: str, device_name: str, app_package: str | None = None,
                            no_reset: bool = True) -> None:
        always: dict[str, Any] = {
            "platformName": "Android",
            "appium:automationName": "UiAutomator2",
            "appium:udid": udid,
            "appium:deviceName": device_name,
            "appium:noReset": no_reset,
            "appium:newCommandTimeout": 120,
        }
        if app_package:
            always["appium:appPackage"] = app_package
        data = await self._request("POST", "/session", {"capabilities": {"alwaysMatch": always, "firstMatch": [{}]}})
        value = data.get("value") or {}
        sid = value.get("sessionId") if isinstance(value, dict) else None
        sid = sid or data.get("sessionId")
        if not sid:
            raise AppiumError("Appium did not return a session id")
        self.session_id = str(sid)

    async def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            resp = await self._client.request(method, path, json=payload)
        except httpx.HTTPError as exc:
            raise AppiumError(f"Appium server unreachable at {self.base_url}: {exc}") from exc
        try:
            data = resp.json()
        except ValueError:
            raise AppiumError(f"Appium returned HTTP {resp.status_code} with a non-JSON body")
        if resp.status_code >= 400:
            val = data.get("value") if isinstance(data, dict) else None
            msg = ""
            if isinstance(val, dict):
                msg = str(val.get("message") or val.get("error") or "")
            elif val:
                msg = str(val)
            raise AppiumError(f"Appium error ({resp.status_code}): {msg or 'request failed'}")
        return data if isinstance(data, dict) else {"value": data}

    def _sid(self) -> str:
        if not self.session_id:
            raise AppiumError("No active Appium session")
        return self.session_id

    async def find_element(self, using: str, value: str) -> str:
        data = await self._request("POST", f"/session/{self._sid()}/element", {"using": using, "value": value})
        el = data.get("value") or {}
        if isinstance(el, dict):
            for key in ELEMENT_KEYS:
                if key in el:
                    return str(el[key])
        raise AppiumError(f"Element not found ({using}={value!r})")

    async def click(self, using: str, value: str) -> None:
        el = await self.find_element(using, value)
        await self._request("POST", f"/session/{self._sid()}/element/{el}/click", {})

    async def type_text(self, using: str, value: str, text: str, clear: bool = False) -> None:
        el = await self.find_element(using, value)
        if clear:
            await self._request("POST", f"/session/{self._sid()}/element/{el}/clear", {})
        await self._request("POST", f"/session/{self._sid()}/element/{el}/value",
                            {"text": text, "value": list(text)})

    async def page_source(self) -> str:
        data = await self._request("GET", f"/session/{self._sid()}/source")
        return str(data.get("value") or "")

    async def aclose(self) -> None:
        await self._client.aclose()

    async def quit(self) -> None:
        try:
            if self.session_id:
                try:
                    await self._request("DELETE", f"/session/{self.session_id}")
                except AppiumError:
                    pass
        finally:
            self.session_id = None
            await self.aclose()
