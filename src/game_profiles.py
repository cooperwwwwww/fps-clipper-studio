"""Validated Apex detection plus user-calibrated personal HUD confirmations."""
import hashlib,json,time
from pathlib import Path
import cv2
import numpy as np
from runtime_paths import APP_ROOT
import find_oneclips as apex
from export_store import atomic_json

from games import GAMES
ACTIVE='apex';PATTERNS=[];MANIFEST={}

def directory(game):return APP_ROOT/'data'/'game-profiles'/game
def load(game):
    try:return json.loads((directory(game)/'profile.json').read_text(encoding='utf-8'))
    except (OSError,ValueError):return {'patterns':[],'threshold':.88}
def ready(game):return game=='apex' or bool(load(game).get('patterns'))
def signature(game):
    return hashlib.sha256(json.dumps(load(game),sort_keys=True).encode()).hexdigest()[:12]
def fingerprint(path,game='apex'):
    value=apex.fingerprint(path)
    return value if game=='apex' else hashlib.sha256(f'{game}|{signature(game)}|{value}'.encode()).hexdigest()[:24]
def save_pattern(game,image,roi,kind='elimination'):
    import uuid
    x,y,w,h=roi
    if min(w*image.width,h*image.height)<12:raise ValueError('Select a larger icon or word, at least 12 pixels across.')
    crop=image.crop((round(x*image.width),round(y*image.height),round((x+w)*image.width),round((y+h)*image.height))).convert('RGB')
    if np.array(crop.convert('L')).std()<8:raise ValueError('Choose an icon or text with visible detail, not a flat background.')
    crop=crop.resize((max(4,round(w*1280)),max(4,round(h*image.height/image.width*1280))))
    folder=directory(game);folder.mkdir(parents=True,exist_ok=True)
    name='pattern-'+uuid.uuid4().hex[:10]+'.png';crop.save(folder/name)
    profile=load(game);profile.setdefault('patterns',[]).append({'file':name,'roi':list(roi),'kind':kind})
    atomic_json(folder/'profile.json',profile)
    return len(profile['patterns'])

def init_worker(game='apex',decoder='auto'):
    global ACTIVE,PATTERNS,MANIFEST
    ACTIVE=game;PATTERNS=[]
    if decoder=='cpu':apex.CUDA_AVAILABLE=False
    if game=='apex':apex.init_worker();return
    cv2.setNumThreads(1);MANIFEST=load(game)
    for item in MANIFEST.get('patterns',[]):
        original=cv2.imread(str(directory(game)/item['file']),cv2.IMREAD_GRAYSCALE)
        if original is not None:PATTERNS.append((item,[cv2.resize(original,None,fx=s,fy=s) for s in [.95,1,1.05]]))
    if not PATTERNS:raise ValueError('Set up a personal kill-confirmation pattern before scanning this game.')

def scan_clip(path,cache_dir,game='apex'):
    if game=='apex':return apex.scan_clip(path,cache_dir)
    if ACTIVE!=game or not PATTERNS:init_worker(game)
    started=time.monotonic();info,expected=apex.video_metadata(path)
    x1=min(max(0,item['roi'][0]-.025) for item,_ in PATTERNS)
    y1=min(max(0,item['roi'][1]-.025) for item,_ in PATTERNS)
    x2=max(min(1,item['roi'][0]+item['roi'][2]+.025) for item,_ in PATTERNS)
    y2=max(min(1,item['roi'][1]+item['roi'][3]+.025) for item,_ in PATTERNS)
    region=(x1,y1,x2-x1,y2-y1);events=[];checked=0
    for cuda in ([True,False] if apex.cuda_available() else [False]):
        try:
            checked=0;events=[];pending=None;on=False;last_seen=-100;streak=0
            for at,image in apex.raw_frames(path,None,region,max(16,round(1280*region[2]/2)*2),cuda=cuda,info=info):
                checked+=1;gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY);best=0;kind='elimination'
                for item,templates in PATTERNS:
                    rx,ry,rw,rh=item['roi']
                    left=max(0,int((rx-.02-x1)/region[2]*gray.shape[1]));right=min(gray.shape[1],int((rx+rw+.02-x1)/region[2]*gray.shape[1]))
                    top=max(0,int((ry-.02-y1)/region[3]*gray.shape[0]));bottom=min(gray.shape[0],int((ry+rh+.02-y1)/region[3]*gray.shape[0]))
                    patch=gray[top:bottom,left:right]
                    for template in templates:
                        if patch.shape[0]<template.shape[0] or patch.shape[1]<template.shape[1]:continue
                        score=float(cv2.minMaxLoc(cv2.matchTemplate(patch,template,cv2.TM_CCOEFF_NORMED))[1])
                        if score>best:best=score;kind=item['kind']
                if best>=float(MANIFEST.get('threshold',.88)):
                    last_seen=at
                    if pending is None:pending=at
                    streak+=1
                    if not on and streak>=2:
                        events.append({'kind':kind,'t':round(pending,3),'end':round(at,3),'text':GAMES[game]+' personal HUD pattern · review',
                            'damage':None,'damage_reads':[],'verification':'user_calibrated_pattern'})
                        on=True
                    elif on and events:events[-1]['end']=round(at,3)
                elif at-last_seen>.15:on=False;pending=None;streak=0
            if expected and checked!=expected:raise RuntimeError(f'Frame coverage mismatch: {checked}/{expected}')
            break
        except InterruptedError:raise
        except Exception:
            if not cuda:raise
    result={'version':1,'game':game,'file':str(Path(path)),'info':info,'frames_checked':checked,'expected_frames':expected,
            'frame_sampling':False,'events':events,'error':None,'seconds':round(time.monotonic()-started,2),'decoder':'GPU' if cuda else 'CPU',
            'calibration':signature(game),'notice':'User-calibrated visual matches; review results. Damage and final blows are not verified.'}
    atomic_json(Path(cache_dir)/(fingerprint(path,game)+'.json'),result)
    return result
