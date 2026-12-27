# VIDAA Smart TV integracija za Home Assistant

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
  <a href="README.sr.md"><img src="https://img.shields.io/badge/🇷🇸_Српски-gray?style=flat-square" alt="Српски"></a>
  <a href="README.sr-Latn.md"><img src="https://img.shields.io/badge/🇷🇸_Srpski-blue?style=flat-square" alt="Srpski"></a>
</p>

[![HACS](https://img.shields.io/badge/HACS-Default-orange.svg)](https://github.com/hacs/default)
[![Documentation](https://img.shields.io/badge/docs-stevene.enuff.com-blue.svg)](https://stevene.enuff.com/vidaa)
[![GitHub Release](https://img.shields.io/github/v/release/stevene1919/vidaa)](https://github.com/stevene1919/vidaa/releases)

Izvorna Home Assistant integracija za pametne televizore i projektore sa **VIDAA OS** sistemom (Hisense, Toshiba, Loewe, Philips, Sharp, JVC, TOPTRO i partnerski brendovi).

Povezuje se **direktno** sa unutrašnjim MQTT brokerom televizora (TLS port `36669`) pomoću klijentskih sertifikata, obezbeđujući trenutna lokalna push ažuriranja, kontrolu reprodukcije, pokretanje aplikacija, Wake-on-LAN i virtuelni daljinski upravljač bez spoljnih mostova ili cloud servisa.

---

## 🔰 Brzi početak (vodič za početnike)

Podešavanje televizora traje manje od 2 minuta u 3 jednostavna koraka:

### 1️⃣ Instalacija preko Marketplace (HACS)
Kliknite na dugme ispod (ili potražite **VIDAA Smart TV** u Marketplace (HACS) → Integracije → Preuzmi):

[![Otvori Marketplace (HACS)](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=stevene1919&repository=vidaa&category=integration)

### 2️⃣ Klijentski sertifikati (otpremanje u 1 kliku iz pregledača ili ručno)
VIDAA televizori zahtevaju uzajamni TLS na portu 36669.
- **✨ Otpremanje u 1 kliku iz pregledača (preporučeno):** Tokom početnog podešavanja Home Assistant automatski proverava postojanje sertifikata. Ako nisu pronađeni, jednostavno otpremite zvanični paket aplikacije (`.apk` ili `.xapk`), PKCS#12 keystore (`client_mobile_android.p12`, `El.p12`, `3R.p12`, `toshiba.p12`) ili kombinovani `.pem` fajl direktno iz pregledača. Home Assistant će automatski izdvojiti, dešifrovati i sačuvati sertifikate.
- **Ručno postavljanje i prilagođene putanje:** Alternativno, možete postaviti `client_mobile_android.p12`, `El.p12`, `3R.p12` ili `hisense.crt` + `hisense.key` u direktorijum `/config/ssl/` (automatsko otkrivanje), ili izabrati opciju za ručni unos putanja u dijalogu za podešavanje.

> [!TIP]
> **Potreban vam je vodič korak po korak sa snimcima ekrana?**  
> Pogledajte **[Vodič za brzi početak za početnike](../quick_start_beginners.md)** (za napredne OpenSSL komande i prilagođene PEM ključeve pogledajte [Napredni SSL vodič](../certificates.md)).

### 3️⃣ Uparivanje pomoću PIN koda na ekranu
1. Ponovo pokrenite Home Assistant (`Podešavanja` → `Sistem` → `Ponovo pokreni`).
2. Idite na **Podešavanja → Uređaji i servisi → Dodaj integraciju** i potražite **VIDAA Smart TV**.
3. Unesite lokalnu IP adresu televizora i kliknite na **Pošalji**.
4. Unesite **4-cifreni PIN kod** prikazan na ekranu televizora da biste dovršili podešavanje!

> [!IMPORTANT]
> **Uslov na televizoru: omogućite pametne / povezane servise**:  
> Televizor mora imati uključene **Povezane / pametne servise** i prihvaćene uslove korišćenja (`Podešavanja → Podrška / Sistem → Uslovi i odredbe / Pametni servisi`). Ako je ova opcija isključena, VIDAA OS će blokirati dijalog za 4-cifreni PIN tokom uparivanja.  
> *(Savet za privatnost: nakon uspešnog uparivanja, potpuno je bezbedno blokirati internet/WAN pristup televizoru na ruteru; lokalna kontrola u Home Assistant-u radi 100% oflajn).*

> [!TIP]
> **Dijagnostički test: provera zvaničnom mobilnom aplikacijom**:  
> Ako se 4-cifreni PIN ne pojavi ili uparivanje ne uspe, testirajte vezu pomoću zvanične **VIDAA** aplikacije ([Apple App Store za iOS](https://apps.apple.com/us/app/vidaa/id1526408639) ili [Google Play Store za Android](https://play.google.com/store/apps/details?id=com.universal.remote.multi)). Ako ni zvanična aplikacija ne može da se poveže, proverite da li su pametni servisi prihvaćeni na televizoru. *Obavezno prinudno zatvorite mobilnu aplikaciju pre uparivanja u Home Assistant-u da biste izbegli sukobe sesija!*

---

## 📺 Podržani brendovi i modeli televizora

Zvanična podrška za **bilo koji pametni TV ili projektor sa VIDAA OS sistemom** (uparivanje preko **4-cifrenog PIN koda na ekranu**):

- 📺 **Hisense** (serije U6, U7, U8, UX, A6, A7 — verzije U4 do U8, modeli od 2018. do 2026+)
- 📺 **Toshiba** (izdanja C350, M550, Z670 sa VIDAA sistemom)
- 📺 **Loewe** (serije We. SEE, stellar sa VIDAA OS)
- 📺 **Philips / TPV** (serije OLED, The One, PUS sa VIDAA OS)
- 📺 **Sharp, JVC, Schneider, Beko, Telefunken** i drugi licencirani partnerski brendovi
- 📽️ **TOPTRO** (prenosivi pametni projektori sa VIDAA OS)

---

## ✨ Glavne mogućnosti

- **100% lokalna kontrola u LAN mreži (`iot_class: local_push`)**: Bez zavisnosti od cloud-a, bez poziva ka spoljnim serverima i potpuna kompatibilnost sa izolovanim IoT VLAN-ovima (blokiran WAN saobraćaj).
- **Jednostavno otpremanje sertifikata iz pregledača**: Otpremite zvanične pakete (`.apk`/`.xapk`), PKCS#12 keystore (`.p12`/`.pfx`) ili `.pem` pakete direktno preko Home Assistant veb interfejsa uz izdvajanje u memoriji, automatsko dešifrovanje lozinki i prepoznavanje proizvođača bez konzolnih komandi ili Samba pristupa.
- **Platforma medijskog plejera (`media_player`)**: Uključivanje/isključivanje, kontrola jačine zvuka, izvori ulaza, biranje kanala, brzo pokretanje aplikacija, kontekstualna dugmad, **Pregledač medija** sa unapred podešenim TV kanalima uživo, **Pretraga medija** (`media_player.search_media`) i **UPnP `AVTransport` emitovanje** (`play_media` za HTTP URL-ove i `media-source://`).
- **Namenski virtuelni daljinski upravljač (`remote`)**: D-pad navigacija, numerička tastatura, dugmad menija/početnog ekrana, dugmad u boji i potpuno podesivo ponavljanje tastera.
- **Podešavanja zvuka (`select` i `number`)**: Režimi zvuka, bas i visoki tonovi (automatski otkriveni); profili ekvilajzera i audio izlaz.
- **Okidači uređaja (`device_trigger`)**: Izvorna podrška za `vidaa.turn_on` (pametne utičnice ili Wake-on-LAN) i UI okidači za **Aktivna aplikacija promenjena**, **Ulazni izvor promenjen**, **MQTT veza izgubljena** i **MQTT veza obnovljena**.
- **Opcioni dvosmerni MQTT most**: Izlaže normalizovano stanje i informacije o TV-u, **automatsko otkrivanje Home Assistant MQTT Discovery** (`mqtt_discovery`) i opcione komande daljinskog upravljanja preko Home Assistant MQTT integracije ([Vodič za MQTT most](../mqtt_bridge.md)).

---

## 📚 Biblioteka dokumentacije

| Vodič | Opis |
| :--- | :--- |
| 🔰 **[Vodič za početnike](../quick_start_beginners.md)** | Podešavanje za 2 minuta otpremanjem fajlova direktno iz pregledača. |
| ⚙️ **[Parametri i opcije](../parameters.md)** | Kompletna referenca svih polja za podešavanje i menija opcija. |
| ⚡ **[Podešavanja napajanja i pripravnosti](../power_and_standby_settings.md)** | Ponašanje u stanju pripravnosti, brzo uključivanje i sprečavanje gubitka tokena. |
| 📱 **[Lovelace kartice i kontrolne table](../lovelace_cards.md)** | Virtuelni daljinski upravljači, Button kartice i šabloni interfejsa. |
| 🛠️ **[Servisi i automatizacije](../services_and_automations.md)** | YAML recepti za bioskopski režim, nizove tastera i unos teksta. |
| 🔒 **[Napredno SSL podešavanje](../certificates.md)** | Prilagođeni PEM sertifikati, OpenSSL komande i validacija ključeva. |
| 🧪 **[CLI alati za dijagnostiku i testiranje](../cli_tools.md)** | Samostalni alati komandne linije (`scripts/test_client.py`, `scripts/diag.sh`). |
| 🩺 **[Rešavanje problema](../troubleshooting.md)** | Dijagnostika grešaka uparivanja, mrežnih problema i rešenja korak po korak. |
| 📡 **[Home Assistant MQTT most](../mqtt_bridge.md)** | Opciono dvosmerno objavljivanje MQTT stanja i daljinska kontrola za Node-RED i skripte. |
