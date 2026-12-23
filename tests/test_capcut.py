"""CapCut project checks that need no recordings: exact joins, vertical zoom, folders, sending twice."""
import json,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'src'))
import capcut_draft as D
def segs(c,kind):return next((t['segments'] for t in c['tracks'] if t['type']==kind),[])
def check(folder,frames):
    c=json.loads((folder/D.CONTENT).read_text(encoding='utf-8'));m=json.loads((folder/D.META).read_text(encoding='utf-8'));at=0
    ids={x['id']:x for v in c['materials'].values() for x in v}
    for s in segs(c,'video'):
        t=s['target_timerange'];r=s['source_timerange'];assert t['start']==at,('gap',t['start'],at);at+=t['duration'];assert r['duration']==t['duration'];assert r['start']>=0 and r['start']+r['duration']<=ids[s['material_id']]['duration']+2;assert all(x in ids for x in s['extra_material_refs'])
    for s in segs(c,'audio'):assert s['target_timerange']['start']+s['target_timerange']['duration']<=at+2;assert s['source_timerange']['start']+s['source_timerange']['duration']<=ids[s['material_id']]['duration']+2
    assert at==c['duration']==m['tm_duration']==D.micro(frames/60),(at,c['duration'],frames/60);assert m['draft_fold_path']==folder.as_posix();return c
clips=[];at=0
for n,size in enumerate((97,133,151,89,120)):
    if n==3:at+=211
    clips.append(dict(file=f'C:/r/{n%2}.mp4',source=10.0+n,lead=15,frames=size,at=at,media=f'C:/e/{n}.mov',start=20,length=size+60));at+=size
plan=dict(clips=clips,logo_at=clips[3]['at']-211,logo_frames=211,ending=at,frames=at+211,music=[dict(path='C:/m/a.mp3',at=0,start=0.0,duration=6.0,gain=-6.5),dict(path='C:/m/b.mp3',at=350,start=12.5,duration=200.0,gain=-4.0)])
with tempfile.TemporaryDirectory() as t:
    t=Path(t);a=D.from_edit(plan,'C:/e/logo.mov',t/'out','My: Edit?');c=check(a,plan['frames']);assert a.name=='My Edit' and len(segs(c,'video'))==7 and len(c['materials']['videos'])==6 and len(segs(c,'audio'))==2
    b=D.from_edit(dict(plan,clips=[dict(clips[0],frames=80),dict(clips[1],at=80)],logo_at=None,ending=None,frames=213,music=plan['music'][:1]),'C:/e/logo.mov',t/'out','Tall',clips=clips);c=check(b,213);assert c['canvas_config']['width']==1080;z=segs(c,'video')[0]['clip']['scale']['x'];assert abs(z-(2560/1440)*(1920/1080))<.001,z
    info={'C:/r/0.mp4':dict(duration=60.0,width=2560,height=1440)};d=D.from_segments(dict(settings=dict(width=1920,height=1080,fps=60),segments=[{'file':'C:/r/0.mp4','in':5.01,'out':9.337},{'file':'C:/r/0.mp4','in':20,'out':23.3}]),info,t/'out','Export');check(d,260+198)
    root=t/'capcut';root.mkdir();one=D.send([a],root)[0];two=D.send([a],root)[0];assert one.name=='My Edit' and two.name=='My Edit (2)';check(two,plan['frames']);assert D.projects(str(root))==root
    if len(sys.argv)>1:
        sys.path[:0]=[sys.argv[1]+'/src',sys.argv[1]+'/deps'];import pycapcut
        for f in (a,b,d):s=pycapcut.ScriptFile.load_template(str(f/D.CONTENT));print('independent reader:',f.name,s.width,s.height,s.fps,round(s.duration/1e6,3),[(k.track_type.name,len(k.segments)) for k in s.imported_tracks])
        ref=json.load(open(sys.argv[1]+'/src/pycapcut/assets/draft_content_template.json',encoding='utf8'));mine=json.loads((a/D.CONTENT).read_text(encoding='utf8'));print('missing keys',set(ref)-set(mine),set(ref['materials'])-set(mine['materials']),set(ref['config'])-set(mine['config']));rm=json.load(open(sys.argv[1]+'/src/pycapcut/assets/draft_meta_info.json',encoding='utf8'));print('missing meta',set(rm)-set(json.loads((a/D.META).read_text(encoding='utf8'))))
print('CAPCUT OK')
