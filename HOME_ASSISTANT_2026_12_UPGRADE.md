# Home Assistant 2026.12.4 upgrade audit

Branch `2027` targets `ghcr.io/home-assistant/home-assistant:2026.12.4`. The running instance was reported as Core `2025.12.5`. The official container registry listed `2026.12.4` as stable at the time of this audit. A `2027.12.x` image had yet to be released. [Home Assistant container tags](https://github.com/home-assistant/core/pkgs/container/home-assistant/versions?filters%5Bversion_type%5D=tagged)

**Production decision: hold for staging.** The `mytasmota` fixes passed offline checks on both Core versions. The unused custom AsusRouter integration and the obsolete `map:` key are removed. The remaining `discovery:` warning, Telegram recipient, and real device behavior still need staging attention before switching the production container.

## Production issues after the upgrade

1. **Cloudflare DNS IPv4.** OpenWrt rejected the integration's method-list request with JSON-RPC `-32602`. A direct `session.login` and the authenticated `network.interface.dump` succeeded from Home Assistant. The configured Cloudflare A record exists and differs from the active public WAN IPv4. The local fix calls `session.login` directly. Verify that the A record matches after deploying the fix.
2. **Frigate sensors and driveway recordings.** Frigate recorded 28 person detections in two hours while all seven Home Assistant person-occupancy sensors stayed off. The broker returned retained availability and detection state, with no live stats or object messages observed in a 72-second sample. Trace the MQTT path during a known detection. The driveway main stream intermittently showed no video, and the recording watchdog repeatedly restarted FFmpeg. Its detection substream continued running.
3. **Variable state and attributes after a crash or restart.** AppDGo's heat-index apps wrote the five states directly about four seconds before the `variable` integration tried to register them. The early states lacked the YAML metadata, and Home Assistant rejected the entity registrations as duplicates. The restore snapshot held the other 13 variables and none of these five. The local `variable` fix takes ownership of those early states, registers `variable.set_variable` after the entities are ready, and preserves the YAML `friendly_name` and `unit_of_measurement: C` during updates and restore. An isolated test reproduced the startup race and checked recovery from both a saved checkpoint followed by abrupt exit and a clean restart.
4. **InfluxDB export to VictoriaMetrics.** Core 2026.12 removed YAML connection properties. The running instance now has an enabled InfluxDB 1.x entry for `hass_db`, and VictoriaMetrics received fresh Home Assistant sensor samples. The obsolete YAML connection stanza was removed from the branch. [InfluxDB setup](https://www.home-assistant.io/integrations/influxdb/)
5. **Midea connectivity and optional entities.** All four AC entities and configured LAN endpoints were reachable. The logs showed intermittent connection retries, mostly on `bedroom_ac` and `baseac1`. Three indoor humidity entities and the bedroom horizontal vane angle were `unknown` while the corresponding climate entities were available. Check the device's Wi-Fi connection if retries continue. Disable optional telemetry only after verifying that the model does not report it.

## Production fix list

1. **Keep the image and loader paired.** The [loader](cfg/hass/loader.py) now comes from the exact `2026.12.4` image with the same three-line `variable` exception that the previous loader applied to `2025.12.5`. Both matched pairs passed the variable and SQLite Recorder restart test. Keep the original `2025.12.5` loader with its image in the rollback checkout. Stock Core blocks the checked-in `variable` manifest. [Core loader](https://github.com/home-assistant/core/blob/2026.12.4/homeassistant/loader.py#L163)
2. **Confirm Telegram in the UI before deploying.** Verify the polling bot and its existing allowed chat in **Settings → Devices & services → Telegram bot**. Set the notify entity for that chat to `notify.telegram_home`, or point [the shared script](cfg/hass/scripts.yaml#L1) to its existing entity ID. Verify the separately maintained AppDGo callers use `script/telegram_notify`. [Telegram Bot setup](https://www.home-assistant.io/integrations/telegram_bot/#allowlisting-chat-ids-via-subentries)
3. **Verify `mytasmota` on the staging MQTT broker.** Local fixtures confirmed subscription cleanup, per-channel counter expiry and recovery, and safe handling of partial telemetry. Check broker reconnect and use a safe relay or test entity to confirm live command and state feedback. [Switch cleanup](cfg/hass/custom_components/mytasmota/switch.py#L226), [counter cleanup and watchdog](cfg/hass/custom_components/mytasmota/sensor.py#L226), [binary sensor cleanup](cfg/hass/custom_components/mytasmota/binary_sensor.py#L210)
4. **Address the remaining `discovery:` warning and stage the real configuration.** The obsolete `map:` key is removed. The warning-strict configuration check passed previously when both keys were removed in a disposable copy. Test Frigate recordings, Midea appliances, MQTT reconnect, the physical shutters, and Telegram. Rehearse rollback with the matching old image, loader, integration files, and data snapshot.

## Changes on this branch

- Pin the root [Compose service](docker-compose.yml#L19) to `2026.12.4`.
- Match the [Compose loader mount](docker-compose.yml#L31) to `2026.12.4` and preserve its existing `variable` exception.
- Fix both template inputs of `variable.set_variable`. Core's `Template.async_render` runs on the event loop and returns a value directly. Awaiting that value raises `TypeError`. The Python helper now leaves absent optional fields out of the service payload so validation accepts literal value updates. The patch keeps the YAML shape, `variable.*` entity IDs, service name, and `restore` option. Six checked-in packages define 18 variables. [Variable source](cfg/hass/custom_components/variable/__init__.py), [Core template API](https://github.com/home-assistant/core/blob/2026.12.4/homeassistant/helpers/template/__init__.py)
- Encrypt the Neolink configuration and the DNSCrypt certificate bundle in the branch tip. See the Git encryption check below.
- Remove `accumulator`, `ping_en`, `duckdns_ipv4_ipv6`, and `mqtt_dnsmasq`. The checked-in [NetDC dnsmasq hook](netdc/cfg/dnsmasq/dnsmasq.conf#L594) is commented out and no Home Assistant consumer was configured. The standalone DHCP-to-MQTT example is still present.
- Remove the unused custom AsusRouter integration and its obsolete dependency pin. Remove the top-level `map:` key from [Home Assistant configuration](cfg/hass/configuration.yaml).
- Fix `mytasmota` subscription cleanup for switch, binary sensor, and counter entities. Counters now expire after their configured timeout and recover on the next valid reading, including an unchanged value. Packets missing the configured channel are ignored.
- Move the shutter switches to modern template entities with the same entity IDs and inverse relay actions. Move Telegram notifications to a shared script that calls `notify.send_message` for the configured Telegram notify entity.
- Remove the legacy AppDaemon application files, configuration, and disabled Compose block. AppDGo remains the automation service in Compose.
- Sync Frigate to `5.16.0` and Midea AC LAN to `2026.12.0`. The Frigate profile selector and LLM support and the Midea refrigerator door fixes are present in the upstream tags. Exclude Midea's runtime account store from Git.

## Fix before deploying

| Priority | Location | What to change and verify |
| --- | --- | --- |
| Verify on staging | [Shutter switches](cfg/hass/pkgs/lamps.yaml#L68) | Confirm `switch.shutter11` and `switch.shutter12` appear with the same IDs and operate the expected relays. Their group and automation references are unchanged. [2026.6 changelog](https://www.home-assistant.io/changelogs/core-2026.6/), [template switch documentation](https://www.home-assistant.io/integrations/template/#switch) |
| Required | [Telegram script](cfg/hass/scripts.yaml#L1) | Match `notify.telegram_home` to the correct allowed chat and send a test message from staging. Core removed the legacy YAML notifier. The ClickSend and ClickSend TTS entries remain in the configuration. [2026.11 release notes](https://www.home-assistant.io/blog/2026/11/04/release-202611/), [Telegram Bot setup](https://www.home-assistant.io/integrations/telegram_bot/) |

## Other custom integrations

Twelve integrations remain. The preceding offline run included all twelve and the subsequently removed AsusRouter integration. The ClickSend action reached a test transport and `wb_irrigation` created three sensors. The legacy Huawei and TP-Link tracker fixture produced two tracker entities from simulated router responses. `variable` passed separately with the matching loader. These checks did not connect to devices, submit real configuration entries, or exercise the production automation runner.

| Integrations | Check on staging |
| --- | --- |
| `mytasmota` | Confirm MQTT subscription, discovery where used, state recovery after reconnect, and a safe test command. It is used in multiple YAML packages, including lighting, irrigation, and climate. |
| `wb_irrigation`, `hebcal`, `cloudflare_dns`, `clicksend_tts_en` | These have YAML registrations. Check irrigation entities without opening valves, the calendar update, DNS integration startup and dependency resolution, and registration of the ClickSend notify actions. `cloudflare_dns` declares unpinned `requests` and `cloudflare` dependencies. Confirm the versions that load in the Python 3.14 target before choosing any pins. |
| `frigate`, `midea_ac_lan` | Their setup flows passed locally. For Frigate, verify MQTT, cameras, profiles, and recordings. For Midea, verify the migrated entries, climate units, setpoints, readings, and any shared cloud account. |
| `solaredge_modbus_multi`, `tplink_router`, `tplink_v2`, `huawei_ws7200` | If installed, check the appropriate device or endpoint and entity updates. SolarEdge declares lower bounds for Modbus dependencies, so record the resolved versions and verify inverter power, energy, and utility meters. |

### Work to do before a later 2027 release

- `huawei_ws7200` and `tplink_v2` use legacy YAML device trackers. If used, move them to modern config-entry tracker entities before Core `2027.5`, preserving entity IDs and presence behavior. [Legacy device tracker removal](https://contributors.home-assistant.io/blog/2026/04/20/legacy-device-tracker-deprecation/)
- `frigate` uses deprecated `ATTR_MODEL` as a key in an internal dictionary. Replace it with a local key and update both the write and read sites before the compatibility shim is removed in 2027.12. [Device info migration](https://contributors.home-assistant.io/blog/2026/11/10/device-info-constants/)
- The synced `midea_ac_lan` release already uses the new concentration units and native climate temperature properties on `2026.12.4`. Verify reported units and setpoints against the devices. [Core constants](https://github.com/home-assistant/core/blob/2026.12.4/homeassistant/const.py), [climate migration](https://contributors.home-assistant.io/blog/2026/10/08/climate-native-temperature/)

## Package and upstream release review

Latest releases checked on 2026-12-30. Installed versions are from the disposable `2026.12.4` test image. The Frigate and Midea rows reflect the synced releases. Other dependency updates remain separate staging candidates.

| Integration | Tested package → latest public package | What to do |
| --- | --- | --- |
| `midea_ac_lan` | `midea-lan` `2026.12.0`, alongside Core `midea-local` `15.5.0` | Synced to upstream `v2026.12.0`. The synthetic migration preserved the entity ID and moved fixture cloud credentials to the shared account store. Both the custom integration and built-in Midea imported in the same image. Back up production data before migrating and verify the actual appliances afterward. [Upstream release](https://github.com/wuwentao/midea_ac_lan/releases/tag/v2026.12.0), [package](https://pypi.org/project/midea-lan/) |
| `frigate` | `hass-web-proxy-lib` `0.0.8` and `titlecase` `2.4.1` | Synced to upstream `v5.16.0` and passed local imports, setup, and config-flow checks. The release requires Core `2026.3+`; keep the previous integration files with the `2025.12.5` rollback image. Test cameras and MQTT against the actual server on staging. [Upstream release](https://github.com/blakeblackshear/frigate-hass-integration/releases/tag/v5.16.0), [proxy package](https://pypi.org/project/hass-web-proxy-lib/), [titlecase](https://pypi.org/project/titlecase/) |
| `solaredge_modbus_multi` | `modbus-connection` `4.12.8` → `4.12.9`; `tmodbus` `1.1.0` is current | The checked-in `4.0.15` matches the current upstream release number, whose supported minimum is Core `2025.11`. Retain the tested dependency pair for the first staging run and test the newer patch against your inverter before changing the resolved version. [Upstream release](https://github.com/WillCodeForCats/solaredge-modbus-multi/releases/tag/v4.0.15), [modbus-connection](https://pypi.org/project/modbus-connection/), [tmodbus](https://pypi.org/project/tmodbus/) |
| `tplink_router` | `tplinkrouterc6u` `5.9.1` → `5.50.0` | Upstream integration `v2.55.0` pairs with `5.49.0` and requires Core `2026.9+`. Test the whole release and the router model together after the dual-version rollout. [Upstream release](https://github.com/AlexandrErohin/home-assistant-tplink-router/releases/tag/v2.55.0), [package](https://pypi.org/project/tplinkrouterc6u/) |
| `cloudflare_dns`, `hebcal`, `clicksend_tts_en` | `cloudflare` `5.11.0` and `requests` `2.34.2` are current | The target's tested versions loaded. Keep `requests` aligned with each Core image's constraints. Verify provider authentication and behavior from staging using the real configuration. [Cloudflare package](https://pypi.org/project/cloudflare/), [Requests package](https://pypi.org/project/requests/) |

## Git encryption check

- `origin/master` stored `frigate/neolink.toml` as plaintext even though its attributes required `git-crypt`. The branch normalizes it through that filter.
- `origin/master` also stored `netdc/cfg/dnscrypt-proxy/localhost.pem` as plaintext. The bundle includes a private key and is referenced by the DNSCrypt configuration. An exact path rule now encrypts it on this branch.
- Encrypting these files on this branch leaves earlier copies in the existing remote history. If the camera credentials or DNSCrypt key are still active, rotate them and update the encrypted files as part of the deployment work.
- The local Git exclude for `a.json` is outside the commit. Report contents and verification output omit credentials and device addresses.

## Verification completed

- Pulled the official `2026.12.4` image and confirmed the Core version inside it. `docker compose config --quiet` accepted the Compose configuration.
- Reproduced the original variable template `TypeError` in a disposable instance with no network access. On the same image the patch passed template value and attribute updates, literal updates through the helper, zero as a value, and attribute replacement.
- Parsed all 114 custom integration Python files in the initial audit with the target image's Python and checked 923 direct Core imports against the tagged source. Verified the missing imports and the compatibility shims in the running test image.
- Compared the previous loader to the exact official `2025.12.5` image. Its only difference was the existing three-line `variable` exception. Carried the same change onto the exact official `2026.12.4` loader. With the matching loader on each image, an isolated normal startup loaded `variable`, SQLite Recorder stored an updated value, and the entity restored that value after restart.
- On both official images, Home Assistant created `switch.shutter11` and `switch.shutter12` and operated simulated relays in the original inverted direction. The shared Telegram script routed a message with and without a title to a simulated notify entity. No physical shutter moved and no Telegram message was sent by the tests.
- Tested the humidity app's notification routing with legacy service aliases and a separate optional destination. The existing full humidity suite stops at a missing `base_sensor` fixture, which also fails at the branch's original code.
- Rechecked 111 Python modules across the 13 integrations present before AsusRouter removal. Eleven integrations passed local setup and the Huawei and TP-Link legacy platforms each created a synthetic tracker entity. The five config-flow integrations opened their forms or menus, and a separate fixture confirmed the Midea migration.
- Retested the fixed `mytasmota` component on Core `2025.12.5` and `2026.12.4`. Both passed simulated relay commands, binary inputs, counter expiry and recovery, invalid or missing channels, and teardown of all 12 registered MQTT callbacks and the watchdog timers.
- The earlier warning-strict configuration check failed on `map:` and `discovery:`. Removing just those two keys from a disposable copy made it pass. The branch now removes `map:`; `discovery:` is still configured.

## Staging checklist

1. Verify the Telegram notify entity configured in the shared script and check the live configuration for local overrides of the removed integrations.
2. With a disposable copy of the configuration and data, run Home Assistant's configuration check, start Core `2026.12.4`, and inspect Repairs and startup logs. Keep a backup of both the current configuration and its data before switching the production image.
3. Confirm `variable.set_variable` updates a literal value and a template value, merges or replaces attributes as requested, and retains restored values across a restart. Confirm the automation runner still calls the same service.
4. Confirm an expected shutter state transition, a Telegram test message, and the MQTT, climate, alarm, energy, and irrigation interactions used by the installation. Use a safe test entity or isolated device session for actuator checks.

The original offline audit excluded the live config entries, startup logs, and physical devices. The production checks are listed above.
