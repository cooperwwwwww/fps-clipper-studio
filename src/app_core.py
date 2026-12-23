"""State behind the window: settings, clips, edits and the background jobs. No drawing here.

Status files are only read when they change, and clips are only recalculated when something about
them changed, so an idle window costs almost nothing.
"""
import json,os,re,subprocess,sys,uuid
from datetime import datetime
from pathlib import Path
from PyQt6.QtCore import QObject,QTimer,pyqtSignal
import capcut_draft,scan_control
from edit_model import apply_edits,clip_id
from export_store import atomic_json,history
from games import GAMES,ready
from runtime_paths import APP_ROOT
import style_config

DATA=APP_ROOT/'data';OUTPUT=APP_ROOT/'Timelines'
DEFAULTS={'minimum_damage':100,'include_knocks':True,'include_kills':True,'multi_exception':True,'merge_events':True,'merge_gap':8,'allow_unknown':False,'min_clip_length':0,
          'width':1920,'height':1080,'fps':60,'recursive':False,'all_files':False,'manual_workers':0,'decoder':'auto','before':3.0,'after':1.0}
SPEEDS=['Fast','Balanced','Low load']
STAGES={'preparing':'Getting ready','scanning':'Scanning your recordings','finished':'Scan complete','finished_with_errors':'Scan complete, some files need another try','stopped':'Scan stopped. Progress is saved',
        'ready':'Clips updated','empty':'No Apex recordings in this folder','error':'The scan ran into a problem'}
EDITING={'choosing':'Picking your best kills','analyzing':'Finding first bullets and knocks','music':'Listening to your song','rendering':'Rendering your edit','joining':'Finishing up','done':'Your edit is ready','stopped':'Edit stopped','error':'The edit ran into a problem'}

def read(path,default):
    try:return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError,ValueError):return default
def clock(seconds):
    seconds=max(0,float(seconds or 0));return f'{int(seconds//60)}:{int(seconds%60):02d}'
def recorded(path):
    match=re.search(r'(\d{4}-\d\d-\d\d)[ _](\d\d)-(\d\d)',Path(path).name)
    if not match:return Path(path).stem
    moment=datetime.strptime(f'{match[1]} {match[2]}{match[3]}','%Y-%m-%d %H%M');return f'{moment:%b} {moment.day}, {moment:%I:%M %p}'.replace(' 0',' ')

class Core(QObject):
    clips_changed=pyqtSignal()
    status_changed=pyqtSignal(dict)      # title, detail, part (0-1 or None), busy, kind
    edit_finished=pyqtSignal(dict)
    message=pyqtSignal(str)

    def __init__(self,poll=True):
        super().__init__();self.prefs=read(APP_ROOT/'app-settings.json',{});self.config={**DEFAULTS,**read(APP_ROOT/'cut-settings.json',{})}
        self.game=self.prefs.get('game','apex') if self.prefs.get('game') in GAMES else 'apex'
        self.edits=read(DATA/'edit-decisions.json',{'clips':{},'manual_clips':[],'order':[]});self.segments=[];self.rows={};self.clips=[]
        self.scan=None;self.edit=None;self.log=None;self.after_scan=False;self.stamps={};self.last=None;self.scan_state={};self.edit_state={};self.watching_edit=False;self.saved=json.dumps(self.edits);self.past=[]
        self.timer=QTimer(self);self.timer.timeout.connect(self.poll);self.settle=QTimer(self,singleShot=True,interval=500);self.settle.timeout.connect(self.recalculate)
        if poll:self.timer.start(400);QTimer.singleShot(0,self.poll)

    # ----- settings -----
    @property
    def folder(self):return Path(self.prefs.get('folder') or Path.home()/'Videos'/'Captures').expanduser()
    @property
    def name(self):return self.prefs.get('name') or 'My Edit'
    def save_prefs(self,**values):self.prefs.update(values,game=self.game);atomic_json(APP_ROOT/'app-settings.json',self.prefs)
    def set_folder(self,path):
        if Path(path)==self.folder:return
        self.save_prefs(folder=str(path));self.forget()
    def set_game(self,game):self.game=game;self.save_prefs();self.forget()
    def forget(self):
        self.segments=[];self.rows={};self.stamps={};self.scan_state={};self.last=None;self.rebuild();self.poll()
    def set_config(self,**values):
        if all(self.config.get(k)==v for k,v in values.items()):return
        self.config.update(values)
        if self.config['before']+self.config['after']==0:self.config['after']=.25
        atomic_json(APP_ROOT/'cut-settings.json',self.config);self.settle.start()
    def recalculate(self):
        """Cut settings changed: refresh the clip list in the background once the slider rests."""
        if self.busy():self.settle.start();return
        if self.scan_state:self.launch('preview')

    # ----- clips -----
    def rebuild(self):
        plan={'segments':self.segments,'settings':{'fps':self.config.get('fps',60)},'game':self.game};kept,_=apply_edits(plan,[],self.edits);order={s['id']:n for n,s in enumerate(kept['segments'])}
        everything=self.segments+[s for s in self.edits.get('manual_clips',[]) if s.get('game','apex')==self.game];clips=[]
        for original in everything:
            clip=dict(original);clip['id']=clip_id(original);change=self.edits.get('clips',{}).get(clip['id'],{})
            clip.update({k:float(v) for k,v in change.items() if k in ('in','out')});clip['kept']=clip['id'] in order;clip['trimmed']='in' in change
            events=[r for r in self.rows.get(Path(clip['file']).name,[]) if original['in']-.01<=r['event_seconds']<=original['out']+.01];clip['events']=events
            damage=[r['damage'] for r in events if r.get('damage')];clip['damage']=max(damage) if damage else None;clip['count']=max(1,sum(r['event_type']=='knock' for r in events));clip['when']=recorded(clip['file'])
            clip['moment']=events[0]['event_seconds'] if events else clip.get('anchor',(clip['in']+clip['out'])/2);clip['length']=clip['out']-clip['in'];clips.append(clip)
        last=len(order);self.clips=sorted(clips,key=lambda c:(order.get(c['id'],last),)) if self.edits.get('order') else clips;self.clips_changed.emit()
    def kept(self):return [c for c in self.clips if c['kept']]
    def find(self,key):return next((c for c in self.clips if c['id']==key),None)
    def save_edits(self,remember=True):
        if remember:self.past=self.past[-49:]+[self.saved]
        self.saved=json.dumps(self.edits);atomic_json(DATA/'edit-decisions.json',self.edits);self.rebuild()
    def undo(self):
        if self.past:self.edits=json.loads(self.past.pop());self.save_edits(False);return True
        return False
    def toggle(self,keys):
        keys=list(keys);keep=not all(self.find(k)['kept'] for k in keys if self.find(k))
        for key in keys:self.edits.setdefault('clips',{}).setdefault(key,{})['enabled']=keep
        if keys:self.save_edits()
    def trim(self,key,start,end):
        clip=self.find(key)
        if not clip:return
        limit=float(clip.get('source_duration',end));start=max(0,min(start,limit));end=max(start+.1,min(end,limit));change=self.edits.setdefault('clips',{}).setdefault(key,{});change.update({'in':round(start,3),'out':round(end,3)});change.setdefault('enabled',True);self.save_edits()
    def untrim(self,key):
        change=self.edits.get('clips',{}).get(key,{});change.pop('in',None);change.pop('out',None);self.save_edits()
    def move(self,key,step):
        ids=[c['id'] for c in self.kept()]
        if key not in ids:return
        at=ids.index(key);to=max(0,min(len(ids)-1,at+step))
        if to!=at:ids.insert(to,ids.pop(at));self.edits['order']=ids;self.save_edits()
    def add_manual(self,path,moment,duration):
        clip={'id':uuid.uuid4().hex[:16],'file':str(path),'in':max(0,moment-self.config['before']),'out':min(duration,moment+self.config['after']),'source_duration':duration,'anchor':moment,'manual':True,'game':self.game,'label':'Manual clip','note':'Manually selected range','zoom':1}
        self.edits.setdefault('manual_clips',[]).append(clip);self.save_edits();return clip['id']

    # ----- background jobs -----
    def scanning(self):return bool(self.scan and self.scan.poll() is None) or (not self.editing() and scan_control.active())
    def editing(self):return bool(self.edit and self.edit.poll() is None)
    def busy(self):return self.editing() or self.scanning()
    def command(self,flag,script):return [sys.executable,flag] if getattr(sys,'frozen',False) else [sys.executable,str(Path(__file__).with_name(script))]
    def spawn(self,command,log):
        DATA.mkdir(exist_ok=True)
        with (DATA/log).open('a',encoding='utf-8') as out:
            return subprocess.Popen(command,stdout=out,stderr=out,creationflags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS,env={**os.environ,'PYINSTALLER_RESET_ENVIRONMENT':'1'})
    def launch(self,mode='scan'):
        """mode: scan, preview (recalculate) or export (new timeline)."""
        if self.busy():return False
        if mode=='scan' and not ready(self.game):self.message.emit('Show me your kill icon first: open a recording, stop on your own kill, then choose Mark kill icon.');return False
        if not self.folder.is_dir():self.message.emit('Choose the folder your recordings are in.');return False
        workers=int(self.config.get('manual_workers') or 0) or {'Fast':min(8,max(1,(os.cpu_count() or 2)//2)),'Balanced':4,'Low load':1}.get(self.prefs.get('speed','Fast'),4)
        command=self.command('--scan','knock_cutter.py')+['--folder',str(self.folder),'--game',self.game,'--cache',str(DATA/'scan-cache'),'--output',str(OUTPUT),'--workers',str(workers),'--name',self.name]
        command+={'preview':['--preview-only'],'export':['--rebuild-only']}.get(mode,[]);self.mode=mode;self.watching_edit=False
        self.scan=self.spawn(command,'launcher.log');self.poll();return True
    def make_edit(self):
        if self.game!='apex':self.message.emit('Make my edit reads the Apex ammo counter, so it only works for Apex. Export a timeline for other games.');return False
        if not any(Path(s).is_file() for s in style_config.load_style()['songs'] if s):self.message.emit('Choose a song first, under My style.');return False
        self.after_scan=self.launch('scan');return self.after_scan
    def start_edit(self):
        self.after_scan=False;style_config.STATUS.unlink(missing_ok=True);self.edit_state={};self.stamps.pop('edit',None);self.watching_edit=True
        self.edit=self.spawn(self.command('--auto-edit','style_edit.py')+['--folder',str(self.folder),'--name',self.name],'edit.log')
    def stop(self):
        self.after_scan=False
        if self.busy():scan_control.STOP.write_text('User requested Stop',encoding='utf-8')
    def newer(self,name,path):
        try:stamp=path.stat().st_mtime_ns
        except OSError:return False
        if self.stamps.get(name)==stamp:return False
        self.stamps[name]=stamp;return True
    def poll(self):
        here=str(self.folder.resolve())
        if self.newer('scan',DATA/'scan-status.json'):
            data=read(DATA/'scan-status.json',{});self.scan_state=data if data.get('folder')==here and data.get('game',self.game)==self.game else {}
        if self.newer('preview',DATA/'preview.json'):
            data=read(DATA/'preview.json',{})
            if data.get('folder')==here and data.get('game','apex')==self.game:
                rows={}
                for row in data.get('rows',[]):rows.setdefault(row['recording'],[]).append(row)
                segments=data.get('segments',[])
                if segments!=self.segments or rows!=self.rows:self.segments,self.rows=segments,rows;self.rebuild()
        if self.watching_edit and self.newer('edit',style_config.STATUS):
            self.edit_state=read(style_config.STATUS,{})
            if self.edit_state.get('stage')=='done':self.edit_finished.emit(self.edit_state['result'])
        scanning=self.scanning()
        if self.after_scan and not scanning:
            if self.scan_state.get('stage') in ('finished','finished_with_errors','ready'):self.start_edit()
            else:self.after_scan=False
        status=self.describe(scanning)
        if status!=self.last:self.last=status;self.status_changed.emit(status)
    def describe(self,scanning):
        editing=self.editing()
        if self.watching_edit:
            s=self.edit_state;stage=s.get('stage','choosing')
            if not editing and stage not in ('done','stopped','error'):return dict(kind='error',title=EDITING['error'],detail='Open the log under Settings to see why.',part=None,busy=False)
            return dict(kind='edit' if editing else stage,title=EDITING.get(stage,'Making your edit'),detail=s.get('text',''),part=s.get('part',0) if stage not in ('stopped','error') else None,busy=editing)
        s=self.scan_state;stage=s.get('stage')
        if scanning and getattr(self,'mode','scan')!='scan':return dict(kind='scan',title='Saving your timeline' if self.mode=='export' else 'Updating your clips',detail='',part=None,busy=True)
        if scanning:
            total=s.get('total_recordings',0);done=s.get('completed_recordings',0);detail=f'{done} of {total} recordings' if total else 'Looking through the folder'
            if s.get('eta_seconds') and stage=='scanning':detail+=f'  ·  about {clock(s["eta_seconds"])} left'
            return dict(kind='scan',title=STAGES['scanning'],detail=detail+('  ·  your edit starts next' if self.after_scan else ''),part=done/total if total else 0,busy=True)
        if stage:return dict(kind='error' if stage=='error' else 'idle',title=STAGES.get(stage,'Ready'),detail=s.get('message','') if stage in ('error','empty') else f'{s.get("completed_recordings",0)} recordings checked',part=None,busy=False)
        return dict(kind='idle',title='Ready',detail='Scan your recordings to find your knocks',part=None,busy=False)

    # ----- finished work -----
    @staticmethod
    def finished_edits():
        found=[]
        for path in style_config.output_folder(style_config.load_style()).glob('*/edit.json'):
            data=read(path,{}).get('result')
            if data and Path(data['video']).is_file():data['when']=path.stat().st_mtime;found.append(data)
        return sorted(found,key=lambda d:d['when'],reverse=True)
    @staticmethod
    def timelines():return history(OUTPUT)
    def capcut_folder(self):return capcut_draft.projects(self.prefs.get('capcut',''))
    def send_to_capcut(self,folders):
        """How many projects were new to CapCut, or None without CapCut. One already there is left alone, edits and all."""
        root=self.capcut_folder()
        if root is None:return None
        sent=dict(self.prefs.get('capcut_sent',{}));new=[f for f in folders if not (sent.get(str(f)) and Path(sent[str(f)]).is_dir())]
        for folder in new:sent[str(folder)]=str(capcut_draft.send([folder],root)[0])
        self.save_prefs(capcut_sent={k:v for k,v in sent.items() if Path(v).is_dir()});return len(new)
