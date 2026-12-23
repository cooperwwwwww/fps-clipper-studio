"""Local Apex highlight preparation for DaVinci Resolve. Standard library only."""
import argparse
import json
import math
import os
from pathlib import Path
import sys

from runtime_paths import APP_ROOT
ROOT = APP_ROOT
VIDEO_EXTENSIONS = {'.mp4', '.mov', '.mkv', '.avi', '.mxf', '.webm'}


def lua(value):
    if value is None:
        return 'nil'
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            raise ValueError('Numbers must be finite')
        return str(value)
    if isinstance(value, str):
        # Lua quoted UTF-8 strings; decimal escapes protect control characters.
        return '"' + ''.join('\\\\' if c == '\\' else '\\"' if c == '"'
                             else '\\%03d' % ord(c) if ord(c) < 32 else c
                             for c in value) + '"'
    if isinstance(value, list):
        return '{' + ','.join(lua(x) for x in value) + '}'
    if isinstance(value, dict):
        return '{' + ','.join('[' + lua(k) + ']=' + lua(v) for k, v in value.items()) + '}'
    raise ValueError(f'Unsupported value: {type(value).__name__}')


def validate(plan, base):
    if not isinstance(plan, dict) or plan.get('version') != 1:
        raise ValueError('Expected an edit plan with version 1')
    settings = plan.get('settings', {})
    fps = settings.get('fps', 60)
    if isinstance(fps, bool) or fps not in (23.976, 24, 25, 29.97, 30, 48, 50, 59.94, 60):
        raise ValueError('Unsupported timeline frame rate')
    for key, default in [('width', 1920), ('height', 1080)]:
        value = settings.get(key, default)
        if isinstance(value, bool) or not isinstance(value, int) or not 256 <= value <= 7680:
            raise ValueError(f'{key} must be an integer between 256 and 7680')
        settings[key] = value
    settings['fps'] = fps
    plan['settings'] = settings
    if not isinstance(plan.get('name'), str) or not plan['name'].strip():
        raise ValueError('A project name is required')
    segments = plan.get('segments')
    if not isinstance(segments, list) or not segments:
        raise ValueError('Add at least one segment before building')
    for i, segment in enumerate(segments, 1):
        if not isinstance(segment, dict) or not isinstance(segment.get('file'), str):
            raise ValueError(f'Segment {i}: a file path is required')
        path = Path(segment['file']).expanduser()
        path = (base / path).resolve() if not path.is_absolute() else path.resolve()
        if not path.is_file() or path.suffix.lower() not in VIDEO_EXTENSIONS:
            raise ValueError(f'Segment {i}: missing or unsupported video: {path}')
        segment['file'] = str(path)
        start = segment.get('in', 0)
        end = segment.get('out')
        for key, value in [('in', start), ('out', end)]:
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))
                                      or not math.isfinite(value) or value < 0):
                raise ValueError(f'Segment {i}: {key} must be non-negative seconds')
        if end is not None and end <= start:
            raise ValueError(f'Segment {i}: out must be after in')
        zoom = segment.get('zoom', 1)
        if isinstance(zoom, bool) or not isinstance(zoom, (int, float)) or not 1 <= zoom <= 2:
            raise ValueError(f'Segment {i}: zoom must be between 1 and 2')
        segment.update({'in': start, 'zoom': zoom, 'label': str(segment.get('label', path.stem)),
                        'note': str(segment.get('note', ''))})
    export_dir = Path(plan.get('export_dir', str(ROOT / 'exports'))).expanduser()
    plan['export_dir'] = str((base / export_dir).resolve() if not export_dir.is_absolute() else export_dir.resolve())
    plan['queue_render'] = bool(plan.get('queue_render', False))
    return plan


def prepare(folder, output, recursive=False):
    folder = Path(folder).resolve()
    if not folder.is_dir():
        raise ValueError(f'Folder does not exist: {folder}')
    candidates = folder.rglob('*') if recursive else folder.iterdir()
    files = sorted(p for p in candidates if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS)
    if not files:
        raise ValueError('No supported videos in this folder')
    if output.exists():
        raise ValueError(f'Refusing to replace an existing edit plan: {output}')
    plan = {'version': 1, 'name': 'Apex Highlights', 'settings': {'fps': 60, 'width': 1920, 'height': 1080},
            'queue_render': False, 'export_dir': str(ROOT / 'exports'),
            'segments': [{'file': str(p), 'in': 0, 'out': None, 'label': p.stem,
                          'note': 'Full recording for review; choose highlight in/out points.', 'zoom': 1}
                         for p in files]}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(plan, indent=2), encoding='utf-8')
    return len(files)


def build(plan_path, output):
    plan = validate(json.loads(plan_path.read_text(encoding='utf-8-sig')), plan_path.parent)
    Path(plan['export_dir']).mkdir(parents=True, exist_ok=True)
    source = '-- Generated locally by Apex Highlight Helper. No playback or automatic rendering.\n'
    source += 'local plan = ' + lua(plan) + '\n'
    source += (ROOT / 'resolve_engine.lua').read_text(encoding='utf-8')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(source, encoding='utf-8')
    return plan


def install(script_path):
    script_path = script_path.resolve()
    if not script_path.is_file():
        raise ValueError(f'Build the script first: {script_path}')
    dest = Path(os.environ['APPDATA']) / 'Blackmagic Design/DaVinci Resolve/Support/Fusion/Scripts/Utility/Apex Highlights.lua'
    content = '-- Local Apex highlight helper\nlocal ok, err = pcall(dofile, ' + lua(str(script_path)) + ')\nif not ok then print("Apex helper error: " .. tostring(err)) end\n'
    if dest.exists() and not dest.read_text(encoding='utf-8').startswith('-- Local Apex highlight helper\n'):
        raise ValueError('An unrelated script already uses the Apex Highlights menu name')
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(content, encoding='utf-8')
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    scan = commands.add_parser('prepare', help='Create a review plan; no automatic kill detection')
    scan.add_argument('folder', type=Path)
    scan.add_argument('--output', type=Path, default=ROOT / 'edit-plan.json')
    scan.add_argument('--recursive', action='store_true')
    generate = commands.add_parser('build', help='Validate a cut list and generate a Resolve script')
    generate.add_argument('plan', type=Path)
    generate.add_argument('--output', type=Path, default=ROOT / 'Apex Build.lua')
    register = commands.add_parser('install', help='Register the local Resolve menu entry')
    register.add_argument('--script', type=Path, default=ROOT / 'Apex Build.lua')
    args = parser.parse_args()
    try:
        if args.command == 'prepare':
            print(f'Prepared {prepare(args.folder, args.output, args.recursive)} recording(s): {args.output}')
        elif args.command == 'build':
            plan = build(args.plan.resolve(), args.output)
            print(f'Validated {len(plan["segments"])} segment(s); generated {args.output}')
        else:
            print(f'Installed: {install(args.script)}')
    except (ValueError, OSError, KeyError, json.JSONDecodeError) as error:
        print(f'Error: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
