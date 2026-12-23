"""Entry point for `python -m folder2m3u`."""

import sys


def main() -> int:
    if "--gui" in sys.argv[1:]:
        from folder2m3u.gui import main as gui_main

        return gui_main([arg for arg in sys.argv[1:] if arg != "--gui"])

    from folder2m3u.cli import main as cli_main

    return cli_main(sys.argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
