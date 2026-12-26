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
  <a href="README.pt.md"><img src="https://img.shields.io/badge/🇵🇹_Português-gray?style=flat-square" alt="Português"></a>
  <a href="README.pt-BR.md"><img src="https://img.shields.io/badge/🇧🇷_Português_(BR)-blue?style=flat-square" alt="Português (BR)"></a>
  <a href="README.sr.md"><img src="https://img.shields.io/badge/🇷🇸_Српски-gray?style=flat-square" alt="Српски"></a>
  <a href="README.sr-Latn.md"><img src="https://img.shields.io/badge/🇷🇸_Srpski-gray?style=flat-square" alt="Srpski"></a>
</p>

[![HACS](https://img.shields.io/badge/HACS-Default-orange.svg)](https://github.com/hacs/default)
[![Documentation](https://img.shields.io/badge/docs-stevene.enuff.com-blue.svg)](https://stevene.enuff.com/vidaa)
[![GitHub Release](https://img.shields.io/github/v/release/stevene1919/vidaa)](https://github.com/stevene1919/vidaa/releases)

Uma integração nativa do Home Assistant para smart TVs e projetores com **VIDAA OS** (Hisense, Toshiba, Loewe, Philips, Sharp, JVC, TOPTRO e marcas parceiras).

Conecta-se **diretamente** ao broker MQTT interno da TV (porta TLS `36669`) usando certificados de cliente, oferecendo atualizações push locais instantâneas, controle de reprodução de mídia, abertura de aplicativos, Wake-on-LAN e navegação por controle remoto virtual sem necessidade de pontes externas ou serviços na nuvem.

---

## 🔰 Início Rápido (Guia para Iniciantes)

A configuração da sua TV leva menos de 2 minutos em 3 passos simples:

### 1️⃣ Instalação via Marketplace (HACS)
Clique no botão abaixo (ou pesquise **VIDAA Smart TV** em Marketplace (HACS) → Integrações → Baixar):

[![Abrir Marketplace (HACS)](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=stevene1919&repository=vidaa&category=integration)

### 2️⃣ Certificados de Cliente (Envio em 1 Clique pelo Navegador ou Instalação Manual)
TVs VIDAA exigem TLS mútuo na porta 36669.
- **✨ Envio em 1 Clique pelo Navegador (Recomendado):** Durante a configuração inicial, o Home Assistant verifica automaticamente se há certificados. Caso não encontre, basta enviar o pacote oficial do aplicativo (`.apk` ou `.xapk`), um keystore PKCS#12 (`client_mobile_android.p12`, `El.p12`, `3R.p12`, `toshiba.p12`) ou um arquivo `.pem` combinado diretamente pelo navegador. O Home Assistant extrairá, descriptografará e salvará os certificados automaticamente.
- **Instalação Manual e Caminhos Personalizados:** Como alternativa, você pode colocar os arquivos `client_mobile_android.p12`, `El.p12`, `3R.p12` ou `hisense.crt` + `hisense.key` no diretório `/config/ssl/` (detecção automática), ou selecionar a opção para informar caminhos personalizados no assistente de configuração.

> [!TIP]
> **Precisa de um guia passo a passo com capturas de tela?**  
> Confira o **[Guia de Início Rápido para Iniciantes](../quick_start_beginners.md)** (para comandos OpenSSL avançados e chaves PEM personalizadas, consulte o [Guia Avançado de SSL](../certificates.md)).

### 3️⃣ Parear com o PIN na Tela
1. Reinicie o Home Assistant (`Configurações` → `Sistema` → `Reiniciar`).
2. Acesse **Configurações → Dispositivos e Serviços → Adicionar Integração** e procure por **VIDAA Smart TV**.
3. Digite o endereço IP local da sua TV e clique em **Enviar**.
4. Digite o **código PIN de 4 dígitos** exibido na tela da TV para concluir a configuração!

> [!IMPORTANT]
> **Requisito da TV: ativar serviços inteligentes / conectados**:  
> A TV precisa estar com os **Serviços Conectados / Inteligentes** ativados e os termos de uso aceitos (`Configurações → Suporte / Sistema → Termos e Condições / Serviços Inteligentes`). Se essa opção estiver desativada, o VIDAA OS bloqueará a caixa de diálogo do PIN de 4 dígitos durante o pareamento.  
> *(Dica de privacidade: após concluir o pareamento, é totalmente seguro bloquear o acesso à Internet/WAN da TV no seu roteador; o controle local no Home Assistant funciona 100% offline).*

> [!TIP]
> **Teste de diagnóstico: verificação com o aplicativo oficial**:  
> Se o PIN de 4 dígitos não aparecer ou o pareamento falhar, teste a conexão usando o aplicativo oficial **VIDAA** ([Apple App Store para iOS](https://apps.apple.com/us/app/vidaa/id1526408639) ou [Google Play Store para Android](https://play.google.com/store/apps/details?id=com.universal.remote.multi)). Se o aplicativo oficial também não conectar, verifique a aceitação dos serviços inteligentes na TV. *Lembre-se de forçar o encerramento do aplicativo no celular antes de parear no Home Assistant para evitar conflitos de sessão!*

---

## 📺 Marcas e Modelos de TV Compatíveis

Suporte oficial para **qualquer smart TV ou projetor com VIDAA OS** (pareamento via **PIN de 4 dígitos na tela**):

- 📺 **Hisense** (séries U6, U7, U8, UX, A6, A7 — versões U4 a U8, modelos de 2018 a 2026+)
- 📺 **Toshiba** (edições C350, M550, Z670 com VIDAA)
- 📺 **Loewe** (séries We. SEE, stellar com VIDAA OS)
- 📺 **Philips / TPV** (séries OLED, The One, PUS com VIDAA OS)
- 📺 **Sharp, JVC, Schneider, Beko, Telefunken** e outras marcas parceiras licenciadas
- 📽️ **TOPTRO** (projetores inteligentes portáteis com VIDAA OS)

---

## ✨ Principais Recursos

- **Controle 100% Local na Rede LAN (`iot_class: local_push`)**: Sem dependências de nuvem, sem chamadas a servidores externos e compatibilidade total com VLANs IoT isoladas (tráfego WAN bloqueado).
- **Envio Prático de Certificados pelo Navegador**: Envie pacotes oficiais (`.apk`/`.xapk`), keystores PKCS#12 (`.p12`/`.pfx`) ou pacotes `.pem` diretamente pela interface web do Home Assistant com extração em memória, descriptografia automática de senhas e detecção de fabricante sem comandos no terminal ou Samba.
- **Plataforma Media Player (`media_player`)**: Ligar/desligar, controle de volume, fontes de entrada, sintonia de canais, abertura rápida de apps, botões contextuais, **Navegador de Mídia** com predefinições de canais de TV ao vivo, **Busca de Mídia** (`media_player.search_media`) e **transmissão UPnP `AVTransport`** (`play_media` para URLs HTTP e `media-source://`).
- **Controle Remoto Virtual Dedicado (`remote`)**: Navegação por D-pad, teclado numérico, botões de menu/início, botões coloridos e repetição de teclas totalmente configurável.
- **Controles de Som (`select` e `number`)**: Modos de som, graves e agudos (detectados automaticamente); perfis de equalização e saída de áudio.
- **Gatilhos de Dispositivo (`device_trigger`)**: Suporte nativo para `vidaa.turn_on` (tomadas inteligentes ou Wake-on-LAN) e gatilhos de interface para **Aplicativo ativo alterado**, **Fonte de entrada alterada**, **Conexão MQTT perdida** e **Conexão MQTT restaurada**.
- **Ponte MQTT Bidirecional Opcional**: Expõe o estado e as informações normalizadas da TV, **descoberta automática MQTT do Home Assistant** (`mqtt_discovery`) e comandos opcionais de controle remoto através da integração MQTT do Home Assistant ([Guia da Ponte MQTT](../mqtt_bridge.md)).

---

## 📚 Biblioteca de Documentação

| Guia | Descrição |
| :--- | :--- |
| 🔰 **[Guia de Início para Iniciantes](../quick_start_beginners.md)** | Configuração em 2 minutos enviando arquivos direto pelo navegador. |
| ⚙️ **[Parâmetros e Opções](../parameters.md)** | Referência completa de todos os campos de configuração e menus de opções. |
| ⚡ **[Configurações de Energia e Stand-by](../power_and_standby_settings.md)** | Comportamento do modo de espera, inicialização rápida e prevenção de perda de tokens. |
| 📱 **[Cartões e Painéis Lovelace](../lovelace_cards.md)** | Controles remotos virtuais, Button Cards e modelos de interface. |
| 🛠️ **[Serviços e Automações](../services_and_automations.md)** | Receitas YAML para modo cinema, sequências de teclas e digitação de texto. |
| 🔒 **[Configuração Avançada de SSL](../certificates.md)** | Certificados PEM personalizados, comandos OpenSSL e validação de chaves. |
| 🧪 **[Ferramentas de Diagnóstico e Testes CLI](../cli_tools.md)** | Utilitários independentes de linha de comando (`scripts/test_client.py`, `scripts/diag.sh`). |
| 🩺 **[Solução de Problemas](../troubleshooting.md)** | Diagnóstico de erros de pareamento, falhas de rede e soluções passo a passo. |
| 📡 **[Ponte MQTT do Home Assistant](../mqtt_bridge.md)** | Publicação opcional de estado MQTT bidirecional e controle remoto para Node-RED e scripts. |
