# Build with:  pyinstaller "FPS Clipper Studio.spec" --noconfirm
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_dynamic_libs
import os, re
import PyInstaller.building.build_main as build_main
SRC = Path(SPECPATH) / 'src'
# Qt ships an older msvcp140.dll than ONNX Runtime needs, and loading both in one process crashes.
# The build must not import them together, and the app gets the newer copy from Windows only.
find = build_main.find_binary_dependencies
build_main.find_binary_dependencies = lambda binaries, packages, *rest: find(binaries, [p for p in packages if p.split('.')[0] not in ('onnxruntime', 'rapidocr_onnxruntime')], *rest)
datas = [(str(SRC / 'templates'), 'templates'), (str(SRC / 'assets'), 'assets'), (str(SRC / 'studio.ico'), '.'), (str(SRC / 'resolve_engine.lua'), '.')]
binaries, hiddenimports = [], ['PySide6.QtMultimedia', 'PySide6.QtMultimediaWidgets']
for package in ('rapidocr_onnxruntime', 'av', 'cv2', 'imageio_ffmpeg'):
    d, b, h = collect_all(package)
    datas += d; binaries += b; hiddenimports += h
# Only the reader itself: its model tools are unused.
datas += collect_data_files('onnxruntime', includes=['LICENSE*', 'ThirdParty*'])
binaries += collect_dynamic_libs('onnxruntime')
hiddenimports += ['onnxruntime', 'onnxruntime.capi.onnxruntime_pybind11_state']
a = Analysis([str(SRC / 'portable_entry.py')], pathex=[str(SRC)], binaries=binaries, datas=datas, hiddenimports=hiddenimports,
             excludes=['onnxruntime.quantization', 'onnxruntime.transformers', 'onnxruntime.tools', 'torch', 'tensorflow', 'matplotlib', 'pandas', 'scipy', 'IPython', 'pytest', 'tkinter', 'customtkinter', 'webview', 'PySide6.QtWebEngineCore', 'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtPdf', 'PyQt5', 'PyQt6'])
runtime = re.compile(r'(msvcp140|vcruntime140|concrt140)\w*\.dll$', re.I)
found = {Path(name).name.lower() for name, _, _ in a.binaries if runtime.search(name)} | {'msvcp140.dll', 'msvcp140_1.dll', 'vcruntime140.dll', 'vcruntime140_1.dll'}
system = Path(os.environ['SystemRoot']) / 'System32'
newest = {n for n in found if (system / n).is_file()}
a.datas = [d for d in a.datas if '__pycache__' not in d[0]]   # leftovers that carry the builder's folder names
a.binaries = [b for b in a.binaries if Path(b[0]).name.lower() not in newest] + [(n, str(system / n), 'BINARY') for n in sorted(newest)]
exe = EXE(PYZ(a.pure), a.scripts, [], exclude_binaries=True, name='FPS Clipper Studio', console=False, upx=False, icon=str(SRC / 'studio.ico'))
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name='FPS Clipper Studio')
