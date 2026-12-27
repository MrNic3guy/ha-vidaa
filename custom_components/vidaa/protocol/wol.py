"""Wake-on-LAN magic packet utilities for VIDAA Smart TV."""

from __future__ import annotations

import contextlib
import ipaddress
import logging
import socket

_LOGGER = logging.getLogger(__name__)
VIDAA_WOL_PORT = 33129


def send_wake_on_lan(
    mac: str | list[str] | tuple[str, ...],
    broadcast_ip: str | None = None,
    port: int = 9,
    ip: str | None = None,
    num_packets: int = 3,
) -> bool:
    """Sends standard and VIDAA (port 33129, 108-byte) Wake-on-LAN magic packets."""
    if not mac:
        return False

    mac_list = [mac] if isinstance(mac, str) else list(mac)
    success = False

    for single_mac in mac_list:
        if not single_mac or not isinstance(single_mac, str):
            continue
        cleaned_mac = single_mac.replace(":", "").replace("-", "").replace(".", "").strip()
        if len(cleaned_mac) != 12:
            continue
        try:
            mac_bytes = bytes.fromhex(cleaned_mac)
            magic_packet = b"\xff" * 6 + mac_bytes * 16
            # Decompiled VIDAA 1.08.01 (WakeupManager) and RemoteNOW 5.01.011 APKs send a
            # 108-byte packet (6*0xFF + 16*MAC + 6*0x00) on UDP 33129 rather than 102 bytes
            # on ports 9/7. Send both when using default port=9 (see Issue #92).
            vendor_packet = magic_packet + b"\x00" * 6
            port_payloads: tuple[tuple[int, bytes], ...] = (
                ((port, magic_packet), (7, magic_packet), (VIDAA_WOL_PORT, vendor_packet))
                if port == 9
                else ((port, magic_packet),)
            )

            broadcast_targets: list[str] = []
            if broadcast_ip:
                broadcast_targets.append(broadcast_ip)
            else:
                broadcast_targets.append("255.255.255.255")
                if ip:
                    with contextlib.suppress(ValueError):
                        ip_obj = ipaddress.ip_address(ip)
                        if isinstance(ip_obj, ipaddress.IPv4Address):
                            ip_str = str(ip_obj)
                            broadcast_targets.append(f"{ip_str.rsplit('.', 1)[0]}.255")
                            broadcast_targets.append(ip_str)
            broadcast_targets = list(dict.fromkeys(broadcast_targets))

            mac_sent = False
            last_error: Exception | None = None
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                for p, packet in port_payloads:
                    for target in broadcast_targets:
                        try:
                            for _ in range(num_packets):
                                sock.sendto(packet, (target, p))
                            _LOGGER.debug(
                                "Sent Wake-on-LAN packet burst (%dx) for MAC %s to %s:%d",
                                num_packets,
                                cleaned_mac,
                                target,
                                p,
                            )
                            mac_sent = True
                        except OSError as target_err:
                            last_error = target_err
                            _LOGGER.debug(
                                "Wake-on-LAN send failed for MAC %s to %s:%d: %s",
                                single_mac,
                                target,
                                p,
                                target_err,
                            )
            if mac_sent:
                success = True
            elif last_error is not None:
                _LOGGER.error("Failed to send Wake-on-LAN packet for MAC %s: %s", single_mac, last_error)
        except (ValueError, OSError) as e:
            _LOGGER.error("Failed to send Wake-on-LAN packet for MAC %s: %s", single_mac, e)

    return success
