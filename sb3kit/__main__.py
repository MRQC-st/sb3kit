"""Allow running `python -m sb3kit <command> ...`."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
