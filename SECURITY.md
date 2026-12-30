# Security Policy

## Reporting a Vulnerability

We take the security of this integration seriously. If you find a security vulnerability, please do not open a public issue. Instead, please report it privately:

1. **GitHub Private Vulnerability Reporting (Recommended)**:
   Navigate to the **Security** tab of this repository on GitHub, click **Vulnerability reporting** on the left menu, and click **Report a vulnerability**. This will open a private draft advisory where you can securely collaborate with the maintainer.
   
2. **Direct Private Contact**:
   Alternatively, you can send a message directly using the secure contact form at:
   https://stevene.enuff.com/contact



## Hardened fork: security defaults

- App artwork downloads are disabled unless explicitly enabled. Previously saved opt-in settings are retained. The downloader accepts HTTPS only, blocks non-public addresses during DNS resolution and connection setup, and exposes only locally cached images to the frontend.
- A configured VIDAA CA enables TLS certificate chain verification; a missing or invalid configured CA fails closed. Without a trusted CA, legacy TLS remains unauthenticated for device compatibility.
- Hostname verification remains disabled for VIDAA certificates without local IP identities. Certificate-chain verification is not individual-device pinning.
- Diagnostics redact network identifiers and pairing PIN fields. Sensitive pairing payloads are masked in logs.
- Protect Home Assistant configuration and backups, which may contain the TV credentials and private keys. Do not forward the TV MQTT port to the internet.

These measures reduce risk but do not constitute a complete security audit or a guarantee of security.
