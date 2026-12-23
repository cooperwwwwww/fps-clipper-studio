"""Which videos to use: a whole folder, or just the files that were dropped in."""
import hashlib,json,os,re
from pathlib import Path
KINDS=('.mp4','.mkv','.mov','.webm','.m4v','.avi','.ts','.m2ts','.flv','.wmv')
OTHERS=('overwatch','valorant','thefinals','counterstrike','cs2','csgo','fortnite','callofduty','blackops','warzone','rainbowsix','fragpunk','marvelrivals','battlefield','destiny','halo','rocketleague','minecraft','roblox','grandtheftauto','gtav','leagueoflegends','rust','tarkov','discovery')
SKIP={'appdata','node_modules','windows','program files','program files (x86)','programdata','$recycle.bin','system volume information'}
def is_video(path):return path.is_file() and path.suffix.lower() in KINDS and not path.name.startswith('.')
def plain(name):return re.sub(r'[^a-z0-9]','',name.lower())   # some recorders hide odd characters in game names
def dated(name):return bool(re.search(r'20\d\d[-._ ]?[01]\d[-._ ]?[0-3]\d',name))
def walk(folder):
    """Every video in a folder and in all the folders inside it, except videos this app made."""
    for place,inside,names in os.walk(folder):
        if 'edit.json' in names:inside[:]=[];continue
        inside[:]=[d for d in inside if d.lower() not in SKIP and not d.startswith('.')]
        for name in names:
            path=Path(place)/name
            if path.suffix.lower() in KINDS and not name.startswith('.'):yield path
def in_folder(folder,game='apex',everything=False):
    """The videos to search. For Apex, recordings of other games and finished edits are left out."""
    found=[];seen=set()
    for path in walk(folder):
        try:same=(path.name.lower(),path.stat().st_size)
        except OSError:continue
        if same not in seen:seen.add(same);found.append(path)   # a copy in another folder counts once
    if game!='apex' or everything:return found
    mine=[p for p in found if not plain(p.stem).startswith(OTHERS)]
    # Recorders put the game or the date in the name. Finished edits have neither, so they only count when there is nothing else.
    return [p for p in mine if 'apex' in plain(p.stem) or dated(p.stem)] or mine or found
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
