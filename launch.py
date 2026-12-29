#!/usr/bin/env python3
"""The command `microblood`: opens the editor, or does what microblood.py does if you name one of its commands.

    microblood             opens the last program in the editor
    microblood lamp        opens the program `lamp`
    microblood run lamp    the same as: python microblood.py run lamp
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def main():
    import microblood
    microblood.ME = "microblood"
    first = sys.argv[1] if len(sys.argv) > 1 else ""
    if first.startswith("-") or first in [name for name, *_ in microblood.COMMANDS]:
        return microblood.main()
    try:
        import editor
    except ImportError as e:
        sys.exit(f"The editor can't start: {e}\nIt needs pyserial and PySide6. Without them, see: microblood --help")
    editor.main()


if __name__ == "__main__":
    main()
