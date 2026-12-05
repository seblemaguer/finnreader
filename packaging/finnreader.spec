# PyInstaller spec: `uv run pyinstaller packaging/finnreader.spec` -> dist/finnreader/ (dist/FinnReader.app on macOS)
# Builds on the OS it runs on (no cross-compilation): see packaging/README.md.
# Run `uv run python packaging/fetch_model.py` first to bundle the default translation model.
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent
PKG = ROOT / "finnreader"
ICON = str(PKG / "qml" / "icons" / "app.png")  # converted to .ico / .icns by PyInstaller (needs Pillow)

datas = [(str(PKG / "qml"), "finnreader/qml"), (str(PKG / "opus_models.json"), "finnreader")]
datas += collect_data_files("simplemma")  # its dictionaries (dictionary forms), every language: ~19 MB
for model in sorted((ROOT / "packaging" / "models").glob("*/")):  # see fetch_model.py
    datas.append((str(model), f"finnreader/models/{model.name}"))
    print(f"bundling the model {model.name}")
hiddenimports = ["finnreader.cli", "finnreader.subtitles", "simplemma"]
try:  # offline extra installed: bundle opus-mt (torch makes the app ~1 GB)
    import transformers  # noqa: F401
    hiddenimports += collect_submodules("transformers.models.marian") + ["sentencepiece", "sacremoses"]
except ImportError:
    print("transformers not installed: building without the offline opus-mt translator")

a = Analysis([str(ROOT / "packaging" / "run.py")], pathex=[str(ROOT)], datas=datas, hiddenimports=hiddenimports,
             excludes=["tkinter", "matplotlib", "IPython", "pytest", "onnxruntime", "pymupdf.layout", "pymupdf4llm"])

# What the hooks collect but FinnReader never uses: about 340 MB. Qt brings every QML module it has (a whole
# Chromium in WebEngine, 3D, charts, Qt 5 effects…), torch its C++ tests, PyMuPDF 2.1 its layout analysis and the ONNX runtime.
# smoke_test.py opens the window with the build: a part that is needed after all fails there.
UNUSED = re.compile(r"webengine|webchannel|webview|websockets|quick3d|qt6?3d|scene[23]d|charts|graphs|datavisualization"
                    r"|multimedia|spatialaudio|texttospeech|positioning|location|sensors|scxml|statemachine"
                    r"|remoteobjects|virtualkeyboard|shadertools|qt6?pdf|qtquick/pdf|imageformats/(lib)?qpdf|qt6?test"
                    r"|quicktest|qmltooling|qt5compat|torch/test/|torch/bin/(?!torch_shm_manager)|pymupdf/layout|pymupdf/mupdf-devel|onnxruntime")
a.binaries = [x for x in a.binaries if not UNUSED.search(x[0].replace("\\", "/").lower())]
a.datas = [x for x in a.datas if not UNUSED.search(x[0].replace("\\", "/").lower())]
pyz = PYZ(a.pure)

gui = EXE(pyz, a.scripts, [], exclude_binaries=True, name="finnreader", console=False, icon=ICON,
          argv_emulation=sys.platform == "darwin")  # macOS: files dropped on the app arrive as arguments
cli = EXE(pyz, a.scripts, [], exclude_binaries=True, name="finnreader-cli", console=True, icon=ICON)
coll = COLLECT(gui, cli, a.binaries, a.datas, name="finnreader")

if sys.platform == "darwin":
    app = BUNDLE(coll, name="FinnReader.app", icon=ICON, bundle_identifier="io.github.finnreader",
                 info_plist={"NSHighResolutionCapable": True, "CFBundleShortVersionString": "0.1.0",
                             "CFBundleDocumentTypes": [{"CFBundleTypeName": "PDF", "CFBundleTypeRole": "Viewer",
                                                        "LSItemContentTypes": ["com.adobe.pdf"]}]})
