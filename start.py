import sys

from viethoa.cli import main as cli
from viethoa.gui import main as gui

sys.exit(cli() if len(sys.argv) > 1 else gui())
