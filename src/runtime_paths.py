import sys
from pathlib import Path
APP_ROOT=Path(sys.executable).resolve().parent if getattr(sys,"frozen",False) else Path(__file__).resolve().parent
BUNDLED=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))   # files shipped inside the app
