<p align="center"><img src="assets/icon.svg" width="96" alt=""></p>
<h1 align="center">MicroBlood</h1>
<p align="center">Live coding for microcontrollers in <a href="https://github.com/anomalyco/blood">Blood</a>.<br>Save the file, and your Raspberry Pi Pico runs it about a third of a second later.</p>

![The MicroBlood editor](docs/editor.png)

- **Flash once.** After that, every save goes straight to the board over USB.
- **Mistakes are safe.** Code that doesn't build is never sent, and the board keeps running the last version that worked.
- **Crashes are safe.** Your program has its own core, so even an endless loop can't block the next save.
- **Start with just the board.** The first programs use its own light, button and temperature sensor.

[Watch the trailer](trailer/microblood-trailer-2.mp4) (36 seconds, with sound and a few bright flashes). It is written in Blood too.

> MicroBlood is young, and so is Blood. It has run on a real Raspberry Pi Pico and a real XIAO RP2040. The builds for the Pico W, Pico 2 and Pico 2 W have not been confirmed on real hardware yet, so reports are welcome.

## 1. Set up your computer (once)

### Arch Linux: install the package

```sh
curl -fLO https://github.com/Loml-1989/MicroBlood/releases/latest/download/microblood-arch.pkg.tar.zst
sudo pacman -U microblood-arch.pkg.tar.zst
microblood
```

pacman also installs clang, lld and the rest. If Blood is missing or you can't use the USB port yet, **⋯ > Set up this computer** in the editor helps you. Then go to [step 2](#2-put-microblood-on-the-board-once).

- Your programs are in `~/MicroBlood/programs`. Updating or removing the package leaves them alone.
- Wherever this page says `python3 microblood.py`, type `microblood` instead.
- **Update:** the editor tells you when there is a new version. Run the first two commands again.
- **Remove:** `sudo pacman -R microblood`

It isn't on the AUR yet. To build the package yourself, download the `PKGBUILD` from the [newest release](https://github.com/Loml-1989/MicroBlood/releases/latest) and run `makepkg -si` next to it.

### Everything else, or to change MicroBlood itself

Get this repository with `git clone`, so MicroBlood can update itself later, and open its folder in a terminal.

You need Python 3.9+, [Blood](https://github.com/anomalyco/blood), clang 16+ and ld.lld. Tested with Blood 0.0.25 and 0.0.26; Blood changes a lot, so a later version may break it.

The editor itself only needs Python, pyserial and PySide6. **⋯ > Set up this computer** shows what else is missing and helps you install it. To do it all by hand:

**Arch Linux**

```sh
sudo pacman -S clang lld python-pyserial pyside6
curl -fsSL https://blood-lang.org/install.sh | sh
sudo usermod -aG uucp $USER       # lets you use the USB port; log out and in again
```

**Ubuntu 24.04**

```sh
sudo apt install clang lld python3-serial python3-venv
curl -fsSL https://blood-lang.org/install.sh | sh
sudo usermod -aG dialout $USER    # lets you use the USB port; log out and in again
python3 -m venv --system-site-packages .venv && .venv/bin/pip install PySide6    # for the editor
```

**Mac (Apple Silicon)**, not tried yet

```sh
brew install llvm lld
curl -fsSL https://blood-lang.org/install.sh | sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
export CLANG="$(brew --prefix llvm)/bin/clang"    # Apple's own clang may not support the Pico's chip
```

**Windows** hasn't been tried. Blood itself is still experimental there.

If you made a `.venv`, use `.venv/bin/python` instead of `python3` below.

## 2. Put MicroBlood on the board (once)

This replaces what is on the board now, such as MicroPython and its files. Copy anything you want to keep first.

Plug in the board and open the editor. In the **⋯** menu, choose **Put MicroBlood on a board**, pick yours and press **Install**. If the board can't restart by itself, the editor tells you which button to hold.

Without the editor: `python3 microblood.py flash pico`. Or by hand: hold the BOOTSEL button (B on a XIAO) while you plug in the board, then drag its file from `firmware/` onto the drive that appears.

| Board | Name for `flash` | File |
|---|---|---|
| Pico | `pico` | `microblood-pico.uf2` |
| Pico W | `pico_w` | `microblood-pico_w.uf2` |
| Pico 2 | `pico2` | `microblood-pico2.uf2` |
| Pico 2 W | `pico2_w` | `microblood-pico2_w.uf2` |
| Seeed XIAO RP2040 | `xiao_rp2040` | `microblood-xiao_rp2040.uf2` |

## 3. Go

```sh
python3 editor.py
```

The first start gives you `warm-light`: the light on the board blinks faster as the chip warms up. Press **Ctrl+S** to run it, then put your finger on the chip.

| Keys | What they do |
|---|---|
| Ctrl+S | Save and run |
| Ctrl+. | Stop |
| Ctrl+N | New program, empty or from an example |
| Ctrl+F | Find; Enter for the next one, Shift+Enter for the one before |
| Ctrl+/ | Turn lines into comments and back |
| Ctrl+D, Alt+Up, Alt+Down | Copy or move a line |
| Ctrl + and Ctrl - | Text size |

- Mistakes are underlined while you type. Click the message at the bottom to go there.
- Point at a board function, such as `glow`, to see what it does.
- A dot next to a line shows its colour, for `color` and for your own functions that take red, green and blue.
- The **⋯** menu has the rest. **Keep on the board** makes the program start whenever the board gets power, without a computer. **Run** only lasts until you unplug the board: after that, it starts the program you last kept.

Your programs are in `programs/`. On Linux, `./install.sh` adds MicroBlood to your app launcher.

### With your own editor

```sh
python3 microblood.py new lamp --example warm_light
python3 microblood.py run lamp      # runs it again every time you save
python3 microblood.py save lamp     # keeps it on the board
python3 microblood.py clear         # removes the kept program
```

If you have more than one board plugged in, add `--port` and the port's name before `run`. Only one program can use the board at a time, so close the editor first.

## Updates

If you got MicroBlood with `git clone`, the editor looks for a new version once a day and shows it at the bottom. Click it to see what changed and to install it. Your programs stay as they are, and if you changed MicroBlood's own files it stops instead of overwriting them. By hand: `python3 microblood.py update`.

**To publish an update**, raise `VERSION` in `microblood.py`, describe it in `packaging/release-notes.md` and push. Once the checks on GitHub have passed, `git tag v1.2.3 && git push origin v1.2.3` (with your version) makes the release with all its files. If the firmware changed too, raise the number in `firmware/main.c`, write it next to the boards that need it in `FIRMWARE` in `microblood.py`, and rebuild the files in `firmware/`; the editor then asks people to put it on their boards again.

## Examples

| Example | What it does |
|---|---|
| `warm_light` | The light blinks faster as the chip gets warmer. The NeoPixel on a XIAO also goes from dark to bright red |
| `breathe` | The light fades in and out, in six shades of blood on a XIAO |
| `thermometer` | Draws the chip's temperature as a moving graph |

## What your program can use

`pico.blood` in your project lists it all. On a XIAO RP2040, `led`, `glow` and `color` all use the NeoPixel. With only the board: `print`, `led`, `glow`, `color`, `boot_button`, `temperature`, `wait_ms`, `millis` and `random`. With parts: `set`, `read`, `button`, `analog`, `pwm` and `tone`. Blood's own text, lists, maps, sorting and decimals work too.

## Limits

- There is no I2C, SPI, Wi-Fi or Bluetooth yet, so no OLED screens for now.
- Files, network, threads and the clock from Blood's standard library don't work on the Pico.
- Program and data share 176 KB. A program that prints text starts at about 15 KB.
- `print` shows text only while `microblood.py run` is open.

## How it works

Blood has no Pico target. `microblood.py` asks Blood for the LLVM code of its WebAssembly target, which is also 32-bit and needs no operating system. It replaces the few WebAssembly-only parts, then compiles for the Pico's Cortex-M0+ with clang. Only the files that changed are compiled again.

| File | What it is |
|---|---|
| `microblood.py` | The tool that builds, uploads and shows output |
| `firmware/main.c` | The loader and the functions your program can call |
| `support/` | Start-up code, memory layout and maths helpers for each program |
| `starter/` | What `new` copies |
| `editor.py` | The editor. It uses `microblood.py` for everything about the board |
| `installer.py` | Puts MicroBlood on a board, sets up the computer, finds updates |
| `launch.py` | The command `microblood` |
| `packaging/` | Makes the Arch and pip packages |
| `site/` | The website, written in Blood |
| `trailer/` | The trailer and its source |

To add a function of your own, add it to `support/api.h`, `firmware/main.c`, `support/runtime.c` and `pico.blood`, then rebuild the firmware with the Pico SDK (see `firmware/CMakeLists.txt`).

## The website

`site/page` is a Blood program that writes the page. `site/light` is the board at the top: Blood running in the browser. After a change, run `site/build.sh`, or `site/build.sh preview` to look at it on your computer, and commit `site/public`.

To put it online, open your repository's **Settings > Pages** once and set the source to **GitHub Actions**. After that, every push updates it.

## Tests

```sh
python3 -m unittest discover -s tests
```

They use a pretend board, so you don't need one plugged in. Tests that need Blood or PySide6 are skipped if those aren't installed.

## Licence

MIT, see `LICENSE`. The firmware and a few other files contain work by others: see `THIRD_PARTY.md`.
