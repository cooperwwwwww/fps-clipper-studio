"""Whatever folder is given, the recordings in it are found, however deep, and other things are not."""
import json,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'src'))
import inputs as I
with tempfile.TemporaryDirectory() as t:
    t=Path(t);n=[0]
    def put(name,size=None):p=t/name;p.parent.mkdir(parents=True,exist_ok=True);n[0]+=1;p.write_bytes(b'x'*(size or n[0]));return p
    good=[put('Apex Legends 2026-11-01 10-00-00.mp4'),put('inner/Apex Legends 2026-11-02 10-00-00.mp4'),put('inner/deeper/2026-11-03 10-00-00.mkv'),put('obs/Replay 2026-11-04 10-00-00.MOV'),put('phone/20261105_101010.ts'),put('x/my apex win.avi')]
    put('Overwatch 2026-11-01 10-00-00.mp4');put('T\u200bH\u200bE F\ufeffINALS 2026-11-01 10-00-00.mp4');put('mav sold me a titan.mov');put('notes.txt');put('copy/Apex Legends 2026-11-01 10-00-00.mp4',good[0].stat().st_size)
    put('My Edit 2026-12-22 22-05/My Edit 2026-12-22.mp4');put('My Edit 2026-12-22 22-05/clips/001.mov');(t/'My Edit 2026-12-22 22-05/edit.json').write_text('{}')
    names=lambda f:sorted(p.name for p in f);assert names(I.in_folder(t))==names(good),names(I.in_folder(t))
    assert len(I.in_folder(t,everything=True))==len(good)+3 and names(I.in_folder(t/'inner'))==names(good[1:3])
    only=t/'plain';put('plain/clip one.mp4');put('plain/deep/clip two.mp4');assert len(I.in_folder(only))==2,'names without a game or date must still work'
    folder,files=I.given([t]);assert folder==t and files is None;folder,files=I.given([t/'inner',good[0],t/'notes.txt']);assert len(files)==3 and I.key(folder,files)!=I.key(folder);assert I.given([t/'notes.txt'])==(None,None)
print('FOLDERS OK')
