"""Silent frame extraction, local encoding, and Resolve timeline interchange."""
from fractions import Fraction
import io
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET

import imageio_ffmpeg
from PIL import Image

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
FLAGS = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0


def run(args, timeout=None):
    result = subprocess.run([FFMPEG, '-hide_banner', '-nostdin', *args],
                            capture_output=True, creationflags=FLAGS, timeout=timeout)
    if result.returncode:
        raise RuntimeError(result.stderr.decode('utf-8', errors='replace')[-2500:])
    return result


def probe(path):
    reader = imageio_ffmpeg.read_frames(str(path))
    try:
        meta = next(reader)
    finally:
        reader.close()
    return {'duration': meta['duration'], 'fps': meta['fps'],
            'width': meta['size'][0], 'height': meta['size'][1],
            'has_audio': bool(meta.get('audio_codec')), 'audio_channels': 2}


def audio_duration(path):
    result = subprocess.run([FFMPEG, '-hide_banner', '-nostdin', '-i', str(path)],
                            capture_output=True, creationflags=FLAGS, timeout=30)
    text = result.stderr.decode('utf-8', errors='replace')
    match = re.search(r'Duration: (\d+):(\d+):(\d+(?:\.\d+)?)', text)
    if not match or not re.search(r'Stream[^\n]*Audio:', text):
        raise ValueError('Music file has no readable audio stream')
    return int(match[1])*3600 + int(match[2])*60 + float(match[3])


def frame(path, seconds, width=900):
    data = run(['-loglevel', 'error', '-ss', str(seconds), '-i', str(path),
                '-map', '0:v:0', '-an', '-frames:v', '1', '-vf', f'scale={width}:-2',
                '-f', 'image2pipe', '-vcodec', 'png', 'pipe:1'], timeout=45).stdout
    if not data:
        raise ValueError('No frame at this time; choose a time before the end of the clip')
    return Image.open(io.BytesIO(data)).copy()


def rational_rate(fps):
    for rounded, exact in [(23.976, Fraction(24000,1001)), (29.97,Fraction(30000,1001)),
                           (59.94,Fraction(60000,1001))]:
        if abs(fps-rounded) < .005:
            return exact
    return Fraction(str(fps)).limit_denominator(100000)


def timing(segment, info, timeline_fps):
    rate = rational_rate(info['fps'])
    start_frame = math.floor(segment['in'] * float(rate) + .5)
    out_seconds = info['duration'] if segment.get('out') is None else segment['out']
    end_frame = math.floor(out_seconds * float(rate) + .5)
    if start_frame < 0 or end_frame <= start_frame or out_seconds > info['duration'] + .001:
        raise ValueError(f'Cut outside recording: {Path(segment["file"]).name}')
    duration_frames = math.floor(float(Fraction(end_frame-start_frame,1)/rate*timeline_fps)+.5)
    if duration_frames < 1:
        raise ValueError('Cut is shorter than one timeline frame')
    return Fraction(start_frame,1)/rate, Fraction(duration_frames,1)/timeline_fps, duration_frames


def media_info(plan):
    return {path: probe(path) for path in dict.fromkeys(s['file'] for s in plan['segments'])}


def time_string(value):
    value = Fraction(value)
    return f'{value.numerator}/{value.denominator}s' if value.denominator != 1 else f'{value.numerator}s'


def write_fcpxml(plan, dest, infos=None):
    infos = infos or media_info(plan)
    rate = rational_rate(plan['settings']['fps'])
    root = ET.Element('fcpxml', version='1.10')
    resources = ET.SubElement(root, 'resources')
    ET.SubElement(resources, 'format', id='timeline-format', name='Apex Timeline',
                  frameDuration=time_string(1/rate), width=str(plan['settings']['width']),
                  height=str(plan['settings']['height']), colorSpace='1-1-1 (Rec. 709)')
    ids = {}
    for i, (path, info) in enumerate(infos.items(),1):
        file_id, format_id = f'asset-{i}', f'format-{i}'
        ids[path] = (file_id, format_id)
        source_rate = rational_rate(info['fps'])
        ET.SubElement(resources, 'format', id=format_id, name='Apex Source',
                      frameDuration=time_string(1/source_rate), width=str(info['width']),
                      height=str(info['height']))
        attrs = {'id': file_id, 'name': Path(path).name, 'start': '0s',
                 'duration': time_string(Fraction(round(info['duration']*float(source_rate)),1)/source_rate),
                 'hasVideo': '1', 'format': format_id}
        if info['has_audio']:
            attrs.update(hasAudio='1', audioSources='1', audioChannels=str(info['audio_channels']), audioRate='48000')
        asset = ET.SubElement(resources, 'asset', attrs)
        ET.SubElement(asset, 'media-rep', kind='original-media', src=Path(path).resolve().as_uri())
    music_seconds = None
    if plan.get('music'):
        music_seconds = audio_duration(plan['music'])
        asset = ET.SubElement(resources, 'asset', id='music-asset', name=Path(plan['music']).name,
                              start='0s', duration=time_string(Fraction(str(music_seconds))),
                              hasAudio='1', audioSources='1', audioChannels='2', audioRate='48000')
        ET.SubElement(asset, 'media-rep', kind='original-media', src=Path(plan['music']).resolve().as_uri())
    library = ET.SubElement(root, 'library')
    event = ET.SubElement(library, 'event', name='Apex Highlights')
    project = ET.SubElement(event, 'project', name=plan['name'])
    sequence = ET.SubElement(project, 'sequence', format='timeline-format', tcStart='0s', tcFormat='NDF',
                             audioLayout='stereo', audioRate='48k')
    spine = ET.SubElement(sequence, 'spine')
    offset = Fraction(0)
    first_clip = None
    for i, segment in enumerate(plan['segments'],1):
        info = infos[segment['file']]
        start, duration, _ = timing(segment, info, rate)
        file_id, format_id = ids[segment['file']]
        clip = ET.SubElement(spine, 'asset-clip', ref=file_id, name=segment['label'],
                             offset=time_string(offset), start=time_string(start),
                             duration=time_string(duration), format=format_id)
        if first_clip is None:
            first_clip = clip
        if segment.get('note'):
            ET.SubElement(clip, 'note').text = segment['note']
        if segment.get('zoom',1) != 1:
            zoom = segment['zoom']
            ET.SubElement(clip, 'adjust-transform', scale=f'{zoom} {zoom}')
        if info['has_audio'] and plan.get('gameplay_gain_db',0):
            ET.SubElement(clip, 'adjust-volume', amount=f'{plan["gameplay_gain_db"]}dB')
        ET.SubElement(clip, 'marker', start=time_string(start), duration=time_string(1/rate), value=segment['label'])
        offset += duration
    if music_seconds is not None:
        # Connected music is anchored to the first clip's source time, not zero.
        music = ET.Element('asset-clip', ref='music-asset', lane='-1', offset=first_clip.get('start'),
                           start='0s', duration=time_string(min(offset,Fraction(str(music_seconds)))),
                           name=Path(plan['music']).name, audioRole='music')
        ET.SubElement(music, 'adjust-volume', amount=f'{plan.get("music_gain_db",-18)}dB')
        # Anchored items precede markers in FCPXML's DTD.
        marker_position = list(first_clip).index(first_clip.find('marker'))
        first_clip.insert(marker_position,music)
    sequence.set('duration',time_string(offset))
    ET.indent(root)
    dest = Path(dest)
    temporary=dest.with_suffix(dest.suffix+'.tmp')
    temporary.write_bytes(b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n' + ET.tostring(root,encoding='utf-8'))
    temporary.replace(dest)
    return float(offset)


def render(plan, dest, progress=lambda text: None, infos=None):
    dest = Path(dest).resolve()
    if dest.exists():
        raise ValueError(f'Export already exists: {dest.name}')
    dest.parent.mkdir(parents=True,exist_ok=True)
    infos = infos or media_info(plan)
    rate = rational_rate(plan['settings']['fps'])
    w,h = plan['settings']['width'],plan['settings']['height']
    if w%2 or h%2:
        raise ValueError('MP4 dimensions must be even numbers')
    total = Fraction(0)
    # All intermediate files live in an isolated temporary directory.
    with tempfile.TemporaryDirectory(prefix='apex-render-') as tmp:
        tmp = Path(tmp)
        parts = []
        for i, segment in enumerate(plan['segments'],1):
            info = infos[segment['file']]
            start, duration, frames = timing(segment,info,rate)
            total += duration
            part = tmp / f'part-{i:04}.mov'
            parts.append((part,duration))
            progress(f'Encoding highlight {i} of {len(plan["segments"])}')
            args = ['-loglevel','error','-ss',str(float(start)),'-i',segment['file']]
            if not info['has_audio']:
                args += ['-f','lavfi','-i','anullsrc=r=48000:cl=stereo']
            filters = f'scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1'
            zoom = segment.get('zoom',1)
            if zoom != 1:
                filters += f',crop=trunc(iw/{zoom}/2)*2:trunc(ih/{zoom}/2)*2,scale={w}:{h}'
            filters += f',fps={rate.numerator}/{rate.denominator}'
            args += ['-map','0:v:0','-map','0:a:0' if info['has_audio'] else '1:a:0',
                     '-vf',filters,'-af',f'volume={plan.get("gameplay_gain_db",0)}dB,apad',
                     '-t',str(float(duration)),'-frames:v',str(frames),'-c:v','libx264',
                     '-preset','fast','-crf','18','-pix_fmt','yuv420p','-c:a','pcm_s16le',
                     '-ar','48000','-ac','2','-video_track_timescale','60000',
                     '-movflags','+faststart','-n',str(part)]
            run(args)
        concat = tmp / 'parts.txt'
        concat.write_text(''.join(f"file '{p.name}'\nduration {float(duration):.12f}\n" for p,duration in parts),encoding='utf-8')
        joined = tmp / 'joined.mov'
        progress('Joining highlights')
        run(['-loglevel','error','-f','concat','-safe','0','-i',str(concat),'-c','copy','-n',str(joined)])
        if plan.get('music'):
            progress('Mixing music and gameplay audio')
            run(['-loglevel','error','-i',str(joined),'-i',plan['music'],
                 '-filter_complex',f'[1:a]volume={plan.get("music_gain_db",-18)}dB,apad[m];[0:a][m]amix=inputs=2:duration=first:normalize=0[a]',
                 '-map','0:v:0','-map','[a]','-c:v','copy','-c:a','aac','-b:a','256k',
                 '-t',str(float(total)),'-movflags','+faststart','-n',str(dest)])
        else:
            run(['-loglevel','error','-i',str(joined),'-c:v','copy','-c:a','aac','-b:a','256k',
                 '-af','apad','-t',str(float(total)),'-movflags','+faststart','-n',str(dest)])
    progress('Export finished')
    return dest
