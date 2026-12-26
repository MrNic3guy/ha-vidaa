# VIDAA Smart TV интеграција за Home Assistant

<p align="center">
  <a href="../../README.md"><img src="https://img.shields.io/badge/🇬🇧_English-gray?style=flat-square" alt="English"></a>
  <a href="README.de.md"><img src="https://img.shields.io/badge/🇩🇪_Deutsch-gray?style=flat-square" alt="Deutsch"></a>
  <a href="README.it.md"><img src="https://img.shields.io/badge/🇮🇹_Italiano-gray?style=flat-square" alt="Italiano"></a>
  <a href="README.fr.md"><img src="https://img.shields.io/badge/🇫🇷_Français-gray?style=flat-square" alt="Français"></a>
  <a href="README.ru.md"><img src="https://img.shields.io/badge/🇷🇺_Русский-gray?style=flat-square" alt="Русский"></a>
  <a href="README.uk.md"><img src="https://img.shields.io/badge/🇺🇦_Українська-gray?style=flat-square" alt="Українська"></a>
  <a href="README.zh-CN.md"><img src="https://img.shields.io/badge/🇨🇳_简体中文-gray?style=flat-square" alt="简体中文"></a>
  <a href="README.es.md"><img src="https://img.shields.io/badge/🇪🇸_Español-gray?style=flat-square" alt="Español"></a>
  <a href="README.pl.md"><img src="https://img.shields.io/badge/🇵🇱_Polski-gray?style=flat-square" alt="Polski"></a>
  <a href="README.pt.md"><img src="https://img.shields.io/badge/🇵🇹_Português-gray?style=flat-square" alt="Português"></a>
  <a href="README.pt-BR.md"><img src="https://img.shields.io/badge/🇧🇷_Português_(BR)-gray?style=flat-square" alt="Português (BR)"></a>
  <a href="README.sr.md"><img src="https://img.shields.io/badge/🇷🇸_Српски-blue?style=flat-square" alt="Српски"></a>
  <a href="README.sr-Latn.md"><img src="https://img.shields.io/badge/🇷🇸_Srpski-gray?style=flat-square" alt="Srpski"></a>
</p>

[![HACS](https://img.shields.io/badge/HACS-Default-orange.svg)](https://github.com/hacs/default)
[![Documentation](https://img.shields.io/badge/docs-stevene.enuff.com-blue.svg)](https://stevene.enuff.com/vidaa)
[![GitHub Release](https://img.shields.io/github/v/release/stevene1919/vidaa)](https://github.com/stevene1919/vidaa/releases)

Изворна Home Assistant интеграција за паметне телевизоре и пројекторе са **VIDAA OS** системом (Hisense, Toshiba, Loewe, Philips, Sharp, JVC, TOPTRO и партнерски брендови).

Повезује се **директно** са унутрашњим MQTT брокером телевизора (TLS порт `36669`) помоћу клијентских сертификата, обезбеђујући тренутна локална push ажурирања, контролу репродукције, покретање апликација, Wake-on-LAN и виртуелни даљински управљач без спољних мостова или cloud сервиса.

---

## 🔰 Брзи почетак (водич за почетнике)

Подешавање телевизора траје мање од 2 минута у 3 једноставна корака:

### 1️⃣ Инсталација преко Marketplace (HACS)
Кликните на дугме испод (или потражите **VIDAA Smart TV** у Marketplace (HACS) → Интеграције → Преузми):

[![Отвори Marketplace (HACS)](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=stevene1919&repository=vidaa&category=integration)

### 2️⃣ Клијентски сертификати (отпремање у 1 клику из прегледача или ручно)
VIDAA телевизори захтевају узајамни TLS на порту 36669.
- **✨ Отпремање у 1 клику из прегледача (препоручено):** Током почетног подешавања Home Assistant аутоматски проверава постојање сертификата. Ако нису пронађени, једноставно отпремите званични пакет апликације (`.apk` или `.xapk`), PKCS#12 keystore (`client_mobile_android.p12`, `El.p12`, `3R.p12`, `toshiba.p12`) или комбиновани `.pem` фајл директно из прегледача. Home Assistant ће аутоматски издвојити, дешифровати и сачувати сертификате.
- **Ручно постављање и прилагођене путање:** Алтернативно, можете поставити `client_mobile_android.p12`, `El.p12`, `3R.p12` или `hisense.crt` + `hisense.key` у директоријум `/config/ssl/` (аутоматско откривање), или изабрати опцију за ручни унос путања у дијалогу за подешавање.

> [!TIP]
> **Потребан вам је водич корак по корак са снимцима екрана?**  
> Погледајте **[Водич за брзи почетак за почетнике](../quick_start_beginners.md)** (за напредне OpenSSL команде и прилагођене PEM кључеве погледајте [Напредни SSL водич](../certificates.md)).

### 3️⃣ Упаривање помоћу PIN кода на екрану
1. Поново покрените Home Assistant (`Подешавања` → `Систем` → `Поново покрени`).
2. Идите на **Подешавања → Уређаји и сервиси → Додај интеграцију** и потражите **VIDAA Smart TV**.
3. Унесите локалну IP адресу телевизора и кликните на **Пошаљи**.
4. Унесите **4-цифрени PIN код** приказан на екрану телевизора да бисте довршили подешавање!

> [!IMPORTANT]
> **Услов на телевизору: омогућите паметне / повезане сервисе**:  
> Телевизор мора имати укључене **Повезане / паметне сервисе** и прихваћене услове коришћења (`Подешавања → Подршка / Систем → Услови и одредбе / Паметни сервиси`). Ако је ова опција искључена, VIDAA OS ће блокирати дијалог за 4-цифрени PIN током упаривања.  
> *(Савет за приватност: након успешног упаривања, потпуно је безбедно блокирати интернет/WAN приступ телевизору на рутеру; локална контрола у Home Assistant-у ради 100% офлајн).*

> [!TIP]
> **Дијагностички тест: провера званичном мобилном апликацијом**:  
> Ако се 4-цифрени PIN не појави или упаривање не успе, тестирајте везу помоћу званичне **VIDAA** апликације ([Apple App Store за iOS](https://apps.apple.com/us/app/vidaa/id1526408639) или [Google Play Store за Android](https://play.google.com/store/apps/details?id=com.universal.remote.multi)). Ако ни званична апликација не може да се повеже, проверите да ли су паметни сервиси прихваћени на телевизору. *Обавезно принудно затворите мобилну апликацију пре упаривања у Home Assistant-у да бисте избегли сукобе сесија!*

---

## 📺 Подржани брендови и модели телевизора

Званична подршка за **било који паметни ТВ или пројектор са VIDAA OS системом** (упаривање преко **4-цифреног PIN кода на екрану**):

- 📺 **Hisense** (серије U6, U7, U8, UX, A6, A7 — верзије U4 до U8, модели од 2018. до 2026+)
- 📺 **Toshiba** (издања C350, M550, Z670 са VIDAA системом)
- 📺 **Loewe** (серије We. SEE, stellar са VIDAA OS)
- 📺 **Philips / TPV** (серије OLED, The One, PUS са VIDAA OS)
- 📺 **Sharp, JVC, Schneider, Beko, Telefunken** и други лиценцирани партнерски брендови
- 📽️ **TOPTRO** (преносиви паметни пројектори са VIDAA OS)

---

## ✨ Главне могућности

- **100% локална контрола у LAN мрежи (`iot_class: local_push`)**: Без зависности од cloud-а, без позива ка спољним серверима и потпуна компатибилност са изолованим IoT VLAN-овима (блокиран WAN саобраћај).
- **Једноставно отпремање сертификата из прегледача**: Отпремите званичне пакете (`.apk`/`.xapk`), PKCS#12 keystore (`.p12`/`.pfx`) или `.pem` пакете директно преко Home Assistant веб интерфејса уз издвајање у меморији, аутоматско дешифровање лозинки и препознавање произвођача без конзолних команди или Samba приступа.
- **Платформа медијског плејера (`media_player`)**: Укључивање/искључивање, контрола јачине звука, извори улаза, бирање канала, брзо покретање апликација, контекстуална дугмад, **Прегледач медија** са унапред подешеним ТВ каналима уживо, **Претрага медија** (`media_player.search_media`) и **UPnP `AVTransport` емитовање** (`play_media` за HTTP URL-ове и `media-source://`).
- **Наменски виртуелни даљински управљач (`remote`)**: D-pad навигација, нумеричка тастатура, дугмад менија/почетног екрана, дугмад у боји и потпуно подесиво понављање тастера.
- **Подешавања звука (`select` и `number`)**: Режими звука, бас и високи тонови (аутоматски откривени); профили еквилајзера и аудио излаз.
- **Окидачи уређаја (`device_trigger`)**: Изворна подршка за `vidaa.turn_on` (паметне утичнице или Wake-on-LAN) и UI окидачи за **Активна апликација промењена**, **Улазни извор промењен**, **MQTT веза изгубљена** и **MQTT веза обновљена**.
- **Опциони двосмерни MQTT мост**: Излаже нормализовано стање и информације о ТВ-у, **аутоматско откривање Home Assistant MQTT Discovery** (`mqtt_discovery`) и опционе команде даљинског управљања преко Home Assistant MQTT интеграције ([Водич за MQTT мост](../mqtt_bridge.md)).

---

## 📚 Библиотека документације

| Водич | Опис |
| :--- | :--- |
| 🔰 **[Водич за почетнике](../quick_start_beginners.md)** | Подешавање за 2 минута отпремањем фајлова директно из прегледача. |
| ⚙️ **[Параметри и опције](../parameters.md)** | Комплетна референца свих поља за подешавање и менија опција. |
| ⚡ **[Подешавања напајања и приправности](../power_and_standby_settings.md)** | Понашање у стању приправности, брзо укључивање и спречавање губитка токена. |
| 📱 **[Lovelace картице и контролне табле](../lovelace_cards.md)** | Виртуелни даљински управљачи, Button картице и шаблони интерфејса. |
| 🛠️ **[Сервиси и аутоматизације](../services_and_automations.md)** | YAML рецепти за биоскопски режим, низове тастера и унос текста. |
| 🔒 **[Напредно SSL подешавање](../certificates.md)** | Прилагођени PEM сертификати, OpenSSL команде и валидација кључева. |
| 🧪 **[CLI алати за дијагностику и тестирање](../cli_tools.md)** | Самостални алати командне линије (`scripts/test_client.py`, `scripts/diag.sh`). |
| 🩺 **[Решавање проблема](../troubleshooting.md)** | Дијагностика грешака упаривања, мрежних проблема и решења корак по корак. |
| 📡 **[Home Assistant MQTT мост](../mqtt_bridge.md)** | Опционо двосмерно објављивање MQTT стања и даљинска контрола за Node-RED и скрипте. |
