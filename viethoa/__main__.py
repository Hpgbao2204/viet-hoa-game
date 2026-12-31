import sys

if len(sys.argv) > 1:
    from viethoa.cli import main
else:
    from viethoa.gui import main
sys.exit(main())
