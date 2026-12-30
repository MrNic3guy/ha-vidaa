"""Regression tests for the security defaults and TLS verification."""

from __future__ import annotations

import importlib.util
import ipaddress
import shutil
import ssl
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2] / "custom_components" / "vidaa"


def _load_module(relative_path: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(Path(relative_path).stem, ROOT / relative_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SecurityHardeningTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tls = _load_module("protocol/tls.py")
        self.artwork = _load_module("artwork_url.py")
        self.dispatcher = _load_module("protocol/dispatcher.py")

    def test_legacy_tls_remains_available(self) -> None:
        context = self.tls.build_mqtt_ssl_context()
        assert context.verify_mode == ssl.CERT_NONE
        assert context.minimum_version >= ssl.TLSVersion.TLSv1_2

    def test_configured_missing_ca_fails_closed(self) -> None:
        with self.assertRaises(FileNotFoundError):
            self.tls.build_mqtt_ssl_context(ca_cert="/nonexistent/vidaa-ca.pem")

    def test_configured_ca_cannot_disable_tls(self) -> None:
        with self.assertRaises(ValueError):
            self.tls.build_mqtt_ssl_context(ca_cert="/nonexistent/vidaa-ca.pem", use_ssl=False)

    def test_verification_without_ca_fails_closed(self) -> None:
        with self.assertRaises(FileNotFoundError):
            self.tls.build_mqtt_ssl_context(verify_ssl=True)

    @unittest.skipUnless(shutil.which("openssl"), "OpenSSL CLI is unavailable")
    def test_tls_handshake_accepts_only_trusted_certificate(self) -> None:
        """Use memory BIOs to exercise real certificate validation, without network access."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            certificates = []
            for name in ("trusted", "untrusted"):
                cert = root / f"{name}.pem"
                key = root / f"{name}.key"
                subprocess.run(
                    [
                        shutil.which("openssl"), "req", "-x509", "-newkey", "rsa:2048",
                        "-sha256", "-days", "1", "-nodes", "-subj", f"/CN={name}",
                        "-keyout", str(key), "-out", str(cert),
                    ],
                    check=True, capture_output=True,
                )
                certificates.append((cert, key))

            trusted_cert, _ = certificates[0]
            client_context = self.tls.build_mqtt_ssl_context(ca_cert=str(trusted_cert))
            assert client_context.verify_mode == ssl.CERT_REQUIRED

            def handshake(cert: Path, key: Path) -> None:
                server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                server_context.load_cert_chain(cert, key)
                client_in, client_out = ssl.MemoryBIO(), ssl.MemoryBIO()
                server_in, server_out = ssl.MemoryBIO(), ssl.MemoryBIO()
                client = client_context.wrap_bio(client_in, client_out, server_hostname="vidaa.local")
                server = server_context.wrap_bio(server_in, server_out, server_side=True)
                done = [False, False]
                for _ in range(20):
                    for i, peer in enumerate((client, server)):
                        if not done[i]:
                            try:
                                peer.do_handshake()
                                done[i] = True
                            except ssl.SSLWantReadError:
                                pass
                    server_in.write(client_out.read())
                    client_in.write(server_out.read())
                    if all(done):
                        return
                self.fail("TLS handshake did not finish")

            handshake(*certificates[0])
            with self.assertRaises(ssl.SSLCertVerificationError):
                handshake(*certificates[1])

    def test_private_and_shared_addresses_are_rejected(self) -> None:
        for host in ("127.0.0.1", "10.0.0.1", "100.64.0.1", "169.254.169.254", "::1", "::ffff:192.168.1.1"):
            with self.subTest(host=host):
                assert not self.artwork._is_public_ip(ipaddress.ip_address(host))
        assert self.artwork._is_public_ip(ipaddress.ip_address("93.184.216.34"))

    def test_only_safe_https_urls_are_accepted(self) -> None:
        for url in (
            "http://example.com/image.png",
            "https://example.com:invalid/image.png",
            "https://user:pass@example.com/image.png",
            "https://example.com:80/image.png",
            "https://100.64.0.1/image.png",
            "https://localhost/image.png",
        ):
            with self.subTest(url=url):
                assert not self.artwork._is_safe_artwork_url(url)
        assert self.artwork._is_safe_artwork_url("https://example.com/image.png")

    def test_pin_is_redacted(self) -> None:
        assert self.dispatcher.mask_sensitive_payload("123456", "/ui_service/data/authenticationcode") == "[payload masked]"
        assert "123456" not in self.dispatcher.mask_sensitive_payload('{"pin_code": "123456"}')


if __name__ == "__main__":
    unittest.main()
