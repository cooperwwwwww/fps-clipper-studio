"""Non-destructive per-clip edits shared by the editor and exported timeline."""
import hashlib
from pathlib import Path

def clip_id(segment):
    return segment.get('id') or hashlib.sha256(f'{segment["file"]}|{segment.get("anchor",segment["in"])}'.encode()).hexdigest()[:16]

def apply_edits(plan,rows,decisions):
    result=dict(plan);clips=[];new_rows=[];overrides=decisions.get('clips',{})
    automatic=list(plan['segments']);automatic.extend(s for s in decisions.get('manual_clips',[]) if s.get('game','apex')==plan.get('game','apex'))
    for original in automatic:
        segment=dict(original);identity=clip_id(segment);segment['id']=identity
        change=overrides.get(identity,{})
        if not change.get('enabled',True):continue
        limit=float(segment.get('source_duration',segment['out']))
        segment['in']=max(0,min(limit,float(change.get('in',segment['in']))))
        segment['out']=max(0,min(limit,float(change.get('out',segment['out']))))
        if segment['out']-segment['in']<1/float(plan['settings']['fps']):continue
        clips.append(segment)
        matched=[r for r in rows if r['recording']==Path(segment['file']).name and original['in']-.01<=r['event_seconds']<=original['out']+.01]
        for row in matched:
            if segment['in']<=row['event_seconds']<=segment['out']:
                row=dict(row,cut_in=round(segment['in'],3),cut_out=round(segment['out'],3));new_rows.append(row)
    order={key:i for i,key in enumerate(decisions.get('order',[]))}
    indexed=list(enumerate(clips));indexed.sort(key=lambda pair:(order.get(pair[1]['id'],len(order)+pair[0])))
    result['segments']=[segment for _,segment in indexed]
    return result,new_rows
