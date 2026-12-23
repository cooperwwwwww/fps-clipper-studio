"""Checkpointed local gameplay review. Silent decoding; no app automation."""
import argparse
from collections import Counter,OrderedDict
import ctypes
from concurrent.futures import ProcessPoolExecutor,as_completed
from datetime import datetime
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

import av
import cv2
import numpy as np
from rapidocr_onnxruntime import RapidOCR
import media
import scan_control

OCR=None
TEMPLATES=[]
SCAN_VERSION=4
OCR_CACHE=OrderedDict()
OCR_CACHE_HITS=0
CUDA_AVAILABLE=None


def video_metadata(path):
    with av.open(str(path)) as source:
        stream=source.streams.video[0]
        duration=float(stream.duration*stream.time_base) if stream.duration else float(source.duration or 0)/av.time_base
        info={'duration':duration,'fps':float(stream.average_rate or stream.guessed_rate or 60),
              'width':stream.width,'height':stream.height,'has_audio':bool(source.streams.audio),'audio_channels':2}
        frames=stream.frames
    if duration<=0:info=media.probe(path)
    return info,frames


def cuda_available():
    global CUDA_AVAILABLE
    if CUDA_AVAILABLE is None:
        try:
            driver=ctypes.WinDLL('nvcuda.dll');count=ctypes.c_int()
            CUDA_AVAILABLE=driver.cuInit(0)==0 and driver.cuDeviceGetCount(ctypes.byref(count))==0 and count.value>0
        except (OSError,AttributeError):CUDA_AVAILABLE=False
    return CUDA_AVAILABLE


def recognize(image):
    global OCR_CACHE_HITS
    key=(image.shape,hashlib.blake2b(image,digest_size=16).digest())
    if key in OCR_CACHE:
        OCR_CACHE_HITS+=1;OCR_CACHE.move_to_end(key);return OCR_CACHE[key]
    rows,_=OCR(image,use_cls=False)
    OCR_CACHE[key]=rows
    if len(OCR_CACHE)>128:OCR_CACHE.popitem(last=False)
    return rows


def init_worker():
    global OCR,TEMPLATES
    cv2.setNumThreads(1)
    TEMPLATES=[];OCR_CACHE.clear()
    # RapidOCR 1.4.4 disables the ONNX CPU arena. Reusing allocation buffers
    # changes memory management only; model inputs/weights and cue checks stay identical.
    from rapidocr_onnxruntime.utils.infer_engine import OrtInferSession
    if not getattr(OrtInferSession,'_apex_arena_enabled',False):
        original=OrtInferSession._init_sess_opts
        def arena_options(config):
            opts=original(config);opts.enable_cpu_mem_arena=True;return opts
        OrtInferSession._init_sess_opts=staticmethod(arena_options)
        OrtInferSession._apex_arena_enabled=True
    OCR=RapidOCR(intra_op_num_threads=min(2,os.cpu_count() or 1),inter_op_num_threads=1,
                 det_limit_type='max',det_limit_side_len=960,text_score=.4)
    for path in (Path(__file__).parent/'templates').glob('*.png'):
        if path.stem not in ('knock','eliminated'):continue
        original=cv2.imread(str(path),cv2.IMREAD_GRAYSCALE)
        for scale in [.45,.5,.65]:
            resized=cv2.resize(original,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
            highpass=cv2.subtract(resized,cv2.GaussianBlur(resized,(0,0),1))
            TEMPLATES.append(highpass)


def cue_score(image):
    # Every source frame reaches this test. No temporal frame sampling.
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    small=cv2.resize(gray,None,fx=.5,fy=.5,interpolation=cv2.INTER_AREA)
    highpass=cv2.subtract(small,cv2.GaussianBlur(small,(0,0),1))
    maximum=0
    for template in TEMPLATES:
        if template.shape[0]>highpass.shape[0] or template.shape[1]>highpass.shape[1]:continue
        score=float(cv2.minMaxLoc(cv2.matchTemplate(highpass,template,cv2.TM_CCOEFF_NORMED))[1])
        maximum=max(maximum,score)
        # Same cue predicate: once any template passes, further matches cannot change it.
        if score>=.4:return score
    return maximum


def fingerprint(path,version=SCAN_VERSION):
    path=Path(path);stat=path.stat()
    return hashlib.sha256(f'{version}|{path}|{stat.st_size}|{stat.st_mtime_ns}'.encode()).hexdigest()[:24]


def damage_value(rows):
    # +150 is a reward, never evidence of inflicted damage.
    for row in rows or []:
        if row[2]<.65:continue
        text=str(row[1]).upper()
        match=re.search(r'(?<![+0-9])([0-9OIL]{2,3})\s*[- ]*DAMAGE',text)
        if match and '+' not in text[max(0,match.start()-2):match.start()]:
            value=int(match[1].translate(str.maketrans({'O':'0','I':'1','L':'1'})))
            if 0<value<=999:return value
    return None


def confirmed_damage(event):
    counts=Counter(event.get('damage_reads',[]))
    if not counts:return None
    value,count=counts.most_common(1)[0]
    # Exclude conflicting readings and single unconfirmed reads.
    return value if count>=2 and count/sum(counts.values())>=.6 else None


def upgrade_damage(record,cache_dir):
    # Legacy records already checked every source frame for knock/kill cues.
    # Re-read only their detected notifications to add damage evidence.
    if OCR is None:init_worker()
    for event in record.get('events',[]):
        event['damage_reads']=[]
        available=min(1,record['info']['duration']-event['t']-.02)
        if available<.2:
            event['damage']=None;continue
        for at,crop in raw_frames(record['file'],5,(.15,.58,.7,.18),896,start=event['t'],duration=available):
            crop=cv2.resize(crop,None,fx=1.5,fy=1.5,interpolation=cv2.INTER_CUBIC)
            rows,_=OCR(crop,use_cls=False)
            hit=classify_banner(rows)
            if not hit or hit['kind']!=event['kind']:continue
            if difflib.SequenceMatcher(None,event['text'],hit['text']).ratio()<.65:continue
            event['banner_text']=hit.get('banner_text',hit['text'])
            damage=damage_value(rows)
            if damage is not None:event['damage_reads'].append(damage)
        event['damage']=confirmed_damage(event)
    record['version']=SCAN_VERSION;record['fingerprint']=fingerprint(record['file'])
    record['damage_checked']=True
    dest=Path(cache_dir)/(record['fingerprint']+'.json')
    dest.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    return record


def classify_banner(rows):
    rows=rows or []
    lines=[str(row[1]) for row in rows if row[2]>=.4]
    text=' '.join(lines)
    normalized=re.sub('[^A-Z]','',text.upper())
    if 'ASSIST' in normalized:
        return None
    for target,kind in [('KNOCKEDDOWN','knock'),('KNOCKDOWN','knock'),('ELIMINATED','elimination')]:
        if target in normalized:
            banner=next((line for line in lines if target in re.sub('[^A-Z]','',line.upper())),text)
            return {'kind':kind,'text':text,'banner_text':banner,'score':max([float(row[2]) for row in rows] or [0])}
    # Modest OCR tolerance for stylized HUD text, with explicit full-word lengths.
    for line in lines:
        words=re.sub('[^A-Z]','',line.upper())
        for width,target,kind in [(11,'KNOCKEDDOWN','knock'),(10,'ELIMINATED','elimination')]:
            if any(difflib.SequenceMatcher(None,words[i:i+width],target).ratio()>=.88
                   for i in range(max(0,len(words)-width+1))):
                return {'kind':kind,'text':text,'banner_text':line,'score':.65}
    return None


def raw_frames(path,fps,crop,width,start=0,duration=None,cuda=True,info=None):
    if info is None:info,_=video_metadata(path)
    x,y,cw,ch=crop
    # Crop rounded to even pixels for nv12; scaling uses an explicit output size.
    source_w,source_h=info['width'],info['height']
    if cuda:
        source_h=round(source_h/source_w*1280/2)*2
        source_w=1280
    dims=[int(source_w*x)//2*2,int(source_h*y)//2*2,
          int(source_w*cw)//2*2,int(source_h*ch)//2*2]
    cx,cy,crop_w,crop_h=dims
    height=max(2,round(crop_h/crop_w*width/2)*2)
    args=[media.FFMPEG,'-hide_banner','-loglevel','error','-nostdin','-threads','1','-filter_threads','1']
    if start:args+=['-ss',str(start)]
    if cuda:args+=['-hwaccel','cuda','-hwaccel_output_format','cuda']
    args+=['-i',str(path)]
    if duration:args+=['-t',str(duration)]
    filters=f'fps={fps},' if fps else ''
    if cuda:filters+='scale_cuda=1280:-2:format=nv12,hwdownload,format=nv12,'
    filters+=f'crop={crop_w}:{crop_h}:{cx}:{cy},scale={width}:{height}'
    args+=['-an','-sn','-vf',filters,'-fps_mode','passthrough','-pix_fmt','bgr24',
           '-c:v','rawvideo','-threads:v','1','-f','nut','pipe:1']
    error_log=tempfile.TemporaryFile()
    process=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=error_log,creationflags=media.FLAGS)
    container=None
    try:
        class PipeReader:
            def read(self,size):return process.stdout.read(size)
        container=av.open(PipeReader(),format='nut')
        for frame in container.decode(video=0):
            scan_control.check_stop()
            yield start+float(frame.pts*frame.time_base),frame.to_ndarray(format='bgr24')
        code=process.wait()
        if code:
            error_log.seek(0)
            raise RuntimeError(error_log.read().decode(errors='replace')[-1500:])
    finally:
        if container is not None:container.close()
        if process.poll() is None:process.kill();process.wait()
        process.stdout.close();error_log.close()


def scan_clip(path,cache_dir,fps=None):
    scan_control.check_stop()
    if OCR is None:init_worker()
    started=time.monotonic();path=Path(path);key=fingerprint(path)
    legacy=Path(cache_dir)/(fingerprint(path,3)+'.json')
    if not fps and legacy.exists():
        record=json.loads(legacy.read_text(encoding='utf-8'))
        if not record.get('error') and not record.get('frame_sampling'):
            return upgrade_damage(record,cache_dir)
    info,expected_frames=video_metadata(path);events=[];samples=0;ocr_calls=0;max_score=0
    cache_hits_before=OCR_CACHE_HITS
    for cuda in ([True,False] if cuda_available() else [False]):
        try:
            events=[];samples=0;last_ocr=-100;ocr_calls=0;max_score=0
            for index,(sample_time,image) in enumerate(raw_frames(path,fps,(.15,.58,.7,.18),896,cuda=cuda,info=info)):
                samples+=1
                if not fps:
                    score=cue_score(image);max_score=max(score,max_score)
                    if score<.40 or sample_time-last_ocr<.3:continue
                last_ocr=sample_time;ocr_calls+=1
                # Enlarge just for text recognition; the frame detector is inexpensive.
                image=cv2.resize(image,None,fx=1.5,fy=1.5,interpolation=cv2.INTER_CUBIC)
                rows=recognize(image)
                hit=classify_banner(rows)
                if hit:
                    hit.update(t=round(sample_time,3),end=round(sample_time,3))
                    damage=damage_value(rows)
                    hit['damage_reads']=[damage] if damage is not None else []
                    prior=events[-1] if events else None
                    similar=(prior and prior['kind']==hit['kind'] and sample_time-prior['end']<=2.1
                             and difflib.SequenceMatcher(None,prior['text'],hit['text']).ratio()>=.65)
                    if similar:
                        prior['end']=hit['end'];prior['damage_reads'].extend(hit['damage_reads'])
                    else:events.append(hit)
            if not fps and expected_frames and samples!=expected_frames:
                raise RuntimeError(f'Frame coverage mismatch: decoded {samples}, expected {expected_frames}')
            break
        except InterruptedError:raise
        except Exception:
            if not cuda:raise
    for event in events:event['damage']=confirmed_damage(event)
    result={'version':SCAN_VERSION,'file':str(path),'fingerprint':key,'info':info,'damage_checked':True,
            'frames_checked':samples,'expected_frames':expected_frames,'frame_sampling':bool(fps),
            'ocr_calls':ocr_calls,'ocr_cache_hits':OCR_CACHE_HITS-cache_hits_before,'decoder':'GPU' if cuda else 'CPU','max_cue_score':max_score,
            'events':events,'seconds':round(time.monotonic()-started,2),'error':None}
    dest=Path(cache_dir)/(key+'.json');dest.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return result


def main():
    parser=argparse.ArgumentParser();parser.add_argument('folder',type=Path)
    parser.add_argument('--cache',type=Path,required=True);parser.add_argument('--workers',type=int,default=4)
    parser.add_argument('--limit',type=int);parser.add_argument('--fps',type=float,default=None,help='Calibration only; default checks every frame')
    args=parser.parse_args();args.cache.mkdir(parents=True,exist_ok=True)
    files=sorted(args.folder.glob('Apex*.mp4'),key=lambda p:p.stat().st_mtime,reverse=True)
    if args.limit:files=files[:args.limit]
    pending=[];results=[]
    for path in files:
        cached=args.cache/(fingerprint(path)+'.json')
        if cached.exists():results.append(json.loads(cached.read_text(encoding='utf-8')))
        else:pending.append(path)
    start=time.monotonic()
    def status():
        data={'stage':'knock_scan','total':len(files),'completed':len(results),
              'candidates':sum(len(x.get('events',[])) for x in results),
              'frames_checked':sum(x.get('frames_checked',0) for x in results),
              'failures':sum(bool(x.get('error')) for x in results),
              'elapsed_seconds':round(time.monotonic()-start),
              'latest_file':results[-1]['file'] if results else None}
        dest=args.cache/'status.json';temp=args.cache/'status.tmp';temp.write_text(json.dumps(data,indent=2),encoding='utf-8');temp.replace(dest)
        print(json.dumps(data),flush=True)
    status()
    with ProcessPoolExecutor(max_workers=args.workers,initializer=init_worker) as pool:
        futures={pool.submit(scan_clip,str(path),str(args.cache),args.fps):path for path in pending}
        for future in as_completed(futures):
            try:results.append(future.result())
            except Exception as error:results.append({'file':str(futures[future]),'events':[],'error':str(error)})
            status()
    (args.cache/'all-results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':main()
