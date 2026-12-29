"""What pip installs. The other files keep their plain names (microblood.py, editor.py...) in this folder, so they work as in a clone."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    sys.path.insert(0, str(HERE))
    import launch
    launch.main()
