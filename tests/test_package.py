"""Tests the copy that pacman or pip installs. It has a file `packaged`, and it must never write next to itself."""
import os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ("editor.py", "installer.py", "install.sh", "launch.py", "microblood.py", "assets", "examples", "firmware", "starter", "support")


class Packaged(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.copy, self.home = self.tmp / "installed", self.tmp / "home"
        self.copy.mkdir()
        self.home.mkdir()
        for name in FILES:
            (shutil.copytree if (ROOT / name).is_dir() else shutil.copy)(ROOT / name, self.copy / name)
        self.env = {**os.environ, "HOME": str(self.home), "USERPROFILE": str(self.home), "PYTHONDONTWRITEBYTECODE": "1", "QT_QPA_PLATFORM": "offscreen"}
        self.env.pop("XDG_DATA_HOME", None)

    def by(self, how):
        (self.copy / "packaged").write_text(how + "\n")

    def run_it(self, *cmd):
        return subprocess.run([str(c) for c in cmd], capture_output=True, text=True, env=self.env, cwd=self.home)

    def python(self, code):
        done = self.run_it(sys.executable, "-c", f"import sys; sys.path.insert(0, {str(self.copy)!r})\n{code}")
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def test_programs_go_in_your_home_folder(self):
        self.assertEqual(self.python("import installer; print(installer.PROGRAMS)"), str(self.copy / "programs"))
        self.by("pacman")
        self.assertEqual(self.python("import installer; print(installer.PROGRAMS)"), str(self.home / "MicroBlood" / "programs"))

    def test_looks_for_releases_and_never_updates_itself(self):
        self.by("pacman")
        look = ("import installer as i; i.latest_release = lambda: 'https://example.com/releases{}'\n"
                "print(i.new_version('1.9.0'))")
        self.assertEqual(self.python(look.format("/tag/v1.10.0")), "('1.10.0', [])")
        self.assertEqual(self.python(look.format("/tag/v1.9.0")), "None")
        self.assertEqual(self.python(look.format("")), "None")                 # nothing released yet
        told = self.python("import installer as i, microblood as m\ni.latest_release = lambda: '/tag/v99.0'\n"
                           "def no(): raise SystemExit('tried to update itself')\ni.update = no\nm.cmd_update(None)")
        self.assertIn("99.0 is out", told)
        self.assertIn("pacman -U", told)
        self.by("pip")
        self.assertIn("pip install --upgrade microblood", self.python("import installer; print(installer.how_to_update())"))

    def test_the_command(self):
        done = self.run_it(sys.executable, self.copy / "launch.py", "new", "lamp", "--example", "warm_light")
        self.assertIn("microblood run lamp", done.stdout)
        self.assertEqual((self.home / "lamp" / "main.blood").read_bytes(), (ROOT / "examples" / "warm_light.blood").read_bytes())
        self.assertRegex(self.run_it(sys.executable, self.copy / "launch.py", "--version").stdout, r"^MicroBlood \d")
        self.assertIn("usage: microblood ", self.run_it(sys.executable, self.copy / "launch.py", "--help").stdout)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux only")
    def test_app_launcher_entry(self):
        self.env["PYTHON"] = sys.executable
        command, app = self.home / ".local/bin/microblood", self.home / ".local/share/applications/microblood.desktop"
        self.run_it("sh", self.copy / "install.sh")
        self.assertRegex(self.run_it(command, "--version").stdout, r"^MicroBlood \d")
        self.run_it("sh", self.copy / "install.sh", "remove")
        self.assertFalse(command.exists() or app.exists())
        self.by("pip")
        command.write_text("made by pip")
        self.run_it("sh", self.copy / "install.sh")
        self.assertIn(f'Exec="{sys.executable}" "{self.copy}/launch.py"', app.read_text())
        self.run_it("sh", self.copy / "install.sh", "remove")
        self.assertEqual(command.read_text(), "made by pip")
        self.assertFalse(app.exists())


if __name__ == "__main__":
    unittest.main()
