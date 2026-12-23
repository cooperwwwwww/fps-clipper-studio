"""Immutable, uniquely named exports; atomic private preview/status files."""
import csv
from datetime import datetime,timezone
import json
from pathlib import Path
import re
import time
import uuid

def patiently(action,seconds=3):
    """Sync, backup and antivirus tools hold files open for a moment. Wait for them instead of failing."""
    end=time.monotonic()+seconds
    while True:
        try:return action()
        except PermissionError:
            if time.monotonic()>end:raise
            time.sleep(.04)
def atomic_json(path,value,seconds=3):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name('.part-'+uuid.uuid4().hex[:16]);text=json.dumps(value,ensure_ascii=False,indent=2)
    try:
        temporary.write_text(text,encoding='utf-8')
        try:patiently(lambda:temporary.replace(path),seconds)
        except PermissionError:patiently(lambda:path.write_text(text,encoding='utf-8'),.5)   # some tools block replacing but not writing
    finally:
        try:temporary.unlink(missing_ok=True)
        except OSError:pass
def discard(path):
    """Deletes a note file. True when it is gone."""
    try:patiently(lambda:Path(path).unlink(missing_ok=True),1);return True
    except OSError:return False

def publish(records,output,options,name='Apex Highlights'):
    import knock_cutter,media,apex_helper
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    budget=max(1,min(32,240-len(str(output.resolve()))-62))
    safe=(re.sub(r'[^A-Za-z0-9 _-]','',name).strip().replace(' ','_') or 'Apex_Highlights')[:budget]
    stamp=datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
    run_id=f'{stamp}_{uuid.uuid4().hex[:8]}'
    stem=f'{safe}_{run_id}'
    folder=output/run_id;folder.mkdir(exist_ok=False)
    try:
        plan,rows=knock_cutter.make_plan(records,folder,**options)
        from edit_model import apply_edits
        from runtime_paths import APP_ROOT
        try:decisions=json.loads((APP_ROOT/'data'/'edit-decisions.json').read_text(encoding='utf-8'))
        except (OSError,ValueError):decisions={}
        plan,rows=apply_edits(plan,rows,decisions)
        if not plan['segments']:
            folder.rmdir();return None
        plan['name']=stem
        timeline=folder/(stem+'.fcpxml')
        info={r['file']:r['info'] for r in records if not r.get('error')}
        for segment in plan['segments']:
            if segment['file'] not in info:info[segment['file']]=media.probe(segment['file'])
        duration=media.write_fcpxml(plan,timeline,info)
        import capcut_draft
        capcut=capcut_draft.from_segments(plan,info,folder/'CapCut',f'{name} {datetime.now():%Y-%m-%d %H-%M}')
        plan_path=folder/(stem+'.json');atomic_json(plan_path,plan)
        apex_helper.build(plan_path,folder/(stem+'.lua'))
        with (folder/(stem+'_events.csv')).open('x',newline='',encoding='utf-8-sig') as file:
            writer=csv.DictWriter(file,fieldnames=['recording','event_type','event_seconds','damage','qualification','cut_in','cut_out','banner'])
            writer.writeheader();writer.writerows(rows)
        result={'id':stem,'name':name,'created_at':datetime.now(timezone.utc).isoformat(),'timeline':str(timeline),'capcut':[str(capcut)],
                'cuts':len(plan['segments']),'duration':round(duration,3),'events':len(rows),'settings':options}
        atomic_json(folder/'export.json',result)
        return result
    except BaseException:
        # Incomplete export remains isolated; it never replaces an earlier saved timeline.
        raise

def history(output):
    result=[]
    for path in Path(output).glob('*/export.json'):
        try:result.append(json.loads(path.read_text(encoding='utf-8')))
        except (OSError,ValueError):pass
    return sorted(result,key=lambda row:row['created_at'],reverse=True)
