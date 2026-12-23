"""Exact knock frame and first bullet of the magazine for each detected Apex knock.

The scanner knows roughly when a banner was readable. A good cut needs two finer moments:
  knock  - the enemy drops 0.2s before the small KNOCKED DOWN banner has settled
  first  - the first bullet of the magazine that got the knock, read from the ammo counter
Recordings are variable frame rate, so every frame is requested on a steady 60 fps clock.
"""
import datetime,json,os,re,subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import cv2
import numpy as np
import imageio_ffmpeg

FFMPEG=imageio_ffmpeg.get_ffmpeg_exe()
# Low priority, so the PC stays usable (and games stay smooth) while an edit is being made.
FLAGS=getattr(subprocess,'CREATE_NO_WINDOW',0)|getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0)
# The Apex HUD moved between seasons. Values are pixels at 2560x1440: banner damage line, ammo digits.
HUDS={'old':dict(banner=959,ammo=1314),'new':dict(banner=1043,ammo=1288)}
BANNER_LEAD=.2          # enemy drops this long before the banner settles
RATE=20                 # ammo reads per second
MAX_AMMO=170
LONG_PAUSE=2.3

def decode(path,start,length,filters,shape):
    """Gray frames from the source. The CPU is fastest for short seeks; the GPU is only the second try."""
    for use_gpu in (False,True):
        command=[FFMPEG,'-hide_banner','-nostdin','-loglevel','error']+(['-hwaccel','cuda'] if use_gpu else [])
        command+=['-threads','4','-ss',f'{max(0,start):.4f}','-t',f'{length:.4f}','-i',str(path),'-an','-vf',filters+',format=gray','-f','rawvideo','-']
        try:data=subprocess.run(command,capture_output=True,creationflags=FLAGS,timeout=40).stdout
        except subprocess.TimeoutExpired:continue
        size=shape[0]*shape[1]
        if len(data)>=size:return np.frombuffer(data[:len(data)//size*size],np.uint8).reshape(-1,*shape)
    return np.zeros((0,*shape),np.uint8)

def scaled(info):return '' if (info['width'],info['height'])==(2560,1440) else 'scale=2560:1440,'

def text_only(frames):
    """Sharp bright text: a frame minus its own local average."""
    out=np.empty((len(frames),frames.shape[1]*frames.shape[2]),np.float32)
    for i,frame in enumerate(frames):
        f=frame.astype(np.float32);out[i]=np.clip(f-cv2.blur(f,(9,9)),0,None).ravel()
    return out

def banner_match(frames,logged):
    """Best (score, settled frame) for a DAMAGE INFLICTED line that stays on screen after the knock."""
    n=len(frames)
    if n<30:return 0,None
    g=text_only(frames);centered=g-g.mean(1,keepdims=True);norm=np.linalg.norm(centered,axis=1)+1e-6;best=(0,None)
    for s in range(min(logged+15,n-9),min(n-8,logged+50),7):
        template=np.median(g[s:s+8],0);z=template-template.mean()
        if z.std()<3:continue
        match=centered@z/(norm*np.linalg.norm(z));score=float(np.median(match[s:s+8]))
        if score>best[0]:best=(score,(match,s))
    if best[1] is None:return 0,None
    match,j=best[1];lost=0;settled=j
    # Walk back through short drop-outs (muzzle flash, smoke) but not through the pop-in animation.
    while j>0 and lost<GAP:
        j-=1
        if match[j]>LEVEL:settled=j;lost=0
        else:lost+=1
    return best[0],settled
GAP=5;LEVEL=.3

BEFORE=5.0;AFTER=.8      # seconds decoded around each logged knock, in a single pass
def look(event):
    """One decode per knock: both banner positions at 60 fps, and the ammo counter beside them."""
    start=max(0,event['t']-BEFORE);length=event['t']-start+AFTER
    graph=f'fps=60:start_time=0,{scaled(event["info"])}split[a][b];[a]crop=272:108:1144:959[a1];[b]crop=88:76:2296:1288,pad=88:108[b1];[a1][b1]hstack'
    frames=decode(event['file'],start,length,graph,(108,360))
    if len(frames)<30:return dict(digits=None,late=True,knock=event['t']-.1,hud=None,sure=False,start=start,ammo=frames[:0,:50,:88])
    logged=int((event['t']-start)*60);skip=max(0,logged-132);result=None;digits=None
    for hud,place in HUDS.items():
        y=place['banner']-959;score,settled=banner_match(frames[skip:,y:y+24,:272],logged-skip)
        if settled is not None and (result is None or score>result[0]):
            result=(score,start+(skip+settled)/60,hud);row=frames[skip+settled+3:skip+settled+27,y:y+24,8:62];digits=np.median(row,0).astype(np.uint8)[None] if len(row) else None
    sure=result is not None and result[0]>=.5
    y=HUDS[result[2] if sure else 'new']['ammo']-1288
    knock=result[1]-BANNER_LEAD if sure else event['t']-.1
    # The scanner cannot have read a banner before the knock that caused it.
    late=knock>event['t']-.05;knock=min(knock,event['t']-.1)
    return dict(digits=digits,late=late,knock=knock,hud=result[2] if sure else None,sure=sure,start=start,
                ammo=frames[::60//RATE,y:y+50,272:].copy())

class DigitReader:
    """Reads the ammo number with the text model that already ships with the app."""
    def __init__(self,threads=6):
        import onnxruntime,rapidocr_onnxruntime
        model=next((Path(rapidocr_onnxruntime.__file__).parent/'models').glob('*rec*.onnx'))
        options=onnxruntime.SessionOptions();options.intra_op_num_threads=threads
        self.net=onnxruntime.InferenceSession(str(model),options,providers=['CPUExecutionProvider'])
        letters=['']+self.net.get_modelmeta().custom_metadata_map['character'].splitlines()+[' ']
        self.columns=[i for i,c in enumerate(letters) if c and c in '0123456789'];self.digits=[letters[i] for i in self.columns]
        self.input=self.net.get_inputs()[0].name
    def read(self,frames):
        if not len(frames):return []
        batch=[]
        for frame in frames:
            x=np.clip((frame.astype(np.float32)-165)/70,0,1);x=np.pad(x,((4,4),(16,16)))
            x=cv2.resize(x,None,fx=48/x.shape[0],fy=48/x.shape[0],interpolation=cv2.INTER_LINEAR);batch.append(x*2-1)
        batch=np.repeat(np.stack(batch)[:,None],3,1).astype(np.float32);numbers=[]
        for s in range(0,len(batch),24):
            scores=self.net.run(None,{self.input:batch[s:s+24]})[0]
            for row in scores[:,:,[0]+self.columns].argmax(2):
                text='';last=0
                for c in row:
                    if c and c!=last:text+=self.digits[c-1]
                    last=c
                numbers.append(int(text) if text and len(text)<=3 else -1)
        return numbers

SLASH=.35
def zero_or_eight(image,text):
    """Apex draws zero with a slash, which text models read as 8. The slash makes it lopsided; an 8 is even."""
    f=image.astype(np.float32);f=f-np.median(f);top=f.max()
    if top<30:return text
    ink=f>top*.5;rows=np.flatnonzero(ink.sum(1)>=2)
    if len(rows)<8:return text
    ink=ink[rows[0]:rows[-1]+1];columns=ink.any(0);edges=np.flatnonzero(np.diff(np.r_[0,columns.astype(int),0]));glyphs=[(edges[i],edges[i+1]) for i in range(0,len(edges),2) if edges[i+1]-edges[i]>=2]
    if len(glyphs)!=len(text):return text
    out='';body=f[rows[0]:rows[-1]+1]
    for letter,(x1,x2) in zip(text,glyphs):
        if letter=='8':
            g=cv2.resize(body[:,x1:x2],(16,24),interpolation=cv2.INTER_LINEAR)/top;above=g[5:10];below=g[14:19]
            slash=(above[:,4:7].mean()+below[:,9:12].mean())-(above[:,9:12].mean()+below[:,4:7].mean())
            if slash>SLASH:letter='0'
        out+=letter
    return out

def _reading_costs():
    costs={-1:np.full(MAX_AMMO,.9)}
    for seen in range(1000):
        s=str(seen);row=np.full(MAX_AMMO,3.0)
        for real in range(MAX_AMMO):
            t=str(real)
            if t==s:row[real]=0
            elif len(t)>len(s):
                walk=iter(t)
                # A dropped digit is nearly always a zero; the leading 1 of 100+ magazines also goes missing.
                if all(c in walk for c in s):row[real]=.12 if real>=100 and (t[1:].lstrip('0') or '0')==s else (.35 if t.replace('0','')==s.replace('0','') else 1.1)*(len(t)-len(s))
        costs[seen]=row
    return costs
_COSTS=None;_STEP=None
def track(numbers):
    """Most likely true ammo count per frame. It only counts down, until a reload or weapon swap."""
    global _COSTS,_STEP
    if _COSTS is None:
        _COSTS=_reading_costs();v=np.arange(MAX_AMMO);drop=v[:,None]-v[None,:];_STEP=np.full((MAX_AMMO,MAX_AMMO),6.0)
        _STEP[drop==0]=0;_STEP[(drop>=1)&(drop<=2)]=.25;_STEP[(drop>=3)&(drop<=5)]=2.5
    cost=_COSTS[numbers[0]].copy();back=[];columns=np.arange(MAX_AMMO)
    for number in numbers[1:]:
        total=cost[:,None]+_STEP;choice=total.argmin(0);cost=total[choice,columns]+_COSTS[number];back.append(choice)
    path=[int(cost.argmin())]
    for choice in reversed(back):path.append(int(choice[path[-1]]))
    return path[::-1]

def first_bullet(numbers,start,knock):
    if len(numbers)<5:return None
    path=track(numbers);end=min(len(path)-1,int(round((knock-start)*RATE)));magazines=[];shots=[]
    for i in range(end,0,-1):
        if path[i-1]==path[i]:continue
        if 0<path[i-1]-path[i]<=5:shots.append(i)
        else:magazines.append((shots,path[i],i));shots=[]
    magazines.append((shots,path[0],0));shots,full,begun=magazines[0];guns=1
    # A quick weapon swap that finishes the fight still counts as one continuous kill.
    if len(magazines)>1 and magazines[1][0] and (not shots or end-shots[-1]<14) and (shots[-1] if shots else end)-magazines[1][0][0]<26:
        shots=shots+magazines[1][0];full=magazines[1][1];begun=magazines[1][2];guns=2
    if not shots:return None
    # Bullets fired long before the fight belong to something else.
    for i in range(len(shots)-1):
        if (shots[i]-shots[i+1])/RATE>LONG_PAUSE:shots=shots[:i+1];begun=-1;break
    sprays=[start+shots[i]/RATE-.03 for i in range(len(shots)-1) if (shots[i]-shots[i+1])/RATE>.6 and i>=4]
    first=shots[-1];gaps=[(shots[i]-shots[i+1])/RATE for i in range(len(shots)-1)]
    return dict(first=start+first/RATE-.03,last=start+shots[0]/RATE,shots=len(shots),magazine=full,guns=guns,pause=max(gaps,default=0),cut_off=begun==0 and first<=2,sprays=sprays)

def recording_clock(path):
    match=re.search(r'(\d{4}-\d\d-\d\d)[ _](\d\d-\d\d-\d\d)',Path(path).name)
    return datetime.datetime.strptime(match[1]+match[2],'%Y-%m-%d%H-%M-%S').timestamp() if match else None

def same_moment(a,b):
    """The same knock read twice, in one recording or in two overlapping saved clips."""
    if a['file']==b['file']:
        near=abs(a['knock']-b['knock'])
        return near<.45 or (near<2.6 and a['damage'] is not None and a['damage']==b['damage'])
    ca,cb=recording_clock(a['file']),recording_clock(b['file'])
    if ca is None or cb is None or abs(ca-cb)>90:return False
    return abs((ca-a['info']['duration']+a['knock'])-(cb-b['info']['duration']+b['knock']))<1.6

VERSION=1;RESULT=('knock','hud','sure','damage','first','kill_seconds','bullet')
def key(event):
    stat=Path(event['file']).stat();return f'{VERSION}|{Path(event["file"]).name}|{stat.st_size}|{int(stat.st_mtime)}|{event["t"]}'

def analyze(events,progress=lambda done,total,text:None,workers=None,memory=None):
    """Adds knock/first/kill_seconds to each event and removes repeats. Finished work is remembered."""
    workers=workers or max(2,min(10,(os.cpu_count() or 4)//3));cv2.setNumThreads(1);saved={}
    if memory:
        try:saved=json.loads(Path(memory).read_text(encoding='utf-8'))
        except (OSError,ValueError):pass
    keys=[key(event) for event in events];todo=[]
    for event,name in zip(events,keys):
        if name in saved:event.update(saved[name])
        else:todo.append((event,name))
    def store():
        if memory:
            from export_store import atomic_json
            atomic_json(memory,saved)
    total=len(todo);reader=DigitReader() if todo else None;unique=[]
    with ThreadPoolExecutor(workers) as pool:
        jobs=[pool.submit(look,event) for event,_ in todo]
        try:
            for done,((event,name),job) in enumerate(zip(todo,jobs),1):
                found=job.result();ammo=found.pop('ammo');start=found.pop('start');digits=found.pop('digits');late=found.pop('late');event.update(found)
                if digits is not None:
                    number=reader.read(digits)[0]
                    if 20<=number<=999:
                        number=int(zero_or_eight(digits[0],str(number)))
                        if number>=20 and (event['damage'] is None or '0' in str(number)):event['damage']=number
                bullet=first_bullet(reader.read(ammo[:max(0,int((event['knock']-start)*RATE)+3)]),start,event['knock'])
                if late and bullet and event['knock']-bullet['last']>.35:event['knock']=bullet['last']+.15
                event['bullet']=bullet;event['first']=bullet['first'] if bullet else None
                event['kill_seconds']=event['knock']-bullet['first'] if bullet else None
                saved[name]={k:event[k] for k in RESULT};progress(done,total,'Finding your first bullet and the exact knock')
        except BaseException:
            for job in jobs:job.cancel()
            raise
        finally:store()
    for event in sorted(events,key=lambda e:(e['file'],e['knock'])):
        twin=next((other for other in unique if same_moment(event,other)),None)
        if twin is None:unique.append(event)
        elif twin['damage'] is None:twin['damage']=event['damage']
    return unique
