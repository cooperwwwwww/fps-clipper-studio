"""Which videos to use: a whole folder, or just the files that were dropped in."""
import hashlib,json
from pathlib import Path
KINDS=('.mp4','.mkv','.mov','.webm')
def is_video(path):return path.is_file() and path.suffix.lower() in KINDS and not path.name.startswith('.')
def ours(path):return (path.parent/'edit.json').exists() or (path.parent.parent/'edit.json').exists()   # videos this app made
def in_folder(folder,game='apex',everything=False,inside=False):
    """Videos in a folder. Looks inside its folders too when asked, or when there are none at the top."""
    folder=Path(folder);found=[p for p in folder.glob('*') if is_video(p)] if not inside else []
    if not found:found=[p for p in folder.rglob('*') if is_video(p)]
    found=[p for p in found if not ours(p)]
    # Recorders name files after the game. When some are named for Apex, the others are other games.
    named=[p for p in found if p.name.lower().startswith('apex')]
    return named if game=='apex' and named and not everything else found
def given(paths):
    """What was dropped or chosen: (folder, files or None). One folder stays a folder, so new videos in it count next time."""
    paths=[Path(p) for p in paths if Path(p).exists()]
    if len(paths)==1 and paths[0].is_dir():return paths[0],None
    files=[]
    for p in paths:files+=in_folder(p) if p.is_dir() else [p] if is_video(p) else []
    files=sorted(set(files));return (files[0].parent,[str(f) for f in files]) if files else (None,None)
def key(folder,files=None):
    folder=str(Path(folder).resolve());return folder if not files else folder+'|'+hashlib.sha256('\n'.join(files).encode()).hexdigest()[:12]
def listed(path):return [Path(f) for f in json.loads(Path(path).read_text(encoding='utf-8'))['files'] if Path(f).is_file()]
