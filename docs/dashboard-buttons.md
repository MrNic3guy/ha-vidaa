# Optional dashboard buttons

The integration can expose native Home Assistant button entities, without a
custom frontend, extra dependencies or new network connections.

1. Open Settings → Devices & services → VIDAA Smart TV (Hardened) → Configure.
2. Open the features and remote options (the menu names can depend on the
   language and Home Assistant version).
3. Enable **Dashboard buttons** and save. Reload the integration if necessary.
4. Open the TV's device page to find the new button entities. Add the buttons
   you want to any dashboard, script or automation. Individual entities can
   also be disabled in the Home Assistant entity registry.

The feature is off by default. It adds 18 remote shortcuts, including
navigation, Home, Menu, Back, OK, Info, Live TV, channel and playback keys.
App buttons are discovered from the TV's own app list, including apps reported
after startup. App launch uses the existing direct app launch command, not the
dedicated remote key. A maximum of 64 app shortcuts is created per loaded TV
entry. Missing or removed apps may not be available as buttons.

All buttons require a connected, authenticated and powered-on TV. Power,
volume, mute, source selection and the optional audio-only switch remain
available through their existing entities/actions. Button presses only report
MQTT command delivery; older firmware may ignore specific commands.

No dashboard is installed or modified automatically. The integration does not
fetch app icons or app URLs to create these buttons. App URLs are only forwarded
as launch metadata to the TV.
