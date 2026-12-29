"""Tests the editor with a hidden window and a pretend board. Works on a copy, so your programs are safe."""
import os, shutil, struct, sys, tempfile, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
from fake_board import FakeBoard
from test_tool import HAVE_BLOOD

try:
    import PySide6
except ImportError:
    PySide6 = None

if PySide6 and HAVE_BLOOD:
    TMP = tempfile.TemporaryDirectory(prefix="microblood-test-")
    COPY = Path(TMP.name) / "microblood"
    COPY.mkdir()
    os.environ.update(QT_QPA_PLATFORM="offscreen", XDG_CONFIG_HOME=TMP.name)
    for name in ("editor.py", "microblood.py", "installer.py"):
        shutil.copy(ROOT / name, COPY)
    for name in ("assets", "examples", "firmware", "starter", "support"):
        shutil.copytree(ROOT / name, COPY / name)
    sys.modules.pop("microblood", None)
    sys.modules.pop("installer", None)
    sys.path.insert(0, str(COPY))
    import editor as ed
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    APP = QApplication.instance() or QApplication([])
    APP.setStyle("Fusion")
    APP.setStyleSheet(ed.STYLE)


@unittest.skipUnless(PySide6 and HAVE_BLOOD, "needs PySide6, Blood, clang and ld.lld")
class Editor(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(COPY / "programs", ignore_errors=True)
        self.board = FakeBoard()
        for owner, name in ((ed.mb.Pico, "find"), (ed.installer, "ports"), (ed.installer, "drives")):
            self.addCleanup(setattr, owner, name, getattr(owner, name))      # the other tests need the real ones
        ed.mb.Pico.find = lambda _: self.board and self.board.port
        ed.installer.ports = ed.installer.drives = lambda: []
        self.w = ed.Window()
        self.w.show()
        self.file = COPY / "programs" / "warm-light" / "main.blood"
        self.until(lambda: "Pico" in self.w.label.text())

    def tearDown(self):
        self.w.saved = self.w.code.toPlainText()     # nothing to ask about
        self.w.close()

    def until(self, true, seconds=20):
        end = time.time() + seconds
        while time.time() < end:
            APP.processEvents()
            if true():
                return
            time.sleep(0.005)
        self.fail(f"took too long. Output: {self.out()[-300:]!r} Line: {self.w.message[0]!r} {self.w.trouble!r} Board: {self.w.label.text()!r}")

    def told(self, text):
        self.until(lambda: text in self.w.message[0])

    def text(self):
        return self.w.code.toPlainText()

    def put_cursor(self, word):
        self.w.code.setTextCursor(self.w.code.document().find(word))
        c = self.w.code.textCursor()
        c.setPosition(c.selectionStart())
        self.w.code.setTextCursor(c)

    def out(self):
        return self.w.out.toPlainText()

    def swap(self, old, new):
        c = self.w.code.document().find(old)
        self.assertFalse(c.isNull(), old)
        c.insertText(new)

    def test_first_start_makes_a_program_and_ctrl_s_runs_it(self):
        self.assertEqual(ed.programs(), ["warm-light"])
        QTest.keyClick(self.w.code, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
        self.until(lambda: "run number 1" in self.out())
        self.assertGreater(self.board.got[-1][1], 5000)

    def test_mistakes_are_marked_and_never_sent(self):
        self.swap("on = !on", "onn = !on")
        self.assertTrue(self.w.dirty())
        self.until(lambda: self.w.code.marks)
        line = self.w.code.toPlainText()[:self.w.code.toPlainText().index("onn = ")].count("\n") + 1
        self.assertEqual(self.w.code.marks[0][0], line)
        self.assertNotIn("onn", self.file.read_text())
        self.assertIn(f"Line {line}:", self.w.trouble)
        self.put_cursor("fn run()")
        self.w.code.insertPlainText("\n\n")                        # the mark moves along with its line
        self.assertEqual(self.w.code.spots[0].blockNumber(), line + 1)
        self.w.line.click()
        self.assertEqual(self.w.code.textCursor().blockNumber(), line + 1)
        self.w.run()
        self.told("Not sent")
        self.assertEqual(self.board.commands(), "")
        self.swap("onn = !on", "on = !on")
        self.until(lambda: not self.w.trouble)

    def test_stop_keep_and_remove(self):
        self.w.keep_it()
        self.told("Kept on the board")
        self.w.halt.click()
        self.told("Stopped.")
        self.w.board.jobs.put(("clear",))
        self.told("no longer keeps")
        self.assertEqual(self.board.commands(), "SXD")

    def test_crash_and_unplugging_are_explained(self):
        self.w.run()
        self.until(lambda: "run number 1" in self.out())
        self.board.send("T", struct.pack("<III", 2, 0, 0))
        self.until(lambda: "Crashed: division by zero" in self.out())
        old, self.board = self.board, None
        old.unplug()
        self.told("unplugged")
        self.until(lambda: "No board" in self.w.label.text())
        self.board = FakeBoard()
        self.until(lambda: self.board.commands() == "R")      # carries on by itself

    def test_fast_printing_does_not_freeze_the_window(self):
        self.board.on_run = lambda: [self.board.print(f"line {i}\n") for i in range(20000)]
        self.w.run()
        longest, end = 0, time.time() + 20
        while "line 19999" not in self.out() and time.time() < end:
            start = time.time()
            APP.processEvents()
            longest = max(longest, time.time() - start)
            time.sleep(0.002)
        self.assertIn("line 19999", self.out())
        self.assertLess(longest, 0.5)

    def test_typing_help(self):
        code = self.w.code
        code.setPlainText("fn a() {")
        code.moveCursor(ed.QTextCursor.MoveOperation.End)
        QTest.keyClick(code, Qt.Key.Key_Return)
        QTest.keyClicks(code, "gl")
        QTest.keyClick(code, Qt.Key.Key_Return)
        self.assertEqual(code.toPlainText(), "fn a() {\n    pico.Pico.glow(50)")
        code.toggle_comment()
        self.assertIn("    // pico.Pico.glow(50)", code.toPlainText())
        code.toggle_comment()
        QTest.keyClick(code, Qt.Key.Key_Return)
        QTest.keyClicks(code, 'x("')
        self.assertTrue(code.toPlainText().endswith('\n    x("")'))

    def test_changes_from_other_programs(self):
        self.file.write_text(self.file.read_text() + "// from outside\n")
        self.until(lambda: "from outside" in self.w.code.toPlainText())
        self.w.code.insertPlainText("// mine\n")
        self.file.write_text("// theirs\n")
        self.told("Another program changed")
        self.assertIn("// mine", self.w.code.toPlainText())

    def test_new_rename_delete(self):
        ask = ed.Ask(self.w, "New program", "Create")
        for bad in ("warm-light", "../up", ""):
            ask.name.setText(bad)
            ask.check()
            self.assertFalse(hasattr(ask, "answer"), bad)
        ask.name.setText("my lamp")
        ask.check()
        ed.make_program(ask.answer)
        self.w.open(ask.answer)
        self.assertEqual((self.w.project.name, self.w.pick.currentText()), ("my-lamp", "my-lamp"))
        self.w.code.insertPlainText("// kept\n")
        self.w.save()
        self.w.rename_to("desk-lamp")
        self.assertEqual(ed.programs(), ["desk-lamp", "warm-light"])
        self.assertIn("// kept", self.text())
        trash = Path(TMP.name) / "trash"
        shutil.rmtree(trash, ignore_errors=True)
        ed.QFile.moveToTrash, before = staticmethod(lambda f: bool(shutil.move(f, trash))), ed.QFile.moveToTrash
        try:
            self.w.delete_now()
            self.assertEqual((ed.programs(), self.w.project.name), (["warm-light"], "warm-light"))
            shutil.rmtree(trash)
            self.w.delete_now()
            self.assertEqual(ed.programs(), ["warm-light"])      # there is always one to start with
        finally:
            ed.QFile.moveToTrash = before

    def test_every_run_starts_with_a_clean_output(self):
        for n in (1, 2):
            self.w.run()
            self.until(lambda: self.out() == f"run number {n}\n")
        self.told("Running")

    def test_put_microblood_on_a_board(self):
        self.board.unplug()
        self.board = FakeBoard(firmware=False)                       # a board that runs something else
        self.until(lambda: "without" in self.w.label.text())
        self.assertEqual(self.w.act, self.w.put_on_board)            # the line at the bottom offers it
        drive = Path(TMP.name) / "drive"
        drive.mkdir(exist_ok=True)
        ask = ed.PutOnBoard(self.w, self.w.board)
        ask.pick.setCurrentIndex(ask.pick.findData("xiao_rp2040"))
        ask.start()
        self.until(lambda: "BOOT button" in ask.note.text())
        def copied():                                                # once it has the file, the board starts as MicroBlood
            self.board.firmware = (drive / "microblood.uf2").exists()
            return ask.go.text() == "Close"
        ed.installer.drives = lambda: [(drive, "RP2040")]
        self.until(copied)
        self.assertIn("Done", ask.note.text())
        self.until(lambda: "Pico" in self.w.label.text() and not self.w.act)
        self.w.run()
        self.told("Running")

    def test_installing_can_be_cancelled(self):
        ask = ed.PutOnBoard(self.w, self.w.board)
        ask.start()
        self.until(lambda: "BOOT button" in ask.note.text())
        ask.reject()
        self.w.run()                                                 # the board is free again
        self.told("Running")

    def test_updates_are_offered(self):
        self.w.show_news(None, True)
        self.assertIn("newest version", self.w.message[0])
        self.w.show_news(("9.0.0", ["Better"]), False)
        self.assertIn("9.0.0 is out", self.w.message[0])
        self.assertIsNotNone(self.w.act)
        self.w.show_news("Are you online?", False)                   # only said if you asked
        self.assertIn("9.0.0", self.w.message[0])
        ed.installer.update, before = lambda: None, ed.installer.update
        self.w.start_again = lambda: started.append(True)
        started = []
        try:
            self.w.update_now()
        finally:
            ed.installer.update = before
        self.assertEqual(started, [True])

    def test_set_up_shows_what_is_missing(self):
        ed.mb.missing_tools, before = lambda: ["blood"], ed.mb.missing_tools
        try:
            box = ed.SetUp(self.w)
            words = " ".join(l.text() for l in box.findChildren(ed.QLabel))
            self.assertIn("blood-lang.org", words)
            self.assertNotIn("Paste this into a terminal: sudo pacman", words)
        finally:
            ed.mb.missing_tools = before

    def test_find(self):
        code = self.w.code
        code.open_finder()
        QTest.keyClicks(code.finder, "BASE")
        first = code.textCursor().selectionStart()
        self.assertEqual(code.textCursor().selectedText().lower(), "base")
        QTest.keyClick(code.finder, Qt.Key.Key_Return)
        self.assertGreater(code.textCursor().selectionStart(), first)
        QTest.keyClick(code.finder, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(code.textCursor().selectionStart(), first)
        QTest.keyClick(code.finder, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)    # round to the last one
        self.assertEqual(code.textCursor().selectionStart(), self.text().lower().rindex("base"))
        QTest.keyClick(code.finder, Qt.Key.Key_Escape)
        self.assertTrue(code.finder.isHidden())

    def test_moving_and_copying_lines(self):
        code = self.w.code
        code.setPlainText("one\ntwo\nthree")
        self.put_cursor("two")
        code.move_line(1)
        self.assertEqual(self.text(), "one\nthree\ntwo")
        code.move_line(1)                                          # already the last line
        code.move_line(-1); code.move_line(-1)
        self.assertEqual(self.text(), "two\none\nthree")
        code.copy_line()
        self.assertEqual(self.text(), "two\ntwo\none\nthree")
        code.undo()
        self.assertEqual(self.text(), "two\none\nthree")

    def test_backspace_home_and_brackets(self):
        code, key = self.w.code, Qt.Key
        code.setPlainText("")
        QTest.keyClicks(code, "f(")
        self.assertEqual(self.text(), "f()")
        QTest.keyClick(code, key.Key_Backspace)
        self.assertEqual(self.text(), "f")
        code.setPlainText("        x = (a[1])")
        self.put_cursor("x")
        QTest.keyClick(code, key.Key_Backspace)
        self.assertEqual(self.text(), "    x = (a[1])")
        code.moveCursor(ed.QTextCursor.MoveOperation.End)
        self.assertEqual(sorted(code.brackets()), [8, 13])
        QTest.keyClick(code, key.Key_Home)
        self.assertEqual(code.textCursor().position(), 4)
        QTest.keyClick(code, key.Key_Home)
        self.assertEqual(code.textCursor().position(), 0)

    def test_colour_dots(self):
        code = self.w.code
        code.setPlainText("fn breathe(red: u32, green: u32, blue: u32) {}\nfn other(a: u32, b: u32, c: u32) {}")
        names = lambda line: [c.name() for c in code.dots(line)]
        self.assertEqual(names("breathe(255, 90, 0)  // color(1, 2, 3)"), ["#ff5a00"])
        self.assertEqual(names("pico.Pico.color(0, 0, 255)"), ["#0000ff"])
        self.assertEqual(names("other(1, 2, 3) color(300, 0, 0) color(x, 0, 0)"), [])


if __name__ == "__main__":
    unittest.main()
