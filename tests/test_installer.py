"""Tests putting MicroBlood on a board, and updating. Uses pretend drives and throwaway git copies in a temporary folder."""
import os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import installer as ins


class Boards(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()) if hasattr(self, "enterContext") else tempfile.mkdtemp())
        self.keep = ins.folders, ins.ports, ins.restart
        ins.folders, ins.ports, self.steps = lambda: [self.tmp], lambda: [], []

    def tearDown(self):
        ins.folders, ins.ports, ins.restart = self.keep
        shutil.rmtree(self.tmp, ignore_errors=True)

    def wait_for_firmware(self, name="RPI-RP2"):
        (self.tmp / "INFO_UF2.TXT").write_text(f"UF2 Bootloader v3.0\nModel: Raspberry Pi RP2\nBoard-ID: {name}\n")

    def test_every_board_gets_its_own_firmware(self):
        for board, (_, chip) in ins.BOARDS.items():
            self.wait_for_firmware("RPI-RP2" if chip == "RP2040" else "RP2350")
            self.assertTrue(ins.install(board, self.steps.append))
            self.assertEqual((self.tmp / "microblood.uf2").read_bytes(), (ROOT / "firmware" / f"microblood-{board}.uf2").read_bytes())

    def test_wrong_chip_is_refused_before_writing(self):
        self.wait_for_firmware("RP2350")
        with self.assertRaisesRegex(ins.InstallError, "RP2350 chip.*Nothing was changed"):
            ins.install("pico", self.steps.append)
        self.assertFalse((self.tmp / "microblood.uf2").exists())

    def test_other_drives_are_left_alone(self):
        self.assertEqual(ins.drives(), [])                                  # an ordinary USB stick
        self.wait_for_firmware("SAMD21G18A-Feather-v0")                     # a board with another chip
        self.assertEqual(ins.drives(), [])

    def test_a_running_board_is_restarted_first(self):
        ins.ports, ins.restart = lambda: [("/dev/pretend", None)], lambda port: self.wait_for_firmware()
        self.assertTrue(ins.install("xiao_rp2040", self.steps.append))
        self.assertEqual(self.steps, ["Restarting the board…", "Copying MicroBlood to the board…"])

    def test_asks_for_the_button_and_can_be_stopped(self):
        self.assertFalse(ins.install("pico", self.steps.append, stop=lambda: bool(self.steps)))
        self.assertIn("BOOT button", self.steps[0])
        with self.assertRaisesRegex(ins.InstallError, "Try another USB cable"):
            ins.install("pico", self.steps.append, patience=0)


@unittest.skipUnless(shutil.which("git"), "needs git")
class Updates(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.online, self.mine, self.keep = self.tmp / "online", self.tmp / "mine", ins.HERE
        self.online.mkdir()
        self.git("init", "-q", "-b", "main")
        self.release("1.1.0", "First")
        subprocess.run(["git", "clone", "-q", str(self.online), str(self.mine)], check=True)
        ins.HERE = self.mine
        (self.mine / "programs").mkdir()
        (self.mine / "programs" / "lamp.blood").write_text("mine")

    def tearDown(self):
        ins.HERE = self.keep
        shutil.rmtree(self.tmp)

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.online), "-c", "user.name=test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false", *args], check=True)

    def release(self, version, about):
        (self.online / "microblood.py").write_text(f'VERSION = "{version}"\n')
        self.git("add", ".")
        self.git("commit", "-q", "-m", about)

    def test_update(self):
        self.assertIsNone(ins.new_version("1.1.0"))
        self.release("1.10.0", "Boards can sing")
        self.assertEqual(ins.new_version("1.1.0"), ("1.10.0", ["Boards can sing"]))
        self.assertIn("1.1.0", (self.mine / "microblood.py").read_text())    # looking changes nothing
        ins.update()
        self.assertIn("1.10.0", (self.mine / "microblood.py").read_text())
        self.assertEqual((self.mine / "programs" / "lamp.blood").read_text(), "mine")
        self.assertIsNone(ins.new_version("1.10.0"))

    def test_your_own_changes_are_never_overwritten(self):
        self.release("2.0.0", "Big")
        (self.mine / "microblood.py").write_text("my own change")
        ins.new_version("1.1.0")
        with self.assertRaisesRegex(ins.InstallError, "you changed files.*microblood.py"):
            ins.update()
        self.assertEqual((self.mine / "microblood.py").read_text(), "my own change")

    def test_clear_words_when_it_cannot_look(self):
        shutil.move(self.online, self.tmp / "gone")
        with self.assertRaisesRegex(ins.InstallError, "Are you online"):
            ins.new_version("1.1.0")
        shutil.rmtree(self.mine / ".git")
        with self.assertRaisesRegex(ins.InstallError, "git clone"):
            ins.new_version("1.1.0")


if __name__ == "__main__":
    unittest.main()
