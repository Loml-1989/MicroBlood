"""Tests microblood.py against a pretend board. The example builds need Blood, clang and ld.lld."""
import shutil, sys, tempfile, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import microblood as mb
from fake_board import FakeBoard

HAVE_BLOOD = bool((shutil.which("blood") or (Path.home() / ".blood/bin/blood").exists()) and shutil.which("clang") and shutil.which("ld.lld"))


class Talking(unittest.TestCase):
    def setUp(self):
        self.board = FakeBoard()
        self.pico = mb.Pico(self.board.port)
        self.addCleanup(self.pico.close)

    def test_connects_and_sends_a_program(self):
        self.assertTrue(self.pico.connect())
        self.assertEqual(self.pico.board, "pico")
        self.pico.ask(b"R", b"x" * 20000)
        self.assertEqual(self.board.got[-1], ("R", 20000))

    def test_output_split_over_reads(self):
        self.pico.connect()
        self.board.print("a" * 300)
        self.board.print("é\n")
        text, end = b"", time.time() + 3
        while not text.endswith(b"\n") and time.time() < end:
            text += b"".join(body for kind, body in self.pico.messages() if kind == "P")
        self.assertEqual(text.decode(), "a" * 300 + "é\n")

    def test_refusal_is_reported(self):
        self.pico.connect()
        self.board.answer = lambda *_: self.board.send("E", b"too big")
        with self.assertRaisesRegex(mb.BuildError, "too big"):
            self.pico.ask(b"R", b"x")

    def test_second_program_is_told_the_board_is_in_use(self):
        self.pico.connect()
        other = mb.Pico(self.board.port)
        self.assertFalse(other.connect())
        self.assertIn("in use", other.trouble)

    def test_board_without_microblood(self):
        other = mb.Pico(FakeBoard(firmware=False).port)
        self.assertFalse(other.connect())
        self.assertIn("without MicroBlood", other.trouble)


@unittest.skipUnless(HAVE_BLOOD, "needs Blood, clang and ld.lld")
class Building(unittest.TestCase):
    def test_every_example_builds(self):
        examples = sorted((ROOT / "examples").glob("*.blood"))
        self.assertTrue(examples)
        for example in [ROOT / "starter" / "main.blood", *examples]:
            with self.subTest(example.stem), tempfile.TemporaryDirectory() as tmp:
                project = Path(tmp) / "app"
                shutil.copytree(ROOT / "starter", project)
                shutil.copyfile(example, project / "main.blood")
                self.assertGreater(len(mb.Builder(project).build()), 200)    # small programs really are under 1 KB


class Firmware(unittest.TestCase):
    def test_uf2_files_are_whole_and_for_the_right_chip(self):
        files = sorted((ROOT / "firmware").glob("*.uf2"))
        self.assertEqual(len(files), 5)
        for f in files:
            data = f.read_bytes()
            self.assertEqual(len(data) % 512, 0, f.name)
            blocks = [data[i:i + 512] for i in range(0, len(data), 512)]
            self.assertTrue(all(b[:8] == b"UF2\n\x57\x51\x5d\x9e" for b in blocks), f.name)
            chip = 0xE48BFF59 if "pico2" in f.name else 0xE48BFF56
            self.assertIn(chip, {int.from_bytes(b[28:32], "little") for b in blocks}, f.name)


if __name__ == "__main__":
    unittest.main()
