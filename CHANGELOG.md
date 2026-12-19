# Changelog

## 1.2.3

- Send black with both white channels cleared whenever a segment's effective brightness is zero. Previously the payload could still contain color or white values at 0%.
- Validate the cleared channels before sending. Keep the saved color, last nonzero brightness, and the pattern behind the hidden segment for the next time it is shown.

## 1.2.2

- Keep the color loop running through dropped status replies, lost write acknowledgments, and temporary UDP failures. Reconnect automatically without a second animation worker or a repeated power-on command.
- Confirm an external off or scene change before ending the loop. Pause, off, static patterns, and unloading still cancel pending retries.
- Show the loop status and retry or stop reason on the main light. Segment output still uses slot 256 only.

## 1.2.1

- Added an AI disclosure at the top of the README, distinguishing generated content from the maintainer's input and third-party code.
- No changes to light control, configuration, or dependencies.

## 1.2.0

- Control segment 1 as a separate light with native RGB, brightness, color temperature, and RGBWW controls.
- Adjust warm and cold white independently. Reverse the channel mapping if the temperature control works backward.
- Turn off just segment 1 and restore its last nonzero brightness without interrupting the animation.
- Target the main light for all four `wiz_segments` actions. The updated dashboard card exposes both lights.

**Upgrading:** Keep the existing configuration entry, update the entire integration folder, restart Home Assistant, and check the example entity IDs against your installation.

## 1.1.0

- Set the first segment to white, choose a fixed RGB color, or let it join the gradient.
- Adjust brightness independently for segment 1 and the rest of the string. The master dimmer scales both groups.
- Save appearance settings per device and change them with `wiz_segments.set_appearance`.

## 1.0.0

- Control the light locally through `wiz_segments`, independently of the built-in WiZ integration.
- Start and pause the color loop, adjust speed and spacing, or send a static frame. All patterns use slot 256.
