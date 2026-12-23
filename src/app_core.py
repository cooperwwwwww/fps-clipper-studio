"""State behind the window: settings, clips, edits and the background jobs. No drawing here.

Status files are only read when they change, and clips are only recalculated when something about
them changed, so an idle window costs almost nothing.
"""
import json,os,re,subprocess,sys,uuid
from datetime import datetime
from pathlib import Path
from PyQt6.QtCore import QObject,QTimer,pyqtSignal
import capcut_draft,scan_control
from export_store import atomic_json
from games import GAMES,ready
from runtime_paths import APP_ROOT
import style_config

DATA=APP_ROOT/'data';PICKS=DATA/'picks.json';OUTPUT=APP_ROOT/'Timelines'
DEFAULTS={'minimum_damage':100,'include_knocks':True,'include_kills':True,'multi_exception':True,'merge_events':True,'merge_gap':8,'allow_unknown':False,'min_clip_length':0,
          'width':1920,'height':1080,'fps':60,'recursive':False,'all_files':False,'manual_workers':0,'decoder':'auto','before':3.0,'after':1.0}
SPEEDS=['Fast','Balanced','Low load']

def read(path,default):
    try:return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError,ValueError):return default
def clock(seconds):
    seconds=max(0,float(seconds or 0));return f'{int(seconds//60)}:{int(seconds%60):02d}'
def day(path):
    match=re.search(r'\d{4}-\d\d-\d\d',Path(path).name);return match[0] if match else ''
def day_name(key):
    d=datetime.strptime(key,'%Y-%m-%d');return f'{d:%b} {d.day}'
def recorded(path):
    match=re.search(r'(\d{4}-\d\d-\d\d)[ _](\d\d)-(\d\d)',Path(path).name)
    if not match:return Path(path).stem
    moment=datetime.strptime(f'{match[1]} {match[2]}{match[3]}','%Y-%m-%d %H%M');return f'{moment:%b} {moment.day}, {moment:%I:%M %p}'.replace(' 0',' ')

class Core(QObject):
    """What the window shows. The clips are the exact cuts that get exported."""
    clips_changed=pyqtSignal()
    status_changed=pyqtSignal(dict)      # kind, title, detail, part (0-1 or None), busy
    exported=pyqtSignal(dict)
    failed=pyqtSignal(str)
    message=pyqtSignal(str)

    def __init__(self,poll=True):
        super().__init__();self.prefs=read(APP_ROOT/'app-settings.json',{});self.config={**DEFAULTS,**read(APP_ROOT/'cut-settings.json',{})};self.style=style_config.load_style()
        self.game=self.prefs.get('game','apex') if self.prefs.get('game') in GAMES else 'apex';saved=read(PICKS,{});self.picks=list(saved.get('picked',[]));self.trims=saved.get('trims',{});self.manual=saved.get('manual',[]);self.past=[];self.future=[];self.now=self.snapshot()
        self.found=[];self.others=[];self.clips=[];self.scan=self.edit=None;self.doing=None;self.stamps={};self.last=None;self.scan_state={};self.edit_state={};self.trouble=''
        self.timer=QTimer(self);self.timer.timeout.connect(self.poll)
        if poll:self.timer.start(400);QTimer.singleShot(0,self.begin)
    def begin(self):
        self.poll()
        # Recordings scanned by an earlier version only need their exact cuts worked out once.
        if self.game=='apex' and not self.found and self.scan_state.get('completed_recordings') and not self.busy():self.launch_cuts()

    # ----- settings -----
    @property
    def folder(self):return Path(self.prefs.get('folder') or Path.home()/'Videos'/'Captures').expanduser()
    @property
    def name(self):return self.prefs.get('name') or 'My Edit'
    def save_prefs(self,**values):self.prefs.update(values,game=self.game);atomic_json(APP_ROOT/'app-settings.json',self.prefs)
    def set_folder(self,path):
        if Path(path)!=self.folder:self.save_prefs(folder=str(path));self.forget()
    def set_game(self,game):self.game=game;self.save_prefs();self.forget()
    def forget(self):self.found=[];self.others=[];self.stamps={};self.scan_state={};self.trouble='';self.rebuild();self.poll()
    def set_config(self,**values):self.config.update(values);atomic_json(APP_ROOT/'cut-settings.json',self.config)
    def set_style(self,**values):
        self.style.update(values);atomic_json(style_config.SETTINGS,self.style)
        if 'before_first_bullet' in values or 'after_knock' in values:self.rebuild()
        if 'minimum_damage' in values or 'max_kill_seconds' in values:
            if self.found and not self.busy():self.launch_cuts()   # only the best picks change, and the slow part is remembered
    def songs(self):return [s for s in self.style['songs'] if s and Path(s).is_file()]

    # ----- clips -----
    def rebuild(self):
        before,after=self.style['before_first_bullet'],self.style['after_knock'];chosen=set(self.picks);clips=[]
        for c in (self.found if self.game=='apex' else self.others)+[m for m in self.manual if m.get('game','apex')==self.game]:
            c=dict(c);limit=c['duration'];start,end=(c['cut'] if c.get('cut') else (max(0,c['first']-before),min(limit,c['knock']+after)));trim=self.trims.get(c['id'])
            if trim:start,end=trim
            c.update({'in':start,'out':end},source_duration=limit,picked=c['id'] in chosen,trimmed=bool(trim),length=end-start,when=recorded(c['file']),day=day(c['file']),moment=c['knock']);clips.append(c)
        self.clips=clips;self.clips_changed.emit()
    def find(self,key):return next((c for c in self.clips if c['id']==key),None)
    def picked(self):return [c for c in self.clips if c['picked']]
    def snapshot(self):return json.dumps(dict(picked=self.picks,trims=self.trims,manual=self.manual))
    def save_picks(self,what=None):
        """what names the change for Undo. Without it, this is an undo or redo itself."""
        fresh=self.snapshot()
        if what and fresh!=self.now:self.past=self.past[-99:]+[(what,self.now)];self.future=[]
        self.now=fresh;atomic_json(PICKS,json.loads(fresh));self.rebuild()
    def step(self,source,target):
        if not source:return None
        what,state=source.pop();target.append((what,self.now));d=json.loads(state);self.picks,self.trims,self.manual=d['picked'],d['trims'],d['manual'];self.save_picks();return what
    def undo(self):return self.step(self.past,self.future)
    def redo(self):return self.step(self.future,self.past)
    def toggle(self,key):
        gone=key in self.picks;self.picks.remove(key) if gone else self.picks.append(key);self.save_picks('taking out a clip' if gone else 'adding a clip')
    def pick_best(self):
        """The app's own choice: clean, fast, one-magazine kills, minus clips deleted from earlier edits."""
        best=[];total=0
        for c in sorted((c for c in self.clips if c.get('best')),key=lambda c:-c['score']):
            if total+c['length']<=180:best.append(c['id']);total+=c['length']   # about one song
        self.picks=list(dict.fromkeys(self.picks+best));self.save_picks('picking the best');return len(best)
    def clear(self):
        here={c['id'] for c in self.clips};self.picks=[k for k in self.picks if k not in here];self.save_picks('unpicking all')
    def trim(self,key,start,end):
        clip=self.find(key)
        if clip:start=max(0,min(start,clip['source_duration']-.2));self.trims[key]=[round(start,3),round(max(start+.2,min(end,clip['source_duration'])),3)];self.save_picks('changing the length')
    def untrim(self,key):self.trims.pop(key,None);self.save_picks('resetting the length')
    def add_manual(self,path,moment,duration):
        key=uuid.uuid4().hex[:16];self.manual.append(dict(id=key,file=str(path),first=max(0,moment-2),knock=moment,damage=None,duration=duration,info=dict(duration=duration,width=0,height=0),game=self.game,manual=True,score=0,clock=0));self.picks.append(key);self.save_picks('adding a clip by hand');return key

    # ----- background jobs -----
    def running(self,process):return bool(process and process.poll() is None)
    def busy(self):return self.running(self.scan) or self.running(self.edit) or scan_control.active()
    def exporting(self):return self.doing=='export' and self.running(self.edit)
    def command(self,flag,script):return [sys.executable,flag] if getattr(sys,'frozen',False) else [sys.executable,str(Path(__file__).with_name(script))]
    def spawn(self,command,log):
        DATA.mkdir(exist_ok=True)
        with (DATA/log).open('a',encoding='utf-8') as out:
            return subprocess.Popen(command,stdout=out,stderr=out,creationflags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS,env={**os.environ,'PYINSTALLER_RESET_ENVIRONMENT':'1'})
    def find_kills(self):
        if self.busy():return False
        if not ready(self.game):self.message.emit('First show the app your kill icon: open Settings, choose Add a clip by hand, stop on your own kill, then press Mark kill icon.');return False
        if not self.folder.is_dir():self.message.emit('Choose the folder your recordings are in.');return False
        workers=int(self.config.get('manual_workers') or 0) or {'Fast':min(8,max(1,(os.cpu_count() or 2)//2)),'Balanced':4,'Low load':1}.get(self.prefs.get('speed','Fast'),4);self.trouble='';self.doing='scan'
        self.scan=self.spawn(self.command('--scan','knock_cutter.py')+['--folder',str(self.folder),'--game',self.game,'--cache',str(DATA/'scan-cache'),'--output',str(OUTPUT),'--workers',str(workers),'--name',self.name,'--no-export'],'launcher.log');self.poll();return True
    def run_edit(self,doing,*extra):
        style_config.STATUS.unlink(missing_ok=True);self.edit_state={};self.stamps.pop('edit',None);self.doing=doing;self.trouble='';self.edit=self.spawn(self.command('--auto-edit','style_edit.py')+['--folder',str(self.folder),*extra],'edit.log');self.poll()
    def launch_cuts(self):self.run_edit('cuts','--cuts')
    def export(self,outputs,style=None):
        """Makes exactly the picked clips into the chosen outputs."""
        clips=self.picked()
        if self.busy() or not clips or not outputs:return False
        extra=dict(style or {})
        if self.game!='apex':extra['blur_names']=False    # the blur covers Apex's own name and kill feed spots
        job=dict(name=self.name,outputs=list(outputs),style=extra,clips=[{k:c.get(k) for k in ('file','first','knock','damage','pause','liked','clock','info')}|({'in':c['in'],'out':c['out']} if c['trimmed'] or c.get('cut') else {}) for c in clips])
        atomic_json(DATA/'export-job.json',job);self.run_edit('export','--job',str(DATA/'export-job.json'));return True
    def stop(self):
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
        if self.newer('cuts',DATA/'cuts.json'):
            data=read(DATA/'cuts.json',{})
            if data.get('folder')==here:self.found=data['clips'];self.rebuild()
        if self.game!='apex' and self.newer('preview',DATA/'preview.json'):
            data=read(DATA/'preview.json',{})
            if data.get('folder')==here and data.get('game')==self.game:self.others=[self.other(s) for s in data.get('segments',[])];self.rebuild()
        if self.newer('edit',style_config.STATUS) and self.doing in ('cuts','export'):
            self.edit_state=read(style_config.STATUS,{});stage=self.edit_state.get('stage')
            if self.doing=='export' and stage=='done':self.doing=None;self.exported.emit(self.edit_state['result'])
            elif stage=='stopped':
                if self.doing=='export':self.failed.emit('')
                self.doing=None
            elif stage=='error':self.fail(self.edit_state.get('text') or 'Something went wrong.')
            elif stage=='cuts_done':self.doing=None
        if self.doing=='scan' and not self.running(self.scan):
            stage=self.scan_state.get('stage');self.doing=None
            if stage in ('finished','finished_with_errors','ready'):
                if self.game=='apex' and not scan_control.STOP.exists():self.launch_cuts();return
            elif stage=='error':self.trouble=self.scan_state.get('message','')
        elif self.doing in ('cuts','export') and not self.running(self.edit) and self.edit_state.get('stage') not in ('done','cuts_done','stopped','error'):self.fail('It stopped unexpectedly. Try again.')
        status=self.describe()
        if status!=self.last:self.last=status;self.status_changed.emit(status)
    def fail(self,text):
        was,self.doing=self.doing,None
        if was=='export':self.failed.emit(text)
        else:self.trouble=text
    def other(self,s):
        moment=s.get('anchor',(s['in']+s['out'])/2);return dict(id=s.get('id') or f'{Path(s["file"]).name}{moment}',file=s['file'],first=max(s['in'],moment-1),knock=min(s['out']-.05,moment),cut=[s['in'],s['out']],damage=None,duration=float(s.get('source_duration',s['out'])),info=dict(duration=float(s.get('source_duration',s['out'])),width=0,height=0),score=0,clock=0,best=True)
    def describe(self):
        if self.doing=='export':
            part=self.edit_state.get('part',0);return dict(kind='export',title='Making your video',detail=self.edit_state.get('text','Starting'),part=part,busy=True)
        if self.doing=='cuts':return dict(kind='find',title='Finding where each kill starts and ends',detail=self.edit_state.get('text','') if self.edit_state.get('stage')=='analyzing' else '',part=self.edit_state.get('part',0) if self.edit_state.get('stage')=='analyzing' else 0,busy=True)
        s=self.scan_state
        if self.doing=='scan':
            total=s.get('total_recordings',0);done=s.get('completed_recordings',0);detail=f'{done} of {total} recordings' if total else ''
            if s.get('eta_seconds') and s.get('stage')=='scanning':detail+=f', about {clock(s["eta_seconds"])} left'
            return dict(kind='find',title='Looking for your kills',detail=detail,part=done/total if total else 0,busy=True)
        if self.trouble:return dict(kind='error',title='That did not work',detail=self.trouble,part=None,busy=False)
        return dict(kind='idle',title='',detail='',part=None,busy=False)

    # ----- finished work -----
    @staticmethod
    def finished_edits():
        found=[]
        for path in style_config.output_folder(style_config.load_style()).glob('*/edit.json'):
            data=read(path,{}).get('result')
            if data and Path(data['folder']).is_dir():data['when']=path.stat().st_mtime;found.append(data)
        return sorted(found,key=lambda d:d['when'],reverse=True)
    def capcut_folder(self):return capcut_draft.projects(self.prefs.get('capcut',''))
    def send_to_capcut(self,folders):
        """How many projects were new to CapCut, or None without CapCut. One already there is left alone, edits and all."""
        root=self.capcut_folder()
        if root is None:return None
        sent=dict(self.prefs.get('capcut_sent',{}));new=[f for f in folders if not (sent.get(str(f)) and Path(sent[str(f)]).is_dir())]
        for folder in new:sent[str(folder)]=str(capcut_draft.send([folder],root)[0])
        self.save_prefs(capcut_sent={k:v for k,v in sent.items() if Path(v).is_dir()});return len(new)
