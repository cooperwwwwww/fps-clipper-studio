"""The owner's editing style: defaults, saved choices and where edits go. Kept free of heavy imports."""
import json
from pathlib import Path
from runtime_paths import APP_ROOT
STATUS=APP_ROOT/'data'/'edit-status.json';SETTINGS=APP_ROOT/'my-style.json'
STYLE={'minimum_damage':120,'maximum_damage_unknown':False,'max_kill_seconds':3.0,'before_first_bullet':.25,'after_knock':.55,
       'logo_after_clips':3,'logo':'','end_logo':True,'songs':[],'blur_names':True,'color_look':True,'one_magazine':True,
       'make_tiktok':True,'tiktok_seconds':56,'gun_volume_db':7,'loudness':-14.5,'fit_to_song':True,'output':''}

def load_style():
    values=dict(STYLE)
    try:values.update(json.loads(SETTINGS.read_text(encoding='utf-8')))
    except (OSError,ValueError):pass
    return values
def output_folder(style):return Path(style.get('output') or Path.home()/'Videos'/'FPS Clipper Edits')
