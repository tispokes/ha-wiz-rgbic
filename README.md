<picture>
  <source media="(prefers-color-scheme: dark)" srcset="custom_components/wiz_segments/brand/dark_icon@2x.png">
  <img align="right" src="custom_components/wiz_segments/brand/icon@2x.png" width="108" height="108" alt="WiZ lettering inside a ring of eight colored segments">
</picture>

# WiZ Fairy Lights – 8-Segment Shifting Color Loop

> **AI-generated content**
>
> The maintainer used **GPT-6.3 Astra** to generate this project's integration code, tests, documentation, examples, and workflows from their specifications, reference scripts, and calibration data. An AI image generator created the project icons.
>
> The bundled [pywizlight library](THIRD_PARTY.md#pywizlight) is third-party software and retains its original attribution and MIT license.

Control a moving rainbow on your WiZ RGBIC Fairy Lights from Home Assistant. By default, **segment 1 stays white** while the colors travel from segment 2 toward segment 8. Use the separate light for segment 1 to pick a color, mix warm and cold white, or turn that segment off without interrupting the other seven.

[Installation](#installation) | [Dashboard card](beispiele/05_dashboard_en.yaml) | [German manual](HANDBUCH.md) | [Changelog](CHANGELOG.md) | [Report an issue](https://github.com/tispokes/ha-wiz-rgbic/issues)

> **Before you start:** This unofficial integration writes segment patterns to **slot 256 only**. Starting the loop or sending a static pattern can replace anything stored in that slot. Turning on segment 1 when the string is off also writes a complete frame. Adding the integration only reads the device state. The light does not reliably report individual segment colors, so the previous pattern cannot be backed up automatically.

## How the loop moves

The animated segments start 15 degrees apart on the hue wheel. Every half second, Home Assistant subtracts 10 degrees from each hue. This moves the colors toward the higher segment numbers. With these defaults, red travels from segment 2 to segment 8 in about 4.5 seconds and the pattern repeats every 18 seconds.

Home Assistant generates the frames locally. The string does not run the animation on its own. You can pause the loop to keep the last frame on display.

## Requirements

- **Reference device:** WiZ RGBIC Fairy Lights, 20 m, eight addressable segments. The reference module is `ESP25_MHORGB_01`, firmware `1.39.4`. Other models and firmware versions are unverified.
- **Home Assistant Core:** targets 2025.11 or later. The light needs local communication enabled and must be reachable from Home Assistant over UDP port `38899`.
- **One active controller:** the built-in WiZ integration can stay installed. Pause other scripts or automations that send color commands to the same string.

## Installation

### Marketplace or HACS

Copy the **repository URL**, not a link to a release or ZIP file:

```text
https://github.com/tispokes/ha-wiz-rgbic
```

- **Home Assistant 2026.11 and later:** Open [Settings > Marketplace](https://www.home-assistant.io/integrations/marketplace/), choose **Add from link**, connect GitHub if prompted, and paste the URL. Select **Integration** if asked, then install the project.
- **Earlier versions with HACS:** Open [HACS > Custom repositories](https://www.hacs.xyz/docs/faq/custom_repositories/) from the three-dot menu. Add the URL as an **Integration**, then find **WiZ Fairy Lights** in HACS and download it.

Follow any restart prompt. For updates, back up your configuration and any custom library profiles first. Do not manage a second manual copy of the same integration.

### Manual installation

1. Download **Source code (zip)** from [Releases](https://github.com/tispokes/ha-wiz-rgbic/releases) or select a [tag](https://github.com/tispokes/ha-wiz-rgbic/tags).
2. Extract the archive. Copy only `custom_components/wiz_segments` into your Home Assistant configuration directory, including `_vendor`, `brand`, and `translations`.
3. Check that the resulting path is `custom_components/wiz_segments/manifest.json` relative to your configuration directory. Restart Home Assistant. No `configuration.yaml` entry is required.

## First run

1. Go to **Settings > Devices & services > Add integration** and search for **WiZ Fairy Lights**.
2. Enter the string's local IPv4 address. For the reference string, select **8** segments and keep the bundled **pywizlight PR #220** profile.
3. Open the new device and note its entity IDs. Replace the example IDs containing `abc123` throughout the YAML, including button targets. Use the light created by `wiz_segments`, not the built-in WiZ light.
4. Select the `colorloop` effect on the main light, or run this action in **Developer tools > Actions**:

```yaml
action: wiz_segments.start_gradient
target:
  entity_id: light.wiz_rgbic_abc123
data:
  speed: 10
  spacing: 15
  interval: 0.5
```

| Control | Default | What it changes |
| --- | --- | --- |
| `speed` | 10 | Hue shift per frame in degrees. A larger step moves the colors faster. |
| `spacing` | 15 | Hue difference in degrees between adjacent segments. |
| `interval` | 0.5 | Seconds between frame starts. A shorter interval sends more packets. |

## Continuous playback

Start the loop once. **There is no duration or cycle limit.** Home Assistant keeps the same animation worker running through temporary network errors. A missing status reply skips a frame rather than stopping the effect. Repeated errors trigger automatic retries with a delay of up to eight seconds between attempts. A disconnected light can hold its last frame until communication returns.

- Before sending again, the integration checks the light's identity, power, and reported scene. It sends a fresh frame, never another power-on command. If the string still reports slot 256 but some write acknowledgments are lost, the loop keeps advancing without replaying stale frames.
- An off or conflicting scene report immediately suspends writes. A second read checks the report before the loop ends. The integration will not fight a confirmed external change or write to a different device at the same address. A device that never reports a usable scene cannot reliably signal external scene changes.
- Use `wiz_segments.stop_gradient` to pause without turning off the string. Use `light.turn_off` on the **main light** to stop and power off. A static pattern replaces the loop. All three cancel pending retries. Home Assistant must be running; after a restart or integration reload, start the effect again.

For diagnostics, open **Developer tools > States** and select the main light. `colorloop_status` shows `running`, `retrying` (after three consecutive failed frames), or `idle`. `colorloop_reason` identifies the retry or the last stop, for example `read_failed`, `write_timeout`, `external_off`, or `external_scene`. The main light remains controllable during recovery so you can cancel the loop. Its displayed power state is then the last known state, not a live measurement.

## Dashboard

Add a **Manual** card and paste the [English card YAML](beispiele/05_dashboard_en.yaml). A [German card](beispiele/05_dashboard.yaml) is also included. Both use built-in cards only.

The integration exposes **two light entities**. For standard light actions, target the individual entity rather than the entire device.

| Target | Example entity ID | Controls |
| --- | --- | --- |
| Main light | `light.wiz_rgbic_abc123` | Whole-string power, master brightness, animation, and static patterns |
| Segment 1 | `light.wiz_rgbic_abc123_segment_1` | Independent on/off, brightness, RGB, color temperature, and RGBWW |

Tap the **Segment 1** tile label to open Home Assistant's native color wheel, or tap its icon to toggle just that segment. Changing it leaves the animation on segments 2 through 8 in phase. **Follow loop** brings segment 1 back into the current pattern. **Restore white** recalls the reference white channels, 255 and 10, without changing either group's brightness.

### Include all eight segments

To start a full-string rainbow, use the main light:

```yaml
action: wiz_segments.start_gradient
target:
  entity_id: light.wiz_rgbic_abc123
data:
  first_mode: gradient
```

The first segment can follow the gradient (`gradient`), use only the white LEDs (`white`), show a fixed color (`rgb`), or combine color and white (`rgbww`). If the loop is already running, changing modes does not restart it.

### Mix RGB and white light

Pick an RGB color, then use the **Warm white** and **Cold white** sliders to add white. Alternatively, send all five channels in one action. Home Assistant expects **red, green, blue, cold white, warm white**, each from 0 to 255.

```yaml
action: light.turn_on
target:
  entity_id: light.wiz_rgbic_abc123_segment_1
data:
  rgbww_color: [255, 96, 0, 20, 120]
  brightness_pct: 60
```

The color temperature slider mixes only the white channels. Its 2,200 to 6,500 K scale is an approximation. The physical order of the two WiZ white channels is unconfirmed. If the slider works backward, reverse the mapping in the integration options and set the temperature again.

### Power and brightness

- Turning off **Segment 1** sends black at 0% brightness without stopping the loop. Turning it back on restores its previous nonzero brightness.
- At an effective brightness of 0%, the integration sends zero on all RGB and white channels for that group. The settings shown on the main light (such as `first_rgb` and `white_1`) are saved values, not measurements from the LEDs.
- Turning on **Segment 1** while the whole string is off lights just the first segment. The rest stay dark until you start a loop or set a static pattern.
- If the string is already on but segment 1 shows **Unknown**, start the loop or set a static pattern once. The integration will not guess the other segments' colors.
- The master dimmer scales both groups. For example, 60% on segment 1 and 50% on the master give 30% output without changing the stored 60% setting.

## Static colors

Use `wiz_segments.set_segments` on the main light to replace the loop with a static pattern. For an eight-segment string, send [seven RGB triplets](beispiele/03_statisch.yaml) when segment 1 has a fixed color, or [eight triplets](beispiele/09_statisch_alle.yaml) when `first_mode` is `gradient`. A static pattern stays still in either mode.

## Development and support

Run the [offline tests](tests/) from the repository root with Python 3.13:

```bash
python -B -Werror -m unittest discover -s tests -v
```

The tests use the bundled WiZ library to build and serialize messages. They simulate UDP transport, light responses, and Home Assistant interfaces. They do not replace a test on real hardware and a running Home Assistant instance.

When [reporting an issue](https://github.com/tispokes/ha-wiz-rgbic/issues), include the model, firmware, Home Assistant version, integration version, and steps to reproduce. Remove IP addresses, MAC addresses, personal entity names, and credentials from logs.

## License and attribution

The original project files are available under the [MIT License](LICENSE). The bundled copy of [pywizlight PR #220](https://github.com/sbidy/pywizlight/pull/220) retains its own MIT license. See [third-party notices](THIRD_PARTY.md).

This independent community project is not affiliated with or endorsed by WiZ or the Home Assistant project.
