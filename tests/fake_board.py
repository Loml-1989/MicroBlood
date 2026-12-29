"""A pretend board on a pseudo-terminal. It speaks the same protocol as firmware/main.c."""
import os, pty, select, struct, threading, tty, zlib


class FakeBoard:
    def __init__(self, firmware=True):
        self.master, self.slave = pty.openpty()
        tty.setraw(self.slave)
        self.port, self.firmware, self.got = os.ttyname(self.slave), firmware, []
        self.plugged = True
        self.on_run = lambda: self.print(f"run number {sum(c in 'RS' for c, _ in self.got)}\n")
        threading.Thread(target=self.listen, daemon=True).start()

    def listen(self):
        data = b""
        while self.plugged:
            if not select.select([self.master], [], [], 0.05)[0]:
                continue
            data += os.read(self.master, 65536)
            while len(data) >= 12 and data.startswith(b"MB\x01"):
                command, (size, crc) = chr(data[3]), struct.unpack("<II", data[4:12])
                if len(data) < 12 + size:
                    break
                body, data = data[12:12 + size], data[12 + size:]
                if self.firmware:
                    self.answer(command, body, crc)
        os.close(self.slave)
        os.close(self.master)

    def answer(self, command, body, crc):
        if zlib.crc32(body) != crc:
            return self.send("E", b"damaged")
        self.got.append((command, len(body)))
        if command == "H":
            return self.send("H", b"MicroBlood 2 pico")
        self.send("K", b"ok")
        if command in "RS":
            self.on_run()

    def send(self, kind, body=b""):
        os.write(self.master, b"\x02" + kind.encode() + struct.pack("<H", len(body)) + body)

    def print(self, text):
        self.send("P", text.encode())

    def commands(self):
        return "".join(c for c, _ in self.got if c != "H")

    def unplug(self):
        self.plugged = False
