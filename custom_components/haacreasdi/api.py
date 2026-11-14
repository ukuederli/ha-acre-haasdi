"""Acre SPC42 API Client."""

from __future__ import annotations

import asyncio
import re
from http import HTTPStatus
from typing import Any

import aiohttp
from bs4 import BeautifulSoup

from .const import DEFAULT_MODE_LABELS, MODE_KEYS, UNSET_KEY

# How many times (1 s apart) to check that Unset took effect before switching mode.
UNSET_WAIT_ATTEMPTS = 5
# Zone table rows have at least: zone, area, type, status.
ZONE_TABLE_MIN_COLUMNS = 4
# Log entries start with a date like "14/11/2026 ..."; shorter cells are not entries.
LOG_ENTRY_MIN_LENGTH = 10


def _is_login_page(body: str) -> bool:
    """
    Return True if the panel answered with its login page (session expired).

    Every logged-in page links to "login.htm?...&action=logoff", so the
    mere presence of "login.htm" does not mean the session has expired.
    """
    return "action=login" in body or 'type="password"' in body


class AcreApiClientError(Exception):
    """Exception to indicate a general API error."""


class AcreApiClientCommunicationError(AcreApiClientError):
    """Exception to indicate a communication error."""


class AcreApiClientAuthenticationError(AcreApiClientError):
    """Exception to indicate an authentication error."""


class AcreApiClient:
    """Acre SPC42 API Client using web scraping."""

    def __init__(
        self,
        host: str,
        username: str,
        password: str,
        session: aiohttp.ClientSession,
    ) -> None:
        """Initialize the Acre API Client."""
        self._host = host.rstrip("/")
        self._username = username
        self._password = password
        self._session = session
        self._session_id: str | None = None
        self._mode_labels: dict[str, str] = {}
        self._command_lock = asyncio.Lock()

    async def async_login(self) -> None:
        """Login to the Acre panel and store session ID."""
        url = f"http://{self._host}/login.htm"
        params = {"action": "login", "language": "253"}
        data = {
            "userid": self._username,
            "password": self._password,
        }
        try:
            async with self._session.post(
                url,
                params=params,
                data=data,
                allow_redirects=True,
            ) as response:
                if response.status != HTTPStatus.OK:
                    msg = f"Login failed with status {response.status}"
                    raise AcreApiClientAuthenticationError(msg)
                final_url = str(response.url)
                match = re.search(r"session=(0x[0-9A-Fa-f]+)", final_url)
                if not match:
                    body = await response.text()
                    match = re.search(r"session=(0x[0-9A-Fa-f]+)", body)
                if not match:
                    msg = "Could not extract session ID - check credentials"
                    raise AcreApiClientAuthenticationError(msg)
                self._session_id = match.group(1)
        except aiohttp.ClientError as exception:
            msg = f"Error connecting to Acre panel: {exception}"
            raise AcreApiClientCommunicationError(msg) from exception

    async def async_get_zones(self, *, retry: bool = True) -> list[dict[str, Any]]:
        """Get zone status from the Acre panel."""
        url = f"http://{self._host}/secure.htm"
        params = {
            "session": self._session_id,
            "page": "status_zones",
        }
        try:
            async with self._session.get(url, params=params) as response:
                if response.status != HTTPStatus.OK:
                    msg = f"Failed to get zones: status {response.status}"
                    raise AcreApiClientCommunicationError(msg)
                body = await response.text()
                if _is_login_page(body) and retry:
                    self._session_id = None
                    await self.async_login()
                    return await self.async_get_zones(retry=False)
                return self._parse_zones(body)
        except aiohttp.ClientError as exception:
            msg = f"Error fetching zones: {exception}"
            raise AcreApiClientCommunicationError(msg) from exception

    def _parse_zones(self, html: str) -> list[dict[str, Any]]:
        """Parse zone table from HTML response."""
        soup = BeautifulSoup(html, "html.parser")
        zones = []
        rows = soup.find_all("tr")
        for row in rows:
            cells = row.find_all("td")
            if len(cells) >= ZONE_TABLE_MIN_COLUMNS:
                zone_name = cells[0].get_text(strip=True)
                area = cells[1].get_text(strip=True)
                zone_type = cells[2].get_text(strip=True)
                status = cells[3].get_text(strip=True)
                if not zone_name or zone_name in ("Zone", ""):
                    continue
                if not zone_name[0].isdigit():
                    continue
                zones.append(
                    {
                        "id": zone_name.split(" ")[0],
                        "name": zone_name,
                        "area": area,
                        "zone_type": zone_type,
                        "status": status,
                        "is_triggered": status.lower() == "actuated",
                    }
                )
        return zones

    async def async_get_alarm_status(self, *, retry: bool = True) -> dict[str, Any]:
        """Get alarm arm/disarm status from the Acre panel."""
        url = f"http://{self._host}/secure.htm"
        params = {
            "session": self._session_id,
            "page": "system_summary",
        }
        try:
            async with self._session.get(url, params=params) as response:
                if response.status != HTTPStatus.OK:
                    msg = f"Failed to get alarm status: status {response.status}"
                    raise AcreApiClientCommunicationError(msg)
                body = await response.text()
                if _is_login_page(body) and retry:
                    self._session_id = None
                    await self.async_login()
                    return await self.async_get_alarm_status(retry=False)
                return self._parse_alarm_status(body)
        except aiohttp.ClientError as exception:
            msg = f"Error fetching alarm status: {exception}"
            raise AcreApiClientCommunicationError(msg) from exception

    def _parse_alarm_status(self, html: str) -> dict[str, Any]:
        """Parse alarm status from system_summary HTML."""
        soup = BeautifulSoup(html, "html.parser")

        # Text next to "All Areas": "Unset" when unset, otherwise the label
        # of the active mode (e.g. "ohne IR").
        status_text = ""
        rows = soup.find_all("tr")
        for row in rows:
            cells = row.find_all("td")
            for i, cell in enumerate(cells):
                if "All Areas" in cell.get_text():
                    for next_cell in cells[i + 1 :]:
                        text = next_cell.get_text(strip=True)
                        if text:
                            status_text = text
                            break
                    break

        # Labels of the form's submit buttons, keyed by their name attribute,
        # e.g. {"partset_a_area1": "ohne IR"}. Labels are configurable on the panel.
        inputs = soup.find_all("input", {"type": "submit"})
        buttons = {
            inp["name"]: inp.get("value", "").strip()
            for inp in inputs
            if inp.get("name") and inp.get("value", "").strip()
        }

        # The mode buttons are only on the page while unset, so remember
        # their labels to recognise the active mode once the system is set.
        mode_buttons = {k: v for k, v in buttons.items() if k in MODE_KEYS}
        self._mode_labels.update(mode_buttons)

        if UNSET_KEY in buttons:
            is_armed = True
        elif mode_buttons:
            is_armed = False
        else:
            is_armed = status_text.lower() not in ("", "unset")

        active_mode = "unset"
        if is_armed:
            active_mode = "unknown"
            labels = {**DEFAULT_MODE_LABELS, **self._mode_labels}
            for key, label in labels.items():
                if label.casefold() == status_text.casefold():
                    active_mode = key
                    break

        return {
            "status": status_text.lower() or "unknown",
            "label": status_text,
            "active_mode": active_mode,
            "is_armed": is_armed,
            "buttons": {**self._mode_labels, **buttons},
        }

    async def async_get_system_log(self, *, retry: bool = True) -> list[str]:
        """Get filtered system log from the Acre panel."""
        url = f"http://{self._host}/secure.htm"
        params = {
            "session": self._session_id,
            "page": "log",
        }
        try:
            async with self._session.get(url, params=params) as response:
                if response.status != HTTPStatus.OK:
                    msg = f"Failed to get log: status {response.status}"
                    raise AcreApiClientCommunicationError(msg)
                body = await response.text()
                if _is_login_page(body) and retry:
                    self._session_id = None
                    await self.async_login()
                    return await self.async_get_system_log(retry=False)
                return self._parse_system_log(body)
        except aiohttp.ClientError as exception:
            msg = f"Error fetching log: {exception}"
            raise AcreApiClientCommunicationError(msg) from exception

    def _parse_system_log(self, html: str) -> list[str]:
        """Parse and filter system log - exclude webapi login entries."""
        soup = BeautifulSoup(html, "html.parser")
        entries = []
        rows = soup.find_all("td")
        for row in rows:
            text = row.get_text(strip=True)
            if not text:
                continue
            if "WWW LOGIN OK, User 80 webapi" in text:
                continue
            if "WWW END, User 80 webapi" in text:
                continue
            if len(text) > LOG_ENTRY_MIN_LENGTH and text[2] == "/":
                entries.append(text)
        return entries

    async def async_set_mode(self, mode_key: str) -> None:
        """
        Set the alarm to the given mode (one of MODE_KEYS).

        The panel only offers the mode buttons while unset, so switching
        from one active mode to another first presses Unset.
        """
        async with self._command_lock:
            if not self._session_id:
                await self.async_login()
            status = await self.async_get_alarm_status()
            if status["is_armed"]:
                if status["active_mode"] == mode_key:
                    return
                status = await self._async_unset(status)
            label = status["buttons"].get(mode_key)
            if mode_key not in status["buttons"] or not label:
                msg = f"Mode button '{mode_key}' not available on the panel page"
                raise AcreApiClientError(msg)
            await self.async_press_button(mode_key, label)

    async def async_unset(self) -> None:
        """Unset (disarm) all areas."""
        async with self._command_lock:
            if not self._session_id:
                await self.async_login()
            status = await self.async_get_alarm_status()
            if status["is_armed"]:
                await self._async_unset(status)

    async def _async_unset(self, status: dict[str, Any]) -> dict[str, Any]:
        """Press Unset and wait until the panel reports unset."""
        label = status["buttons"].get(UNSET_KEY, "Unset")
        await self.async_press_button(UNSET_KEY, label)
        for _ in range(UNSET_WAIT_ATTEMPTS):
            status = await self.async_get_alarm_status()
            if not status["is_armed"]:
                return status
            await asyncio.sleep(1)
        msg = "Panel did not report 'Unset' after pressing Unset"
        raise AcreApiClientError(msg)

    async def async_press_button(
        self, button_name: str, button_value: str, *, retry: bool = True
    ) -> None:
        """
        Press a submit button on the system_summary (SPC Home) form.

        Mimics a browser submitting the form: only the clicked submit
        button's name/value pair is sent.
        """
        if not self._session_id:
            await self.async_login()
        url = f"http://{self._host}/secure.htm"
        params = {
            "session": self._session_id,
            "page": "system_summary",
            "action": "update",
        }
        try:
            async with self._session.post(
                url,
                params=params,
                data={button_name: button_value},
                allow_redirects=True,
            ) as response:
                if response.status != HTTPStatus.OK:
                    msg = f"Failed to press '{button_name}': status {response.status}"
                    raise AcreApiClientCommunicationError(msg)
                body = await response.text()
                if _is_login_page(body) and retry:
                    self._session_id = None
                    await self.async_login()
                    await self.async_press_button(
                        button_name, button_value, retry=False
                    )
        except aiohttp.ClientError as exception:
            msg = f"Error pressing '{button_name}': {exception}"
            raise AcreApiClientCommunicationError(msg) from exception

    async def async_get_data(self) -> dict[str, Any]:
        """Get all data from the Acre panel."""
        if not self._session_id:
            await self.async_login()
        zones = await self.async_get_zones()
        alarm_status = await self.async_get_alarm_status()
        system_log = await self.async_get_system_log()
        return {
            "zones": zones,
            "alarm_status": alarm_status,
            "system_log": system_log,
        }
