"""PyInstaller entrypoint for TUPAQ's embedded Python USB/AFC engine inside Electron."""

from importios.bridge_server import main


if __name__ == '__main__':
    main()
