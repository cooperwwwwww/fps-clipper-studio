"""Find own knock/kill banners frame by frame; assemble 10-before/1-after cuts."""
import argparse
from concurrent.futures import ProcessPoolExecutor,wait,FIRST_COMPLETED
import csv
import hashlib
import os
from datetime import datetime
import difflib
import json
from pathlib import Path
import re
import time

import apex_helper
import find_oneclips as detector
import media
import scan_control
import game_profiles

from runtime_paths import APP_ROOT
ROOT=APP_ROOT
CONTROLS=ROOT/'cut-settings.json'


def settings(pre=3,post=1,minimum=100,multi='knock_or_kill'):
    values={'before':pre,'after':post,'minimum_damage':minimum,'multi_mode':multi,'include_knocks':True,'include_kills':True,
            'multi_exception':True,'merge_events':True,'merge_gap':8,'allow_unknown':False,'min_clip_length':0,
            'width':1920,'height':1080,'fps':60,'recursive':False,'all_files':False,'manual_workers':0,'decoder':'auto'}
    if CONTROLS.exists():
        try:values.update(json.loads(CONTROLS.read_text(encoding='utf-8')))
        except (OSError,ValueError):pass
    values['before']=min(30,max(0,float(values['before'])))
    values['after']=min(10,max(0,float(values['after'])))
    values['minimum_damage']=max(0,min(1000,int(values['minimum_damage'])))
    values['merge_gap']=max(0,min(60,float(values['merge_gap'])))
    if values['multi_mode'] not in ('knock_or_kill','eliminations'):values['multi_mode']='knock_or_kill'
    return values


def victim(event):
    text=event.get('banner_text',event['text']).upper()
    match=re.search(r'KNOCK(?:ED)?\s*D[O0]?\s*W?\s*[NM]{1,2}\s*(.*)',text)
    if event['kind']=='elimination':
        match=re.search(r'ELIMINAT[EP][DO]\s*(.*)',text)
    text=match[1] if match else text
    text=re.split(r'\+\s*[1IL][5S][0O]|\s+[1IL][5S][0O](?:\s|[△个▲])|\d+[\s-]*DAMAGE',text)[0]
    return re.sub(r'[^\w]','',text)


def knocks(record):
    events=sorted([dict(e,damage_reads=list(e.get('damage_reads',[]))) for e in record.get('events',[]) if e['kind'] in ('knock','elimination')],key=lambda e:e['t'])
    combined=[]
    for event in events:
        previous=combined[-1] if combined else None
        same=(previous and previous['kind']==event['kind'] and event['t']-previous['end']<2.5 and
              (not victim(event) or not victim(previous) or
               difflib.SequenceMatcher(None,victim(event),victim(previous)).ratio()>.75 or
               (set(event.get('damage_reads',[])) & set(previous.get('damage_reads',[])) and
                difflib.SequenceMatcher(None,victim(event),victim(previous)).ratio()>.5)))
        if same:
            previous['end']=max(previous['end'],event['end'])
            previous.setdefault('damage_reads',[]).extend(event.get('damage_reads',[]))
            previous['damage']=detector.confirmed_damage(previous)
        else:combined.append(event)
    return combined


def distinct_opponents(events,mode):
    names=[]
    for event in events:
        if mode=='eliminations' and event['kind']!='elimination':continue
        name=victim(event)
        if len(name)<3:continue
        if not any(difflib.SequenceMatcher(None,name,old).ratio()>=.72 for old in names):names.append(name)
    return len(names)


def make_plan(records,output,pre=3,post=1,minimum=100,multi='knock_or_kill',include_knocks=True,include_kills=True,
              multi_exception=True,merge_events=True,merge_gap=8,allow_unknown=False,min_clip_length=0,width=1920,height=1080,fps=60,game='apex'):
    segments=[];rows=[]
    for record in sorted(records,key=lambda r:Path(r['file']).name):
        if record.get('error'):continue
        events=knocks(record);groups=[];windows=[]
        for event in events:
            # A finish may use confirmed damage from an earlier knock of this opponent.
            if event.get('damage') is None and event['kind']=='elimination':
                prior=next((old for old in reversed(events) if old['t']<=event['t'] and old['kind']=='knock'
                            and old.get('damage') is not None and victim(old) and victim(event)
                            and difflib.SequenceMatcher(None,victim(old),victim(event)).ratio()>=.8),None)
                if prior:event['damage']=prior['damage'];event['damage_from_knock']=prior['t']
            if event['kind']=='knock' and not include_knocks:continue
            if event['kind']=='elimination' and not include_kills:continue
            if merge_events and groups and event['t']-groups[-1][-1]['t']<=max(merge_gap,pre+post):groups[-1].append(event)
            else:groups.append([event])
        for group in groups:
            exception=bool(multi_exception) and distinct_opponents(group,multi)>=2
            is_apex=record.get('game','apex')=='apex'
            selected=group if exception or not is_apex else [e for e in group if (e.get('damage') is not None and e['damage']>=minimum) or (allow_unknown and e.get('damage') is None)]
            if not selected:continue
            start=max(0,selected[0]['t']-pre);end=min(record['info']['duration'],selected[-1]['t']+post)
            if end<=start or end-start<float(min_clip_length):continue
            windows.append({'in':start,'out':end,'events':selected,'exception':exception})
            for event in selected:
                rows.append({'recording':Path(record['file']).name,'event_type':event['kind'],'event_seconds':round(event['t'],3),
                    'damage':event.get('damage'),'qualification':'visual match · review' if not is_apex else 'multi-opponent exception' if exception else 'unconfirmed damage allowed' if event.get('damage') is None else f'{minimum}+ damage',
                    'cut_in':round(start,3),'cut_out':round(end,3),'banner':event['text']})
        for i,window in enumerate(windows,1):
            count=len(window['events'])
            note=' | '.join(f'{e["t"]:.3f}s · damage {e["damage"] if e.get("damage") is not None else "unknown"}: {e["text"]}' for e in window['events'])
            if window['exception']:note='Multi-opponent exception · '+note
            segments.append({'file':record['file'],'in':round(window['in'],6),'out':round(window['out'],6),
                             'id':hashlib.sha256(f'{record["file"]}|{window["events"][0]["kind"]}|{window["events"][0]["t"]}'.encode()).hexdigest()[:16],
                             'anchor':window['events'][0]['t'],'source_duration':record['info']['duration'],'game':record.get('game','apex'),
                             'label':f'{Path(record["file"]).stem} · {count} knock/kill event(s) · cut {i}',
                             'note':note,'zoom':1})
    plan={'version':1,'name':'FPS Highlights','game':game,'settings':{'fps':fps,'width':width,'height':height},
          'export_dir':str(output),'queue_render':False,'segments':segments,
          'selection_rule':f'Own knock/kill banners; {minimum}+ confirmed damage per opponent, waived for multiple opponents ({multi}); {pre}s before / {post}s after; fights grouped within 8 seconds',
          'cut_settings':{'before':pre,'after':post,'minimum_damage':minimum,'multi_mode':multi}}
    return plan,rows


def options(values):
    result={'pre':values['before'],'post':values['after'],'minimum':values['minimum_damage'],'multi':values['multi_mode']}
    for key in ['include_knocks','include_kills','multi_exception','merge_events','merge_gap','allow_unknown','min_clip_length','width','height','fps']:
        if key in values:result[key]=values[key]
    return result

def cached_records(files,cache,game='apex'):
    result=[]
    for path in files:
        item=cache/(game_profiles.fingerprint(path,game)+'.json')
        try:
            record=json.loads(item.read_text(encoding='utf-8'))
            if record.get('error') or record.get('frame_sampling'):continue
            if record.get('expected_frames') and record['frames_checked']!=record['expected_frames']:continue
            result.append(record)
        except (OSError,ValueError,KeyError):continue
    return result

def main():
    from export_store import atomic_json,publish
    from uuid import uuid4
    parser=argparse.ArgumentParser(description='Apex Clipper Studio: every-frame knock/kill scanner')
    parser.add_argument('--folder',type=Path,default=Path.home()/'Videos'/'Captures')
    parser.add_argument('--cache',type=Path,default=ROOT/'data'/'scan-cache')
    parser.add_argument('--output',type=Path,default=ROOT/'Timelines')
    parser.add_argument('--workers',type=int,default=max(1,min(8,(os.cpu_count() or 2)//2)))
    parser.add_argument('--before',type=float,default=3);parser.add_argument('--after',type=float,default=1)
    parser.add_argument('--minimum-damage',type=int,default=100)
    parser.add_argument('--multi-mode',default='knock_or_kill',choices=['knock_or_kill','eliminations'])
    parser.add_argument('--rebuild-only',action='store_true');parser.add_argument('--preview-only',action='store_true')
    parser.add_argument('--name',default='Apex Highlights');parser.add_argument('--limit',type=int)
    parser.add_argument('--game',choices=list(game_profiles.GAMES),default='apex')
    args=parser.parse_args()
    args.folder=args.folder.resolve();args.cache=args.cache.resolve();args.output=args.output.resolve()
    if not args.folder.is_dir():parser.error('Choose an existing recordings folder.')
    if args.workers<1:parser.error('At least one worker is required.')
    lock=scan_control.acquire()
    if lock is None:return
    state=ROOT/'data'/'scan-status.json';preview=ROOT/'data'/'preview.json'
    session=uuid4().hex;started=time.monotonic();run_checked=0;run_completed=0
    records=[];latest=None;failures=[];current=None;cache_count=0
    try:
        if not args.preview_only:scan_control.STOP.unlink(missing_ok=True)
        args.cache.mkdir(parents=True,exist_ok=True);args.output.mkdir(parents=True,exist_ok=True)
        initial=settings(args.before,args.after,args.minimum_damage,args.multi_mode)
        candidates=args.folder.rglob('*') if initial.get('recursive') else args.folder.glob('*')
        files=sorted([p for p in candidates if p.is_file() and p.suffix.lower() in ('.mp4','.mkv','.mov','.webm') and
                      (args.game!='apex' or initial.get('all_files') or p.name.lower().startswith('apex'))],key=lambda p:p.stat().st_mtime,reverse=True)
        if args.limit:files=files[:args.limit]
        records=cached_records(files,args.cache,args.game);known={r['file'] for r in records};cache_count=len(records)
        pending=[p for p in files if str(p) not in known]
        def status(stage,message='',force_export=False):
            nonlocal current,latest
            current=settings(args.before,args.after,args.minimum_damage,args.multi_mode)
            active_options=options(current);active_options['game']=args.game
            plan,rows=make_plan(records,args.output,**active_options)
            from edit_model import apply_edits
            try:decisions=json.loads((ROOT/'data'/'edit-decisions.json').read_text(encoding='utf-8'))
            except (OSError,ValueError):decisions={}
            edited,edited_rows=apply_edits(plan,rows,decisions)
            if force_export and edited['segments']:latest=publish(records,args.output,active_options,args.name)
            elapsed=time.monotonic()-started
            done=len(records)+len(failures)
            rate=run_checked/max(elapsed,.001)
            eta=round(elapsed/run_completed*max(0,len(files)-done)) if run_completed else None
            data={'session':session,'stage':stage,'message':message,'folder':str(args.folder),'total_recordings':len(files),
                  'completed_recordings':done,'successful_recordings':len(records),'failed_recordings':len(failures),
                  'cached_recordings':cache_count,'frames_checked':sum(r.get('frames_checked',0) for r in records),
                  'frames_per_second':round(rate,1),'eta_seconds':eta,'elapsed_seconds':round(elapsed),
                  'knocks':sum(r['event_type']=='knock' for r in rows),'kills':sum(r['event_type']=='elimination' for r in rows),
                  'cuts':len(edited['segments']),'timeline_seconds':round(sum(s['out']-s['in'] for s in edited['segments']),3),'game':args.game,
                  'cut_settings':current,'latest_export':latest,'workers':args.workers,'errors':failures[-12:]}
            atomic_json(preview,{'session':session,'folder':str(args.folder),'game':args.game,'segments':plan['segments'],'rows':rows,'settings':current})
            atomic_json(state,data)
            print(json.dumps(data),flush=True)
        status('preparing','Loading saved detections')
        if args.rebuild_only or args.preview_only:
            status('ready','Preview updated' if args.preview_only else 'New timeline saved',force_export=not args.preview_only)
            return
        if not files:
            status('empty','No Apex*.mp4 recordings in this folder.');return
        status('scanning','Checking every decoded frame')
        if not game_profiles.ready(args.game):raise ValueError('Set up the personal HUD pattern for this game first.')
        with ProcessPoolExecutor(max_workers=args.workers,initializer=game_profiles.init_worker,initargs=(args.game,initial.get('decoder','auto'))) as pool:
            futures={pool.submit(game_profiles.scan_clip,str(path),str(args.cache),args.game):path for path in pending}
            last_status=time.monotonic();dirty=False
            while futures:
                if scan_control.STOP.exists():
                    for future in futures:future.cancel()
                    pool.shutdown(wait=True,cancel_futures=True)
                    records=cached_records(files,args.cache,args.game)
                    status('stopped','Completed scans are saved. Resume whenever you like.',force_export=True)
                    return
                done,_=wait(futures,timeout=.4,return_when=FIRST_COMPLETED)
                for future in done:
                    path=futures.pop(future)
                    try:
                        record=future.result();records.append(record)
                        run_checked+=record.get('frames_checked',0);run_completed+=1
                    except InterruptedError:pass
                    except Exception as error:failures.append({'file':str(path),'error':str(error)})
                    dirty=True
                changed=settings(args.before,args.after,args.minimum_damage,args.multi_mode)!=current
                if changed or (dirty and time.monotonic()-last_status>=.8):
                    status('scanning','Checking every decoded frame');last_status=time.monotonic();dirty=False
        atomic_json(ROOT/'data'/'last-scan-report.json',records)
        status('finished' if not failures else 'finished_with_errors',
               'Scan complete' if not failures else 'Some recordings need another pass',force_export=True)
    except BaseException as error:
        try:atomic_json(state,{'stage':'error','message':str(error),'folder':str(args.folder),'session':session,'errors':failures})
        except OSError:pass
        raise
    finally:scan_control.release(lock)

if __name__=='__main__':main()
