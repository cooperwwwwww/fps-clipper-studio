"""Make my edit: turns scanned Apex knocks into a finished montage in the owner's own style.

Rules learned from "mav sold me a titan" and the 79 clips kept on 2026-12-22 (see STYLE):
  start 0.25s or less before the first bullet of the magazine, hold about half a second after the
  knock, 120+ damage, dead within 3 seconds, one magazine, no repeats, hard cuts, no gaps, names
  blurred, logo after three clips and right before the drop, knocks on the beat, plus a 9:16 cut.
"""
import argparse,itertools,json,os,re,shutil,subprocess,sys,threading,time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from fractions import Fraction
from pathlib import Path
import xml.etree.ElementTree as ET
import numpy as np
from runtime_paths import APP_ROOT
from export_store import atomic_json,discard
import capcut_draft,inputs,style_analyze,style_music

ASSETS=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))/'assets'
FFMPEG=style_analyze.FFMPEG;FLAGS=style_analyze.FLAGS;FPS=60;HANDLE=45
from style_config import STATUS,SETTINGS,STYLE,load_style,output_folder
def frames(seconds):return int(round(seconds*FPS))

# ---------- choosing clips ----------
def candidates(folder,style,cache=None,everything=False,files=None):
    """Scanned knocks, minus the clips removed in the editor. everything=True keeps those and low damage too."""
    import knock_cutter
    from edit_model import apply_edits
    folder=Path(folder).resolve();files=sorted(files or inputs.in_folder(folder,'apex',knock_cutter.settings().get('all_files')))
    records=knock_cutter.cached_records(files,Path(cache or APP_ROOT/'data'/'scan-cache'))
    options=knock_cutter.options(knock_cutter.settings());options.update(minimum=0,include_knocks=True,include_kills=True,allow_unknown=True)
    try:decisions=json.loads((APP_ROOT/'data'/'edit-decisions.json').read_text(encoding='utf-8'))
    except (OSError,ValueError):decisions={}
    # Removed clips are matched by time, because their ids depend on the damage setting.
    full,_=knock_cutter.make_plan(records,folder,**knock_cutter.options(knock_cutter.settings()))
    kept,_=apply_edits(full,[],decisions);from_ids={s['id'] for s in kept['segments']}
    removed=[s for s in full['segments'] if s['id'] not in from_ids];result=[];skipped={'removed by you':0,'assist':0,'low damage':0}
    for record in records:
        for event in knock_cutter.knocks(record):
            if event['kind']!='knock':continue
            if re.search(r'ASS|SSIST',event['text'].upper().split('KNOCK')[0]):skipped['assist']+=1;continue
            if not everything and any(s['file']==record['file'] and s['in']<=event['t']<=s['out'] for s in removed):skipped['removed by you']+=1;continue
            damage=event.get('damage')
            # Unknown damage is read again from the settled banner during analysis.
            if not everything and damage is not None and damage<style['minimum_damage']:skipped['low damage']+=1;continue
            result.append(dict(file=record['file'],t=event['t'],damage=damage,info=record['info']))
    return result,skipped,len(records)

HISTORY=APP_ROOT/'data'/'style-history.json'
def load_history():
    """Clips kept or deleted in earlier edits: {file name: [[knock seconds, kept], ...]}"""
    try:return json.loads(HISTORY.read_text(encoding='utf-8'))
    except (OSError,ValueError):return {}
def remembered(history,event):
    return next((kept for at,kept in history.get(Path(event['file']).name,[]) if abs(at-event['knock'])<.9),None)

def choose(events,style):
    """Clean, fast, one-magazine kills whose first bullet and knock are both known."""
    chosen=[];why={}
    def no(reason):why[reason]=why.get(reason,0)+1
    limit=float(style['max_kill_seconds'])
    history=load_history()
    for event in events:
        bullet=event.get('bullet');liked=remembered(history,event)
        if liked is False:no('deleted by you before');continue
        damage=event['damage']
        # FAST RELOAD can cover the number; a long spray from a full magazine is still a real one-clip.
        if damage is None and bullet and bullet['shots']>=12:damage=event['damage']=int(style['minimum_damage'])
        if not liked and (damage is None or damage<style['minimum_damage']):no('low damage');continue
        event['damage']=damage or 0
        if not event['sure']:no('knock not clear');continue
        if not bullet:no('no shots seen');continue
        first=event['first'];length=event['knock']-first
        if length>limit or bullet['cut_off']:
            # Use the last clean spray when the whole fight is too long.
            later=[s for s in bullet['sprays'] if .5<=event['knock']-s<=limit]
            if not later:no('kill took too long');continue
            first=min(later);length=event['knock']-first
        if length<.35 and not (bullet['shots']==1 and event['damage']>=190):no('clean-up kill');continue
        if style['one_magazine'] and bullet['guns']>1 and length>limit:no('more than one magazine');continue
        chosen.append(dict(file=event['file'],first=first,knock=max(event['knock'],first+.05),damage=event['damage'],info=event['info'],
                           pause=bullet['pause'],shots=bullet['shots'],liked=bool(liked),clock=(style_analyze.recording_clock(event['file']) or 0)+event['knock']))
    return sorted(chosen,key=lambda c:c['clock']),why

def kill(clip):return clip['knock']-clip['first']
def score(clip):
    """Big damage, fast, no long pauses."""
    return min(clip['damage'],240)/(max(kill(clip),1.0)+.8)-25*(clip['pause']>1.2)-30*(kill(clip)<.6)+15*clip.get('liked',False)

# ---------- timing ----------
def solve(clips,at,beat,phase,style,end=None):
    """Lead and hold in frames for each clip, so knocks land on the beat within the timing rules."""
    most=max(3,frames(style['before_first_bullet']));leads=range(max(1,most-6),most+1);hold=frames(style['after_knock']);holds=range(max(6,hold-4),hold+4)
    states={at:(0.,None)}
    for clip in clips:
        length=frames(kill(clip));fresh={};mine=clip.get('fixed');clip_leads=(mine[0],) if mine else leads;clip_holds=(mine[1],) if mine else holds
        for position,(cost,history) in states.items():
            for lead in clip_leads:
                off=(((position+lead+length)/FPS-phase)/beat)%1;miss=min(off,1-off)*beat
                for tail in clip_holds:
                    stop=position+lead+length+tail;price=cost+miss*10+(0 if mine else (most-lead)*.05+abs(tail-hold)*.05)
                    if stop not in fresh or price<fresh[stop][0]:fresh[stop]=(price,(history,lead,tail))
        states=dict(sorted(fresh.items(),key=lambda item:item[1][0])[:40 if end is None else 600])
    stop=min(states,key=(lambda s:states[s][0]) if end is None else (lambda s:states[s][0]+abs(s-end)*.4))
    history=states[stop][1];picks=[]
    while history:history,lead,tail=history;picks.append((lead,tail))
    return stop,picks[::-1]

def span(clip,style):return kill(clip)+sum(clip['fixed'])/FPS if clip.get('fixed') else kill(clip)+style['before_first_bullet']+style['after_knock']

def openers(clips,wanted,count,style):
    """Strong opening clips whose total length ends where the logo has to start."""
    if len(clips)<count:return clips
    if not wanted:return sorted(clips,key=score,reverse=True)[:count][::-1]
    # Length comes first, because the logo must end exactly on the drop; then the most impressive kills.
    ranked=sorted((c for c in clips if c['pause']<1.2),key=score,reverse=True)[:45] or clips
    if len(ranked)<count:ranked=clips
    if count>3:return ranked[:count]
    def rate(group):return (round(max(0,abs(sum(span(c,style) for c in group)-wanted)-.1)/.15),-sum(score(c) for c in group))
    return sorted(min(itertools.combinations(ranked,count),key=rate),key=score,reverse=True)

def arrange(clips,songs,style,logo_frames,limit=None):
    """Whole edit on the frame grid. limit=None fits the songs; a number makes a short cut of that length."""
    count=min(int(style['logo_after_clips']),len(clips)) if logo_frames else 0
    song=songs[0] if songs else None;drop=song['drop'] if song else None;lead_in=0.
    natural=sum(sorted(span(c,style) for c in clips)[-max(1,count):]) if count else 0
    fixed=bool(drop and limit is None and 4.5<=drop-logo_frames/FPS<=max(5,natural))
    opening=openers(clips,drop-logo_frames/FPS if fixed else None,count,style) if count else []
    rest=[c for c in clips if not any(c is o for o in opening)]
    room=None;dropped=[]
    if limit:room=limit-logo_frames/FPS-sum(span(c,style) for c in opening)
    elif songs and style['fit_to_song']:
        begins=(drop if fixed else sum(span(c,style) for c in opening)+logo_frames/FPS)
        offset=0 if fixed or not drop else max(0,drop-begins);room=sum(s['end'] for s in songs)-offset-begins-(logo_frames/FPS if style['end_logo'] else .5)
    if room is not None:
        order=sorted(rest,key=score,reverse=True);keep=[];total=0
        if limit:order=[c for c in order if kill(c)>.7 and c['pause']<.7]+[c for c in order if not(kill(c)>.7 and c['pause']<.7)]
        for clip in order:
            if total+span(clip,style)<=room:keep.append(clip);total+=span(clip,style)
            else:dropped.append(clip)
        rest=sorted(keep,key=lambda c:c['clock'])
    beat,phase=(song['beat'],song['phase']) if song else (.5,0.);sequence=[];position=0;music=[]
    if opening:
        want=frames(drop)-logo_frames if fixed else None
        if not fixed and drop:
            stop=frames(sum(span(c,style) for c in opening))
            for _ in range(4):lead_in=max(0,drop-(stop+logo_frames)/FPS);stop,picks=solve(opening,0,beat,(phase-lead_in)%beat,style)
        else:stop,picks=solve(opening,0,beat,phase%beat,style,end=want)
        if fixed and 0<abs(want-stop)<=6 and not opening[-1].get('fixed'):lead,tail=picks[-1];picks[-1]=(lead,tail+want-stop);stop=want
        if not fixed and drop:lead_in=max(0,drop-(stop+logo_frames)/FPS)
        sequence+=list(zip(opening,picks));position=stop
    logo_at=position if logo_frames else None;position+=logo_frames
    if song:music.append(dict(path=song['path'],start=lead_in,at=0,level=song['level']))
    index=0;song_index=0;shift=-lead_in
    while index<len(rest):
        song=songs[song_index] if songs else None;until=(song['end']+shift)*FPS if song and song_index+1<len(songs) else None;batch=[];length=position
        while index<len(rest) and (until is None or length+frames(span(rest[index],style))<=until+24):batch.append(rest[index]);length+=frames(span(rest[index],style));index+=1
        beat,phase=(song['beat'],(song['phase']+shift)%song['beat']) if song else (.5,0.)
        position,picks=solve(batch,position,beat,phase,style);sequence+=list(zip(batch,picks))
        if index<len(rest):song_index+=1;shift=position/FPS;music.append(dict(path=songs[song_index]['path'],start=0.,at=position,level=songs[song_index]['level']))
    clips_out=[];at=0
    for n,(clip,(lead,tail)) in enumerate(sequence):
        if logo_frames and n==len(opening):at+=logo_frames
        size=frames(kill(clip));source=max(0,clip['first']-lead/FPS)
        clips_out.append(dict(file=clip['file'],source=source,frames=lead+size+tail,at=at,knock=lead+size,lead=lead,hold=tail,damage=clip['damage'],width=clip['info']['width'],height=clip['info']['height'],limit=clip['info']['duration']));at+=lead+size+tail
    if logo_frames and len(sequence)<=len(opening):at+=logo_frames;style={**style,'end_logo':False}   # few clips: the logo itself is the ending
    ending=at if logo_frames and style['end_logo'] and not limit else None;total=at+(logo_frames if ending is not None else 0)
    if songs and not limit:
        # Let the last song reach its next natural break, up to four seconds after the picture ends.
        last=songs[song_index];now=total/FPS-shift;stops=[b for b in last['breaks']+[last['end']] if now-.5<=b<=now+4];total=max(total,frames((min(stops)+shift) if stops else total/FPS+1)+frames(1.2))
    return dict(clips=clips_out,logo_at=logo_at,logo_frames=logo_frames,ending=ending,frames=total,music=music,left_out=len(dropped))

# ---------- rendering ----------
class Renderer:
    def __init__(self,work,style,progress):
        self.work=Path(work);self.work.mkdir(parents=True,exist_ok=True);self.style=style;self.progress=progress;self.lock=threading.Lock();self.done=0;self.total=1
        self.nvenc=self.ok(['-f','lavfi','-i','color=black:s=640x360:r=60:d=0.2','-c:v','h264_nvenc','-f','null','-'])
        # Consumer NVIDIA cards allow only a few encoders at once; three two-output jobs stay inside that.
        self.workers=3 if self.nvenc else max(1,(os.cpu_count() or 4)//6);self.masks()
    def masks(self):
        from PIL import Image
        def soft(w,h,left,top,right,bottom,f=44):
            x=np.arange(w);y=np.arange(h);a=np.minimum(x/f if left else np.ones(w),(w-1-x)/f if right else np.ones(w));b=np.minimum(y/f if top else np.ones(h),(h-1-y)/f if bottom else np.ones(h))
            m=np.clip(a,0,1)[None]*np.clip(b,0,1)[:,None];return Image.fromarray((m*m*(3-2*m)*255).astype(np.uint8))
        soft(660,208,0,1,1,0).save(self.work/'name.png');soft(980,270,1,1,1,1).save(self.work/'feed.png');shutil.copy2(ASSETS/'titan-look.cube',self.work/'look.cube')
    def ok(self,args):
        try:return subprocess.run([FFMPEG,'-hide_banner','-nostdin','-loglevel','error',*args],capture_output=True,creationflags=FLAGS,timeout=30,cwd=self.work if self.work.exists() else None).returncode==0
        except subprocess.TimeoutExpired:return False
    def codec(self,quality=18):
        video=['-c:v','h264_nvenc','-preset','p4','-rc','vbr','-cq',str(quality),'-b:v','0','-maxrate','120M','-bufsize','160M'] if self.nvenc else ['-c:v','libx264','-preset','veryfast','-crf',str(quality)]
        return video+['-g','60','-bf','0','-pix_fmt','yuv420p','-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709','-c:a','pcm_s16le','-ar','48000','-ac','2']
    def run(self,args,timeout=90,tries=3):
        error=''
        for attempt in range(tries):
            stop_requested()
            use=args if attempt<1 else [a for i,a in enumerate(args) if a!='-hwaccel' and (i==0 or args[i-1]!='-hwaccel')]
            try:result=subprocess.run([FFMPEG,'-hide_banner','-nostdin','-loglevel','error','-y',*use],capture_output=True,creationflags=FLAGS,timeout=timeout,cwd=self.work)
            except subprocess.TimeoutExpired:error='the video tool stopped responding';continue
            if result.returncode==0:return
            error=result.stderr.decode('utf-8','replace')[-600:]
        raise RuntimeError(error or 'Rendering failed')
    def count(self,path):
        path=Path(path)
        if not path.is_file() or path.stat().st_size<1000:return 0
        out=subprocess.run([FFMPEG,'-hide_banner','-nostdin','-loglevel','error','-i',str(path),'-map','0:v:0','-c','copy','-f','framecrc','-'],capture_output=True,creationflags=FLAGS,timeout=60).stdout
        return sum(line[:1]==b'0' for line in out.splitlines())
    def step(self,text):
        with self.lock:self.done+=1;self.progress(self.done/self.total,f'Clip {self.done} of {self.total}')
    def clip(self,clip,n,media):
        before=min(HANDLE,int(clip['source']*FPS));size=clip['frames'];whole=before+size+HANDLE;length=whole/FPS;clip.update(media=str(media/f'{n+1:03d}.mov'),start=before,length=whole)
        exact=self.work/f'main-{n:03d}.mov';look='lut3d=look.cube,' if self.style['color_look'] else ''
        fit='' if (clip['width'],clip['height'])==(2560,1440) else ',scale=2560:1440:flags=lanczos'
        graph=f'[0:v]fps=60:start_time=0,tpad=stop_mode=clone:stop_duration=3{fit}'
        inputs=[]
        if self.style['blur_names']:
            inputs=['-loop','1','-t',f'{length+1:.3f}','-i','name.png','-loop','1','-t',f'{length+1:.3f}','-i','feed.png']
            graph+=(',split=3[m][a][b];[a]crop=660:208:0:1232,gblur=sigma=26,format=yuv444p[a1];[b]crop=980:270:1470:160,gblur=sigma=26,format=yuv444p[b1];[1:v]format=gray[ma];[2:v]format=gray[mb];'
                    '[a1][ma]alphamerge[a2];[b1][mb]alphamerge[b2];[m][a2]overlay=0:1232[m1];[m1][b2]overlay=1470:160,')
        else:graph+=','
        graph+=f'{look}format=yuv420p,split[v][q];[q]trim=start_frame={before}:end_frame={before+size},setpts=PTS-STARTPTS[w]'
        sound=(f';[0:a]aresample=48000:async=1:first_pts=0,volume={self.style["gun_volume_db"]}dB,apad,atrim=0:{length:.6f},asplit[a][e];[e]atrim={before/FPS:.6f}:{(before+size)/FPS:.6f},asetpts=PTS-STARTPTS,'
               f'afade=t=in:d=0.006,afade=t=out:st={size/FPS-.012:.6f}:d=0.012[b]')
        self.run(['-hwaccel','cuda','-threads','2','-ss',f'{clip["source"]-before/FPS:.4f}','-t',f'{length+.3:.4f}','-i',clip['file'],*inputs,'-filter_complex',graph.replace('[a]crop','[na]crop').replace('split=3[m][a][b]','split=3[m][na][nb]').replace('[b]crop','[nb]crop')+sound,
                  '-map','[w]','-map','[b]','-frames:v',str(size),*self.codec(),str(exact),'-map','[v]','-map','[a]','-frames:v',str(whole),*self.codec(),clip['media']])
        if self.count(exact)!=size:raise RuntimeError(f'Clip {n+1} came out with the wrong length')
        self.step(f'Rendering clip {n+1}');return exact
    def tall(self,clip,n):
        size=clip['frames'];length=size/FPS;out=self.work/f'tall-{n:03d}.mov';look='lut3d=look.cube,' if self.style['color_look'] else ''
        self.run(['-hwaccel','cuda','-threads','2','-ss',f'{clip["source"]:.4f}','-t',f'{length+.3:.4f}','-i',clip['file'],'-filter_complex',
                  f'[0:v]fps=60:start_time=0,tpad=stop_mode=clone:stop_duration=1,crop=ih*9/16:ih,scale=1080:1920:flags=lanczos,{look}format=yuv420p[v];[0:a]aresample=48000:async=1:first_pts=0,volume={self.style["gun_volume_db"]}dB,apad,atrim=0:{length:.6f},afade=t=in:d=0.006,afade=t=out:st={length-.012:.6f}:d=0.012[a]',
                  '-map','[v]','-map','[a]','-frames:v',str(size),*self.codec(),str(out)])
        if self.count(out)!=size:raise RuntimeError(f'TikTok clip {n+1} came out with the wrong length')
        self.step(f'Rendering TikTok clip {n+1}');return out
    def logo(self,source,size,w,h):
        out=self.work/f'logo-{h}.mov';inner=f'crop=iw*0.8333:ih*0.8333,scale={w-40}:-2:flags=lanczos' if h>w else f'scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos'
        self.run(['-f','lavfi','-i',f'color=black:s={w}x{h}:r=60:d={size/FPS+1}','-i',str(source),'-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-filter_complex',f'[1:v]fps=60,{inner}[l];[0:v][l]overlay=(W-w)/2:(H-h)/2:format=auto,format=yuv420p[v]',
                  '-map','[v]','-map','2:a','-frames:v',str(size),'-t',f'{size/FPS:.6f}',*self.codec(),str(out)]);return out
    def black(self,size,w,h):
        out=self.work/f'black-{h}.mov';self.run(['-f','lavfi','-i',f'color=black:s={w}x{h}:r=60:d={size/FPS+1}','-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-frames:v',str(size),'-t',f'{size/FPS:.6f}',*self.codec(),str(out)]);return out
    def join(self,plan,parts,logo,size,target,quiet_end):
        items=[(p,c['frames']) for p,c in zip(parts,plan['clips'])]
        if plan['logo_at'] is not None:items.insert(next((i for i,c in enumerate(plan['clips']) if c['at']>=plan['logo_at']+plan['logo_frames']),len(items)),(logo,plan['logo_frames']))
        if plan['ending'] is not None:items.append((logo,plan['logo_frames']))
        missing=plan['frames']-sum(n for _,n in items)
        if missing>0:items.append((self.black(missing,*size),missing))
        # Durations are written out: without them the joiner loses a frame per clip and drifts off the beat.
        listing=self.work/(Path(target).stem.replace(' ','-')+'.txt');listing.write_text('ffconcat version 1.0\n'+''.join(f"file '{Path(p).name}'\nduration {n/FPS:.9f}\n" for p,n in items),encoding='utf-8')
        total=plan['frames']/FPS;args=['-f','concat','-safe','0','-i',listing.name];graph=[];names='[0:a]'
        for i,m in enumerate(plan['music']):
            stop=plan['music'][i+1]['at']/FPS if i+1<len(plan['music']) else total;length=stop-m['at']/FPS;fade=quiet_end if i+1==len(plan['music']) else .4;begin=.35 if m['start']>.1 else .02
            args+=['-ss',f'{m["start"]:.4f}','-t',f'{length:.4f}','-i',m['path']]
            graph.append(f'[{i+1}:a]aresample=48000,aformat=channel_layouts=stereo,volume={m["gain"]}dB,afade=t=in:d={begin},afade=t=out:st={max(0,length-fade):.3f}:d={fade},adelay={round(m["at"]/FPS*1000)}:all=1[m{i}]');names+=f'[m{i}]'
        graph.append(f'{names}amix=inputs={len(plan["music"])+1}:normalize=0:duration=first,alimiter=limit=0.89:level=0[a]')
        self.run([*args,'-filter_complex',';'.join(graph),'-map','0:v','-map','[a]','-c:v','copy','-c:a','aac','-b:a','320k','-t',f'{total:.6f}','-movflags','+faststart',str(target)],timeout=900,tries=1)
        got=self.count(target)
        if got!=plan['frames']:raise RuntimeError(f'Finished video has {got} frames instead of {plan["frames"]}')

def write_timeline(plan,logo,target,name):
    """Resolve timeline: no gaps, steady 60 fps media, songs with forward-slash paths."""
    def t(n):
        f=Fraction(n,FPS);return f'{f.numerator}/{f.denominator}s' if f.denominator!=1 else f'{f.numerator}s'
    E=ET.SubElement;root=ET.Element('fcpxml',version='1.10');res=E(root,'resources');sound=dict(hasAudio='1',audioSources='1',audioChannels='2',audioRate='48000')
    E(res,'format',id='f60',name='60p',frameDuration='1/60s',width='2560',height='1440',colorSpace='1-1-1 (Rec. 709)')
    def asset(key,path,length,**more):a=E(res,'asset',id=key,name=Path(path).name,start='0s',duration=t(length),**more);E(a,'media-rep',kind='original-media',src=Path(path).resolve().as_uri())
    for n,c in enumerate(plan['clips']):asset(f'c{n}',c['media'],c['length'],hasVideo='1',format='f60',**sound)
    if plan['logo_at'] is not None:asset('logo',logo,plan['logo_frames'],hasVideo='1',format='f60')
    for n,m in enumerate(plan['music']):asset(f's{n}',m['path'],int(m['duration']*FPS),**sound)
    sequence=E(E(E(E(root,'library'),'event',name='FPS Clipper'),'project',name=name),'sequence',format='f60',tcStart='0s',tcFormat='NDF',audioLayout='stereo',audioRate='48k',duration=t(plan['frames']));spine=E(sequence,'spine')
    def put_logo(at,label):E(spine,'asset-clip',ref='logo',name=label,offset=t(at),start='0s',duration=t(plan['logo_frames']),format='f60')
    placed=plan['logo_at'] is None
    for n,c in enumerate(plan['clips']):
        if not placed and c['at']>=plan['logo_at']+plan['logo_frames']:put_logo(plan['logo_at'],'Logo');placed=True
        item=E(spine,'asset-clip',ref=f'c{n}',name=Path(c['file']).stem,offset=t(c['at']),start=t(c['start']),duration=t(c['frames']),format='f60')
        if n==0:
            for i,m in enumerate(plan['music']):
                stop=plan['music'][i+1]['at'] if i+1<len(plan['music']) else plan['frames'];length=min(stop-m['at'],int((m['duration']-m['start'])*FPS))
                s=E(item,'asset-clip',ref=f's{i}',lane='-1',name=Path(m['path']).stem,offset=t(c['start']+m['at']),start=t(frames(m['start'])),duration=t(length),audioRole='music');E(s,'adjust-volume',amount=f'{m["gain"]}dB')
        E(item,'marker',start=t(c['start']+c['knock']),duration='1/60s',value=f'knock · {c["damage"]} damage')
    if not placed:put_logo(plan['logo_at'],'Logo')
    if plan['ending'] is not None:put_logo(plan['ending'],'End logo')
    ET.indent(root);Path(target).write_bytes(b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n'+ET.tostring(root,encoding='utf-8'))

# ---------- the whole job ----------
class Stopped(Exception):pass
def stop_requested():
    import scan_control
    if scan_control.STOP.exists():raise Stopped()

def make(folder,style=None,report=lambda **k:None,name=None,cache=None,limit_clips=None):
    style=style or load_style();started=time.time()
    songs=[s for s in style['songs'] if s and Path(s).is_file()]
    if style['songs'] and not songs:raise ValueError('Your song file was not found. Choose it again under My style.')
    report(stage='choosing',text='Reading your scanned knocks',part=0)
    events,skipped,recordings=candidates(folder,style,cache)
    if not events:raise ValueError('No knocks to use yet. Scan this folder first.')
    if limit_clips:events=events[:limit_clips]
    def analyzing(done,total,text):stop_requested();report(stage='analyzing',text=f'{text} · {done} of {total}',part=.03+.32*done/total)
    events=style_analyze.analyze(events,analyzing,memory=APP_ROOT/'data'/'moments.json');clips,why=choose(events,style)
    if not clips:raise ValueError('No clean kills matched your rules. Try a lower damage minimum in My style.')
    result=build(clips,style,songs,('video','tiktok','capcut','resolve') if style['make_tiktok'] else ('video','capcut','resolve'),name,report,started)
    result.update(recordings=recordings,skipped={**skipped,**why});return result

def build(clips,style,songs,outputs,name,report,started=None):
    """Renders the given clips. outputs: any of video, tiktok, capcut, resolve."""
    import media as media_tools
    started=started or time.time();outputs=set(outputs);report(stage='music',text='Finding the beat',part=.36 if started<time.time()-1 else .02);music=[style_music.song(s) for s in songs]
    logo=Path(style['logo']) if style['logo'] else ASSETS/'logo.mp4'
    if not logo.is_file():raise ValueError('Your logo file was not found. Choose it again in Settings.')
    logo_frames=min(480,frames(media_tools.probe(logo)['duration'])) if int(style['logo_after_clips'])>0 else 0
    if len(clips)<=int(style['logo_after_clips']):style={**style,'end_logo':False}
    songs_for=music
    if music and not style['fit_to_song']:
        # Nothing is left out, so start the song again if the clips outlast it.
        need=sum(span(c,style) for c in clips)+2*logo_frames/FPS;once=sum(m['end'] for m in music);songs_for=music*(1+int(need//max(1,once-15)))
    plan=arrange(clips,songs_for,style,logo_frames);short=None;files=bool(outputs&{'video','capcut','resolve'})
    if 'tiktok' in outputs:
        used={(c['file'],round(c['source']+c['lead']/FPS,2)) for c in plan['clips']};best=[c for c in clips if any(c['file']==f and abs(c['first']-t)<.02 for f,t in used)]
        short=arrange(best,music,style,logo_frames,limit=float(style['tiktok_seconds']))
    lengths={m['path']:m['duration'] for m in music}
    for p in filter(None,(plan,short)):
        for m in p['music']:m['duration']=lengths[m['path']];m['path']=str(Path(m['path']).resolve());m['gain']=round(style['loudness']-1.0-m['level'],1)
    label=re.sub(r'[^\w -]','',name or 'My Edit').strip() or 'My Edit';stamp=datetime.now().strftime('%Y-%m-%d %H-%M');root=output_folder(style);home=root/f'{label} {stamp}';n=2
    while home.exists():home=root/f'{label} {stamp} ({n})';n+=1
    clip_folder=home/'clips';home.mkdir(parents=True);work=home/'working'
    try:
        size=sum(c['frames'] for c in plan['clips'])/FPS;need=(2.2*(size/60+len(plan['clips'])*1.5/60)*.75 if files else 0)+.6
        if shutil.disk_usage(home).free/1024**3<need+3:raise ValueError(f'Not enough free space. This export needs about {need+3:.0f} GB.')
        begin=.38 if started<time.time()-3 else .04;render=Renderer(work,style,lambda part,text:report(stage='rendering',text=text,part=begin+(.90-begin)*part));render.total=(len(plan['clips']) if files else 0)+(len(short['clips']) if short else 0)
        saved_logo=clip_folder/'logo.mov';video=tiktok=timeline=None;capcut=[]
        if files:
            clip_folder.mkdir()
            if logo_frames:shutil.move(render.logo(logo,logo_frames,2560,1440),saved_logo);shutil.copy2(saved_logo,work/'logo-1440.mov')
            with ThreadPoolExecutor(render.workers) as pool:parts=list(pool.map(lambda x:render.clip(x[1],x[0],clip_folder),enumerate(plan['clips'])))
        if 'video' in outputs:video=home/f'{label}.mp4';report(stage='joining',text='Joining the video and adding the music',part=.91);render.join(plan,parts,work/'logo-1440.mov',(2560,1440),video,2.5)
        if short:
            tall_logo=render.logo(logo,logo_frames,1080,1920) if logo_frames else None
            with ThreadPoolExecutor(render.workers+1) as pool:tall=list(pool.map(lambda x:render.tall(x[1],x[0]),enumerate(short['clips'])))
            tiktok=home/f'{label} TikTok.mp4';report(stage='joining',text='Joining the TikTok',part=.96);render.join(short,tall,tall_logo,(1080,1920),tiktok,1.5)
        report(stage='joining',text='Saving',part=.99);cover=home/'cover.jpg'
        try:render.run(['-ss',f'{((short if tiktok and not files else plan)["clips"][0]["knock"]-6)/FPS:.3f}','-i',str(video or tiktok or work/'main-000.mov'),'-frames:v','1','-vf','scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720','-q:v','3',str(cover)],tries=1)
        except RuntimeError:cover=None
        if 'resolve' in outputs:timeline=home/f'{label}.fcpxml';write_timeline(plan,saved_logo,timeline,f'{label} {stamp}')
        if 'capcut' in outputs:
            capcut.append(str(capcut_draft.from_edit(plan,saved_logo,home/'CapCut',f'{label} {stamp}',cover=cover)))
            if short:capcut.append(str(capcut_draft.from_edit(short,saved_logo,home/'CapCut',f'{label} {stamp} TikTok',clips=plan['clips'],cover=cover)))
        if not outputs&{'capcut','resolve'}:shutil.rmtree(clip_folder,ignore_errors=True)   # only a project needs the separate clips
        shown=plan if files else short
        result=dict(capcut=capcut,folder=str(home),name=label,video=str(video) if video else None,tiktok=str(tiktok) if tiktok else None,timeline=str(timeline) if timeline else None,clips=len(shown['clips']),seconds=round(shown['frames']/FPS,1),tiktok_clips=len(short['clips']) if short else 0,tiktok_seconds=round(short['frames']/FPS,1) if short else 0,
                    left_out_for_song=plan['left_out'],took=round(time.time()-started),longest_kill=round(max((c['knock']-c['lead'])/FPS for c in plan['clips']),2))
        atomic_json(home/'edit.json',dict(result=result,style=style,plan=plan,tiktok_plan=short));shutil.rmtree(work,ignore_errors=True);return result
    except BaseException:
        shutil.rmtree(home,ignore_errors=True);raise   # only this run's own unfinished folder

# ---------- the pick screen ----------
CUTS=APP_ROOT/'data'/'cuts.json';JOB=APP_ROOT/'data'/'export-job.json'
def find_cuts(folder,report=lambda **k:None,cache=None,target=None,files=None):
    """Every knock with its first bullet found, so the clip on screen is the clip that gets exported."""
    import hashlib
    style=load_style();events,skipped,recordings=candidates(folder,style,cache,everything=True,files=files)
    def analyzing(done,total,text):stop_requested();report(stage='analyzing',text=f'{done} of {total}',part=done/total)
    asked={id(e):e['t'] for e in events};events=style_analyze.analyze(events,analyzing,memory=APP_ROOT/'data'/'moments.json')
    good,_=choose([dict(e) for e in events],style);history=load_history();clips=[]
    for e in events:
        match=next((g for g in good if g['file']==e['file'] and abs(g['knock']-e['knock'])<.2),None);bullet=e.get('bullet')
        if match:first=match['first']
        elif bullet and .1<e['knock']-e['first']<=6:first=e['first']
        else:first=max(0,e['knock']-2)
        c=dict(file=e['file'],first=first,knock=max(e['knock'],first+.05),damage=(match or e)['damage'],pause=bullet['pause'] if bullet else 0,liked=bool(match and match['liked']),clock=(style_analyze.recording_clock(e['file']) or 0)+e['knock'])
        c.update(id=hashlib.sha256(f'{Path(e["file"]).name}|{asked[id(e)]:.2f}'.encode()).hexdigest()[:16],best=bool(match),gone=remembered(history,e) is False,score=round(score({**c,'damage':c['damage'] or 0}),2),duration=e['info']['duration'],info={k:e['info'][k] for k in ('duration','width','height')});clips.append(c)
    atomic_json(target or CUTS,dict(folder=inputs.key(folder,[str(f) for f in files] if files else None),recordings=recordings,clips=sorted(clips,key=lambda c:-c['clock'])));return clips
def picked(job,report=lambda **k:None):
    """Exports exactly the clips in the job, all of them."""
    style={**load_style(),'fit_to_song':False,**job.get('style',{})};clips=[]
    for c in job['clips']:
        if not Path(c['file']).is_file():raise ValueError(f'{Path(c["file"]).name} was moved or deleted.')
        c={'pause':0,'liked':False,'clock':0,**c,'damage':c.get('damage') or 0}
        if c.get('in') is not None:
            first=min(max(c['first'],c['in']),c['out']-.1);knock=min(max(c['knock'],first+.05),c['out']-.02);c.update(first=first,knock=knock);c['fixed']=(frames(first-c['in']),max(1,frames(c['out']-c['in'])-frames(first-c['in'])-frames(knock-first)))
        clips.append(c)
    if not clips:raise ValueError('Pick at least one clip first.')
    songs=[s for s in style['songs'] if s and Path(s).is_file()]
    return build(clips,style,songs,job['outputs'],job.get('name'),report)

def main(arguments=None):
    import scan_control
    parser=argparse.ArgumentParser();parser.add_argument('--folder',type=Path,required=True);parser.add_argument('--name',default='My Edit');parser.add_argument('--cuts',action='store_true');parser.add_argument('--job',type=Path);parser.add_argument('--list',type=Path);args=parser.parse_args(arguments)
    lock=scan_control.acquire()
    if lock is None:return
    def report(**values):
        # A missed progress note is harmless; a missed ending is not.
        try:atomic_json(STATUS,{**values,'folder':str(args.folder.resolve()),'updated':time.time()},.3 if values.get('stage') in ('analyzing','rendering') else 8)
        except PermissionError:
            if values.get('stage') not in ('analyzing','rendering','joining','music'):raise
    try:
        discard(scan_control.STOP)
        if args.cuts:find_cuts(args.folder,report,files=inputs.listed(args.list) if args.list else None);report(stage='cuts_done',text='',part=1);return
        result=picked(json.loads(args.job.read_text(encoding='utf-8')),report) if args.job else make(args.folder,report=report,name=args.name);report(stage='done',text=f'{result["clips"]} clips · {int(result["seconds"]//60)}:{int(result["seconds"]%60):02d}',part=1,result=result)
    except Stopped:report(stage='stopped',text='Stopped. Nothing was saved.',part=0)
    except Exception as error:
        import traceback
        traceback.print_exc();report(stage='error',text=str(error),part=0)
    finally:scan_control.release(lock)
if __name__=='__main__':main()
