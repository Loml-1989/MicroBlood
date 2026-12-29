#!/usr/bin/env python3
"""MicroBlood editor: write Blood, press Ctrl+S, and the board runs it.

    python3 editor.py          opens the last program
    python3 editor.py lamp     opens the program in `programs/lamp`

Your programs are in the folder `programs`, or in `~/MicroBlood/programs` if pacman or pip installed this. Uses microblood.py for building and for talking to the board.
"""
import codecs, os, queue, re, shutil, struct, subprocess, sys, tempfile, threading, time
from pathlib import Path

from PySide6.QtCore import QEvent, QFile, QFileSystemWatcher, QPointF, QRect, QSettings, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QIcon, QKeySequence, QPainter, QShortcut, QStandardItem, QStandardItemModel,
                           QSyntaxHighlighter, QTextCharFormat, QTextCursor, QTextFormat)
from PySide6.QtWidgets import (QApplication, QComboBox, QCompleter, QDialog, QHBoxLayout, QLabel, QLineEdit, QMenu,
                               QMessageBox, QPlainTextEdit, QPushButton, QSplitter, QTextEdit, QToolTip, QVBoxLayout, QWidget)

import installer, microblood as mb

HERE = Path(__file__).resolve().parent
PROGRAMS = installer.PROGRAMS
BLACK, PANEL, LINE, RED, PAPER, DIM = "#0b0909", "#151112", "#2a2123", "#dc1f3a", "#f2ecea", "#a08b8f"
SOFT, GOLD, CLAY, ROSE, GOOD = "#ff6b7f", "#e8b872", "#e0a690", "#d98f9f", PAPER
KEYWORDS = """fn let const if else while for in match return break continue struct enum trait impl service extern pub
namespace provide needs use requires ensures as loop type test defer move mut and or not self true false""".split()
SAMPLE = {"text": '"Hello\\n"', "on": "true", "percent": "50", "ms": "500", "pin": "15", "hz": "440",
          "red": "255", "green": "0", "blue": "0"}

STYLE = f"""
* {{ font-family: Outfit, 'Noto Sans', sans-serif; font-size: 14px; color: {PAPER}; }}
QWidget#root, QDialog, QMessageBox {{ background: {BLACK}; }}
QPlainTextEdit {{ background: {PANEL}; border: 0; border-radius: 14px; padding: 8px 6px; selection-background-color: #5a1a26; }}
QPlainTextEdit#out {{ background: transparent; border-top: 1px solid {LINE}; border-radius: 0; padding: 8px 14px; }}
QPlainTextEdit, QPlainTextEdit * {{ font-family: 'JetBrains Mono', monospace; }}
QPushButton, QComboBox, QLineEdit {{ background: transparent; border: 1px solid transparent; border-radius: 11px; padding: 6px 14px; }}
QPushButton:hover, QComboBox:hover {{ background: #1d1618; }}
QPushButton:focus, QComboBox:focus {{ border-color: #6d2333; }}
QPushButton:disabled {{ color: #5d4e51; }}
QPushButton#go {{ background: {RED}; color: white; font-weight: 600; min-width: 66px; }}
QPushButton#go:hover {{ background: #ee3a53; }} QPushButton#go:focus {{ border-color: #ff9aa8; }}
QPushButton#go:disabled {{ background: #4a1420; color: #a08b8f; border-color: #4a1420; }}
QPushButton#line {{ color: {DIM}; text-align: left; padding: 3px 8px; font-size: 13px; border-radius: 8px; }}
QLineEdit, QDialog QComboBox, QDialog QPushButton {{ background: {PANEL}; border-color: {LINE}; }}
QDialog QPushButton#go {{ background: {RED}; }}
QLineEdit:focus {{ border-color: {RED}; }}
QLineEdit#find {{ background: #241b1d; padding: 5px 10px; border-radius: 9px; }}
QComboBox#pick {{ font-size: 16px; font-weight: 600; padding: 5px 10px; }}
QPushButton::menu-indicator {{ width: 0; border: 0; }}
QComboBox::drop-down {{ width: 28px; border: 0; }}
QComboBox::down-arrow {{ image: url("{(HERE / 'assets' / 'arrow.svg').as_posix()}"); width: 12px; height: 12px; }}
QComboBox QAbstractItemView, QMenu, QListView {{ background: {PANEL}; border: 1px solid {LINE}; selection-background-color: #5a1a26; outline: 0; }}
QMenu {{ padding: 5px; }} QMenu::item {{ padding: 7px 18px; border-radius: 7px; }} QMenu::item:selected {{ background: #5a1a26; }}
QMenu::item:disabled {{ color: #5d4e51; }} QMenu::separator {{ height: 1px; background: {LINE}; margin: 5px 8px; }}
QLabel#dim {{ color: {DIM}; font-size: 13px; }}
QSplitter::handle {{ background: transparent; }}
QScrollBar {{ background: transparent; width: 8px; height: 8px; margin: 0; }}
QScrollBar::handle {{ background: #2e2326; border-radius: 4px; min-height: 30px; min-width: 30px; }}
QScrollBar::handle:hover {{ background: #5a4448; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; width: 0; height: 0; }}
QToolTip {{ background: #241b1d; color: {PAPER}; border: 1px solid #4a3338; padding: 6px; }}
"""


def programs():
    return sorted(p.parent.name for p in PROGRAMS.glob("*/package.blood"))


def make_program(name, example=None):
    shutil.copytree(HERE / "starter", PROGRAMS / name)
    if example:
        shutil.copyfile(example, PROGRAMS / name / "main.blood")


def board_functions():
    """Reads pico.blood: {name: (text to insert, signature, help)}."""
    out, notes = {}, []
    for line in (HERE / "starter" / "pico.blood").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("///"):
            notes.append(line[3:].strip())
            continue
        if m := re.match(r"fn (\w+)\((.*?)\)(?: -> (\w+))? = ", line):
            name, args, gives = m.groups()
            values = [SAMPLE.get(a.split(":")[0].strip(), "0") for a in args.split(",") if a.strip()]
            out[name] = (f"pico.Pico.{name}({', '.join(values)})", f"{name}({args})" + (f" -> {gives}" if gives else ""), " ".join(notes))
        notes = []
    return out


def problems(text):
    """Finds (line, column, message) in what Blood prints."""
    found = []
    for m in re.finditer(r"^\[\w+\] (?:rejected )?(?:\w+: )?(.*?)(?: \([\w./]+\))? at (\S+?):(\d+):(\d+)$", text, re.M):
        if Path(m[2]).name == "main.blood":
            found.append((int(m[3]), int(m[4]), m[1].replace("app.", "")))
    return found


class Board(QThread):
    """The only thread that builds programs and talks to the board."""
    printed = Signal(str)
    said = Signal(str, str)          # message, colour
    state = Signal(str, bool)        # text for the board label, usable
    failed = Signal(str)
    running = Signal(bool)
    fresh = Signal()                 # a new run begins
    step = Signal(str, bool, bool)   # installing on a board: text, over, worked

    def __init__(self):
        super().__init__()
        self.jobs, self.alive, self.cancel = queue.Queue(), True, False
        self.pico, self.image, self.functions, self.pending = mb.Pico(None), None, {}, ""

    def run(self):
        decoder, shown, next_try, last = codecs.getincrementaldecoder("utf-8")("replace"), None, 0, 0
        import serial
        while self.alive:
            try:
                if not self.pico.link and time.time() >= next_try:
                    next_try = time.time() + 1
                    now = (self.name(), True) if self.pico.connect() else (self.pico.trouble, False)
                    if now[1] and self.image:          # plugged back in: carry on where it was
                        self.start_image(b"R")
                    if now != shown:
                        shown = now
                        self.state.emit(*now)
                try:
                    job = self.jobs.get_nowait() if self.pico.link else self.jobs.get(timeout=0.1)
                except queue.Empty:
                    job = None
                if job:
                    self.work(*job)
                if self.pico.link:
                    for kind, body in self.pico.messages():
                        if kind == "P":
                            self.pending += decoder.decode(body)
                        elif kind == "F":
                            self.running.emit(False)
                            self.said.emit("The program finished.", DIM)
                        elif kind == "T":
                            self.crashed(body)
                    if self.pending and time.time() - last > 0.04:      # in small batches, so fast printing can't freeze the window
                        self.printed.emit(self.pending[-20000:])
                        self.pending, last = "", time.time()
            except mb.BuildError as e:
                self.failed.emit(str(e))
            except (OSError, serial.SerialException):
                self.pico.close()
                shown = "No board", False
                self.state.emit(*shown)
                self.running.emit(False)
                self.said.emit("The board was unplugged.", GOLD)
            except SystemExit as e:                                # a missing tool, such as clang
                self.failed.emit(str(e))
        self.pico.close()

    def crashed(self, body):
        why, fn, _ = struct.unpack("<III", body)
        self.running.emit(False)
        if why or fn:
            where = f" in {self.functions[fn]}" if fn in self.functions else ""
            self.said.emit(f"Crashed: {mb.CRASHES.get(why, f'trap {why}')}{where}.", SOFT)
        else:
            self.said.emit(f"Crashed: {mb.CRASHES[0]}.", SOFT)

    def start_image(self, command):
        self.pico.ask(command, self.image, wait=30)
        self.pending = ""
        self.fresh.emit()
        self.running.emit(True)

    def install(self, board):
        """Puts MicroBlood on a board, then waits until it answers."""
        self.cancel, stop = False, lambda: self.cancel or not self.alive
        self.pico.close()
        try:
            if not installer.install(board, lambda text: self.step.emit(text, False, False), stop):
                return self.step.emit("", True, False)
            self.step.emit("Waiting for the board to start…", False, False)
            end = time.time() + 20
            while time.time() < end and not stop():
                if self.pico.connect():
                    self.image = None
                    self.state.emit(self.name(), True)
                    return self.step.emit("Done. The board is ready.", True, True)
                time.sleep(0.4)
            self.step.emit(f"Copied, but the board doesn't answer: {self.pico.trouble}. Unplug it and plug it in again.", True, False)
        except (installer.InstallError, OSError) as e:
            self.step.emit(str(e), True, False)
        finally:
            if self.alive and not self.pico.link:      # stopped or failed: carry on with the board that is there
                self.pico.connect()

    def name(self):
        return self.pico.board.replace("seeed_", "").replace("_", " ").replace("pico", "Pico").replace("xiao rp", "XIAO RP")

    def work(self, what, project=None):
        if what == "install":
            self.install(project)
        elif what in ("run", "keep"):
            started, builder = time.time(), mb.Builder(project)
            self.image = builder.build()
            self.functions = dict(builder.functions)
            self.failed.emit("")
            if not self.pico.link:
                self.said.emit("Your code is fine. It starts when you plug in a board with MicroBlood.", GOLD)
                return
            self.start_image(b"S" if what == "keep" else b"R")
            size, took = len(self.image) / 1024, time.time() - started
            self.said.emit("Kept on the board. It starts whenever the board gets power." if what == "keep"
                           else f"Running ({size:.0f} KB, {took:.1f} s after saving)", GOOD)
        elif self.pico.link:
            self.pico.ask(b"X" if what == "stop" else b"D")
            self.image = None
            self.running.emit(False)
            self.said.emit("Stopped." if what == "stop" else "The board no longer keeps a program.", DIM)
        else:
            self.said.emit("No board is connected.", GOLD)


class Checker(QThread):
    """Checks the code while you type, on a copy. Never touches your file or the board."""
    checked = Signal(int, str)

    def __init__(self):
        super().__init__()
        self.wake, self.lock, self.next, self.alive = threading.Event(), threading.Lock(), None, True

    def ask(self, number, project, text):
        with self.lock:
            self.next = number, project, text
        self.wake.set()

    def run(self):
        with tempfile.TemporaryDirectory(prefix="microblood-") as tmp:
            while True:
                self.wake.wait()
                self.wake.clear()
                if not self.alive:
                    return
                with self.lock:
                    number, project, text = self.next
                try:
                    copy = Path(tmp) / "app"
                    shutil.rmtree(copy, ignore_errors=True)
                    copy.mkdir()
                    for f in project.glob("*.blood"):
                        shutil.copyfile(f, copy / f.name)
                    (copy / "main.blood").write_text(text, encoding="utf-8")
                    done = subprocess.run([mb.find_tool("BLOOD", "blood"), "check", "--all-errors", "--no-color"], cwd=copy,
                                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
                    self.checked.emit(number, "" if done.returncode == 0 else done.stdout + done.stderr)
                except (OSError, subprocess.SubprocessError, SystemExit):
                    pass

    def stop(self):
        self.alive = False
        self.wake.set()


class Colours(QSyntaxHighlighter):
    def __init__(self, doc):
        super().__init__(doc)
        def f(colour, bold=False, italic=False):
            x = QTextCharFormat()
            x.setForeground(QColor(colour))
            x.setFontItalic(italic)
            if bold:
                x.setFontWeight(QFont.Weight.DemiBold)
            return x
        self.rules = [(re.compile(r"\b\d[\d_]*(?:\.\d+)?(?:[iuf]\d+)?\b"), f(GOLD)),
                      (re.compile(r"\b(?:[A-Z]\w*|[iu](?:8|16|32|64|size)|f32|f64|bool|str)\b"), f(ROSE)),
                      (re.compile(r"\b[a-z_]\w*(?=\()"), f("#f4c9cf")),
                      (re.compile(r"\b(?:" + "|".join(KEYWORDS) + r")\b"), f(SOFT, True))]
        self.text, self.hole, self.note = f(CLAY), f(GOLD), f(DIM, italic=True)

    def highlightBlock(self, line):
        for rule, look in self.rules:
            for m in rule.finditer(line):
                self.setFormat(m.start(), len(m[0]), look)
        for m in re.finditer(r'"(?:\\.|[^"\\])*"?|//.*', line):
            self.setFormat(m.start(), len(m[0]), self.note if m[0].startswith("//") else self.text)
            if m[0].startswith('"'):
                for h in re.finditer(r"\$\{[^}]*\}|\$\w+", m[0]):
                    self.setFormat(m.start() + h.start(), len(h[0]), self.hole)


class Numbers(QWidget):
    def __init__(self, code):
        super().__init__(code)
        self.code = code

    def paintEvent(self, event):
        self.code.paint_numbers(self, event)


class Code(QPlainTextEdit):
    def __init__(self, functions):
        super().__init__()
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.marks, self.spots, self.numbers = [], [], Numbers(self)
        self.finder = QLineEdit(self, objectName="find")
        self.finder.setPlaceholderText("Find")
        self.finder.hide()
        self.finder.installEventFilter(self)
        self.finder.textChanged.connect(lambda _: self.find_next(stay=True))
        self.colour_calls = {"color"}
        self.textChanged.connect(self.find_colour_calls)
        self.colours = Colours(self.document())
        self.blockCountChanged.connect(self.margins)
        self.updateRequest.connect(self.scroll_numbers)
        self.cursorPositionChanged.connect(self.show_marks)
        self.functions = functions
        self.words = QCompleter(self)
        model = QStandardItemModel(self)
        for name, sign in sorted((n, f[1]) for n, f in functions.items()) + [(k, k) for k in sorted(KEYWORDS)]:
            item = QStandardItem(sign)
            item.setData(name, Qt.ItemDataRole.UserRole)
            model.appendRow(item)
        self.words.setModel(model)
        self.words.setCompletionRole(Qt.ItemDataRole.UserRole)
        self.words.setWidget(self)
        self.words.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.words.activated.connect(self.complete)
        self.size_to(15)

    def size_to(self, points):
        self.points = max(9, min(points, 32))
        font = QFont("JetBrains Mono")
        font.setPixelSize(self.points)
        self.setStyleSheet(f"font-size: {self.points}px")
        self.setFont(font)
        self.setTabStopDistance(4 * self.fontMetrics().horizontalAdvance(" "))
        self.margins()

    # --- line numbers
    def margins(self, *_):
        self.wide = self.fontMetrics().horizontalAdvance("9") * max(2, len(str(self.blockCount()))) + 26
        self.setViewportMargins(self.wide, 0, 0, 0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        r = self.contentsRect()
        self.numbers.setGeometry(QRect(r.left(), r.top(), self.wide, r.height()))
        self.finder.setGeometry(r.right() - 236, r.top() + 10, 216, 32)

    def scroll_numbers(self, rect, dy):
        self.numbers.scroll(0, dy) if dy else self.numbers.update()

    def paint_numbers(self, widget, event):
        p, block = QPainter(widget), self.firstVisibleBlock()
        p.setFont(self.font())
        bad, here = {c.blockNumber() for c in self.spots}, self.textCursor().blockNumber()
        shift = self.viewport().geometry().top() - widget.geometry().top()
        while block.isValid():
            box = self.blockBoundingGeometry(block).translated(self.contentOffset())
            if box.top() + shift > event.rect().bottom():
                break
            n = block.blockNumber()
            p.setPen(QColor(RED if n in bad else PAPER if n == here else "#6b5b5e"))
            p.drawText(QRect(0, int(box.top()) + shift, self.wide - 14, int(box.height())), Qt.AlignmentFlag.AlignRight, str(n + 1))
            block = block.next()

    # --- mistakes, brackets and search results
    def set_marks(self, marks):
        """Turns (line, column, message) into cursors, which move along when text above them changes."""
        self.marks, self.spots = marks, []
        for row, col, _ in marks:
            block = self.document().findBlockByNumber(row - 1)
            if block.isValid():
                text, start = block.text(), max(0, min(col - 1, len(block.text()) - 1))
                word = re.match(r"\w+|.", text[start:])
                c = QTextCursor(block)
                c.setPosition(block.position() + start)
                c.setPosition(block.position() + start + (len(word[0]) if word else 0), QTextCursor.MoveMode.KeepAnchor)
                self.spots.append(c)
        self.show_marks()

    def brackets(self):
        """The bracket next to the cursor and its partner."""
        text, at = self.toPlainText(), self.textCursor().position()
        for here in (at - 1, at):
            if 0 <= here < len(text) and text[here] in "()[]{}":
                mine, step = text[here], 1 if text[here] in "([{" else -1
                other, depth = dict(zip("()[]{}", ")(][}{"))[mine], 0
                for i in range(here, len(text) if step > 0 else -1, step):
                    depth += (text[i] == mine) - (text[i] == other)
                    if not depth:
                        return [here, i]
                return []
        return []

    def show_marks(self):
        out = []
        def mark(cursor, back, whole=False):
            x = QTextEdit.ExtraSelection()
            x.cursor = cursor
            x.format.setBackground(QColor(back))
            if whole:
                x.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            out.append(x)
            return x.format
        def piece(start, size):
            c = QTextCursor(self.document())
            c.setPosition(start)
            c.setPosition(start + size, QTextCursor.MoveMode.KeepAnchor)
            return c
        line = self.textCursor()
        line.clearSelection()
        mark(line, "#1c1618", whole=True)
        for at in self.brackets():
            mark(piece(at, 1), "#4a2a31")
        if not self.finder.isHidden() and self.finder.text():
            for m in list(re.finditer(re.escape(self.finder.text()), self.toPlainText(), re.I))[:500]:
                mark(piece(m.start(), len(m[0])), "#5b4416")
        for spot in self.spots:
            look = mark(spot, "#3d141d")
            look.setUnderlineStyle(QTextCharFormat.UnderlineStyle.WaveUnderline)
            look.setUnderlineColor(QColor(RED))
        self.setExtraSelections(out)
        self.numbers.update()

    def go_to_mark(self):
        if self.spots:
            self.go_to(self.spots[0].blockNumber() + 1, self.spots[0].selectionStart() - self.spots[0].block().position() + 1)

    # --- find
    def open_finder(self):
        self.finder.show()
        if picked := self.textCursor().selectedText():
            self.finder.setText(picked)
        self.finder.setFocus()
        self.finder.selectAll()
        self.show_marks()

    def find_next(self, back=False, stay=False):
        word, text, c = self.finder.text().lower(), self.toPlainText().lower(), self.textCursor()
        if word:
            if back:
                at = text.rfind(word, 0, max(0, c.selectionStart() + len(word) - 1))
                at = text.rfind(word) if at < 0 else at
            else:
                at = text.find(word, c.selectionStart() + (0 if stay else 1))
                at = text.find(word) if at < 0 else at
            if at >= 0:
                c.setPosition(at)
                c.setPosition(at + len(word), QTextCursor.MoveMode.KeepAnchor)
                self.setTextCursor(c)
        self.show_marks()

    def eventFilter(self, thing, event):
        if thing is self.finder and event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape:
                self.finder.hide()
                self.setFocus()
                self.show_marks()
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.find_next(back=bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
                return True
        return super().eventFilter(thing, event)

    # --- help when pointing at a board function, and dots that show colours
    def viewportEvent(self, event):
        if event.type() == QEvent.Type.ToolTip:
            c = self.cursorForPosition(event.pos())
            c.select(QTextCursor.SelectionType.WordUnderCursor)
            found = self.functions.get(c.selectedText())
            before = c.block().text()[:c.selectionStart() - c.block().position()]
            if found and before.endswith("Pico."):
                safe = lambda t: t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                QToolTip.showText(event.globalPos(), f"<b>{safe(found[1])}</b><br>{safe(found[2])}", self)
            else:
                QToolTip.hideText()
            return True
        return super().viewportEvent(event)

    def find_colour_calls(self):
        """Functions whose three inputs are red, green and blue."""
        self.colour_calls = {"color"} | {m[1] for m in re.finditer(r"fn (\w+)\(\s*r\w*: \w+, g\w*: \w+, b\w*: \w+\s*\)", self.toPlainText())}

    def dots(self, text):
        return [QColor(*rgb) for m in re.finditer(r"(\w+)\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", text.split("//")[0])
                if m[1] in self.colour_calls and max(rgb := [int(m[i]) for i in (2, 3, 4)]) <= 255]

    def paintEvent(self, event):
        super().paintEvent(event)
        p, block = QPainter(self.viewport()), self.firstVisibleBlock()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = self.points * 0.36
        while block.isValid():
            box = self.blockBoundingGeometry(block).translated(self.contentOffset())
            if box.top() > event.rect().bottom():
                break
            if colours := self.dots(block.text()):
                x = box.left() + self.document().documentMargin() + self.fontMetrics().horizontalAdvance(block.text()) + 2.4 * size
                for colour in colours:
                    p.setBrush(colour)
                    p.setPen(QColor("#5a4448"))
                    p.drawEllipse(QPointF(x, box.center().y()), size, size)
                    x += 2.8 * size
            block = block.next()

    def go_to(self, row, col):
        c = QTextCursor(self.document().findBlockByNumber(row - 1))
        c.movePosition(QTextCursor.MoveOperation.Right, n=max(0, min(col - 1, c.block().length() - 1)))
        self.setTextCursor(c)
        self.centerCursor()
        self.setFocus()

    # --- typing
    def word(self):
        c = self.textCursor()
        return re.search(r"((?:pico\.Pico\.)?)([a-z_]*)$", c.block().text()[:c.positionInBlock()])

    def complete(self, name):
        found, c = self.word(), self.textCursor()
        c.movePosition(QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.KeepAnchor, len(found[0]))
        c.insertText(self.functions[name][0] if name in self.functions else name)
        self.setTextCursor(c)

    def over_lines(self, change):
        c = self.textCursor()
        a, b = self.document().findBlock(c.selectionStart()).blockNumber(), self.document().findBlock(c.selectionEnd()).blockNumber()
        lines = [self.document().findBlockByNumber(n).text() for n in range(a, b + 1)]
        c.beginEditBlock()
        for n, new in zip(range(a, b + 1), change(lines)):
            k = QTextCursor(self.document().findBlockByNumber(n))
            k.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
            k.insertText(new)
        c.endEditBlock()

    def move_line(self, by):
        c = self.textCursor()
        block, column = c.block(), c.positionInBlock()
        other = block.next() if by > 0 else block.previous()
        if other.isValid():
            mine, theirs, row = block.text(), other.text(), other.blockNumber()
            c.beginEditBlock()
            for b, text in ((block, theirs), (other, mine)):
                k = QTextCursor(b)
                k.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
                k.insertText(text)
            c.endEditBlock()
            c.setPosition(self.document().findBlockByNumber(row).position() + column)
            self.setTextCursor(c)

    def copy_line(self):
        c = self.textCursor()
        text, column = c.block().text(), c.positionInBlock()
        c.movePosition(QTextCursor.MoveOperation.EndOfBlock)
        c.insertText("\n" + text)
        c.setPosition(c.block().position() + column)
        self.setTextCursor(c)

    def toggle_comment(self):
        def change(lines):
            full = [l for l in lines if l.strip()]
            if full and all(l.lstrip().startswith("//") for l in full):
                return [re.sub(r"^(\s*)// ?", r"\1", l) for l in lines]
            return [re.sub(r"^(\s*)", r"\1// ", l, count=1) if l.strip() else l for l in lines]
        self.over_lines(change)

    def keyPressEvent(self, event):
        key, popup, c = event.key(), self.words.popup(), self.textCursor()
        keys, mods = Qt.Key, event.modifiers()
        if popup.isVisible() and key in (keys.Key_Return, keys.Key_Enter, keys.Key_Tab):
            name = popup.currentIndex().data(Qt.ItemDataRole.UserRole) or self.words.currentCompletion()
            popup.hide()
            return self.complete(name)
        if popup.isVisible() and key == keys.Key_Escape:
            return popup.hide()
        left = c.block().text()[:c.positionInBlock()]
        after = c.block().text()[c.positionInBlock():]
        if key == keys.Key_Tab:
            return self.over_lines(lambda ls: ["    " + l for l in ls]) if c.hasSelection() else c.insertText("    ")
        if key == keys.Key_Backtab:
            return self.over_lines(lambda ls: [re.sub(r"^ {1,4}", "", l) for l in ls])
        if key in (keys.Key_Return, keys.Key_Enter) and not mods & Qt.KeyboardModifier.ControlModifier:
            indent = re.match(r"\s*", left)[0]
            deeper = left.rstrip().endswith(("{", "(", "["))
            c.insertText("\n" + indent + ("    " if deeper else ""))
            if deeper and after[:1] in ("}", ")", "]") and after:
                at = c.position()
                c.insertText("\n" + indent)
                c.setPosition(at)
            self.setTextCursor(c)
            return self.ensureCursorVisible()
        if key == keys.Key_Backspace and not c.hasSelection() and not mods:
            if left and after and left[-1] + after[0] in ("()", "[]", "{}", '""'):
                c.deleteChar()
            elif left and not left.strip() and len(left) % 4 == 0:
                for _ in range(3):
                    c.deletePreviousChar()
        if key == keys.Key_Home and not mods & Qt.KeyboardModifier.ControlModifier:
            first = len(left + after) - len((left + after).lstrip())
            keep = QTextCursor.MoveMode.KeepAnchor if mods & Qt.KeyboardModifier.ShiftModifier else QTextCursor.MoveMode.MoveAnchor
            c.setPosition(c.block().position() + (0 if len(left) == first else first), keep)
            return self.setTextCursor(c)
        pairs, t = {"{": "}", "(": ")", "[": "]", '"': '"'}, event.text()
        if t and t in "})]\"" and after[:1] == t and not c.hasSelection():
            return self.moveCursor(QTextCursor.MoveOperation.Right)
        if t in pairs and t and not c.hasSelection() and (not after or after[0] in " )]},") and not (t == '"' and left[-1:].isalnum()):
            c.insertText(t + pairs[t])
            self.moveCursor(QTextCursor.MoveOperation.Left)
            return popup.hide()
        if t == "}" and not left.strip() and left.endswith("    "):
            for _ in range(4):
                c.deletePreviousChar()
        super().keyPressEvent(event)
        self.suggest(t)

    def suggest(self, typed):
        found, popup = self.word(), self.words.popup()
        c = self.textCursor()
        before = c.block().text()[:c.positionInBlock()]
        quiet = "//" in before or before.count('"') % 2
        if not typed or not (typed.isalpha() or typed in "_.") or quiet or len(found[2]) < (0 if found[1] else 2):
            return popup.hide()
        self.words.setCompletionPrefix(found[2])
        if not self.words.completionCount() or self.words.currentCompletion() == found[2] and self.words.completionCount() == 1 and found[2] in KEYWORDS:
            return popup.hide()
        popup.setCurrentIndex(self.words.completionModel().index(0, 0))
        box = self.cursorRect()
        box.translate(self.wide, 4)
        box.setWidth(380)
        self.words.complete(box)


class Ask(QDialog):
    """Asks for a program name. With `kinds`, also what to start from."""
    def __init__(self, parent, title, button, name="", kinds=()):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.name, self.kind, self.note = QLineEdit(name), QComboBox(), QLabel("", objectName="dim")
        self.name.setPlaceholderText("name, such as lamp")
        for text, file in kinds:
            self.kind.addItem(text, file)
        self.kind.setVisible(bool(kinds))
        yes, no, row, box = QPushButton(button, objectName="go"), QPushButton("Cancel"), QHBoxLayout(), QVBoxLayout(self)
        row.addWidget(self.note, 1); row.addWidget(no); row.addWidget(yes)
        box.setContentsMargins(18, 18, 18, 18); box.setSpacing(12)
        box.addWidget(self.name); box.addWidget(self.kind); box.addLayout(row)
        yes.setDefault(True)
        yes.clicked.connect(self.check)
        no.clicked.connect(self.reject)
        self.setMinimumWidth(400)

    def check(self):
        name = self.name.text().strip().replace(" ", "-")
        if not re.fullmatch(r"\w[\w-]*", name):
            return self.note.setText("Use letters, numbers, - and _")
        if (PROGRAMS / name).exists():
            return self.note.setText("That name is taken")
        self.answer = name
        self.accept()


class PutOnBoard(QDialog):
    """Pick a board, press Install."""
    def __init__(self, parent, board):
        super().__init__(parent)
        self.setWindowTitle("Put MicroBlood on a board")
        self.board, self.busy = board, False
        self.pick, self.note = QComboBox(), QLabel(wordWrap=True)
        for key, (name, _) in installer.BOARDS.items():
            self.pick.addItem(name, key)
        guess = next((b for _, b in installer.ports() if b), None) or parent.keep.value("board")
        self.pick.setCurrentIndex(max(0, self.pick.findData(guess)))
        self.go, self.no = QPushButton("Install", objectName="go"), QPushButton("Cancel")
        self.note.setText("Plug in the board. This replaces what is on it now, such as MicroPython and its files.")
        self.note.setMinimumHeight(66)
        row, box = QHBoxLayout(), QVBoxLayout(self)
        row.addStretch(); row.addWidget(self.no); row.addWidget(self.go)
        box.setContentsMargins(18, 18, 18, 18); box.setSpacing(12)
        box.addWidget(self.pick); box.addWidget(self.note); box.addLayout(row)
        self.go.setDefault(True)
        self.go.clicked.connect(self.start)
        self.no.clicked.connect(self.reject)
        board.step.connect(self.show_step)
        self.setMinimumWidth(460)

    def start(self):
        if self.go.text() == "Close":
            return self.accept()
        self.parent().keep.setValue("board", self.pick.currentData())
        self.busy = True
        self.go.setEnabled(False); self.pick.setEnabled(False)
        self.board.jobs.put(("install", self.pick.currentData()))

    def show_step(self, text, over, worked):
        self.note.setText(text)
        self.busy = self.busy and not over
        self.go.setEnabled(over); self.pick.setEnabled(over and not worked)
        self.go.setText("Close" if worked else "Try again" if over else "Install")
        self.no.setVisible(not worked)

    def reject(self):
        self.board.cancel = True
        super().reject()


class SetUp(QDialog):
    """What this computer still needs, each with one button."""
    done = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Set up this computer")
        self.rows, box = QVBoxLayout(), QVBoxLayout(self)
        self.rows.setSpacing(10)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        box.setContentsMargins(18, 18, 18, 18); box.setSpacing(16)
        box.addLayout(self.rows); box.addWidget(close, 0, Qt.AlignmentFlag.AlignRight)
        self.done.connect(self.fill)
        self.setMinimumWidth(560)
        self.fill()

    def fill(self, trouble=""):
        while self.rows.count():
            self.rows.takeAt(0).widget().deleteLater()
        copy = lambda text: lambda b: (QApplication.clipboard().setText(text), b.setText("Copied"))
        missing, group = mb.missing_tools(), installer.usb_group()
        self.row("Blood", "blood" not in missing, trouble or "The language itself, from blood-lang.org", "Install", self.get_blood)
        if packs := installer.packages():
            self.row("clang and lld", not {"clang", "ld.lld"} & set(missing), f"Paste this into a terminal: {packs}", "Copy", copy(packs))
        else:
            self.row("clang and lld", not {"clang", "ld.lld"} & set(missing), "Install clang 16 or newer, and lld")
        if sys.platform.startswith("linux"):
            join = f"sudo usermod -aG {group} $USER"
            self.row("USB port", not group, f"Paste this into a terminal, then log out and in again: {join}", "Copy", copy(join))
            self.row("App launcher", mb.in_launcher(), "Adds MicroBlood to your apps", "Add", self.add_to_apps)

    def row(self, name, fine, help, button="", act=None):
        line = QWidget()
        box = QHBoxLayout(line)
        box.setContentsMargins(0, 0, 0, 0)
        text = QLabel(f"<span style='color:{GOOD if fine else GOLD}'>{'✓' if fine else '●'}</span>&nbsp; <b>{name}</b>"
                      + ("" if fine else f"<br><span style='color:{DIM}'>{help}</span>"), wordWrap=True)
        box.addWidget(text, 1)
        if button and not fine:
            b = QPushButton(button)
            b.clicked.connect(lambda: act(b))
            box.addWidget(b)
        self.rows.addWidget(line)

    def get_blood(self, button):
        button.setText("Installing…"); button.setEnabled(False)
        def work():
            try:
                installer.install_blood()
                self.done.emit("")
            except installer.InstallError as e:
                self.done.emit(str(e))
        threading.Thread(target=work, daemon=True).start()

    def add_to_apps(self, button):
        done = subprocess.run(["sh", str(HERE / "install.sh")], capture_output=True, text=True, env={**os.environ, "PYTHON": sys.executable})
        self.fill() if done.returncode == 0 else button.setText("Failed")


class Window(QWidget):
    news = Signal(object, bool)      # a new version or None or the trouble, and whether you asked

    def __init__(self, name=None):
        super().__init__(objectName="root")
        self.keep = QSettings("microblood", "editor")
        self.project, self.saved, self.number, self.changing = None, "", 0, False
        self.message, self.trouble, self.act = ("", DIM), "", None

        self.pick, self.label = QComboBox(objectName="pick"), QLabel("Looking for a board…", objectName="dim")
        self.halt, self.go, self.more = QPushButton("Stop"), QPushButton("Run", objectName="go"), QPushButton("⋯")
        self.halt.setToolTip("Ctrl+.")
        self.go.setToolTip("Saves and runs: Ctrl+S")
        self.pick.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.code, self.out, self.line = Code(board_functions()), QPlainTextEdit(objectName="out"), QPushButton(objectName="line")
        self.where = QLabel(objectName="dim")
        self.out.setReadOnly(True)
        self.out.setMaximumBlockCount(3000)
        self.out.setPlaceholderText("What your program prints shows up here")

        menu = QMenu(self)
        self.fill(menu)
        self.more.setMenu(menu)

        top, foot, root = QHBoxLayout(), QHBoxLayout(), QVBoxLayout(self)
        top.setSpacing(6)
        top.addWidget(self.pick); top.addWidget(self.label); top.addStretch()
        top.addWidget(self.halt); top.addWidget(self.go); top.addWidget(self.more)
        foot.setContentsMargins(4, 0, 10, 0)
        foot.addWidget(self.line, 1); foot.addWidget(self.where)
        self.split = QSplitter(Qt.Orientation.Vertical)
        self.split.addWidget(self.code); self.split.addWidget(self.out)
        self.split.setSizes([560, 170]); self.split.setHandleWidth(12)
        self.split.setCollapsible(0, False)
        root.setContentsMargins(12, 10, 12, 8); root.setSpacing(8)
        root.addLayout(top); root.addWidget(self.split, 1); root.addLayout(foot)
        self.line.setMinimumWidth(60)

        self.board, self.checker, self.watch = Board(), Checker(), QFileSystemWatcher(self)
        self.pause = QTimer(self, singleShot=True, interval=500)
        self.pause.timeout.connect(self.check)
        self.board.printed.connect(self.write)
        self.board.fresh.connect(self.out.clear)
        self.board.said.connect(self.say)
        self.board.state.connect(self.board_is)
        self.board.failed.connect(self.build_failed)
        self.board.running.connect(lambda _: self.go.setText("Run"))
        self.checker.checked.connect(self.was_checked)
        self.watch.fileChanged.connect(lambda _: QTimer.singleShot(120, self.changed_outside))
        self.code.textChanged.connect(self.edited)
        self.code.cursorPositionChanged.connect(lambda: self.where.setText(f"Line {self.code.textCursor().blockNumber() + 1}"))
        self.go.clicked.connect(self.run)
        self.halt.clicked.connect(lambda: self.board.jobs.put(("stop",)))
        self.pick.activated.connect(lambda _: self.open(self.pick.currentText()))
        self.line.clicked.connect(self.line_clicked)
        self.news.connect(self.show_news)
        for keys, act in (("Ctrl+S", self.run), ("Ctrl+R", self.run), ("Ctrl+.", self.halt.click), ("Ctrl++", lambda: self.zoom(1))):
            QShortcut(QKeySequence(keys), self, act)
        self.board_is("Looking for a board…", False)
        self.zoom(int(self.keep.value("size", 15)) - 15)
        self.resize(1000, 720)
        if self.keep.value("window"):
            self.restoreGeometry(self.keep.value("window"))
        if self.keep.value("split"):
            self.split.restoreState(self.keep.value("split"))

        names, last = self.names(), self.keep.value("program")
        self.open(name if name in names else last if last in names else names[0])
        self.code.setFocus()
        self.board.start(); self.checker.start()
        if mb.missing_tools():
            self.say("This computer still needs something. Click here to set it up.", GOLD, self.set_up)
        elif time.time() - float(self.keep.value("looked", 0)) > 86400:
            self.look_for_updates(asked=False)

    def fill(self, menu):
        for item in (("New program…", "Ctrl+N", self.make_new), ("Rename…", "", self.rename), ("Delete…", "", self.delete), None,
                     ("Keep on the board", "", self.keep_it), ("Remove from the board", "", lambda: self.board.jobs.put(("clear",))), None,
                     ("Find", "Ctrl+F", self.code.open_finder), ("Comment", "Ctrl+/", self.code.toggle_comment),
                     ("Copy line", "Ctrl+D", self.code.copy_line), ("Move line up", "Alt+Up", lambda: self.code.move_line(-1)),
                     ("Move line down", "Alt+Down", lambda: self.code.move_line(1)), None,
                     ("Bigger text", "Ctrl+=", lambda: self.zoom(1)), ("Smaller text", "Ctrl+-", lambda: self.zoom(-1)), None,
                     ("Put MicroBlood on a board…", "", self.put_on_board), ("Set up this computer…", "", self.set_up),
                     ("Look for updates", "", lambda: self.look_for_updates(asked=True))):
            if not item:
                menu.addSeparator()
                continue
            action = menu.addAction(item[0], item[2])
            if item[1]:
                action.setShortcut(QKeySequence(item[1]))
                self.addAction(action)       # so the keys work while the menu is closed

    # --- programs
    def names(self):
        """All programs. Makes a first one if there are none."""
        if not programs():
            make_program("warm-light", HERE / "examples" / "warm_light.blood")
        return programs()

    def open(self, name):
        if self.project and name == self.project.name:
            return
        if not self.ask_to_save():
            return self.pick.setCurrentText(self.project.name)
        self.remember()
        self.project = PROGRAMS / name
        self.pick.clear(); self.pick.addItems(self.names())
        self.pick.setCurrentText(name)
        self.load()
        self.code.go_to(int(self.keep.value(f"line/{name}", 1)), 1)
        self.keep.setValue("program", name)

    def remember(self):
        if self.project:
            self.keep.setValue(f"line/{self.project.name}", self.code.textCursor().blockNumber() + 1)

    def load(self):
        try:
            self.saved = (self.project / "main.blood").read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            self.saved = ""
            self.say(f"Could not read main.blood: {e}", SOFT)
        self.changing = True
        self.code.setPlainText(self.saved)
        self.changing = False
        self.watch_file()
        self.edited()
        self.check()

    def make_new(self):
        ask = Ask(self, "New program", "Create", kinds=[("Empty: blinks the light", None)] + [
            (f"Example: {f.stem.replace('_', ' ')}", f) for f in sorted((HERE / "examples").glob("*.blood"))])
        if ask.exec():
            make_program(ask.answer, ask.kind.currentData())
            self.open(ask.answer)

    def rename(self):
        ask = Ask(self, "Rename", "Rename", self.project.name)
        ask.name.selectAll()
        if ask.exec() and self.ask_to_save():
            self.rename_to(ask.answer)

    def rename_to(self, name):
        try:
            self.project.rename(PROGRAMS / name)
        except OSError as e:
            return self.say(f"Could not rename it: {e.strerror}", SOFT)
        self.saved = self.code.toPlainText()      # already saved or given up just before
        self.project = None
        self.open(name)

    def delete(self):
        B = QMessageBox.StandardButton
        name = self.project.name
        if QMessageBox.question(self, "MicroBlood", f"Move {name} to the trash?", B.Yes | B.Cancel, B.Cancel) == B.Yes:
            self.delete_now()

    def delete_now(self):
        name = self.project.name
        if not QFile.moveToTrash(str(self.project)):
            return self.say("Could not move it to the trash, so it is still there.", SOFT)
        self.saved = self.code.toPlainText()
        self.project = None
        self.open(self.names()[0])
        self.say(f"{name} is in the trash.", DIM)

    # --- the file
    def watch_file(self):
        if self.watch.files():
            self.watch.removePaths(self.watch.files())
        self.watch.addPath(str(self.project / "main.blood"))

    def dirty(self):
        return bool(self.project) and self.code.toPlainText() != self.saved

    def edited(self):
        if not self.changing:
            self.setWindowTitle(f"{self.project.name}{' •' if self.dirty() else ''} – MicroBlood")
            self.pause.start()

    def save(self):
        path, text = self.project / "main.blood", self.code.toPlainText()
        try:
            part = path.with_name(".main.blood.part")
            part.write_text(text, encoding="utf-8")
            os.replace(part, path)
        except OSError as e:
            self.say(f"Could not save: {e.strerror}", SOFT)
            return False
        self.saved = text
        self.watch_file()
        self.edited()
        return True

    def ask_to_save(self):
        if not self.dirty():
            return True
        B = QMessageBox.StandardButton
        answer = QMessageBox.question(self, "MicroBlood", f"Save your changes to {self.project.name}?", B.Save | B.Discard | B.Cancel, B.Save)
        return self.save() if answer == B.Save else answer == B.Discard

    def changed_outside(self):
        try:
            text = (self.project / "main.blood").read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return
        self.watch_file()
        if text == self.saved:
            return
        if self.dirty():
            self.say("Another program changed this file too. Saving here replaces that change.", GOLD)
        else:
            row = self.code.textCursor().blockNumber() + 1
            self.load()
            self.code.go_to(row, 1)

    # --- setting up and updating
    def put_on_board(self):
        PutOnBoard(self, self.board).exec()

    def set_up(self):
        SetUp(self).exec()
        if not mb.missing_tools():
            self.say("", DIM)
            self.check()

    def look_for_updates(self, asked):
        if asked:
            self.say("Looking for a new version…", DIM)
        def work():
            try:
                self.news.emit(installer.new_version(mb.VERSION), asked)
            except installer.InstallError as e:
                self.news.emit(str(e), asked)
        threading.Thread(target=work, daemon=True).start()

    def show_news(self, found, asked):
        if isinstance(found, str):
            return self.say(found, GOLD) if asked else None
        self.keep.setValue("looked", time.time())
        if found:
            self.say(f"MicroBlood {found[0]} is out. Click here to see what's new.", GOOD, lambda: self.offer(*found))
        elif asked:
            self.say(f"You have the newest version, {mb.VERSION}.", GOOD)

    def offer(self, version, changes):
        B = QMessageBox.StandardButton
        if installer.PACKAGED:
            ask = QMessageBox(QMessageBox.Icon.NoIcon, "MicroBlood", f"MicroBlood {version} is out.\n\n{installer.how_to_update()}\n\n"
                              "Your programs stay as they are.", B.Open | B.Close, self)
            ask.setTextFormat(Qt.TextFormat.PlainText)
            ask.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            ask.button(B.Open).setText("Open its page")
            if ask.exec() == B.Open:
                QDesktopServices.openUrl(QUrl(f"{installer.WEB}/releases/latest"))
            return
        ask = QMessageBox(QMessageBox.Icon.NoIcon, "MicroBlood", f"Update to MicroBlood {version}?\n\n" + "\n".join(f"•  {c}" for c in changes)
                          + "\n\nYour programs stay as they are. The editor starts again.", B.Ok | B.Cancel, self)
        ask.setTextFormat(Qt.TextFormat.PlainText)
        ask.button(B.Ok).setText("Update")
        if ask.exec() == B.Ok and self.ask_to_save():
            self.update_now()

    def update_now(self):
        try:
            installer.update()
        except installer.InstallError as e:
            return self.say(str(e), SOFT)
        self.saved = self.code.toPlainText()     # saved or given up just before
        self.close()
        self.start_again()

    def start_again(self):
        os.execv(sys.executable, [sys.executable, str(HERE / "editor.py"), self.project.name])

    # --- running and checking
    def run(self):
        if self.save():
            self.go.setText("…")
            self.board.jobs.put(("run", self.project))

    def keep_it(self):
        if self.save():
            self.board.jobs.put(("keep", self.project))

    def check(self):
        self.number += 1
        self.checker.ask(self.number, self.project, self.code.toPlainText())

    def was_checked(self, number, text):
        if number == self.number:
            self.show_problems(text)

    def build_failed(self, text):
        self.go.setText("Run")
        if text:
            self.say("Not sent. The board keeps running the last version that worked.", SOFT)
        self.show_problems(text)

    def show_problems(self, text):
        found = problems(text)
        self.code.set_marks(found)
        first = f"Line {found[0][0]}: {found[0][2]}" if found else next((l for l in text.splitlines() if l.strip()), "")
        self.trouble = first + (f"  (and {len(found) - 1} more)" if len(found) > 1 else "")
        self.show_line()

    def board_is(self, text, usable):
        self.label.setText(f"<span style='color:{RED if usable else GOLD}'>●</span>&nbsp; {text}")
        self.halt.setEnabled(usable)
        if "without" in text:
            self.say("This board doesn't have MicroBlood yet. Click here to put it on.", GOLD, self.put_on_board)
        elif "permission" in text:
            self.say("You can't use the USB port yet. Click here to set it up.", GOLD, self.set_up)
        elif usable and self.board.pico.old:
            self.say("This board has older firmware. Click here to update it.", GOLD, self.put_on_board)
        elif self.act in (self.put_on_board, self.set_up) and not mb.missing_tools():
            self.say("", DIM)

    # --- the output, and the line at the bottom
    def write(self, text, colour=PAPER):
        bar = self.out.verticalScrollBar()
        stick = bar.value() >= bar.maximum() - 4
        c, look = QTextCursor(self.out.document()), QTextCharFormat()
        c.movePosition(QTextCursor.MoveOperation.End)
        look.setForeground(QColor(colour))
        c.insertText(text, look)
        if stick:
            bar.setValue(bar.maximum())

    def say(self, text, colour, act=None):
        self.message, self.act = (text, colour), act
        if text.startswith("Crashed"):          # worth keeping next to what the program printed last
            self.write(("\n" if self.out.document().lastBlock().text() else "") + text + "\n", colour)
        self.show_line()

    def line_clicked(self):
        if self.trouble:
            self.code.go_to_mark()
        elif self.act:
            self.act()

    def show_line(self):
        text, colour = (self.trouble, "#ff9aa8") if self.trouble else self.message
        self.line.setStyleSheet(f"color: {colour}")
        self.line.setToolTip(text if not self.trouble else text + "\n\nClick to go there")
        self.line.setCursor(Qt.CursorShape.PointingHandCursor if self.trouble or self.act else Qt.CursorShape.ArrowCursor)
        self.line.setText(self.line.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, max(40, self.line.width() - 24)).replace("&", "&&"))

    # --- the window
    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self.show_line)

    def zoom(self, by):
        self.code.size_to(self.code.points + by)
        self.out.setStyleSheet(f"font-size: {self.code.points - 1}px")
        self.keep.setValue("size", self.code.points)

    def closeEvent(self, event):
        if not self.ask_to_save():
            return event.ignore()
        self.remember()
        self.keep.setValue("window", self.saveGeometry())
        self.keep.setValue("split", self.split.saveState())
        self.board.alive = False
        self.checker.stop()
        self.board.wait(4000); self.checker.wait(4000)
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("MicroBlood")
    app.setDesktopFileName("microblood")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    app.setWindowIcon(QIcon(str(HERE / "assets" / "icon.svg")))
    window = Window(sys.argv[1].rstrip("/") if len(sys.argv) > 1 else None)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
