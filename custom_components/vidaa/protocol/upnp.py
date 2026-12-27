"""Asynchronous UPnP/DLNA LAN control client for VIDAA Smart TV.

Provides zero-certificate local volume, mute, playback state tracking,
and fast device reachability probing via UPnP RenderingControl and AVTransport.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
from typing import Any

try:
    import defusedxml.ElementTree as ET
except ImportError:
    import xml.etree.ElementTree as ET

import aiohttp

from .upnp_controls import (
    PATH_AV_TRANSPORT,
    PATH_LAN_CONTROL,
    PATH_RENDERING_CONTROL,
    SERVICE_AV_TRANSPORT,
    SERVICE_LAN_CONTROL,
    SERVICE_RENDERING_CONTROL,
    UpnpControlsMixin,
)
from .upnp_desc import parse_upnp_description_properties

__all__ = [
    "CANDIDATE_UPNP_PORTS",
    "DEFAULT_UPNP_PORT",
    "PATH_AV_TRANSPORT",
    "PATH_LAN_CONTROL",
    "PATH_RENDERING_CONTROL",
    "SERVICE_AV_TRANSPORT",
    "SERVICE_LAN_CONTROL",
    "SERVICE_RENDERING_CONTROL",
    "SOAP_ENVELOPE",
    "HisenseUpnpClient",
    "VidaaUpnpClient",
]

_LOGGER = logging.getLogger(__name__)

DEFAULT_UPNP_PORT = 38400
CANDIDATE_UPNP_PORTS = (38400, 18400)
_MAX_UPNP_XML_BYTES = 1024 * 1024

SOAP_ENVELOPE = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
    's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
    "<s:Body>"
    '<u:{action} xmlns:u="{service}">'
    "{args}"
    "</u:{action}>"
    "</s:Body>"
    "</s:Envelope>"
)


class VidaaUpnpClient(UpnpControlsMixin):
    """Asynchronous client for VIDAA OS Smart TV UPnP / DLNA endpoints."""

    def __init__(
        self,
        host: str,
        port: int = DEFAULT_UPNP_PORT,
        session: aiohttp.ClientSession | None = None,
        timeout: float = 2.0,
    ) -> None:
        """Initializes the UPnP client."""
        self.host = host
        self.port = port
        self._session = session
        self._timeout = timeout
        self._owns_session = False
        self._active_port: int | None = None

    async def _get_session(self) -> aiohttp.ClientSession:
        """Returns the active ClientSession or creates a managed one."""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
            self._owns_session = True
        return self._session

    async def close(self) -> None:
        """Closes the underlying session if owned."""
        if self._owns_session and self._session and not self._session.closed:
            await self._session.close()
            await asyncio.sleep(0.05)

    def _candidate_ports(self) -> list[int]:
        """Return candidate UPnP ports, prioritizing active port then custom port."""
        if self._active_port is not None:
            return [self._active_port, *(p for p in CANDIDATE_UPNP_PORTS if p != self._active_port)]
        if self.port != DEFAULT_UPNP_PORT:
            return [self.port, *(p for p in CANDIDATE_UPNP_PORTS if p != self.port)]
        return list(CANDIDATE_UPNP_PORTS)

    async def _read_bounded_xml(self, resp: Any) -> bytes | None:
        """Read UPnP XML body up to _MAX_UPNP_XML_BYTES."""
        content = getattr(resp, "content", None)
        if isinstance(content, aiohttp.StreamReader):
            data = await content.read(_MAX_UPNP_XML_BYTES + 1)
        else:
            data = await resp.read()
        if not isinstance(data, (bytes, bytearray)) or len(data) > _MAX_UPNP_XML_BYTES:
            return None
        return bytes(data)

    async def async_probe(self) -> dict[str, Any] | None:
        """Probes candidate UPnP ports and returns basic device info if alive."""
        session = await self._get_session()
        ports_to_try = self._candidate_ports()
        for port in ports_to_try:
            url = f"http://{self.host}:{port}/MediaServer/rendererdevicedesc.xml"
            try:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=self._timeout)) as resp:
                    if resp.status == 200:
                        text = await self._read_bounded_xml(resp)
                        if text is None:
                            continue
                        root = ET.fromstring(text.decode("utf-8", errors="ignore"))
                        ns = {"d": "urn:schemas-upnp-org:device-1-0"}
                        fn = root.find(".//d:friendlyName", ns)
                        mn = root.find(".//d:modelName", ns)
                        friendly = fn.text if fn is not None else "VIDAA TV"
                        model = mn.text if mn is not None else "Renderer"
                        self._active_port = port
                        return {
                            "is_alive": True,
                            "port": port,
                            "friendly_name": friendly,
                            "model_name": model,
                        }
            except Exception as err:
                _LOGGER.debug("UPnP probe on %s:%s failed: %s", self.host, port, err)
        return None

    async def async_get_tv_timestamp(self, timeout: float = 2.0) -> int | None:
        """Fetches the live timestamp from the TV's UPnP HTTP Date header asynchronously."""
        import email.utils

        session = await self._get_session()
        ports_to_try = self._candidate_ports()
        for port in ports_to_try:
            url = f"http://{self.host}:{port}/MediaServer/rendererdevicedesc.xml"
            try:
                async with session.get(
                    url,
                    headers={"User-Agent": "HisenseVIDAAClient/1.0"},
                    timeout=aiohttp.ClientTimeout(total=timeout),
                ) as resp:
                    date_str = resp.headers.get("Date")
                    if date_str:
                        dt = email.utils.parsedate_to_datetime(date_str)
                        self._active_port = port
                        return int(dt.timestamp())
            except Exception as err:
                _LOGGER.debug(
                    "Could not fetch TV clock from HTTP Date header on %s:%s: %s",
                    self.host,
                    port,
                    err,
                )
        return None

    async def async_get_device_fingerprint(self, timeout: float = 2.0) -> dict[str, Any]:
        """Queries UPnP/DLNA XML descriptors asynchronously across candidate ports."""
        info: dict[str, Any] = dict.fromkeys(
            (
                "friendly_name",
                "model_name",
                "model_number",
                "manufacturer",
                "serial_number",
                "presentation_url",
                "upnp_port",
                "brand",
                "model",
                "platform",
                "vidaa_support",
                "voice",
                "transport_protocol",
                "mac_wifi",
                "mac_ethernet",
                "model_description",
            )
        )
        session = await self._get_session()
        for port in self._candidate_ports():
            url = f"http://{self.host}:{port}/MediaServer/rendererdevicedesc.xml"
            try:
                async with session.get(
                    url,
                    headers={"User-Agent": "HisenseVIDAAClient/1.0"},
                    timeout=aiohttp.ClientTimeout(total=timeout),
                ) as resp:
                    if resp.status == 200:
                        content = await self._read_bounded_xml(resp)
                        if content is None:
                            continue
                        root = ET.fromstring(content.decode("utf-8", errors="ignore"))
                        ns = {"d": "urn:schemas-upnp-org:device-1-0"}
                        device = root.find(".//d:device", ns)
                        if device is not None:
                            for tag, key in (
                                ("friendlyName", "friendly_name"),
                                ("modelName", "model_name"),
                                ("modelNumber", "model_number"),
                                ("manufacturer", "manufacturer"),
                                ("serialNumber", "serial_number"),
                                ("presentationURL", "presentation_url"),
                            ):
                                el = device.find(f"d:{tag}", ns)
                                if el is not None and el.text:
                                    info[key] = el.text.strip()

                            desc_el = device.find("d:modelDescription", ns)
                            if desc_el is not None and desc_el.text:
                                raw_desc = desc_el.text.strip()
                                info["model_description"] = raw_desc
                                props = parse_upnp_description_properties(raw_desc)
                                info["mac_wifi"] = (
                                    props.get("macWifi") or props.get("mac") or props.get("network_device")
                                )
                                if "macEthernet" in props:
                                    info["mac_ethernet"] = props["macEthernet"]
                                for k in ("brand", "model", "platform", "vidaa_support", "voice", "transport_protocol"):
                                    if k in props:
                                        info[k] = props[k]

                            info["upnp_port"] = port
                            self._active_port = port
                            return info
            except Exception as err:
                _LOGGER.debug("Could not fetch UPnP descriptor on %s:%s: %s", self.host, port, err)
        return info

    async def async_send_soap(
        self,
        control_path: str,
        service: str,
        action: str,
        args: str = "",
    ) -> tuple[int, str]:
        """Dispatches a SOAP action across candidate UPnP ports."""
        ports = self._candidate_ports()
        headers = {
            "Content-Type": 'text/xml; charset="utf-8"',
            "SOAPAction": f'"{service}#{action}"',
            "User-Agent": "HisenseVIDAAClient/1.0",
        }
        data = SOAP_ENVELOPE.format(action=action, service=service, args=args).encode("utf-8")
        session = await self._get_session()
        last_err = ""
        for port in ports:
            url = f"http://{self.host}:{port}{control_path}"
            try:
                async with session.post(
                    url, headers=headers, data=data, timeout=aiohttp.ClientTimeout(total=self._timeout)
                ) as resp:
                    if isinstance(getattr(resp, "content", None), aiohttp.StreamReader) or inspect.iscoroutinefunction(
                        getattr(resp, "read", None)
                    ):
                        raw = await self._read_bounded_xml(resp)
                        text = raw.decode("utf-8", errors="replace") if raw is not None else ""
                    else:
                        raw_text = await resp.text()
                        text = (
                            ""
                            if isinstance(raw_text, str)
                            and len(raw_text.encode("utf-8", errors="replace")) > _MAX_UPNP_XML_BYTES
                            else raw_text
                        )
                    if 200 <= resp.status < 300:
                        self._active_port = port
                    return resp.status, text
            except (TimeoutError, aiohttp.ClientError) as err:
                _LOGGER.debug("UPnP SOAP error on %s (%s): %s", url, action, err)
                last_err = str(err)
            except Exception as err:
                _LOGGER.warning("Unexpected UPnP error on %s (%s): %s", url, action, err)
                return 0, str(err)
        return 0, last_err


# Backwards-compatible alias during migration
HisenseUpnpClient = VidaaUpnpClient
