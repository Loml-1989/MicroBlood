# MicroBlood

Live coding for microcontrollers in [Blood](https://github.com/anomalyco/blood). Save the file, and your Raspberry Pi Pico runs it about a third of a second later.

![The MicroBlood editor](https://raw.githubusercontent.com/Loml-1989/MicroBlood/main/docs/editor.png)

- **Flash once.** After that, every save goes straight to the board over USB.
- **Mistakes are safe.** Code that doesn't build is never sent, and the board keeps running the last version that worked.
- **Start with just the board.** The first programs use its own light, button and temperature sensor.

```sh
pipx install microblood    # or: pip install microblood
microblood                 # opens the editor
```

You also need Blood, clang 16 or newer, and ld.lld, which pip can't install. **⋯ > Set up this computer** in the editor shows what is missing and helps you install it. Your programs are in `~/MicroBlood/programs`.

It has run on a real Raspberry Pi Pico and a real XIAO RP2040, from Linux. The builds for the Pico W, Pico 2 and Pico 2 W have not been confirmed on real hardware yet. Macs haven't been tried, and neither has Windows.

[Website](https://loml-1989.github.io/MicroBlood/) · [Guide and source](https://github.com/Loml-1989/MicroBlood) · [Tell us what doesn't work](https://github.com/Loml-1989/MicroBlood/issues)

MicroBlood is under the MIT licence. The firmware and a few other files contain work by others: see `THIRD_PARTY.md` in the package. It isn't made by the Blood, Raspberry Pi or Seeed teams.
