# Home Assistant 2026.12.4 upgrade audit

Branch `2027` targets `ghcr.io/home-assistant/home-assistant:2026.12.4`. The running instance was reported as Core `2025.12.5`. The official container registry listed `2026.12.4` as stable at the time of this audit. A `2027.12.x` image had yet to be released. [Home Assistant container tags](https://github.com/home-assistant/core/pkgs/container/home-assistant/versions?filters%5Bversion_type%5D=tagged)

**Deployment is pending.** The image pin and variable patch are ready for a staging instance. Migrate the two shutter switches and Telegram before switching the production container. Check whether the two integrations with broken imports are enabled in the live instance.

## Changes on this branch

- Pin the root [Compose service](docker-compose.yml#L19) to `2026.12.4`.
- Fix both template inputs of `variable.set_variable`. Core's `Template.async_render` runs on the event loop and returns a value directly. Awaiting that value raises `TypeError`. The Python helper now leaves absent optional fields out of the service payload so validation accepts literal value updates. The patch keeps the YAML shape, `variable.*` entity IDs, service name, and `restore` option. Six checked-in packages define 18 variables. [Variable source](cfg/hass/custom_components/variable/__init__.py), [Core template API](https://github.com/home-assistant/core/blob/2026.12.4/homeassistant/helpers/template/__init__.py)
- Encrypt the Neolink configuration and the DNSCrypt certificate bundle in the branch tip. See the Git encryption check below.

## Fix before deploying

| Priority | Location | What to change and verify |
| --- | --- | --- |
| Required | [Shutter switches](cfg/hass/pkgs/lamps.yaml#L68) | Core removed legacy template switches in 2026.6. Move the two `platform: template` entries into a package-level `template:` list with a `switch:` block. Set `default_entity_id` to `switch.shutter11` and `switch.shutter12`. Use `state` for the existing inverted state expression. Preserve the inverse `turn_on` and `turn_off` actions and keep group and automation references pointing to the same entity IDs. Validate the YAML on a staging instance before operating either shutter. [2026.6 changelog](https://www.home-assistant.io/changelogs/core-2026.6/), [template switch documentation](https://www.home-assistant.io/integrations/template/#switch) |
| Required | [Telegram configuration](cfg/hass/configuration.yaml#L128) and [automation caller](cfg/hass/apps/apps.yaml#L551) | The target requires a Telegram Bot config entry and removed the legacy `notify` platform for Telegram. Set up or verify the polling bot and its chat subentries in the UI. Update `notify/telegram` callers to use `notify.send_message` with the actual notify entity, or `telegram_bot.send_message` where bot features are needed. Update the configured automation runner as well if its copy of the caller lives outside this checkout. Once the new path works, remove the YAML `telegram_bot` block and only the Telegram entry in `notify`. [2026.11 release notes](https://www.home-assistant.io/blog/2026/11/04/release-202611/), [Telegram Bot setup](https://www.home-assistant.io/integrations/telegram_bot/) |
| Required if enabled | [Accumulator](cfg/hass/custom_components/accumulator/__init__.py#L17) | Core no longer exports `async_track_state_change`. Replace both listener registrations with `async_track_state_change_event`. Adapt callbacks to take a single event and read `event.data` for `entity_id`, `old_state`, and `new_state`. Handle a missing old or new state and keep the unsubscribe callbacks tied to entity removal. Test accumulation and interval reset against a synthetic source sensor. No active YAML registration was found in this checkout. [Core event helpers](https://github.com/home-assistant/core/blob/2026.12.4/homeassistant/helpers/event.py) |
| Required if enabled | [Ping EN](cfg/hass/custom_components/ping_en/device_tracker.py#L25) | Its import of `gather_with_concurrency` fails in the target image. Prefer the built-in Ping integration if it covers the required tracking behavior. If keeping the fork, replace the helper with bounded `asyncio` concurrency and test timeout and error behavior. Reconcile its `icmplib==3.0` requirement with Core Ping's `3.0.4` if both are used. No active YAML registration was found in this checkout. [Core Ping manifest](https://github.com/home-assistant/core/blob/2026.12.4/homeassistant/components/ping/manifest.json) |

## Other custom integrations

The direct import scan covered 114 Python files across 17 manifests. It identified the two missing Core imports above. It did not exercise device connections, UI config entries, integration-private calls, or dependency installation on the production host. Check the live list under **Settings → Devices & services** to determine which config-entry integrations need a smoke test.

| Integrations | Check on staging |
| --- | --- |
| `mytasmota`, `mqtt_dnsmasq` | Confirm MQTT subscription, discovery where used, state recovery after reconnect, and a safe test command. `mytasmota` is used in multiple YAML packages, including lighting, irrigation, and climate. |
| `wb_irrigation`, `hebcal`, `cloudflare_dns`, `clicksend_tts_en` | These have YAML registrations. Check irrigation entities without opening valves, the calendar update, DNS integration startup and dependency resolution, and registration of the ClickSend notify actions. `cloudflare_dns` declares unpinned `requests` and `cloudflare` dependencies. Confirm the versions that load in the Python 3.14 target before choosing any pins. |
| `asusrouter`, `frigate`, `midea_ac_lan` | If installed, verify config-entry startup and device entities. `asusrouter` and `midea_ac_lan` pin different library versions from Core's `asuswrt` and `midea` integrations. Check resolution if the custom and built-in versions coexist. For Frigate, check MQTT, cameras, and media browsing. For Midea, check climate temperature units, targets, and state updates. |
| `solaredge_modbus_multi`, `tplink_router`, `tplink_v2`, `huawei_ws7200`, `duckdns_ipv4_ipv6` | If installed, check the appropriate device or endpoint and entity updates. SolarEdge declares lower bounds for Modbus dependencies, so record the resolved versions and verify inverter power, energy, and utility meters. |

### Work to do before a later 2027 release

- `asusrouter` uses deprecated `ATTR_CONNECTIONS` and `ATTR_IDENTIFIERS` in diagnostics redaction. Use the corresponding field names or structured `DeviceInfo` properties and verify diagnostics still redact identifiers. `frigate` uses deprecated `ATTR_MODEL` as a key in an internal dictionary. Replace it with a local key and update both the write and read sites. The target still exports these names through compatibility shims scheduled for removal in 2027.12. [Device info migration](https://contributors.home-assistant.io/blog/2026/11/10/device-info-constants/)
- `midea_ac_lan` uses deprecated concentration constants that Core schedules for removal in 2027.8. Use `UnitOfDensity.MICROGRAMS_PER_CUBIC_METER` and `UnitOfRatio.PARTS_PER_MILLION`. Migrate `ClimateEntity` temperature implementation properties to `native_*` before the 2027.11 removal and preserve device units. Core keeps these compatibility APIs in `2026.12.4`. [Core constants](https://github.com/home-assistant/core/blob/2026.12.4/homeassistant/const.py), [climate migration](https://contributors.home-assistant.io/blog/2026/10/08/climate-native-temperature/)

## Git encryption check

- `origin/master` stored `frigate/neolink.toml` as plaintext even though its attributes required `git-crypt`. The branch normalizes it through that filter.
- `origin/master` also stored `netdc/cfg/dnscrypt-proxy/localhost.pem` as plaintext. The bundle includes a private key and is referenced by the DNSCrypt configuration. An exact path rule now encrypts it on this branch.
- Encrypting these files on this branch leaves earlier copies in the existing remote history. If the camera credentials or DNSCrypt key are still active, rotate them and update the encrypted files as part of the deployment work.
- The local Git exclude for `a.json` is outside the commit. Report contents and verification output omit credentials and device addresses.

## Verification completed

- Pulled the official `2026.12.4` image and confirmed the Core version inside it. `docker compose config --quiet` accepted the Compose configuration.
- Reproduced the original variable template `TypeError` in a disposable instance with no network access. On the same image the patch passed template value and attribute updates, literal updates through the helper, zero as a value, and attribute replacement.
- Parsed all 114 custom integration Python files with the target image's Python and checked 923 direct Core imports against the tagged source. Verified the two missing imports and the compatibility shims in the running test image.

## Staging checklist

1. Apply the shutter and Telegram migrations with the staging instance's real entity IDs. Resolve the conditional import failures for integrations that are enabled.
2. With a disposable copy of the configuration and data, run Home Assistant's configuration check, start Core `2026.12.4`, and inspect Repairs and startup logs. Keep a backup of both the current configuration and its data before switching the production image.
3. Confirm `variable.set_variable` updates a literal value and a template value, merges or replaces attributes as requested, and retains restored values across a restart. Confirm the automation runner still calls the same service.
4. Confirm an expected shutter state transition, a Telegram test message, and the MQTT, climate, alarm, energy, and irrigation interactions used by the installation. Use a safe test entity or isolated device session for actuator checks.

The live instance was not accessed. Its config entries, startup logs, and physical devices were outside this audit.
