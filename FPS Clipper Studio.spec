# Build with:  pyinstaller "FPS Clipper Studio.spec" --noconfirm
from pathlib import Path
from PyInstaller.utils.hooks import collect_all
SRC = Path(SPECPATH) / 'src'
datas = [(str(SRC / 'templates'), 'templates'), (str(SRC / 'assets'), 'assets'), (str(SRC / 'studio.ico'), '.')]
binaries, hiddenimports = [], ['PyQt6.QtMultimedia', 'PyQt6.QtMultimediaWidgets']
for package in ('rapidocr_onnxruntime', 'onnxruntime', 'av', 'cv2', 'imageio_ffmpeg'):
    d, b, h = collect_all(package)
    datas += d; binaries += b; hiddenimports += h
a = Analysis([str(SRC / 'portable_entry.py')], pathex=[str(SRC)], binaries=binaries, datas=datas, hiddenimports=hiddenimports,
             excludes=['torch', 'tensorflow', 'matplotlib', 'pandas', 'scipy', 'IPython', 'pytest', 'tkinter', 'customtkinter', 'webview', 'PyQt6.QtWebEngineCore', 'PyQt6.QtQml', 'PyQt6.QtQuick', 'PyQt6.QtPdf', 'PyQt5', 'PySide6'])
exe = EXE(PYZ(a.pure), a.scripts, [], exclude_binaries=True, name='FPS Clipper Studio', console=False, upx=False, icon=str(SRC / 'studio.ico'))
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name='FPS Clipper Studio')
