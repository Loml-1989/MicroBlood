"""Puts MicroBlood on a board, checks what this computer still needs, and gets new versions. Used by the editor and microblood.py."""
import json, os, re, shutil, string, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
BOARDS = {"pico": ("Raspberry Pi Pico", "RP2040"), "pico_w": ("Raspberry Pi Pico W", "RP2040"),
          "pico2": ("Raspberry Pi Pico 2", "RP2350"), "pico2_w": ("Raspberry Pi Pico 2 W", "RP2350"),
          "xiao_rp2040": ("Seeed XIAO RP2040", "RP2040")}
CHIPS = {"RPI-RP2": "RP2040", "RP2350": "RP2350"}    # what the flashing drive calls itself
MAKERS = {0x2E8A, 0x2886, 0x239A}                    # USB makers: Raspberry Pi, Seeed, Adafruit
BLOOD_URL = "https://blood-lang.org/install.sh"
WEB = "https://github.com/Loml-1989/MicroBlood"
# Packages carry a file that says what installed them: "pacman" or "pip". A copy made with `git clone` has none.
PACKAGED = (HERE / "packaged").read_text().strip() if (HERE / "packaged").exists() else ""
# A package can't keep your programs next to itself, because an update or removal would take them along.
PROGRAMS = Path.home() / "MicroBlood" / "programs" if PACKAGED else HERE / "programs"


class InstallError(Exception):
    pass


# ---- The board ----

def run(*cmd, timeout=10, **kw):
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, **kw)
        return done.returncode, done.stdout, done.stderr.strip()
    except (OSError, subprocess.SubprocessError) as e:
        return 1, "", str(e)


def folders():
    """Where a board's flashing drive could be. On Linux this also opens the drive if nothing else did."""
    if sys.platform == "win32":
        return [Path(f"{letter}:\\") for letter in string.ascii_uppercase[2:]]
    if sys.platform == "darwin":
        return [Path("/Volumes") / name for name in CHIPS]
    try:
        disks = json.loads(run("lsblk", "-J", "-l", "-o", "PATH,LABEL,MOUNTPOINT")[1])["blockdevices"]
    except (ValueError, KeyError):
        return []
    found = []
    for disk in disks:
        if disk.get("label") in CHIPS:
            if not disk.get("mountpoint"):
                run("udisksctl", "mount", "-b", disk["path"], "--no-user-interaction")
                disk["mountpoint"] = run("lsblk", "-n", "-o", "MOUNTPOINT", disk["path"])[1].strip()
            if disk["mountpoint"]:
                found.append(Path(disk["mountpoint"]))
    return found


def drives():
    """Boards that wait for new firmware: [(folder, chip)]."""
    found = []
    for folder in folders():
        try:
            name = re.search(r"Board-ID: *(\S+)", (folder / "INFO_UF2.TXT").read_text(errors="replace"))
        except OSError:
            continue
        if name and name[1] in CHIPS:
            found.append((folder, CHIPS[name[1]]))
    return found


def ports():
    """Boards that are running something: [(port, likely board or None)]."""
    from serial.tools import list_ports
    return [(p.device, "xiao_rp2040" if (p.vid, p.pid) == (0x2886, 0x0042) else None) for p in list_ports.comports() if p.vid in MAKERS]


def restart(port):
    """Asks a board to wait for new firmware. Works for MicroBlood, Arduino, MicroPython and CircuitPython."""
    import serial
    try:
        with serial.Serial(port, 115200, timeout=0.2, write_timeout=1) as link:
            link.write(b"\r\x03\x03")
            time.sleep(0.3)
            for line in (b"import microcontroller as m; m.on_next_reset(m.RunMode.UF2); m.reset()", b"import machine; machine.bootloader()"):
                link.write(line + b"\r\n")
                time.sleep(0.4)
    except (OSError, serial.SerialException):
        pass                                      # it may already be gone
    try:
        serial.Serial(port, 1200).close()         # the sign that Arduino and the Pico's own USB code listen for
    except (OSError, serial.SerialException):
        pass


def firmware(board):
    return HERE / "firmware" / f"microblood-{board}.uf2"


def put(board, folder, chip):
    """Copies the firmware. The board restarts by itself when it has everything, so its drive disappears."""
    name, needs = BOARDS[board]
    if chip != needs:
        raise InstallError(f"This board has an {chip} chip, but a {name} has an {needs}. Nothing was changed.")
    data = firmware(board).read_bytes()
    try:
        out = open(folder / "microblood.uf2", "wb", buffering=0)
    except OSError as e:
        raise InstallError(f"Could not write to the board: {e.strerror}") from None
    sent = 0
    try:
        while sent < len(data):
            sent += out.write(data[sent:sent + 65536])
        os.fsync(out.fileno())
    except OSError as e:
        if sent < len(data):
            raise InstallError(f"The copy stopped halfway: {e.strerror}. Unplug the board and try again.") from None
    finally:
        try:
            out.close()
        except OSError:
            pass


def install(board, tell, stop=lambda: False, patience=120):
    """The whole way: find a board, restart it, copy. `tell` gets each step as text. False if stopped."""
    ready = drives()
    if not ready:
        for port, _ in ports()[:1]:
            tell("Restarting the board…")
            restart(port)
            end = time.time() + 8
            while not ready and time.time() < end and not stop():
                time.sleep(0.3)
                ready = drives()
    if not ready:
        tell("Unplug the board. Hold its BOOT button (B on a XIAO) while you plug it in again.")
        end = time.time() + patience
        while not ready and not stop():
            if time.time() > end:
                raise InstallError("No board showed up. Try another USB cable: some only carry power.")
            time.sleep(0.3)
            ready = drives()
    if stop():
        return False
    if len(ready) > 1:
        raise InstallError("More than one board is waiting. Leave only the one you want plugged in.")
    tell("Copying MicroBlood to the board…")
    put(board, *ready[0])
    return True


# ---- This computer ----

def packages():
    """The command that installs clang and lld here."""
    if sys.platform == "darwin":
        return "brew install llvm lld"
    try:
        about = Path("/etc/os-release").read_text()
    except OSError:
        about = ""
    kind = " ".join(re.findall(r'(?m)^ID(?:_LIKE)?="?([^"\n]*)', about))
    for names, command in ((("arch",), "sudo pacman -S clang lld"), (("debian", "ubuntu"), "sudo apt install clang lld"),
                           (("fedora", "rhel"), "sudo dnf install clang lld"), (("suse",), "sudo zypper install clang lld")):
        if any(n in kind for n in names):
            return command
    return ""


def usb_group():
    """The group this user still has to join to use the USB port, or "". Linux only."""
    if not sys.platform.startswith("linux"):
        return ""
    import grp
    for name in ("uucp", "dialout"):
        try:
            group = grp.getgrnam(name)
        except KeyError:
            continue
        if name == "uucp" and "arch" not in Path("/etc/os-release").read_text().lower():
            continue
        return "" if group.gr_gid in os.getgroups() or os.geteuid() == 0 else name
    return ""


def install_blood():
    """Runs Blood's own installer. Downloads all of it first, so a lost connection can't leave half a script running."""
    if sys.platform == "win32":
        raise InstallError("Blood has no installer for Windows yet.")
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "install.sh"
        code, _, why = run("curl", "-fsSL", "--proto", "=https", BLOOD_URL, "-o", str(script), timeout=60)
        if not code:
            code, _, why = run("sh", str(script), timeout=900)
    if code:
        raise InstallError("Blood could not be installed: " + (why.splitlines() or ["unknown reason"])[-1])


# ---- New versions ----
# A copy made with `git clone` knows where it came from. The newest version is what that place has now.
# A package only looks at the newest release on GitHub: pacman or pip has to install it.

def git(*args, timeout=60):
    return run("git", "-C", str(HERE), *args, timeout=timeout, env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"})


def number(version):
    return tuple(int(n) for n in re.findall(r"\d+", version)[:3])


def latest_release():
    """The address of the newest release ends in its version."""
    try:
        with urllib.request.urlopen(f"{WEB}/releases/latest", timeout=20) as page:
            return page.url
    except (OSError, ValueError):
        raise InstallError("Could not look for updates. Are you online?") from None


def how_to_update():
    return ("Run this in a terminal: pip install --upgrade microblood   (or: pipx upgrade microblood)" if PACKAGED == "pip" else
            "Download the new package, then run: sudo pacman -U microblood-arch.pkg.tar.zst")


def new_version(current):
    """Looks online. None if this is the newest, else (version, [what changed])."""
    if PACKAGED:
        version = re.search(r"/tag/v([\d.]+)$", latest_release())
        return (version[1], []) if version and number(version[1]) > number(current) else None
    if not (HERE / ".git").exists():
        raise InstallError("This copy was not made with `git clone`, so it can't update itself.")
    if git("rev-parse", "--abbrev-ref", "@{u}")[0]:
        raise InstallError("This copy isn't linked to a place online yet.")
    if git("fetch", "--quiet")[0]:
        raise InstallError("Could not look for updates. Are you online?")
    code, text, _ = git("show", "@{u}:microblood.py")
    version = re.search(r'(?m)^VERSION = "([\d.]+)"', text)
    if code or not version or number(version[1]) <= number(current):
        return None
    return version[1], git("log", "--no-merges", "--format=%s", "-8", "HEAD..@{u}")[1].splitlines()


def update():
    """Moves this copy to the newest version. Never touches programs/ or files you changed yourself."""
    code, _, why = git("merge", "--ff-only", "--quiet", "@{u}")
    if code:
        files = re.findall(r"(?m)^\t(.+)$", why)
        if files:
            raise InstallError("Nothing was updated, because you changed files that the new version changes too: " + ", ".join(files[:4]))
        raise InstallError("Nothing was updated, because this copy has changes of its own.")
