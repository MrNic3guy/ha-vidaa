# 📡 VIDAA MQTT Wire & APK Protocol Reference

This document is the low-level wire and binary protocol reference for the VIDAA OS MQTT interface (`port 36669`), compiled from unpacked companion APK analysis (`RemoteNOW 5.01.011`, `VIDAA 1.08.01.006.0`, `VIDAA 1.09.06.002.3`), `libmqttcrypt.so` native inspection, and live-hardware packet captures.

> For the high-level architecture, multi-tier authentication formulas, UPnP/DLNA control subsystem, and multi-brand OEM matrix, see [`protocol_architecture.md`](protocol_architecture.md).

---

## 📋 Quick Reference

| Property | Value |
| :--- | :--- |
| **MQTT Port** | `36669` (TLS v1.2 / v1.3, mutual TLS required) |
| **MQTT Protocol** | `MQTT v3.1.1` (modern sets also return MQTT v5 reason codes such as `134`/`135` on auth failure) |
| **Client Keystore** | `res/raw/client_mobile_android.p12`, `res/raw/remoteclientmobile.p12` + `remoteclientoem.p12` (`1.08.01`), or `res/3R.p12` / `El.p12` (`1.09.06+` obfuscated) |
| **P12 Passwords** | `186e990688070325a1c4b0ce275d2388` (`client_mobile_android.p12` / `3R.p12`), `multiscreen123` (`remoteclientmobile.p12`), `ayd6afbj2huf3` (`remoteclientoem.p12`) |
| **Client Certs** | `CN=VidaaAppAndroidV01` (`2024–2034`), `CN=remoteclientmobile` (`2018–2043`), `CN=remoteclient2` (`2022–2042`) |
| **Truststore (TV CA)** | `res/raw/remoteca.bks` (`1.08.01` / older) or `res/dM.bks` (`1.09.06+`), BKS v1, alias `mykey`, password `multiscreen123` |
| **Root CA (`RemoteCA`)** | `C=CN, ST=shandong, L=qingdao, O=hh, OU=multimedia, CN=RemoteCA` (self-signed, `2018-04-19` – `2043-04-13`) |
| **Static Legacy Creds** | `hisenseservice` / `multimqttservice` |

---

## 🔑 Keystores & `libmqttcrypt.so` Internals

### 1. Client Keystore & Server Truststore
Both sides of the mTLS handshake are anchored to the same private root CA (`RemoteCA`):
- **Client Keystores (3 distinct shipped `.p12` bundles):**
  - `client_mobile_android.p12` / `3R.p12` / `El.p12`: `CN=VidaaAppAndroidV01` (`OU=multimedia`, `Serial: 0C`, valid `2024-06-27` to `2034-06-25`), unlocked with `186e990688070325a1c4b0ce275d2388`.
  - `remoteclientmobile.p12` (`1.08.01`): `CN=remoteclientmobile` (`OU=multiscreen`, `Serial: 02`, valid `2018-04-19` to `2043-04-13`), unlocked with `multiscreen123`.
  - `remoteclientoem.p12` (`1.08.01`): `CN=remoteclient2` (`OU=multiscreen`, `Serial: 02`, valid `2022-05-16` to `2042-05-11`), unlocked with `ayd6afbj2huf3`.
  - Note: Older/RC2-encrypted `.p12` archives require `-legacy` on OpenSSL 3.x.
- **Server Truststore (`remoteca.bks` / `dM.bks`):** BouncyCastle KeyStore (BKS v1, SHA-1 HMAC, 1904 iterations) containing a single `BksTrustedCertEntry` (`RemoteCA`, `Serial: B925FCE67D5D45C3`) under alias `mykey`, unlocked with `multiscreen123`.
- **Manual Extraction & Inspection:**
```bash
# Locate and extract client cert + key from APK
unzip -l vidaa.apk | grep -i p12
openssl pkcs12 -in client_mobile_android.p12 -out client_cert.pem -clcerts -nokeys \
    -passin pass:186e990688070325a1c4b0ce275d2388
openssl pkcs12 -in client_mobile_android.p12 -out client_key.pem -nocerts -nodes \
    -passin pass:186e990688070325a1c4b0ce275d2388

# Verify client cert against extracted RemoteCA
openssl verify -CAfile remote_ca.pem client_cert.pem   # => OK
```
```python
# Inspect BKS truststore in Python (requires pyjks)
import jks

ks = jks.bks.BksKeyStore.load("res/dM.bks", "multiscreen123")  # entry alias: "mykey"
```
Note that TVs present a self-signed/private-CA leaf without matching IP SANs, so clients disable hostname verification (`CERT_NONE` or custom CA without hostname check).

**Verified Keystore Password Matrix:**

| Getter / Value | `3R.p12` / `client_mobile_android.p12` | `remoteclientmobile.p12` | `remoteclientoem.p12` | `remoteca.bks` / `dM.bks` |
| :--- | :---: | :---: | :---: | :---: |
| `getNewClientP12Password` (`186e99...`) | ✓ | ✗ | ✗ | ✗ |
| `getClientKeyPass` (`multiscreen123`) | ✗ | ✓ | ✗ | ✓ |
| `getNewClientKeyPass` (`ayd6afbj2huf3`) | ✗ | ✗ | ✓ | ✗ |
| `getNewClientKeyPassword` (`441a14046a67f604bb7cdb85b6783c0f`) | ✗ | ✗ | ✗ | ✗ |

*(Note: `getNewClientKeyPassword` is reconstructed via the 16-symbol obfuscated-seed bijection from `getNewClientP12Password`; 15 of 16 symbols are directly observed and `0x12 -> f` is deduced by elimination.)*

### 2. Native JNI Surface (`ConnectUtils` in `libmqttcrypt.so`)
`libmqttcrypt.so` is unencrypted native code (even when the Java DEX layer is protected by Baidu Protect) and exposes credential/keystore helpers under `com.universal.remote.multicomm.sdk.ConnectUtils`:

| JNI Getter | Value / Signature | Role |
| :--- | :--- | :--- |
| `getUserName()` | `hisenseservice` *(base64: `aGlzZW5zZXNlcnZpY2U=`)* | Legacy static MQTT username |
| `getUserPass()` | `multimqttservice` *(base64: `bXVsdGltcXR0c2VydmljZQ==`)* | Legacy static MQTT password |
| `getClientKeyPass()` | `multiscreen123` *(base64: `bXVsdGlzY3JlZW4xMjM=`)* | BKS truststore (`remoteca.bks` / `dM.bks`) + `remoteclientmobile.p12` password |
| `getNewClientP12Password()` | `186e990688070325a1c4b0ce275d2388` | `client_mobile_android.p12` / `3R.p12` password (`1.09.06+`) |
| `getNewClientKeyPass()` | `ayd6afbj2huf3` *(base64: `YXlkNmFmYmoyaHVmMw==`)* | `remoteclientoem.p12` password (`1.08.01`) |
| `getNewClientKeyPassword()` | `441a14046a67f604bb7cdb85b6783c0f` *(reconstructed)* | Unused by shipped keystores |
| `getSalt()` / `getInfo()` | `38D65DC30F45109A369A86FCE866A85B` | `PATTERN` constant (`1.08.01`; not exported in `1.09.06+`) |
| `getConnectUser(...)` | `(uuid, brand, operation, time_str, flag)` | Returns `ConnectAccountBean(clientId, userName, passWord)` (`1.09.06+`) |
| `getConnectUserVidaaApp(...)` | `(uuid, brand, operation, time_lld, flag)` | Same as `getConnectUser`, taking a 64-bit integer timestamp (`1.09.06+`) |

### 3. Binary & Client Identity Details
- **Synthetic UUID vs. Hardware MAC:** Clearing the companion app's storage generates a brand-new random MAC-shaped `uuid` (e.g. `88:b8:0a:41:bb:48`, `2b:00:f8:ab:56:e1`) rather than reading the phone's `wlan0` MAC. Because `client_id` carries both `{uuid}` and `md5(PATTERN + "$" + uuid)[:6]`, the TV validates self-consistency of the `client_id` rather than checking against a pre-known device MAC.
  - *Practical note:* Running a CLI tool with the same `client_id` as Home Assistant causes the TV broker to kick the existing session; generating a distinct synthetic MAC avoids session collisions (see [`cli_tools.md`](cli_tools.md)).
- **`001` vs. `002` Suffix (`flag`):** `.rodata` in `libmqttcrypt.so` selects `"001"` when `flag == 1` and `"002"` otherwise (`_vidaacommon_001` / `_vidaacommon_002`). Normal app traffic only uses `flag = 1`.
- **Dual Connections (`vidaacommon` & `vidaavoice`):** Modern VIDAA apps open two simultaneous MQTT connections using identical credential formulas—one with `operation = "vidaacommon"` for remote/UI/platform control, and one with `operation = "vidaavoice"` for voice streaming (`avs_service`).
- **Value-Suffix Table (48-byte `.rodata` blob):** Contains three 16-byte slots:
  1. Offset `0`: `h*i&s%e!r^v0i1c9` (Standard / Middle salt)
  2. Offset `16`: `h!i@s#$v%i^d&a*a` (Modern VIDAA 2.0 salt)
  3. Offset `32`: `4v5z/y9}.\x02*l5m?e` *(internal deobfuscation input; not a third auth tier)*
- **`.rodata` Format Strings:** Native credential formatting uses `client_id`: `%s%c%s%c%s%c%s%c%s`, `value`: `%s%d%s`, `username`: `%s%c%ld`, and `password`: `%ld%c%s`.

### 4. Worked Credential Test Vector (Modern Tier)
For verifying third-party client implementations against `libmqttcrypt.so` (`brand="his"`, `operation="vidaacommon"`, `flag=1`):

```text
Input:
  uuid:      56:b8:88:4e:f7:19
  timestamp: 1766974704

Derived:
  PATTERN:   38D65DC30F45109A369A86FCE866A85B
  race:      38D65DC30F45109A369A86FCE866A85B$56:b8:88:4e:f7:19
  race_md5:  256DBF  (first 6 uppercase hex chars)
  client_id: 56:b8:88:4e:f7:19$his$256DBF_vidaacommon_001
  username:  his$6239759786168176024  (1766974704 ^ 0x569814772b03a968)
  value:     his1h!i@s#$v%i^d&a*a   (sum(digits(timestamp)) % 10 == 1)
  value_md5: 56FAC6  (first 6 uppercase hex chars)
  password:  C3BA44782E18ABF4892AC44D79A622D2  (MD5("1766974704$56FAC6").upper())
```

---

## 📡 Complete MQTT Topic Inventory

All topics follow `/remoteapp/{direction}/{service}/{scope}/{type}`:
- **Outgoing (App/HA → TV):** `/remoteapp/tv/{service}/{client_id}/actions/{action}` *(or `data/gettoken`)*
- **Incoming Unicast (TV → Client):** `/remoteapp/mobile/{client_id}/{service}/data/{data_type}`
- **Incoming Broadcast (TV → All Clients):** `/remoteapp/mobile/broadcast/{service}/{category}/{event}`

### 1. Outgoing Commands (Client → TV)

| Service | Path | Payload / Notes |
| :--- | :--- | :--- |
| `ui_service` | `actions/vidaa_app_connect` | `ConnectBean` JSON (`transport_protocol != "1140"`). Triggers PIN or returns `connect_result: 1` if already paired. |
| `ui_service` | `actions/vidaa_app_ble_connect` | `{"app_version": 1}` (used during First-Time Experience / BLE setup). |
| `ui_service` | `actions/login_each_other_info` | Optional login handshake JSON (`tvLogin`, `mobileLogin`, `mobileDeviceId`). |
| `ui_service` | `actions/authenticationcode` | `{"authNum": "1234"}` — submits 4-digit on-screen PIN. |
| `ui_service` | `actions/authenticationcodeclose` | Empty — dismisses PIN dialog on TV. |
| `ui_service` | `actions/gettvstate` | Empty — requests current TV state *(ignored/silent on some MTK9602 sets; state arrives via broadcast)*. |
| `ui_service` | `actions/capability` | Empty — queries TV capability flags. |
| `ui_service` | `actions/sourcelist` | Empty — requests physical input list (`TV`, `HDMI1`–`HDMI4`, `AV`, etc.). |
| `ui_service` | `actions/changesource` | `{"sourceid": "HDMI1", "sourcename": "HDMI1"}` *(older sets also accept numeric IDs like `"3"`)*. |
| `ui_service` | `actions/applist` | Empty — requests installed apps (`transport_protocol == "1140"` or standard sets). |
| `ui_service` | `actions/vidaaapplist` | Empty — alternate app list query (`transport_protocol != "1140"`). |
| `ui_service` | `actions/applisticon` | Icon request JSON for installed apps. |
| `ui_service` | `actions/editedapplist` | Reordered/edited app list JSON. |
| `ui_service` | `actions/appversion` | Empty — queries app list version. |
| `ui_service` | `actions/launchapp` | App launch JSON (`appId`/`name`/`url`/`urlType`/`storeType`). |
| `ui_service` | `actions/uievent` | App install / UI event JSON. |
| `ui_service` | `actions/dlnastop` | Empty — stops active DLNA playback. |
| `platform_service` | `data/gettoken` | `{"refreshtoken": "<token>"}` (or empty on initial issuance). |
| `platform_service` | `actions/gettvinfo` | Empty — requests TV hardware/model info. |
| `platform_service` | `actions/getdeviceinfo` | Empty — requests device metadata. |
| `platform_service` | `actions/getplatformcapbility` | Empty — requests platform capabilities *(note TV-side typo: `capbility`)*. |
| `platform_service` | `actions/getvolume` | Empty — requests current volume/mute state. |
| `platform_service` | `actions/changevolume` | Integer string `"0"`–`"100"`. |
| `platform_service` | `actions/soundsetting` | `{"action": "get_menu_info"}` or `set_value` JSON *(legacy/model-specific)*. |
| `platform_service` | `actions/getchannellistinfo` | Empty — queries Live TV channel list categories *(RemoteNOW / legacy)*. |
| `platform_service` | `actions/channellist` | Channel list query *(RemoteNOW / legacy)*. |
| `ui_service` | `actions/changechannel` | Tune Live TV channel by `channel_param` *(RemoteNOW / legacy)*. |
| `platform_service` | `actions/txtinputdata` | `{"text": "...", "action": "insert"}` — injects text into native input fields. |
| `platform_service` | `actions/bwsinputdata` | `{"text": "...", "action": "insert"}` — injects text into built-in browser bar. |
| `remote_service` | `actions/sendkey` | Key string (e.g. `KEY_POWER`, `KEY_HOME`, `KEY_OK`). |
| `remote_service` | `actions/input` | `"Lit_<text>"` — literal text input fallback used by modern VIDAA apps. |
| `remote_service` | `actions/mouse` | Mouse/trackpad movement coordinates string. |
| `avs_service` | `actions/voicestart` | Empty — starts voice session (paired with `KEY_VOICEDOWN`). |
| `avs_service` | `actions/voicedata` | Raw `byte[]` audio stream frames. |
| `avs_service` | `actions/voicestop` | Empty — ends voice session (paired with `KEY_VOICEUP`). |

### 2. Incoming Unicast Topics (TV → Client)

Subscribed under `/remoteapp/mobile/{client_id}/...`:

| Service | Data Path | Purpose |
| :--- | :--- | :--- |
| `ui_service` | `data/vidaa_app_connect` | Handshake response (`{"connect_result": 1}` skips PIN when already paired) |
| `ui_service` | `data/authentication` | Empty or challenge payload confirming PIN dialog is displayed |
| `ui_service` | `data/authenticationcode` | PIN verification result (`{"result": 1}` on success) |
| `ui_service` | `data/authenticationcodetoast` | PIN toast / error notification |
| `ui_service` | `data/authenticationcodeclose` | Notification that on-screen PIN dialog closed |
| `ui_service` | `data/login_each_other_info` | Login handshake acknowledgement |
| `ui_service` | `data/state` | Unicast response to `gettvstate` |
| `ui_service` | `data/sourcelist` | JSON array of physical inputs (`sourceid`, `sourcename`, `displayname`, `is_signal`) |
| `ui_service` | `data/applist` | JSON array of installed applications |
| `ui_service` | `data/applisticon` | App icon binary/metadata response |
| `ui_service` | `data/appversion` | Current app list version |
| `ui_service` | `data/capability` | TV capability descriptor |
| `ui_service` | `data/closeinput` | On-screen keyboard/input closed notification |
| `ui_service` | `data/vidaa_app_ble_*` / `vidaa_app_fte_*` | BLE / First-Time Experience setup responses |
| `platform_service` | `data/tokenissuance` | Issued/refreshed `accesstoken` and `refreshtoken` *(some legacy sets use `ui_service/data/tokenissuance`)* |
| `platform_service` | `data/volume` | Unicast response to `getvolume` |
| `platform_service` | `data/gettvinfo` | TV model/firmware info |
| `platform_service` | `data/getdeviceinfo` | Device hardware info |
| `platform_service` | `data/getplatformcapbility` | Platform hardware capability JSON |
| `platform_service` | `data/soundsetting` | Sound menu tree & active EQ parameters |

### 3. Incoming Broadcast Topics (TV → All Clients)

Subscribed under `/remoteapp/mobile/broadcast/...`:

| Topic | Payload / Behavior |
| :--- | :--- |
| `ui_service/state` | **Retained** on the broker; every new subscriber immediately receives the last published state JSON (`statetype`, active source/app/channel). |
| `ui_service/actions/sourcechange` | Input source changed notification. |
| `ui_service/actions/initsuccess` | TV UI initialization complete. |
| `ui_service/actions/applistverchange` | App list version changed (triggers `applist` refresh). |
| `ui_service/actions/vkbinvoke` | Virtual keyboard open/close state (`1` / `0`). *(Some firmware routes this under `platform_service/actions/vkbinvoke`.)* |
| `ui_service/data/hotelmodechange` | Hotel mode status (e.g. `{"hotel_mode": "off"}`). |
| `ui_service/data/txtinputdata` | Text input field state push from TV. |
| `platform_service/actions/volumechange` | Volume & mute broadcast (`{"volume_type": 0, "volume_value": 25}`). |
| `ui_service/volume` | Secondary volume broadcast on select firmware builds. |
| `platform_service/actions/tvsleep` | Standby notification *(note: many modern TVs never publish `tvsleep` and instead emit `statetype: "fake_sleep_0"` on `ui_service/state`)*. |
| `platform_service/actions/sourceinsert` | Physical HDMI/AV cable plug-in event (triggers `sourcelist` refresh). |
| `platform_service/actions/channelverchange` | Live TV channel list version changed. |
| `platform_service/actions/bwsinputdata` | Browser input field push from TV. |
| `platform_service/data/voicetype` | Voice assistant capability/mode state. |
| `platform_service/data/soundsetting` | Sound mode / EQ change push. |

> [!NOTE]
> **Wildcard Subscriptions (`/remoteapp/#`) & Client Isolation:** Live testing on `V0002.09.01O` (`MTK9602`) confirmed that `/remoteapp/#` is **granted** by the broker and delivers unicast replies as well as broadcasts. (An earlier community assumption that `/remoteapp/#` returned `SUBACK 0x80` was caused by a client-side callback bug; similarly, whether the broker strictly isolates unicast traffic between different `client_id` sessions has not been re-tested under a wildcard listener.) Subscribing to explicit unicast/broadcast topics remains the safest default across older firmware revisions.

---

## 📦 JSON Payloads & `statetype` Reference

### 1. Pairing & Token Payloads

**`actions/vidaa_app_connect`:**
```json
{
  "app_version": 2,
  "connect_result": 0,
  "device_type": "Mobile App"
}
```
- If the `client_id` is **not** paired, the TV displays a 4-digit PIN (60-second timeout) and publishes on `ui_service/data/authentication`.
- If the `client_id` is **already** paired, modern firmware responds immediately on `ui_service/data/vidaa_app_connect` with `{"connect_result": 1}` and skips the PIN dialog.
- **Paired Device Limit:** Some TVs enforce a maximum number of paired mobile clients; if the PIN dialog stops appearing for new `client_id`s, clear old paired devices in the TV's network/mobile-app settings.

**`actions/login_each_other_info` (optional handshake):**
```json
{
  "type": "login",
  "tvLogin": false,
  "tvDeviceId": "",
  "tvCountry": "",
  "mobileLogin": true,
  "mobileDeviceId": "aa:bb:cc:dd:ee:ff"
}
```

**`actions/authenticationcode`:**
```json
{"authNum": "1234"}
```

**`platform_service/data/tokenissuance` (response):**
```json
{
  "accesstoken": "<token_string>",
  "accesstoken_duration_day": 2,
  "accesstoken_time": 1735432800,
  "refreshtoken": "<token_string>",
  "refreshtoken_duration_day": 30,
  "refreshtoken_time": 1735432800
}
```
*(Duration fields vary by firmware—e.g. `2`/`30` days on many Hisense sets, `30`/`365` days on others.)*

### 2. Source & App Payloads

**`actions/changesource`:**
```json
{"sourceid": "HDMI1", "sourcename": "HDMI1"}
```
*(Legacy sets use numeric `sourceid` strings: `0` = TV, `1` = AV, `2` = Component, `3`–`6` = `HDMI1`–`HDMI4`.)*

**`actions/launchapp`:**
```json
{"name": "Netflix", "urlType": 37, "storeType": 0, "url": "netflix"}
```
Common `url` values: `"netflix"`, `"youtube"`, `"amazon"`, `"disneyplus"`, `"plex"`. Modern `applist` entries also include `appId` and `appName` fields which should be passed back when launching.

### 3. `statetype` Values (`ui_service/state`)

| `statetype` | Meaning | Notable Payload Fields & Quirks |
| :--- | :--- | :--- |
| `fake_sleep_0` | TV in standby (Fast Power On / Tier 1) | Emitted instead of `tvsleep` on modern sets. |
| `fake_sleep_1` | TV **waking up** | Transitional state emitted while waking, immediately followed by `remote_launcher`—do **not** treat as asleep. |
| `livetv` | Watching Live TV / tuner | Includes `channel_name`, `channel_num`, `channel_param`, `sourceid` (`"TV"`). **Omits** `sourcename` and `displayname` (even though `sourcelist` may list `displayname: "TV Channels▶"`). |
| `sourceswitch` | Watching external input | Includes `sourceid`, `sourcename`, `displayname`, `is_signal`. |
| `app` | Running Smart TV app | Includes app identifiers (`appId`, `name`, `url`). |
| `remote_launcher` / `launcher` | TV Home / Launcher screen | — |
| `remote_setting` | Settings menu overlay open | — |
| `screen_saver` / `screensaver` | Screensaver active | TV is awake. |

### 4. Ready-to-Use Wire Command Examples

```text
# Power toggle
Publish: /remoteapp/tv/remote_service/{client_id}/actions/sendkey
Payload: KEY_POWER

# Get volume (unicast reply on .../platform_service/data/volume)
Publish: /remoteapp/tv/platform_service/{client_id}/actions/getvolume
Payload: (empty)

# Set volume to 50
Publish: /remoteapp/tv/platform_service/{client_id}/actions/changevolume
Payload: 50

# Get TV state (ignored on some modern firmware; rely on broadcast ui_service/state)
Publish: /remoteapp/tv/ui_service/{client_id}/actions/gettvstate
Payload: (empty)

# Launch Netflix
Publish: /remoteapp/tv/ui_service/{client_id}/actions/launchapp
Payload: {"name":"Netflix","urlType":37,"storeType":0,"url":"netflix"}

# Trigger pairing PIN
Publish: /remoteapp/tv/ui_service/{client_id}/actions/vidaa_app_connect
Payload: {"app_version":2,"connect_result":0,"device_type":"Mobile App"}

# Submit pairing PIN
Publish: /remoteapp/tv/ui_service/{client_id}/actions/authenticationcode
Payload: {"authNum":"1234"}
```

---

## 🔬 Empirical Action Probe (`MTK9602` / `V0002.09.01O`)

Testing candidate actions under a `/remoteapp/#` wildcard listener on a live `MTK9602` set (`32A35HUV_0002`, `V0002.09.01O.P0814`) demonstrates how firmware support varies per model:

| Responds | Silent / Unimplemented on This Firmware |
| :--- | :--- |
| `ui_service`: `sourcelist`, `applist`, `capability`<br>`platform_service`: `gettvinfo`, `getdeviceinfo` | `gettvstate`, `getvolume`, `vidaaapplist`, `channellist`, `deviceinfo`, `networkinfo`, `getsysteminfo`, `getpicturemode`, `getsoundmode`, `gettime`, `getplatformcapbility`, `picturesetting`, `soundsetting`, `txtinputdata`, `bwsinputdata` |

- **`gettvstate` silence:** On sets where `gettvstate` is silent, state is delivered solely via the retained `broadcast/ui_service/state` topic.
- **Push-only topics:** `txtinputdata` and `bwsinputdata` are primarily active when an input field is open or as TV → App notifications.

---

## 🎮 Remote Key Codes (`actions/sendkey`)

Publish the plain key string (not JSON) to `/remoteapp/tv/remote_service/{client_id}/actions/sendkey`:

| Category | Key Codes |
| :--- | :--- |
| **Navigation** | `KEY_UP`, `KEY_DOWN`, `KEY_LEFT`, `KEY_RIGHT`, `KEY_OK`, `KEY_RETURNS` *(Back)*, `KEY_MENU`, `KEY_HOME`, `KEY_EXIT` |
| **Volume & Voice** | `KEY_VOLUMEUP`, `KEY_VOLUMEDOWN`, `KEY_MUTE`, `KEY_MUTE_LONG_PRESS`, `KEY_VOICEUP`, `KEY_VOICEDOWN` |
| **Playback** | `KEY_PLAY`, `KEY_PAUSE`, `KEY_STOP`, `KEY_FORWARDS`, `KEY_BACK` *(Rewind)* |
| **Numbers** | `KEY_0` – `KEY_9`, `KEY_CHANNELDOT` |
| **Channels** | `KEY_CHANNELUP`, `KEY_CHANNELDOWN` |
| **Color Buttons** | `KEY_RED`, `KEY_GREEN`, `KEY_YELLOW`, `KEY_BLUE` |
| **Browser Pointer** | `KEY_LEFTMOUSEKEYS`, `KEY_UDDLEFTMOUSEKEYS`, `KEY_UDULEFTMOUSEKEYS`, `KEY_ZOOMIN`, `KEY_ZOOMOUT` |
| **Special** | `KEY_POWER`, `KEY_OK_LONG_PRESS`, `KEY_INFO`, `KEY_SUBTITLE`, `KEY_AUDIO` |

> For Home Assistant service aliases and automation examples, see [`services_and_automations.md`](services_and_automations.md).

---

## 🔄 Protocol Evolution: RemoteNOW vs. VIDAA App

Comparing unpacked companion APKs explains why certain legacy features are absent on modern VIDAA OS televisions:

| Feature / Topic | RemoteNOW `5.01.011` | VIDAA `1.08.01+` | `vidaa` HA Integration |
| :--- | :--- | :--- | :--- |
| `picturesetting` | Present (`platform_service` + `ui_service`) | **Absent** | Removed (no-op on modern firmware) |
| `soundsetting` | **Absent** | **Absent** | Supported for legacy/model-specific sets |
| `getchannellistinfo` / `channellist` / `changechannel` | Present | **Absent** | Supported for legacy/tuner sets |
| `screencapture` | Present | **Absent** | Not implemented |
| `vkbinvoke` / `bwsinputdata` | Present | Present | Implemented (`keyboard_active` binary sensor) |
| `sourceinsert` / `applistverchange` | Present | Present | Implemented (auto-refresh) |
| `vidaaapplist` / `getplatformcapbility` | Absent | Present | Implemented (fallback & diagnostic probe) |
| `remote_service/actions/input` (`Lit_`) | Present | Present | Implemented alongside `txtinputdata`/`bwsinputdata` |
| `avs_service/voice*` | Absent | Present | Documented (not exposed in HA) |
