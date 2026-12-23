"""Supported games. Kept free of heavy imports so the window opens at once."""
import json
from runtime_paths import APP_ROOT
GAMES={'apex':'Apex Legends','overwatch':'Overwatch 2','finals':'THE FINALS','valorant':'Valorant',
       'cs2':'Counter-Strike 2','siege':'Rainbow Six Siege','cod':'Call of Duty / Warzone','custom':'Other FPS'}

def ready(game):
    if game=='apex':return True
    try:return bool(json.loads((APP_ROOT/'data'/'game-profiles'/game/'profile.json').read_text(encoding='utf-8')).get('patterns'))
    except (OSError,ValueError):return False
