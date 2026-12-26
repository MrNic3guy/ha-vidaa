# Integração VIDAA Smart TV para Home Assistant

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
  <a href="README.pt.md"><img src="https://img.shields.io/badge/🇵🇹_Português-blue?style=flat-square" alt="Português"></a>
  <a href="README.pt-BR.md"><img src="https://img.shields.io/badge/🇧🇷_Português_(BR)-gray?style=flat-square" alt="Português (BR)"></a>
  <a href="README.sr.md"><img src="https://img.shields.io/badge/🇷🇸_Српски-gray?style=flat-square" alt="Српски"></a>
  <a href="README.sr-Latn.md"><img src="https://img.shields.io/badge/🇷🇸_Srpski-gray?style=flat-square" alt="Srpski"></a>
</p>

[![HACS](https://img.shields.io/badge/HACS-Default-orange.svg)](https://github.com/hacs/default)
[![Documentation](https://img.shields.io/badge/docs-stevene.enuff.com-blue.svg)](https://stevene.enuff.com/vidaa)
[![GitHub Release](https://img.shields.io/github/v/release/stevene1919/vidaa)](https://github.com/stevene1919/vidaa/releases)

Uma integração nativa do Home Assistant para televisores inteligentes e projetores com **VIDAA OS** (Hisense, Toshiba, Loewe, Philips, Sharp, JVC, TOPTRO e marcas parceiras).

Liga-se **diretamente** ao broker MQTT interno da TV (porta TLS `36669`) através de certificados de cliente, oferecendo atualizações push locais instantâneas, controlo de reprodução multimédia, abertura de aplicações, Wake-on-LAN e navegação remota virtual sem necessidade de pontes externas ou serviços na nuvem.

---

## 🔰 Início Rápido (Guia para Principiantes)

A configuração da sua TV demora menos de 2 minutos em 3 passos simples:

### 1️⃣ Instalação através do Marketplace (HACS)
Clique no botão abaixo (ou procure **VIDAA Smart TV** em Marketplace (HACS) → Integrações → Transferir):

[![Abrir Marketplace (HACS)](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=stevene1919&repository=vidaa&category=integration)

### 2️⃣ Certificados de Cliente (Carregamento em 1 Clique no Navegador ou Colocação Manual)
As TVs VIDAA requerem TLS mútuo na porta 36669.
- **✨ Carregamento em 1 Clique no Navegador (Recomendado):** Durante a configuração inicial, o Home Assistant verifica automaticamente a presença de certificados. Se não forem encontrados, basta carregar o pacote oficial da aplicação (`.apk` ou `.xapk`), um keystore PKCS#12 (`client_mobile_android.p12`, `El.p12`, `3R.p12`, `toshiba.p12`) ou um ficheiro `.pem` combinado diretamente a partir do navegador. O Home Assistant extrairá, desencriptará e guardará os certificados de forma totalmente automática.
- **Colocação Manual e Caminhos Personalizados:** Em alternativa, pode colocar os ficheiros `client_mobile_android.p12`, `El.p12`, `3R.p12` ou `hisense.crt` + `hisense.key` no diretório `/config/ssl/` (deteção automática), ou selecionar a opção para introduzir caminhos personalizados no assistente de configuração.

> [!TIP]
> **Precisa de um guia passo a passo com capturas de ecrã?**  
> Consulte o **[Guia de Início Rápido para Principiantes](../quick_start_beginners.md)** (para comandos OpenSSL avançados e chaves PEM personalizadas, consulte o [Guia Avançado de SSL](../certificates.md)).

### 3️⃣ Emparelhar com o PIN no Ecrã
1. Reinicie o Home Assistant (`Definições` → `Sistema` → `Reiniciar`).
2. Aceda a **Definições → Dispositivos e Serviços → Adicionar Integração** e procure **VIDAA Smart TV**.
3. Introduza o endereço IP local da sua TV e clique em **Submeter**.
4. Introduza o **código PIN de 4 dígitos** apresentado no ecrã da TV para concluir a configuração!

> [!IMPORTANT]
> **Requisito da TV: ativar serviços inteligentes / ligados**:  
> A TV tem de ter os **Serviços Ligados / Inteligentes** ativados e os termos de utilização aceites (`Definições → Suporte / Sistema → Termos e Condições / Serviços Inteligentes`). Se esta opção estiver desativada, o VIDAA OS bloqueará a caixa de diálogo do PIN de 4 dígitos durante o emparelhamento.  
> *(Dica de privacidade: após concluir o emparelhamento, é totalmente seguro bloquear o acesso à Internet/WAN da TV no seu router; o controlo local no Home Assistant funciona 100% offline).*

> [!TIP]
> **Teste de diagnóstico: verificação com a aplicação móvel oficial**:  
> Se o PIN de 4 dígitos não aparecer ou o emparelhamento falhar, teste a ligação utilizando a aplicação oficial **VIDAA** ([Apple App Store para iOS](https://apps.apple.com/us/app/vidaa/id1526408639) ou [Google Play Store para Android](https://play.google.com/store/apps/details?id=com.universal.remote.multi)). Se a aplicação oficial também não se ligar, verifique a aceitação dos serviços inteligentes na TV. *Lembre-se de forçar o fecho completo da aplicação móvel antes de emparelhar no Home Assistant para evitar conflitos de sessão!*

---

## 📺 Marcas e Modelos de TV Compatíveis

Suporte oficial para **qualquer TV inteligente ou projetor com VIDAA OS** (emparelhamento através de **PIN de 4 dígitos no ecrã**):

- 📺 **Hisense** (séries U6, U7, U8, UX, A6, A7 — versões U4 a U8, modelos de 2018 a 2026+)
- 📺 **Toshiba** (edições C350, M550, Z670 com VIDAA)
- 📺 **Loewe** (séries We. SEE, stellar com VIDAA OS)
- 📺 **Philips / TPV** (séries OLED, The One, PUS com VIDAA OS)
- 📺 **Sharp, JVC, Schneider, Beko, Telefunken** e outras marcas parceiras licenciadas
- 📽️ **TOPTRO** (projetores inteligentes portáteis com VIDAA OS)

---

## ✨ Principais Funcionalidades

- **Controlo 100% Local na Rede LAN (`iot_class: local_push`)**: Sem dependências da nuvem, sem chamadas a servidores externos e compatibilidade total com VLANs IoT isoladas (tráfego WAN bloqueado).
- **Carregamento Conveniente de Certificados pelo Navegador**: Carregue pacotes oficiais (`.apk`/`.xapk`), keystores PKCS#12 (`.p12`/`.pfx`) ou pacotes `.pem` diretamente na interface web do Home Assistant com extração em memória, desencriptação automática de palavras-passe e deteção de fabricante sem comandos de consola nem Samba.
- **Plataforma Media Player (`media_player`)**: Ligar/desligar, controlo de volume, fontes de entrada, sintonia de canais, abertura rápida de aplicações, botões contextuais, **Explorador Multimédia** com predefinições de canais de TV em direto, **Pesquisa Multimédia** (`media_player.search_media`) e **transmissão UPnP `AVTransport`** (`play_media` para URLs HTTP e `media-source://`).
- **Comando Remoto Virtual Dedicado (`remote`)**: Navegação com D-pad, teclado numérico, botões de menu/início, botões de cores e repetição de teclas totalmente configurável.
- **Ajustes de Som (`select` e `number`)**: Modos de som, graves e agudos (detetados automaticamente); perfis de equalização e saída de áudio.
- **Acionadores de Dispositivo (`device_trigger`)**: Suporte nativo para `vidaa.turn_on` (tomadas inteligentes ou Wake-on-LAN) e acionadores de interface para **Aplicação ativa alterada**, **Fonte de entrada alterada**, **Ligação MQTT perdida** e **Ligação MQTT restabelecida**.
- **Ponte MQTT Bidirecional Opcional**: Expõe o estado e a informação normalizados da TV, **descoberta automática MQTT do Home Assistant** (`mqtt_discovery`) e comandos opcionais de controlo remoto através da integração MQTT do Home Assistant ([Guia da Ponte MQTT](../mqtt_bridge.md)).

---

## 📚 Biblioteca de Documentação

| Guia | Descrição |
| :--- | :--- |
| 🔰 **[Guia de Início para Principiantes](../quick_start_beginners.md)** | Configuração em 2 minutos ao carregar ficheiros pelo navegador. |
| ⚙️ **[Parâmetros e Opções](../parameters.md)** | Referência completa de todos os campos de configuração e menus de opções. |
| ⚡ **[Definições de Energia e Modo de Espera](../power_and_standby_settings.md)** | Comportamento do modo de espera, arranque rápido e prevenção de perda de tokens. |
| 📱 **[Cartões e Painéis Lovelace](../lovelace_cards.md)** | Comandos virtuais, Button Cards e modelos de interface de utilizador. |
| 🛠️ **[Serviços e Automatizações](../services_and_automations.md)** | Receitas YAML para modos de cinema, sequências de teclas e introdução de texto. |
| 🔒 **[Configuração Avançada de SSL](../certificates.md)** | Certificados PEM personalizados, comandos OpenSSL e validação de chaves. |
| 🧪 **[Ferramentas de Diagnóstico e Testes CLI](../cli_tools.md)** | Utilitários autónomos de linha de comandos (`scripts/test_client.py`, `scripts/diag.sh`). |
| 🩺 **[Resolução de Problemas](../troubleshooting.md)** | Diagnóstico de erros de emparelhamento, falhas de rede e soluções passo a passo. |
| 📡 **[Ponte MQTT do Home Assistant](../mqtt_bridge.md)** | Publicação de estado MQTT bidirecional opcional e controlo remoto para Node-RED e scripts. |
