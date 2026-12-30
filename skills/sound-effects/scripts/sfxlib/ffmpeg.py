"""Finding FFmpeg, which this skill needs only to encode FLAC, Ogg Vorbis and MP3 exports and to decode recordings that
are not WAV. Synthesis, WAV masters, measurement, FSD50K's recordings (WAV) and the audition page need nothing.

The order, first found wins: a path the agent passes (--ffmpeg), the SFX_SKILL_FFMPEG environment variable, the FFmpeg
an installed music-production skill's configuration names (--config), `ffmpeg` in the folders the PATH names, then in those
package managers put programs in: an app started from the desktop, or before FFmpeg was installed, goes without them on its PATH.

_on_path is adapted from music-production 0.11.0, scripts/bootstrap.py:

    MIT License, Copyright (c) 2026 music-skill contributors; the full notice is in
    LICENSES/music-production-MIT.txt beside this skill."""
import glob
import os
from pathlib import Path

ENV = 'SFX_SKILL_FFMPEG'


class FFmpegError(Exception):
    """A named FFmpeg is missing."""


def find(explicit=None, config=None):
    """The FFmpeg to use (a Path), or None when there is none. `config` is music-production's configuration (a dict).
    A path passed or set in the environment that does not exist is an error, not a fall-through."""
    for given, where in ((explicit, '--ffmpeg'), (os.environ.get(ENV), ENV)):
        if given:
            p = Path(given)
            if not p.is_file():
                raise FFmpegError(f'{where} names {p}, which is not a file')
            return p.resolve()                # a bare relative name would be looked up on the PATH
    if config:
        from . import mpbridge
        try:
            return Path(mpbridge.ffmpeg_path(config))
        except mpbridge.MusicSkillError:
            pass
    return _on_path('ffmpeg')


def _managers():
    """The folders package managers put programs in: WinGet (each package's own, where it may make no links), Scoop and Chocolatey; Homebrew, MacPorts and the
    system's own."""
    if os.name != 'nt':
        return ['/opt/homebrew/bin', '/usr/local/bin', '/opt/local/bin', '/usr/bin']
    places = (('LOCALAPPDATA', r'Microsoft\WinGet\Links'), ('LOCALAPPDATA', r'Microsoft\WinGet\Packages\*FFmpeg*\*\bin'), ('USERPROFILE', r'scoop\shims'),
              ('ProgramData', r'chocolatey\bin'))
    return [found for name, place in places if os.environ.get(name) for found in sorted(glob.glob(os.path.join(glob.escape(os.environ[name]), place)))]


def _on_path(name):
    """The program `name` in the folders the PATH names, in their order, then in the package managers', as an absolute path, or None. (shutil.which looks in the
    working folder first on Windows, where a file put there would run in the program's place.) An empty entry names no folder."""
    endings = [e for e in (os.environ.get('PATHEXT') or '.COM;.EXE;.BAT;.CMD').split(';') if e] if os.name == 'nt' else ['']
    for entry in [*os.environ.get('PATH', '').split(os.pathsep), *_managers()]:
        folder = entry.strip('"') if os.name == 'nt' else entry                  # cmd takes a quoted entry; the quotes are not its name
        for ending in endings if folder else ():
            candidate = os.path.abspath(os.path.join(folder, name + ending))
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return Path(candidate)
    return None
