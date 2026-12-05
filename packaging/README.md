# FinnReader for Linux, macOS and Windows

Each download contains everything FinnReader needs, including Python, Qt and the Finnish → English translation model. It works offline from the first start, with the default settings: Finnish to English with opus-mt, and dictionary forms.

## Without installing

| System | File | How |
|---|---|---|
| Linux (x86-64) | `FinnReader-linux-x86_64.AppImage` | One file: allow it to run once (right-click → *Properties* → *Allow executing as program*, or `chmod +x`), then double-click it. In a terminal, `./FinnReader-linux-x86_64.AppImage export book.pdf` runs the commands too. |
| Windows | `FinnReader-windows-x86_64.zip` | Unzip it anywhere, a USB stick too (*Extract all*: it does not run from inside the zip), then double-click `FinnReader\finnreader.exe`. |
| macOS (Apple Silicon) | `FinnReader-macos-arm64.dmg` | Open it and double-click FinnReader: it runs from there. |

Nothing is copied anywhere else, and deleting the file or folder removes FinnReader.

The permission step on Linux is needed because no web browser keeps a file runnable when it downloads it.

## Installing

| System | File | How |
|---|---|---|
| Windows | `FinnReader-windows-x86_64-setup.exe` | Run it. It installs for you alone (no administrator rights needed), adds FinnReader to the Start menu and, if you like, a desktop shortcut and "Open with" for PDFs. Uninstall from *Settings → Apps*. |
| macOS (Apple Silicon) | `FinnReader-macos-arm64.dmg` | Open it and drag FinnReader to *Applications*. |
| Linux (x86-64) | `FinnReader-linux-x86_64.tar.gz` | Unpack it and run `FinnReader/install.sh`. FinnReader appears in your applications menu, and `finnreader book.pdf` works in a terminal. `install.sh --uninstall` removes it. |

The installers are not signed, so the first start shows a warning:
- **macOS**: right-click FinnReader → *Open*, or run `xattr -dr com.apple.quarantine /Applications/FinnReader.app`.
- **Windows** (SmartScreen): *More info* → *Run anyway*.

Your vocabulary and settings are never touched by installing, updating or uninstalling. The settings live in `~/.config/finnreader/` on Linux and macOS, and in `%USERPROFILE%\.config\finnreader\` on Windows.

## Building them

On GitHub, the workflow `.github/workflows/build.yml` builds all of them. Start it from the *Actions* tab (*build* → *Run workflow*) or push a tag `v*`. Each build is tested before it is packaged: it must translate a word with no network and no downloaded models, using only what it carries, and its window must open.

Locally, on the system you want to build for:

```bash
uv sync --extra offline --group build
```

```bash
uv run python packaging/fetch_model.py
```

```bash
uv run pyinstaller --noconfirm packaging/finnreader.spec
```

The second step downloads the Finnish → English model once and stores it at half size (146 MB instead of 288 MB, same translations) in `packaging/models/`, which the build includes. The app ends up in `dist/finnreader/`, or `dist/FinnReader.app` on macOS. The installers and the other downloads are made by the workflow's last steps: `install.sh` and `linux/appimage.sh` (with [appimagetool](https://github.com/AppImage/appimagetool)) for Linux, Inno Setup and a zip for Windows, `hdiutil` for macOS.

The spec leaves out what the build tools collect but FinnReader never uses: Qt's web browser, 3D, charts and the like, PyTorch's tests, and PyMuPDF's layout analysis.

## Notes

- **Size**: about 1.3 GB unpacked, mostly PyTorch (520 MB), which runs the translation model, Qt (180 MB) and the model itself (146 MB).
- **Other languages**: their opus-mt models are downloaded the first time they are used (300 MB to 1 GB each), then work offline too.
- **Videos**: reading subtitles from a video (or `.vtt`/`.ass` files) needs `ffmpeg` on the system: `apt install ffmpeg`, `brew install ffmpeg`, or `winget install ffmpeg`. `.srt` files never need it.
- **Two programs**: `finnreader` opens the reader, and `finnreader-cli` runs `import`, `export` and `subtitles` in a terminal. Windows programs with a window cannot print to a terminal.
- **Plugins**: Python plugins can only import what the build contains, plus the standard library. Command plugins work everywhere.
