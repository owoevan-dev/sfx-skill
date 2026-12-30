"""Shared test helpers: repository paths, the local settings file and scratch folders that are never deleted.

Tests write only into work/tests/<run>/..., a new folder per test run; nothing here removes files (the project's
rule: files are deleted only through a clean command, so scratch output is left for the user to clear). None reaches past
this computer: what one asks for elsewhere, by its own mistake or the program's, goes to a proxy that is not there. Nor does
what the sample library of this computer holds change what they find."""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / 'skills' / 'sound-effects' / 'scripts'
EXAMPLES = REPO / 'skills' / 'sound-effects' / 'examples'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
if str(REPO / 'tools') not in sys.path:
    sys.path.insert(0, str(REPO / 'tools'))

for _name in ('http_proxy', 'https_proxy'):
    os.environ[_name] = os.environ[_name.upper()] = 'http://127.0.0.1:9'
os.environ['no_proxy'] = os.environ['NO_PROXY'] = 'localhost,127.0.0.1,::1'

_RUN = time.strftime('%Y%m%d-%H%M%S') + f'-{os.getpid()}'
QUICK = os.environ.get('SFX_QUICK') == '1'                # check_all.py --quick: no FFmpeg, no Godot
# the tools a run must have (a comma-separated list, as CI sets it): one that is missing fails test_ci_tools, so that
# the tests needing it cannot pass by being skipped
REQUIRED = {name for name in os.environ.get('SFX_TEST_REQUIRE', '').split(',') if name}


def local():
    """tools/local.json (not committed): music_skill, music_config, tmp, work. Empty dict when missing."""
    path = REPO / 'tools' / 'local.json'
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding='utf-8'))


os.environ['SFX_SKILL_LIBRARY'] = str(Path(local().get('work') or REPO / 'work') / 'tests' / _RUN / 'no_library')          # nor is the one in the home folder asked


def ffmpeg_or_none():
    """The FFmpeg the tests use, found as the skill finds one (the environment, the music-production configuration of
    tools/local.json, the PATH), or None."""
    if QUICK:
        return None
    from sfxlib import ffmpeg, mpbridge
    config = None
    path = local().get('music_config')
    if path and Path(path).is_file():
        try:
            config = mpbridge.load_config(path)
        except mpbridge.MusicSkillError:
            config = None
    try:
        return ffmpeg.find(None, config)
    except ffmpeg.FFmpegError:
        return None


def ogg_coder():
    """What makes that FFmpeg write Ogg Vorbis: libvorbis, or its own encoder (in two channels) where it was built without, as Homebrew's `ffmpeg` is."""
    return ['-c:a', 'libvorbis'] if writes_ogg() else ['-c:a', 'vorbis', '-strict', 'experimental', '-ac', '2']


def writes_ogg():
    """Whether that FFmpeg has the encoder this skill writes Ogg with."""
    from sfxlib import mpbridge
    return 'libvorbis' in mpbridge.ffmpeg_features(ffmpeg_or_none())['encoders']


def godot_or_none():
    """A Godot 4 console build: the one SFX_TEST_GODOT names, or one in work/godot/bin; None without."""
    if QUICK:
        return None
    named = os.environ.get('SFX_TEST_GODOT')
    if named:
        return Path(named) if Path(named).is_file() else None
    found = sorted((REPO / 'work' / 'godot' / 'bin').glob('Godot_v4*_console.exe'))
    return found[-1] if found else None


def not_imported(folder):
    """The sounds of a Godot project that Godot has not taken in: beside each that it has lies a file that names what was made of it."""
    left = []
    for p in sorted(p for p in Path(folder).rglob('*') if p.suffix in ('.wav', '.ogg', '.mp3')):
        beside = p.with_name(f'{p.name}.import')
        made = re.search(r'^path="res://(.+)"', beside.read_text(encoding='utf-8'), re.M) if beside.is_file() else None
        if not made or not Path(folder, made[1]).is_file():
            left.append(p.name)
    return left


def godot_import(godot, folder):
    """Imports a Godot project's files before a script runs in it: `--import` where the Godot's help lists it, else (an older Godot, such as
    4.0, has none, and given it runs the project) the editor's first scan. A busy machine's Godot may quit with a sound left out: it is run
    until every one is in."""
    shown = subprocess.run([str(godot), '--help'], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60, env=child_env())
    way = ['--import'] if '--import' in shown.stdout + shown.stderr else ['--editor', '--quit']
    for _ in range(4):
        subprocess.run([str(godot), '--headless', '--path', str(folder), *way], capture_output=True, timeout=300, env=child_env())
        if not not_imported(folder):
            return
    raise AssertionError(f'Godot was run four times and has not imported {", ".join(not_imported(folder))}')


def scratch(name):
    """A new folder for one test under work/tests/<run>/<name> (made, never cleared)."""
    base = Path(local().get('work') or REPO / 'work') / 'tests' / _RUN / name
    base.mkdir(parents=True, exist_ok=False)
    return base


def child_env():
    """Environment for child processes: TMP and TEMP from local.json, UTF-8 output, no bytecode files, no MUSIC_SKILL_CONFIG."""
    env = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONDONTWRITEBYTECODE='1')
    env.pop('MUSIC_SKILL_CONFIG', None)              # a test that wants one sets it: the runner's own changes nothing
    tmp = local().get('tmp')
    if tmp:
        env['TMP'] = env['TEMP'] = tmp
    return env
