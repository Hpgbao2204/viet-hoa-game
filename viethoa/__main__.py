import sys

GUI = {"--chon-thu-muc", "--khong-mo"}


def main():
    args = set(sys.argv[1:])
    if args and not args & GUI:
        from viethoa.cli import main as run
        return run()
    from viethoa.web import main as run
    return run(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
