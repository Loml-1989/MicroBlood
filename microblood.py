#!/usr/bin/env python3
"""MicroBlood: save a .blood file and it runs on your Pico or XIAO RP2040 about a second later.

    python microblood.py new blinky     make a new project
    python microblood.py new lamp --example warm_light
    python microblood.py run blinky     run it, and run it again every time you save
    python microblood.py save blinky    keep it on the Pico, so it starts at power-on
    python microblood.py clear          remove the kept program
    python microblood.py flash pico     put MicroBlood on a board
    python microblood.py update         get the newest version

Needs Blood, clang and ld.lld on your PATH, and `pip install pyserial`.
"""
import argparse, hashlib, os, re, shutil, struct, subprocess, sys, tempfile, time, zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import installer

HERE = Path(__file__).resolve().parent
SUPPORT = HERE / "support"
CACHE = Path.home() / ".cache" / "microblood"
CLANG_FLAGS = ["--target=thumbv6m-none-eabi", "-mcpu=cortex-m0plus", "-mfloat-abi=soft",
               "-mthread-model", "single", "-Os", "-ffunction-sections", "-fdata-sections",
               "-ffp-contract=off", "-fno-builtin", "-ffreestanding", "-Wno-override-module",
               "-Wno-unused-command-line-argument"]
ME = "python microblood.py"    # how you started it, for the help. launch.py changes this
CRASHES = {0: "ran out of stack (is a function calling itself forever?) or touched bad memory",
           1: "a number got too big (integer overflow)", 2: "division by zero", 3: "bad bit shift",
           4: "index out of range", 5: "a `requires` rule was broken", 6: "an `ensures` rule was broken",
           7: "out of memory", 9: "an assert failed", 10: "text was cut in the middle of a character",
           11: "out of memory"}


VERSION = "1.2.0"
FIRMWARE = {"seeed_xiao_rp2040": 4}    # the oldest firmware/main.c that is fine for a board; 2 for the others


class BuildError(Exception):
    pass


def paint(text, code):
    return f"\033[{code}m{text}\033[0m" if sys.stdout.isatty() and "NO_COLOR" not in os.environ else text


def say(text, code="36"):
    print(paint(f"[microblood] {text}", code), flush=True)


def find_tool(env, *names):
    if os.environ.get(env):
        return os.environ[env]
    for name in names:
        if found := shutil.which(name):
            return found
    home_blood = Path.home() / ".blood" / "bin" / "blood"
    if names[0] == "blood" and home_blood.exists():
        return str(home_blood)
    sys.exit(f"Can't find `{names[0]}`. Install it, put it on your PATH, or set {env}.")


def missing_tools():
    missing = []
    for env, *names in (("BLOOD", "blood"), ("CLANG", "clang", *[f"clang-{v}" for v in range(30, 15, -1)]),
                        ("LLD", "ld.lld", *[f"ld.lld-{v}" for v in range(30, 15, -1)])):
        try:
            find_tool(env, *names)
        except SystemExit:
            missing.append(names[0])
    return missing


def in_launcher():
    return installer.PACKAGED == "pacman" or (Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "applications/microblood.desktop").exists()


# ---- Turning Blood into Pico machine code ----
# Blood has no Pico target yet. Its WebAssembly target is also 32-bit and needs no operating
# system, so we take the LLVM code Blood makes for that and point it at the Pico's processor.

def vector_helpers(text):
    """Plain versions of the few WebAssembly vector instructions Blood's std uses."""
    out = []
    for name, n, bits in sorted(set(re.findall(r"@llvm\.wasm\.(anytrue|alltrue|bitmask)\.v(\d+)i(\d+)", text))):
        vec, test = f"<{n} x i{bits}>", {"anytrue": "ne", "alltrue": "ne", "bitmask": "slt"}[name]
        out += [f"define internal i32 @mb.{name}.v{n}i{bits}({vec} %v) alwaysinline {{",
                f"  %c = icmp {test} {vec} %v, zeroinitializer", f"  %b = bitcast <{n} x i1> %c to i{n}"]
        if name == "bitmask":
            out.append(f"  %r = zext i{n} %b to i32")
        else:
            out += [f"  %t = icmp {'ne' if name == 'anytrue' else 'eq'} i{n} %b, {0 if name == 'anytrue' else -1}",
                    "  %r = zext i1 %t to i32"]
        out += ["  ret i32 %r", "}"]
    if "@llvm.wasm.swizzle" in text:
        out += ["define internal <16 x i8> @mb.swizzle(<16 x i8> %a, <16 x i8> %i) {",
                "  %ok = icmp ult <16 x i8> %i, <" + ", ".join(["i8 16"] * 16) + ">",
                "  %m = and <16 x i8> %i, <" + ", ".join(["i8 15"] * 16) + ">", "  %r0 = freeze <16 x i8> zeroinitializer"]
        for k in range(16):
            out += [f"  %x{k} = extractelement <16 x i8> %m, i32 {k}", f"  %z{k} = zext i8 %x{k} to i32",
                    f"  %e{k} = extractelement <16 x i8> %a, i32 %z{k}",
                    f"  %r{k + 1} = insertelement <16 x i8> %r{k}, i8 %e{k}, i32 {k}"]
        out += ["  %r = select <16 x i1> %ok, <16 x i8> %r16, <16 x i8> zeroinitializer", "  ret <16 x i8> %r", "}"]
    return "\n".join(out)


def patch_ir(text):
    helpers = vector_helpers(text)
    text = re.sub(r"(?m)^target (datalayout|triple).*\n", "", text)
    text = re.sub(r'"target-cpu"="[^"]*"', '"target-cpu"="cortex-m0plus"', text)
    text = re.sub(r'"target-features"="[^"]*"', '"target-features"="+strict-align,+soft-float"', text)
    text = re.sub(r"(?m)^declare .*@llvm\.(wasm|threadlocal|trap)\b.*\n", "", text)
    text = re.sub(r"@llvm\.wasm\.(anytrue|alltrue|bitmask)", r"@mb.\1", text)
    text = text.replace("@llvm.wasm.swizzle", "@mb.swizzle")
    if left := set(re.findall(r"@llvm\.wasm\.(?!memory)[\w.]+", text)):
        raise BuildError("This program uses something MicroBlood can't translate yet: " + ", ".join(sorted(left)))
    # One app, one thread: thread-local variables are ordinary ones.
    text = re.sub(r"\bthread_local(\([a-z]+\))? ", "", text)
    text = text.replace("@llvm.threadlocal.address.p0(", "@mb.address(")
    helpers += "\ndefine internal ptr @mb.address(ptr %p) alwaysinline {\n  ret ptr %p\n}\n"
    # All memory is there from the start, so it never grows.
    text = re.sub(r"call i32 @llvm\.wasm\.memory\.size\.i32\([^)]*\)", "call i32 @mb_memory_pages()", text)
    text = re.sub(r"call i32 @llvm\.wasm\.memory\.grow\.i32\(i32 0, i32 (%?[\w.]+)\)", r"select i1 true, i32 -1, i32 \1", text)
    # On WebAssembly these are single instructions. Here they'd call themselves, so runtime.c has real ones.
    for name in ("memcpy", "memmove", "memset", "memcmp", "strlen"):
        define = re.compile(rf"(?m)^define hidden ((?:ptr|i32) )@{name}(\([^{{]*)\{{")
        if m := define.search(text):
            text = define.sub(rf"define internal \1@mb.unused.{name}\2{{", text)
            args = {"memset": "ptr, i32, i32", "strlen": "ptr"}.get(name, "ptr, ptr, i32")
            helpers += f"declare {m[1]}@{name}({args})\n"
    # Send crashes to the firmware, which reports them.
    text = re.sub(r"(@__blood_wasm_record_trap_id\(i32 %kind, i32 %fn_id, i32 %expr_id\)[^{]*\{.*?)call void @llvm\.trap\(\)",
                  r"\1call void @mb_trap(i32 %kind, i32 %fn_id, i32 %expr_id)", text, count=1, flags=re.S)
    text = re.sub(r"(@__blood_wasm_record_trap\(i32 %kind, ptr %site\)[^{]*\{.*?)call void @llvm\.trap\(\)",
                  r"\1call void @mb_trap(i32 %kind, i32 0, i32 0)", text, count=1, flags=re.S)
    text = text.replace("call void @llvm.trap()", "call void @mb_trap(i32 255, i32 0, i32 0)")
    for name, sig in (("mb_trap", "void @mb_trap(i32, i32, i32) cold noreturn nounwind"),
                      ("mb_memory_pages", "i32 @mb_memory_pages() nounwind")):
        if f"@{name}(" in text:
            helpers += f"declare {sig}\n"
    return text + "\n" + helpers


def run_tool(cmd, **kw):
    done = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)
    if done.returncode:
        raise BuildError((done.stderr + done.stdout).strip() or f"{cmd[0]} failed")
    return done.stdout


class Builder:
    def __init__(self, project):
        self.project = project
        self.blood = find_tool("BLOOD", "blood")
        self.clang = find_tool("CLANG", "clang", *[f"clang-{v}" for v in range(30, 15, -1)])
        self.lld = find_tool("LLD", "ld.lld", *[f"ld.lld-{v}" for v in range(30, 15, -1)])
        self.salt = (run_tool([self.clang, "--version"]) + repr(CLANG_FLAGS)
                     + Path(__file__).read_text(encoding="utf-8")).encode()
        self.functions = {}
        CACHE.mkdir(parents=True, exist_ok=True)

    def compile(self, source, suffix, extra=()):
        """Compile one file, or reuse the result if we've seen the same file before."""
        key = hashlib.sha256(self.salt + suffix.encode() + source.encode() + repr(extra).encode()).hexdigest()[:32]
        obj = CACHE / f"{key}.o"
        if not obj.exists():
            with tempfile.TemporaryDirectory() as tmp:
                src = Path(tmp) / f"in{suffix}"
                src.write_text(patch_ir(source) if suffix == ".ll" else source, encoding="utf-8")
                run_tool([self.clang, *CLANG_FLAGS, *extra, "-c", src, "-o", Path(tmp) / "out.o"])
                part = obj.with_suffix(f".{os.getpid()}.{key[:4]}.part")
                shutil.copyfile(Path(tmp) / "out.o", part)
                os.replace(part, obj)
        else:
            os.utime(obj)
        return obj

    def build(self):
        with tempfile.TemporaryDirectory() as tmp:
            ir = Path(tmp) / "ir"
            run_tool([self.blood, "build", "--target", "wasm32-unknown-unknown", "--emit", "ir", "-o", ir], cwd=self.project)
            shards = [p.read_text(encoding="utf-8") for p in sorted(ir.glob("*.ll"))]
            self.functions = {}
            for text in shards:
                self.note_functions(text)
            with ThreadPoolExecutor() as pool:
                objs = set(pool.map(lambda s: self.compile(s, ".ll"), [s for s in shards if re.search(r"(?m)^(define|@)", s)]))
            objs.add(self.compile((SUPPORT / "runtime.c").read_text(encoding="utf-8"), ".c", ("-I", str(SUPPORT))))
            image = Path(tmp) / "app.bin"
            try:
                run_tool([self.lld, "-T", SUPPORT / "app.ld", "--gc-sections", "--oformat=binary",
                          "-o", image, *sorted(objs), SUPPORT / "libbuiltins.a"])
            except BuildError as e:
                missing = sorted(set(re.findall(r"undefined (?:hidden )?symbol: (\S+)", str(e))))
                raise BuildError("MicroBlood doesn't have: " + ", ".join(missing) if missing else str(e)) from None
            return image.read_bytes()

    def note_functions(self, text):
        """Crash reports carry a number for the function. Remember which name goes with it."""
        name = None
        for line in text.splitlines():
            if line.startswith("define"):
                m = re.search(r"@blood\$([^$(]+)", line)
                name = re.sub(r"^\w+?_(?=\w+\.)", "", m[1]) if m else None
            elif name and "@__blood_trap_" in line and (m := re.search(r"_id\(i32 (-?\d+), i32", line)):
                self.functions.setdefault(int(m[1]) & 0xFFFFFFFF, name)


def trim_cache(keep=400):
    files = sorted(CACHE.glob("*.o"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[keep:]:
        old.unlink(missing_ok=True)


# ---- Talking to the Pico ----

class Pico:
    def __init__(self, port):
        self.port, self.link, self.data, self.board = port, None, b"", None
        self.trouble = ""    # why the last connect() didn't work
        self.old = False     # its firmware is older than this version of MicroBlood

    def find(self):
        if self.port:
            return self.port
        from serial.tools import list_ports
        return next((p.device for p in list_ports.comports() if p.vid == 0x2E8A), None)

    def connect(self):
        """Try once. True if a Pico with MicroBlood on it answered."""
        import serial
        port, self.trouble = self.find(), "No board"
        if not port:
            if not self.port and installer.ports():
                self.trouble = "Board without MicroBlood"
            return False
        try:
            self.link = serial.serial_for_url(port, baudrate=115200, timeout=0.02, write_timeout=5, exclusive=True)
            self.data = b""
            self.send(b"H")
            end = time.time() + 2
            while time.time() < end:
                for kind, body in self.messages():
                    if kind == "H":
                        words = body.decode().split()
                        self.board, self.trouble, self.old = words[-1], "", not words[1].isdigit() or int(words[1]) < FIRMWARE.get(words[-1], 2)
                        return True
            self.trouble = "Board without MicroBlood"
        except (OSError, serial.SerialException) as e:
            text = str(e).lower()
            self.trouble = ("Board in use by another program" if "lock" in text or "busy" in text else
                            "No permission to use the board" if "permission" in text or "denied" in text else "No board")
        self.close()
        return False

    def close(self):
        if self.link:
            try:
                self.link.close()
            except OSError:
                pass
        self.link = None

    def send(self, command, body=b""):
        self.link.write(b"MB\x01" + command + struct.pack("<II", len(body), zlib.crc32(body)) + body)

    def messages(self):
        self.data += self.link.read(max(1, self.link.in_waiting))
        while True:
            start = self.data.find(b"\x02")
            if start < 0:
                self.data = b""
                return
            self.data = self.data[start:]
            if len(self.data) < 4:
                return
            kind, size = chr(self.data[1]), struct.unpack("<H", self.data[2:4])[0]
            if len(self.data) < 4 + size:
                return
            body, self.data = self.data[4:4 + size], self.data[4 + size:]
            yield kind, body

    def ask(self, command, body=b"", wait=10):
        self.send(command, body)
        end = time.time() + wait
        while time.time() < end:
            for kind, reply in self.messages():
                if kind == "K":
                    return
                if kind == "E":
                    raise BuildError("The board said: " + reply.decode())
        raise BuildError("The board didn't answer.")


def show(kind, body, functions):
    if kind == "P":
        sys.stdout.buffer.write(body)
        sys.stdout.flush()
    elif kind == "F":
        say("the program finished")
    elif kind == "T":
        why, fn, _ = struct.unpack("<III", body)
        where = f" in {functions[fn]}" if why and fn in functions else ""
        say(f"crashed: {CRASHES.get(why, f'trap {why}')}{where}. Fix it and save to run again.", "31")


def snapshot(project):
    files = {}
    for path in project.rglob("*.blood"):
        try:
            files[path] = path.stat().st_mtime_ns
        except OSError:
            pass  # an editor is replacing it right now
    return files


# ---- Commands ----

def cmd_new(args):
    if args.project.exists() and any(args.project.iterdir()):
        sys.exit(f"{args.project} already has files in it.")
    shutil.copytree(HERE / "starter", args.project, dirs_exist_ok=True)
    if args.example:
        shutil.copyfile(HERE / "examples" / f"{args.example}.blood", args.project / "main.blood")
    say(f"made {args.project}. Now run:  {ME} run {args.project}")


def need_project(project):
    if not (project / "package.blood").exists():
        sys.exit(f"No package.blood in {project}. Make a project with:  {ME} new NAME")


def cmd_run(args):
    import serial
    need_project(args.project)
    builder, pico = Builder(args.project), Pico(args.port)
    trim_cache()
    image, functions, seen, waiting, sent = None, {}, None, False, None
    say(f"watching {args.project}, press Ctrl+C to stop")
    while True:
        now = snapshot(args.project)
        if now != seen:
            seen, started = now, time.time()
            try:
                image = builder.build()
                functions = dict(builder.functions)
                sent = None
            except BuildError as e:
                say("can't build this yet, so the board keeps running the last version:", "31")
                print(e, flush=True)
        try:
            if not pico.link:
                if not pico.connect():
                    if waiting != pico.trouble:
                        waiting = pico.trouble
                        say(f"{waiting}. Waiting for a board with MicroBlood on it...", "33")
                    time.sleep(0.3)
                    continue
                say(f"connected to a {pico.board.replace('seeed_', '')}")
                waiting, sent = False, None
            if image and sent is not image:
                sent = image
                pico.ask(b"R", image)
                after = f", {time.time() - started:.1f} s after saving" if started else ""
                say(f"running ({len(image) / 1024:.1f} KB{after})", "32")
                started = None
            for kind, body in pico.messages():
                show(kind, body, functions)
        except BuildError as e:
            say(str(e), "31")
        except (OSError, serial.SerialException):
            say("the board was unplugged", "33")
            pico.close()


def connect_or_exit(args, tries=3):
    pico = Pico(args.port)
    for _ in range(tries):
        if pico.connect():
            return pico
        time.sleep(0.3)
    sys.exit(f"{pico.trouble}. " + ("Close it first, such as the editor." if "in use" in pico.trouble else f"See steps 1 and 2 at {installer.WEB}"))


def cmd_save(args):
    need_project(args.project)
    image = Builder(args.project).build()
    connect_or_exit(args).ask(b"S", image, wait=30)
    say("saved. The board now runs this whenever it gets power.", "32")


def cmd_clear(args):
    connect_or_exit(args).ask(b"D")
    say("removed the saved program")


def cmd_flash(args):
    say(f"this replaces what is on the board now with MicroBlood for a {installer.BOARDS[args.board][0]}", "33")
    installer.install(args.board, say)
    connect_or_exit(args, 40)
    say("done. The board is ready.", "32")


def cmd_update(args):
    found = installer.new_version(VERSION)
    if not found:
        return say(f"{VERSION} is the newest version", "32")
    if installer.PACKAGED:
        return say(f"{found[0]} is out: {installer.WEB}/releases/latest\n{installer.how_to_update()}", "33")
    installer.update()
    say(f"updated to {found[0]}:", "32")
    print("\n".join(f"  {line}" for line in found[1]))


COMMANDS = (("new", cmd_new, "make a new project"), ("run", cmd_run, "run, and run again on every save"),
            ("save", cmd_save, "keep the program on the Pico"), ("clear", cmd_clear, "remove the kept program"),
            ("flash", cmd_flash, "put MicroBlood on a board"), ("update", cmd_update, "get the newest version"))


def main():
    parser = argparse.ArgumentParser(prog=ME.split()[-1], description=__doc__.replace("python microblood.py", ME), formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", help="serial port, if it isn't found by itself (COM5, /dev/ttyACM0, ...)")
    parser.add_argument("--version", action="version", version=f"MicroBlood {VERSION}")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, func, about in COMMANDS:
        sub = commands.add_parser(name, help=about)
        sub.set_defaults(func=func)
        if name == "flash":
            sub.add_argument("board", choices=installer.BOARDS)
        elif name not in ("clear", "update"):
            if name == "new":
                sub.add_argument("--example", choices=sorted(p.stem for p in (HERE / "examples").glob("*.blood")))
            sub.add_argument("project", type=Path, nargs=None if name == "new" else "?", default=Path("."))
    args = parser.parse_args()
    try:
        args.func(args)
    except (BuildError, installer.InstallError) as e:
        sys.exit(str(e))
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
