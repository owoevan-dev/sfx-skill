"""The doctor command and the lines it prints."""
import os
import platform
from pathlib import Path
import numpy

from .. import catalogue, mpbridge, samples, surge, surgefx
from .common import _ffmpeg


def _there(folder, files):
    """The library's recordings whose file is there, by one look into each of its folders."""
    names = {}
    for at in {Path(f['path']).parent for f in files}:
        try:
            names[at] = set(os.listdir(folder / at))
        except OSError:
            names[at] = set()
    return [f for f in files if Path(f['path']).name in names[Path(f['path']).parent] or (folder / f['path']).is_file()]     # a disk may spell a name its own way


def _library_line(named=None):
    folder = Path(named) if named else samples.default_library()
    held = (folder / samples.INDEX).is_file()
    try:
        index = samples.offered(samples.load_index(folder)) if held else samples.new_index()
    except samples.SampleError as error:
        return f'sample library: {error}'
    files = _there(folder, index['files'])
    gone = len(index['files']) - len(files)
    more = len(catalogue.listed().keys() - {(f['library'], f['file']) for f in files})
    if not held:
        return (f'sample library: none yet at {folder}; ' + (f"{more:,} recordings of this project's release can be searched now and fetched one at a time "
                '(sfx.py samples tells how)' if more else 'sfx.py samples tells how to fill it'))
    packs, clean = len(index['packs']), sum(1 for f in files if not f.get('screen'))
    return (f"sample library: {folder}: {packs} pack{'s' if packs != 1 else ''}, {len(files)} recordings, {clean} pass every screen"
            + (f"; the file{'s' if gone != 1 else ''} of {gone} more {'are' if gone != 1 else 'is'} gone" if gone else '')
            + (f"; {more:,} more of this project's release can be fetched one at a time" if more else ''))


def _ffmpeg_line(ff, missing):
    """What doctor says of this FFmpeg. It is optional, so one that lacks an encoder costs that format and fails nothing."""
    if not missing:
        return f'FFmpeg: OK ({ff})'
    lost = [name for encoder, name in (('libvorbis', 'Ogg'), ('libmp3lame', 'MP3'), ('flac', 'FLAC')) if encoder in missing]
    costs = f", so no {' or '.join(lost)} exports" if lost else ''
    hint = " (on macOS, Homebrew's ffmpeg-full has libvorbis)" if 'libvorbis' in missing else ''
    return f"FFmpeg: {ff}, lacks {', '.join(missing)}{costs}; the rest works{hint}"


def cmd_doctor(args):
    ok = True                           # this script stops before here without Python 3.10 and NumPy
    print(f'Python {platform.python_version()}: OK')
    print(f'NumPy {numpy.__version__}: OK')
    print('synthesis: OK')

    try:
        skill = mpbridge.find_music_skill(args.music_skill or None)
    except mpbridge.MusicSkillError as error:
        print(f'music-production: {error}')
        return 1
    print(f'music-production: {skill}' if skill else
          'music-production: not found (needed only for instrument and Surge layers and Surge XT effects; one installed as a plugin sits in a folder of its '
          'own: name it with --music-skill DIR; it comes only from https://github.com/owoevan-dev/music-skill)')
    try:
        path, where = mpbridge.configuration(args.config)
        config = mpbridge.load_config(path) if path is not None else None
    except mpbridge.MusicSkillError as error:
        print(f'configuration: {error}')
        return 1
    print(f'configuration: {path} (from {where})' if path is not None else
          "configuration: none (instrument and Surge layers and effects need music-production's: name it with --config CONFIG, or set "
          f'{mpbridge.CONFIG_ENV} to its absolute path)')
    print(f'Surge XT: {surge.status(config, skill)}')
    print(f'Surge XT effects: {surgefx.status(config, skill)}')

    print(_library_line(args.library))
    found, ff = _ffmpeg(args, 'FFmpeg')
    if not found:
        return 1
    if ff is None:
        print('FFmpeg: not found (needed only for FLAC, Ogg and MP3 exports and for recordings that are not WAV; pass '
              '--ffmpeg PATH or put ffmpeg on the PATH)')
    else:
        print(_ffmpeg_line(ff, mpbridge.missing_features(mpbridge.ffmpeg_features(ff, env=mpbridge.child_env(args.tmp)))))
    if path is not None:
        if skill:
            proc = mpbridge.run_studio(skill, ['doctor', '--config', path], env=mpbridge.child_env(args.tmp))
            if proc.returncode == 0:
                print('music-production doctor: OK')
            else:
                print('music-production doctor: FAILED')
                print((proc.stdout + proc.stderr).strip()[-600:])
                ok = False
    return 0 if ok else 1
