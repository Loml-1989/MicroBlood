You can now install MicroBlood as a package, without cloning the repository.

**Arch Linux:** download `microblood-arch.pkg.tar.zst` below, then run this in the same folder:

```sh
sudo pacman -U microblood-arch.pkg.tar.zst
microblood
```

pacman gets clang, lld and the rest. If Blood itself is missing, the editor shows it and can install it for you.

**Other systems:** follow the [guide](https://github.com/Loml-1989/MicroBlood#1-set-up-your-computer-once).

**Only the firmware:** hold BOOTSEL (B on a XIAO) while you plug in the board, then drag its `.uf2` file onto the drive that appears. This replaces what is on the board now.

## New
- The command `microblood` opens the editor, and `microblood run lamp` does the same as `python microblood.py run lamp`.
- An installed package keeps your programs in `~/MicroBlood/programs`, so updating or removing it never touches them. It tells you when a new version is out.
- Nothing changes if you use `git clone`: your programs stay where they are, and the editor still updates itself.

The firmware is the same as before, so you don't need to put it on your board again.

It has run on a real Pico and a real XIAO RP2040. The Pico W, Pico 2 and Pico 2 W files haven't been confirmed on real boards yet, so [tell us](https://github.com/Loml-1989/MicroBlood/issues) if you try one.
