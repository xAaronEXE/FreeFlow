"""PyInstaller entry point for the packaged FreeFlow backend."""

from freeflow.bridge import main

if __name__ == "__main__":
    raise SystemExit(main())
