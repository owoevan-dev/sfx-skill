"""The folder of a game that sounds go into: what the sounds that are there say of its level and format, and new files written beside them.

New sounds follow the folder. Its one-shots are read apart from its loops, each kind for its usual loudness (the median; one-shots over their loudest
200 ms, loops as they play on), rate, channels, bits and format. A loop is a file marked as one, by this skill's record or in the WAV itself, or one that
neither starts nor ends near silence; music is left out by its name and length. A sound this skill put there counts without the trim it was given, so a
soft one does not lower the next. With nothing to follow, one-shots come at LEVEL and loops BED_UNDER_DB under them (this skill's choices).

Files are written whole or not at all. All of them are written beside their places first, under names an engine passes over, and read back; then each is
moved to its place, none over a file that is there; a fault on the way takes back what was moved. A file that is there with the same bytes is done already,
so a command that was stopped can be given again. Only a file this skill made, and nobody changed since, is replaced, and only when asked.

Where every file came from is kept in `<folder>.origin.json` beside the folder (a game that loads whatever lies in its sound folder would trip over it
there), or in `origin.json` inside a folder that is a project itself or that the command is run from, with no project above it: the recipe with its values or
the clip with its cut, the level, and the checksum the file had, by which a changed one is known, and one that somebody has called otherwise since. It holds no
path of this computer."""
import contextlib
import hashlib
import json
import math
import os
import re
import secrets
import stat
import tempfile
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from . import RATE, VERSION, check, clips, export, licences, loudness, measure, render, samples, wav
from .record import is_link

LEVEL = -18.0                      # a coin made alone and one made in a set of fifty stand at the same level
BED_UNDER_DB = 12.0                # loops lie this far under the one-shots where there are none to follow
WRITTEN = ('.wav', '.ogg', '.mp3', '.flac')
MEASURED = 40                      # at most this many files of a folder are measured, spread over it
LONGEST_S = 60.0                   # a longer file is music or speech, and sets no level
LONG_BYTES = 1_500_000             # ... which a compressed file of this size is, without opening it
LOOP_FROM_S = 20.0                 # a file this long goes round
LOOP_ENDS_S, LOOP_ENDS_DB, LOOP_ALIKE_DB = 0.05, 12.0, 6.0     # a shorter one of a second or more, when its ends lie within this of its level and each other
MUSIC = re.compile(r'music|bgm|soundtrack|theme|(?:^|[^a-z])(?:song|ost)(?:[^a-z]|$)', re.I)
OF_SOUNDS = re.compile(r'sound|audio|sfx|snd|effect', re.I)
PROJECTS = ('project.godot', 'ProjectSettings', 'default.project.json', 'package.json', 'index.html', '.git', 'pyproject.toml', 'main.py', 'main.lua',
            'Cargo.toml', 'game.project', 'go.mod')
RECORD, RENDERED = 'origin.json', ('resolved.json', 'manifest.json')
OURS = re.compile(r'"made_by"\s*:\s*"sound-effects ')
MADE_BY = 'sound-effects'
CREDITED = ('licence', 'author', 'page', 'title', 'recording')
NUMBER = (int, float)
KINDS = {**dict.fromkeys(('level', 'rate', 'channels', 'bits', 'seconds', 'gain_db', 'variant', 'slower'), NUMBER),            # what these commands reckon with
         **dict.fromkeys(('made', 'recipe', 'asked', 'clip', 'sha256', 'of'), str), 'values': dict, 'before': list, 'frames': int}
EARLIER = 10                       # how many earlier makings of a replaced file its row keeps
RESERVED = re.compile(r'(?:con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\.|$)', re.I)
LONGEST_NAME = 120
TRIES, WAIT_S = 40 if os.name == 'nt' else 1, 0.05      # how often, and how far apart, a file is asked for that another program holds
PEAK_OVER_DB = 0.2                 # a compressed file may come this near full scale; over it, it is written again a little lower
DITHER = 1e-9                      # the power (-90 dBFS) under which a written file holds its dither and nothing else


class FolderError(ValueError):
    """The folder cannot take the files; the text says why."""


class Taken(FolderError):
    """Names that are in use: nothing was written."""


class Left(FolderError):
    """Something failed, and not all of what was done till then could be taken back: the text names what is not as it was, and where that lies."""


def _same(name):
    """A name as the most forgiving file system reads it."""
    return unicodedata.normalize('NFC', name).casefold()


def wrong_name(name):
    """Why a file cannot be called this on every system a game is made on, or ''."""
    parts = name.split('/')
    if not name or any(not part for part in parts):
        return 'it is empty, or a part of it is'
    for part in parts:
        if part in ('.', '..') or part.startswith('.'):
            return 'a part of it starts with a dot'
        bad = sorted(set(re.findall(r'[<>:"|?*\\\x00-\x1f\x7f-\x9f\u2028\u2029]', part)))
        if bad:
            return f"it holds {' '.join(repr(c) for c in bad)}"
        if part[-1] in '. ':
            return 'a part of it ends with a dot or a space'
        if RESERVED.match(part):
            return f"Windows keeps '{part}' for itself"
        if len(part) > LONGEST_NAME:
            return f'it is longer than {LONGEST_NAME} characters'
    return ''


def _is_project(folder):
    return any((folder / mark).exists() for mark in PROJECTS) or any(folder.glob('*.uproject'))


def _above(folder):
    """The folder and those above it, up to a repository's or a drive's top."""
    folder = Path(os.path.abspath(folder))
    while True:
        yield folder
        if folder.parent == folder or (folder / '.git').exists():
            return
        folder = folder.parent


def engine_of(folder):
    """The engine whose project the folder lies in, or None."""
    for at in _above(folder):
        if (at / 'project.godot').is_file():
            return 'godot'
        if (at / 'ProjectSettings').is_dir() and (at / 'Assets').is_dir():
            return 'unity'
        if any(at.glob('*.uproject')):
            return 'unreal'
        if (at / 'default.project.json').is_file():
            return 'roblox'
        if (at / 'package.json').is_file() or (at / 'index.html').is_file():
            return 'web'
    return None


def folders_in(folder):
    """(it, the names of its files) for a folder and each one inside it, in order. What starts with a dot is passed over, and what the folder links to is not part of it."""
    for top, folders, names in os.walk(folder) if Path(folder).is_dir() else ():
        folders[:] = sorted(f for f in folders if not f.startswith('.') and not is_link(Path(top) / f))
        yield Path(top), sorted(names)


def sounds_in(folder):
    """The sound files of a folder and those inside it, in order."""
    return [top / n for top, names in folders_in(folder) for n in names
            if Path(n).suffix.lower() in samples.AUDIO and not n.startswith('.') and not is_link(top / n)]


def _once_free(do, *given, **named):
    """What do(...) gives, asked again for a while where Windows refuses it: a virus scanner, an engine that imports the file or another command has it open just then."""
    for left in reversed(range(TRIES)):
        try:
            return do(*given, **named)
        except PermissionError:
            if not left:
                raise
            time.sleep(WAIT_S)


def _is_ours(record):
    """Whether one of these commands wrote a record, by how it starts. With nothing in it nobody can say, and whom it credited may be lost."""
    try:
        with _once_free(open, record, 'rb') as f:
            start = f.read(200)
    except OSError:
        return False
    return not start.strip() or b'"made_by"' in start and MADE_BY.encode() in start


def _standing(folder):
    """The record a folder has, or None."""
    beside, inside = folder.parent / f'{folder.name}.{RECORD}', folder / RECORD
    if folder.parent != folder and beside.is_file():
        return beside
    return inside if inside.is_file() and (_is_ours(inside) or _is_project(folder)) else None


def _record_of(folder):
    """Where the record of a folder that has none is to be. What lies beside the folder one works in, with no project round it, is somebody else's."""
    here = Path(os.path.realpath('.'))
    inside = folder.parent == folder or _is_project(folder) or folder in (here, *here.parents) and not any(_is_project(at) for at in _above(folder.parent))
    return folder / RECORD if inside else folder.parent / f'{folder.name}.{RECORD}'


def _ways(path):
    """A path as it lies, the links on the way to it followed, and as it is named: a folder that is reached through a link has its record where it lies."""
    path = Path(os.path.abspath(path))
    return dict.fromkeys((Path(os.path.realpath(path)), path))


def up_to(folder):
    """A folder and all that are over it, as it lies and as it is named."""
    return {at for way in _ways(Path(folder, 'x')) for at in way.parents}


def _nearest(path):
    """(the record of the nearest folder above a file that has one, that folder, which its names count from), or None."""
    return next(((record, at) for at in _above(path.parent) if (record := _standing(at))), None)


def _key(rows, top, path):
    """The name by which a record has a file: door.wav for Door.wav too, where the two are one file. None where it has none."""
    name = path.relative_to(top).as_posix()
    return name if name in rows else next((other for other in rows if _same(other) == _same(name) and _one_file(top / other, path)), None)


def _held(path, read, strict=False):
    """(the record that has a file, the name it has there), or None. `read` and `strict` as for `told`."""
    for p in _ways(path):
        record, top = _nearest(p) or (None, None)
        if record is None:
            continue
        record = Path(os.path.realpath(record))            # the same one by either way is read once
        if record not in read:
            try:
                rows = _rows(record)
            except FolderError as error:                   # said when something is to be written into it, and beside a page
                rows = {}
                read.setdefault('unread', {})[record] = str(error)
            read[record] = rows
        if strict and record in read.get('unread', ()) and (_is_ours(record) or record.name != RECORD):
            raise FolderError(read['unread'][record])
        if (key := _key(read[record], top, p)) is not None:
            return record, key
    return None


def told(path, read, strict=False):
    """What the record says of a file, or None. `read` keeps the records that were read already, {} at first. `strict`: raises FolderError where it is one of these
    commands', by what it says or by its name beside the folder, and cannot be read."""
    found = _held(path, read, strict)
    return found and read[found[0]][found[1]]


def _set_down(folder, read):
    """{a file: {'owed': the recordings in it that are to be credited, 'by': what made it, 'loop': whether it goes round, 'frames': how many it does so in, where that is
    said, 'sha256': the checksum it was written with, or None}} of a folder that `render` or `export` made, {} of another."""
    for record in (folder / name for name in RENDERED):
        try:
            text = record.read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        if not OURS.search(text):
            continue                                       # somebody else's
        try:
            held = json.loads(text)
            if not isinstance(held, dict) or not str(held.get('made_by')).startswith(f'{MADE_BY} '):
                continue                                   # ours lies somewhere in it
            lists = {f"{r['library']}/{r['file']}": r for r in held.get('recordings', ())}
            files = [(f.get('file') or f['path'], s, f, f.get('recordings', ())) for s in held['sounds'] for f in s.get('variants') or s['files']]
            if any(n not in lists for *_, names in files for n in names):
                raise ValueError('a sound in it names a recording that it does not list')
            if not all(isinstance(name, str) for name, *_ in files):
                raise ValueError('a sound in it has something else for a name')
            asks, sums = {n for n, r in lists.items() if licences.conditions(r['licence'])}, {}
            with contextlib.suppress(OSError, ValueError, KeyError, TypeError, RecursionError):
                sums = {f['path']: f['sha256'] for f in json.loads((folder / 'files.json').read_text(encoding='utf-8'))}
            return {name: {'owed': [lists[n] for n in names if n in asks], 'by': f"designed with {held['made_by']}", 'loop': bool(s.get('loop')) or s.get('use') == 'loop',
                           'frames': f['loop']['end'] if isinstance(f.get('loop'), dict) and isinstance(f['loop'].get('end'), int) else None, 'sha256': sums.get(name)} for name, s, f, names in files}
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as error:
            read.setdefault('unread', {})[record] = f'{record} cannot be read ({error}): mend it, or move it away, and run this again'
    return {}


def rendered(path, read, strict=False):
    """What `render` or `export` wrote down of a file that lies where it put it, however one comes there: `_set_down`, or {}. `read` and `strict` as for `told`."""
    for p in _ways(path):
        for at in p.parents[:3]:
            if at not in read:
                read[at] = _set_down(at, read)
            if strict and (why := next((read['unread'][at / name] for name in RENDERED if at / name in read.get('unread', ())), None)):
                raise FolderError(why)
            name = p.relative_to(at).as_posix()
            if name not in read[at]:                       # called otherwise since: where a disk tells capitals apart, a name that is another file's says nothing of this one
                name = next((n for n in read[at] if _same(n) == _same(name) and (_one_file(at / n, p) or not (at / n).exists())), None)
            if name is not None:
                return read[at][name]
    return {}


def _rows_in(at, read):
    """The rows of every record in a folder, whichever folder it is of, each with those it had before. One that cannot be read says nothing here."""
    if (at, 'rows') not in read:
        rows = []
        with contextlib.suppress(OSError):
            for name in sorted(os.listdir(at)):
                if (name == RECORD or name.endswith(f'.{RECORD}')) and (at / name).is_file():
                    with contextlib.suppress(FolderError, OSError):
                        for row in _rows(at / name).values():
                            rows += [row, *(old for old in row.get('before', ()) if isinstance(old, dict) and not _odd(old))]
        read[at, 'rows'] = rows                            # whole, for a page reads several files at a time
    return read[at, 'rows']


def _sounds_over(folder, read):
    """{a sound's checksum: (its row in a record, {}) or (None, what a list says of it)} for all that the records beside a folder and over it tell of, and the list of a render or
    export it lies in. Of two that are the same sound the one that credits somebody holds."""
    if (folder, 'sounds') not in read:
        ways = [p.parent for p in _ways(folder / 'any')]
        found = [((row, {}), row.get('sha256'), any(_asking(row))) for at in dict.fromkeys(at for way in ways for at in _above(way)) for row in _rows_in(at, read)]
        for at in dict.fromkeys(at for way in ways for at in (way, *way.parents[:2])):
            if at not in read:
                read[at] = _set_down(at, read)
            found += [((None, held), held['sha256'], bool(held['owed'])) for held in read[at].values()]
        sounds = {}
        for said, digest, owes in found:
            if isinstance(digest, str) and (owes or digest not in sounds):
                sounds[digest] = said
        read[folder, 'sounds'] = sounds
    return read[folder, 'sounds']


def known(path, data, read, strict=False, named=True):
    """(what a record says of a file, what the list of a render or export says of it, whether it is still the sound they tell of), as `told` and `rendered` have it; None and {} where there is
    nothing. A sound is what it is, to the bit, whatever it is called by now: somebody may have moved it, copied it, or laid it in the place of another. Only one that they do not know so
    is what its name says: it was changed since. `data()` gives its bytes; without `named` its name is not looked for. `read` and `strict` as for `told`."""
    row = told(path, read, strict) if named else None
    held = rendered(path, read, strict) if named and not row else {}
    if held and held['sha256'] is None or (row or held) and as_it_was(data(), (row or held).get('sha256')):         # a list without sums says of none that it was changed
        return row, held, True
    if sounds := _sounds_over(Path(path).parent, read):
        blob = data()
        if found := sounds.get(hashlib.sha256(blob).hexdigest()) or blob[:4] == b'RIFF' and sounds.get(hashlib.sha256(wav.bare(blob)).hexdigest()):
            return *found, True
    return row, held, not (row or held)


def _credit(row):
    return {k: str(row[k]) for k in CREDITED if row.get(k)}                     # as text: somebody may have edited it


def _asking(row):
    """The recordings in a row of the record whose licence asks for something: its clip, those it was joined of, those of its origin, and `also` those that the same
    file was said to be of before."""
    if row.get('licence') and licences.conditions(str(row['licence'])):
        yield row
    for held in (row.get('parts'), [row.get('origin')], row.get('also')):
        for other in held if isinstance(held, list) else ():
            if isinstance(other, dict):
                yield from _asking(other)


def owed(row):
    """What is to be said of each recording in a row of the record that asks for something."""
    for asks in _asking(row):
        yield dict(_credit(asks), file=Path(str(asks.get('clip') or '')).stem)


def is_record(name, read):
    """Whether a file is a record of these commands, or a list of `render` or `export`: by its name, and by what it says where others use that name too. `read` gives its
    bytes; what cannot be read is somebody else's."""
    try:
        return name.endswith(f'.{RECORD}') or name in (RECORD, *RENDERED) and OURS.search(read().decode('utf-8', 'replace')) is not None
    except OSError:
        return False


def recorded(folder):
    """Whether one of these lies beside a folder or above it, where `told` and `rendered` look for one that has its files."""
    return any(any(_standing(at) for at in _above(p)) or any(at.is_file() and is_record(at.name, at.read_bytes) for top in (p, *p.parents[:2]) for at in (top / name for name in RENDERED))
               for p in _ways(folder))


def terms(path, data, read, named=True):
    """What the record that has a sound says of whose it is, or the list of the render or export it lies in; None where neither has it (`known`). {'owed': the recordings in it that are
    to be credited or ask for more, 'free': its own recording where that one asks for nothing, 'made': whether it was made with this skill of nothing else, 'unsaid': clips in it of
    which nobody has said whose they are, 'from': what the person had written down, 'changed': whether somebody has changed it since}. `data()` gives its bytes: of a changed one only what
    is owed holds, and their words. `read` as for `told`, `named` as for `known`; FolderError where a record or list is there and cannot be read."""
    row, held, same = known(path, data, read, strict=True, named=named)
    if row is None:
        return {'owed': held['owed'], 'free': None, 'made': same and not held['owed'], 'unsaid': [], 'from': '', 'changed': not same} if held else None
    asks = list(owed(row))
    free = _credit(row) if same and not asks and row.get('licence') else None
    return {'owed': asks, 'free': free, 'made': same and not asks and not free and _made_here(row), 'unsaid': unsaid(row) if asks else [], 'from': licences.one_line(row.get('from') or ''),
            'changed': not same}


def _made_here(row):
    """Whether what a row of the record tells of is this skill's own work, out of recordings that ask for nothing at the most."""
    if row.get('made') == 'recipe' or row.get('by'):
        return True
    within = [other for other in (row['parts'] if isinstance(row.get('parts'), list) else [row.get('origin')]) if isinstance(other, dict)]
    return bool(within) and all(_made_here(other) or other.get('licence') and not licences.conditions(str(other['licence'])) for other in within)


def whose(row):
    """The same recordings as a row of another file has them, in its `also`."""
    return [{k: asks[k] for k in ('clip', *CREDITED) if k in asks} for asks in _asking(row)]


def unsaid(row):
    """The clips in a row of the record of which it does not say whose they are: nobody has said so, no licence of theirs is known, and it was not made with this skill."""
    if any(row.get(k) for k in ('by', 'from', *CREDITED)):
        return []
    within = row.get('also') or (row['parts'] if isinstance(row.get('parts'), list) else [row.get('origin')])
    within = [unsaid(other) for other in within if isinstance(other, dict)] if isinstance(within, list) else []
    return [clip for some in within for clip in some] if within else [licences.one_line(row.get('clip', 'a clip'))]


def _said_again(old, new, anew):
    """What the record says of a file that stays the same to the bit: what is said of it now, but nobody who is to be credited is forgotten."""
    if not old:
        return new
    if old.get('made') != new.get('made') and not anew or any(_asking(old)) and not any(_asking(new)):
        row, other = dict(old, **({'from': new['from']} if 'from' in new else {})), new
    else:
        row, other = {**{k: old[k] for k in ('from', 'before') if k in old}, **new}, old
    named, also = [_credit(r) for r in _asking(row)], []
    for asks in _asking(other):
        if _credit(asks) not in named:
            named.append(_credit(asks))
            also.append({k: asks[k] for k in ('clip', *CREDITED) if k in asks})
    return dict(row, also=[*(row['also'] if isinstance(row.get('also'), list) else ()), *also]) if also else row


def through_a_link(folder, path):
    """The link between a folder and a path in it, itself among them, or None: what a folder links to is not part of it."""
    folder, path = Path(os.path.abspath(folder)), Path(os.path.abspath(path))
    return next((at for at in (path, *path.parents) if folder in at.parents and is_link(at)), None)


def _one_file(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def as_it_was(data, sha256):
    """Whether the sound in a file's bytes is the one a record tells of: they are the same, or, of a WAV, but for what somebody wrote beside its sound, such as a title."""
    return sha256 is not None and (hashlib.sha256(data).hexdigest() == sha256 or data[:4] == b'RIFF' and hashlib.sha256(wav.bare(data)).hexdigest() == sha256)


def heard(path, ffmpeg):
    """A sound file as it is: {'x': frames at 48 kHz, 'rate', 'bits', 'seconds', 'loops': those its WAV names, 'round': whether one of them or its ends
    say that it goes round, 'loop': whether it counts as a loop, which a long one does too}. None for a longer one than LONGEST_S: that is music, or speech."""
    head = None
    if path.suffix.lower() == '.wav':
        with contextlib.suppress(ValueError):              # one that only FFmpeg reads
            head = wav.info(path)
            if head['frames'] > LONGEST_S * head['rate']:
                return None
    elif path.stat().st_size > LONG_BYTES:
        return None
    x, rate = samples.decode(path, ffmpeg)
    seconds = len(x) / rate
    if seconds > LONGEST_S:
        return None
    if not len(x):
        raise ValueError(f'{path.name}: holds no sound')
    loops = head['loops'] if head else []
    x = clips.rated(x, rate, RATE)
    goes = any(b - a > seconds * rate / 2 for a, b in loops) or seconds >= 1 and _goes_round(x)
    return {'x': x, 'rate': rate, 'bits': 24 if head and head['bits'] > 16 else 16, 'seconds': seconds, 'loops': loops, 'round': goes,
            'loop': goes or seconds >= LOOP_FROM_S}


def _odd(row):
    """The first thing in a row of the record that is not as these commands write it, or None: somebody has edited it, and nothing is to be reckoned with that."""
    def right(value, kind):
        return isinstance(value, kind) and not isinstance(value, bool) and (kind is not NUMBER or math.isfinite(value))
    needed = ('recipe', 'asked', 'values', 'seconds', 'gain_db') if row.get('made') == 'recipe' else ()
    odd = [k for k, kind in KINDS.items() if (k in row or k in needed) and not right(row.get(k), kind)]
    return next(iter(odd or [k for k, value in row.get('values', {}).items() if not right(value, NUMBER)]), None) or ('licence' if _nameless(row) else None)


def _nameless(row):
    """Whether something in a row says who recorded it and not under what licence, which these commands never leave out."""
    within = [other for held in (row.get('parts'), [row.get('origin')], row.get('also')) if isinstance(held, list) for other in held if isinstance(other, dict)]
    return any(k in row for k in CREDITED) and not (isinstance(row.get('licence'), str) and row['licence']) or any(_nameless(other) for other in within)


def readable(folder):
    """Raises FolderError when the record that the files of a folder belong to cannot be read."""
    for p in _ways(Path(folder) / 'any'):
        if found := _nearest(p):
            _rows(found[0])


def _rows(record):
    """The rows of a record, {} when there is none."""
    try:
        data = json.loads(_once_free(record.read_text, encoding='utf-8'))
        if not str(data['made_by']).startswith(MADE_BY) or not all(isinstance(row, dict) for row in data['sounds'].values()):
            raise ValueError('it is not one this skill wrote')
        if odd := next((f"{licences.one_line(name)}: its '{what}'" for name, row in data['sounds'].items() if (what := _odd(row))), None):
            raise ValueError(f'{odd} is not as it was written')
        if not data['sounds']:
            raise ValueError('it lists no sound, and it was written with some')
    except FileNotFoundError:
        return {}
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as error:
        raise FolderError(f'{record} cannot be read ({error}): mend it, or move it away, and run this again') from None
    return data['sounds']


def story(row):
    """What a row of the record says a file was made from, as the command that made it had it."""
    if row.get('made') == 'recipe' or 'recipe' in row:
        return licences.one_line(','.join([row.get('recipe', 'a recipe'), *(f'{k}={v:g}' for k, v in row.get('values', {}).items())]))
    return licences.one_line(row.get('clip', 'a clip'))


def standing(folder, name):
    """The files of a folder that have this name (without its ending), in any format and spelling."""
    path = Path(os.path.abspath(folder)) / name
    try:
        return sorted(p for p in path.parent.iterdir() if _same(p.stem) == _same(path.name) and p.suffix.lower() in samples.AUDIO)
    except (FileNotFoundError, NotADirectoryError):
        return []


def _own_away(path):
    """Takes away what this very call wrote a moment ago: a draft, a file that is put back, a folder it made and nobody has put anything into. Nothing else in the
    skill deletes, and nothing of the game's comes here: of its files one that these commands made and nobody changed is replaced, no other is touched."""
    with contextlib.suppress(OSError):                     # a folder that holds something stays
        _once_free(os.rmdir if os.path.isdir(path) else os.unlink, path)


def _settle(tmp, target):
    """tmp moved to its place, where no file may be."""
    if os.name == 'nt':
        _once_free(os.rename, tmp, target)             # refuses a place that is taken
        return
    try:
        os.link(tmp, target)
    except FileExistsError:
        raise
    except OSError:                                    # a file system without hard links
        data, f = tmp.read_bytes(), open(target, 'xb')
        try:
            with f:
                f.write(data)
        except OSError:                                # the disk is full: half a file is none
            _own_away(target)
            raise
    _own_away(tmp)


def _taken_back(target, aside, data):
    """A new sound goes away again, and the one it replaced, which lies `aside`, back to its place. It goes by what lies there and not by what was done last, for a command may be
    stopped between any two steps. What somebody has saved there since is the one that counts."""
    if aside and not aside.exists():                       # it never left its place
        return
    if target.exists() and _once_free(target.read_bytes) == data:
        away = target.parent / f'.{secrets.token_hex(6)}.tmp'
        _once_free(os.rename, target, away)                # out of the way before it is looked at again: what somebody saves there now is theirs
        if _once_free(away.read_bytes) == data:
            _own_away(away)
        else:
            _settle(away, target)
    if aside:
        try:
            _settle(aside, target)
        except FileExistsError:                            # theirs
            _own_away(aside)
        except OSError:                                    # a copy needs room on the disk, where a new name does not
            if target.exists():
                raise
            os.rename(aside, target)


def own_folder():
    """A folder of this user's for what is to lie in no game: the lock that `put` holds, a page to hear sounds on. Where the temporary folder is everybody's, one
    there that is a link or another user's is not used."""
    if not hasattr(os, 'getuid'):
        return Path(tempfile.gettempdir()) / 'sfx-skill-user'
    for folder in (Path(tempfile.gettempdir()) / f'sfx-skill-{os.getuid()}', Path(os.path.expanduser('~')) / '.sfx-skill'):
        with contextlib.suppress(OSError):
            folder.mkdir(mode=0o700, exist_ok=True)
            found = os.lstat(folder)
            if stat.S_ISDIR(found.st_mode) and found.st_uid == os.getuid():
                return folder
    raise FolderError(f'{folder} cannot be made, nor can one in the temporary folder: this command needs a folder of your own')


def _usual(values):
    return max(sorted(set(values)), key=values.count)


class Folder:
    """`path` need not be there yet. `like`: another folder to follow. `but`: names (without their endings) about to be written again, and `apart`, files that are
    about to be read and that no record tells of, set no level. `level`: the loudness of what is written, whatever the folder says, and loops lie under it unless there are only `loops`.
    A folder with nothing to follow follows the one above it, when that is one of sounds by its name."""

    def __init__(self, path, like=None, ffmpeg=None, but=(), level=None, apart=(), loops=False):
        self.path = Path(os.path.abspath(path))
        self.ffmpeg, self.unread = ffmpeg, []
        self._read_records = {}
        if self.path.exists() and not self.path.is_dir():
            raise FolderError(f'{path} is a file: name the folder the sounds go into')
        self.engine = engine_of(self.path)
        self.followed = self.path
        if like is not None:
            self.followed = Path(os.path.abspath(like))
            if not self.followed.is_dir():
                raise FolderError(f'{like}: no such folder to follow')
        but, apart = {_same(name) for name in but}, {Path(os.path.abspath(p)) for p in apart}

        def there(folder):
            return [p for p in sounds_in(folder) if (p not in apart or told(p, self._read_records))
                    and not (self.path in p.parents and _same(p.relative_to(self.path).with_suffix('').as_posix()) in but)]
        files = there(self.followed)
        self.raw = any(self.followed in p.parents for p in apart)          # it holds what is to be put in, whatever else
        if like is not None and not files:
            raise FolderError(f'{like} holds no sounds to follow')
        above = self.path.parent
        if not files and OF_SOUNDS.search(above.name) and above.is_dir() and not _is_project(above):
            files = there(above)
            self.followed = above if files else self.path
        self.holds, self.spread, self.lowered = len(files), 0, 0.0
        self._follow(files)
        if level is not None:
            self.hits['level'], self.loops['level'] = float(level), float(level) - (0 if loops else BED_UNDER_DB)

    def lower(self, by):
        """The level comes down by `by` dB, and that of the loops with it, where there are none of them to follow either."""
        self.lowered = by
        for form in (self.hits, self.loops)[:1 if self.loops['count'] else 2]:
            form['level'] = round(form['level'] - by, 2)

    # ---- what is there -------------------------------------------------------------------------------------------------------------------------------

    def _look(self, path, row):
        """{'loop', 'level', 'rate', 'channels', 'bits', 'ext'} of a file, or None when it sets no level."""
        found = heard(path, self.ffmpeg)
        if found is None:
            return None
        out = {'rate': found['rate'], 'channels': found['x'].shape[1], 'bits': found['bits'], 'ext': path.suffix.lower()}
        if row and 'level' in row and as_it_was(path.read_bytes(), row.get('sha256')):
            return dict(out, loop=bool(row.get('loop')), level=float(row['level']))
        level = loudness.loop_integrated(found['x']) if found['loop'] else loudness.brief(found['x'])
        return dict(out, loop=found['loop'], level=float(level)) if level is not None and math.isfinite(level) else None

    def _follow(self, files):
        named = [(p, p.relative_to(self.followed).as_posix()) for p in files]
        named = [(p, rel) for p, rel in named if not MUSIC.search(rel)]
        step = max(1, math.ceil(len(named) / MEASURED))
        chosen = [(p, rel, told(p, self._read_records)) for p, rel in named[::step]]
        self.spread = len(chosen) if step > 1 else 0            # how many were measured, where it was not all of them

        def look(item):
            path, rel, row = item
            try:
                return self._look(path, row)
            except (samples.SampleError, ValueError, OSError):      # a broken file, or one that needs FFmpeg
                self.unread.append(rel)
                return None
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows = [r for r in pool.map(look, chosen) if r]
        self.unread.sort()
        hits, loops = [r for r in rows if not r['loop']], [r for r in rows if r['loop']]
        endings = [p.suffix.lower() for p, _, _ in chosen]
        self.hits = self._form(hits or loops, LEVEL, hits, endings)
        self.loops = self._form(loops or hits, self.hits['level'] - BED_UNDER_DB, loops, endings)
        if not loops:
            self.loops['channels'] = None                  # a bed keeps its own

    def _form(self, rows, level, own, endings):
        levels = [r['level'] for r in own]
        rate = _usual([r['rate'] for r in rows]) if rows else RATE
        ext = _usual([r['ext'] for r in rows] or endings or ['.wav'])
        theirs = [*([f'{rate / 1000:g} kHz'] if rate > RATE else []), *([ext[1:].upper()] if ext not in WRITTEN else [])]
        usual = round(float(np.median(levels)), 2) if levels else level
        return {'level': usual, 'usual': usual, 'low': min(levels, default=level), 'high': max(levels, default=level), 'count': len(own),
                'rate': rate if rate <= RATE else RATE, 'channels': _usual([r['channels'] for r in own]) if own else 1,
                'bits': _usual([r['bits'] for r in rows]) if rows else 16, 'ext': ext if ext in WRITTEN else '.wav', 'theirs': ' '.join(theirs)}

    # ---- the record ----------------------------------------------------------------------------------------------------------------------------------

    def _home(self, path):
        """(the record a file at `path` belongs to, the name it has there): the one that has it, else the nearest above it where it lies, else one for this folder."""
        if found := _held(path, self._read_records):
            return found
        path, lies = (Path(os.path.realpath(p)) for p in (path, self.path))
        record, top = _nearest(path) or (_record_of(lies), lies)
        return record, path.relative_to(top).as_posix()

    def row(self, name):
        """What the record says of a file of this folder, or None."""
        return told(self.path / name, self._read_records)

    def _text(self, rows):
        return json.dumps({'made_by': f'{MADE_BY} {VERSION}', 'about': "Where the sounds of this folder came from. Keep it with them: it says which may be made "
                           'again, and what each needs in the credits.', 'sounds': dict(sorted(rows.items()))}, indent=1, ensure_ascii=False) + '\n'

    # ---- writing -------------------------------------------------------------------------------------------------------------------------------------

    def standing(self, name):
        return standing(self.path, name)

    def put(self, files, replace=False):
        """Write `files` ([{'name', 'ext', 'data', 'row'}]), all or none. Returns {'new', 'same', 'replaced'}: their names in the folder."""
        seen = {}
        for f in files:
            why = wrong_name(f['name'])
            if why:
                raise FolderError(f"'{f['name']}' cannot be a file's name: {why}")
            if _same(f['name']) in seen:
                raise FolderError(f"two files would be called '{f['name']}'")
            seen[_same(f['name'])] = f
            link = through_a_link(self.path, (self.path / f['name']).parent)
            if link:
                raise FolderError(f"{link.relative_to(self.path).as_posix()} is a link to another folder: name that one after --into")
        with samples.locked(own_folder(), name='.put.lock'):
            self._read_records.clear()
            try:
                return self._put(files, replace)
            finally:
                self._read_records.clear()

    def _put(self, files, replace):
        done, records, work, taken = {'new': [], 'same': [], 'replaced': []}, {}, [], []
        for f in files:
            target = self.path / (f['name'] + f['ext'])
            shown, there = f['name'] + f['ext'], self.standing(f['name'])
            if link := next((p.name for p in there if is_link(p)), None):          # what it leads to is no file of this folder, whoever made it
                taken.append(f'{link} is a link: it is left as it is. Take the link away first, or choose another name')
                continue
            if there and _one_file(there[0], target):      # in other letters, where a file system does not mind: it keeps the name it has
                target = there[0]
            record, key = self._home(there[0] if there else target)
            if record not in records:
                records[record] = dict(self._read_records.get(record) or _rows(record))
            rows = records[record]
            row = dict(f['row'], sha256=hashlib.sha256(f['data']).hexdigest())
            if not there:
                done['new'].append(shown)
            else:
                old, old_row = there[0], rows.get(key)
                found = hashlib.sha256(old.read_bytes()).hexdigest()
                if old.name == target.name and len(there) == 1 and found == row['sha256']:
                    done['same'].append(shown)
                    rows[key] = _said_again(rows.get(key), row, replace or f.get('anew'))
                    continue
                name = old.relative_to(self.path).as_posix()
                if old_row is None:
                    taken.append(f'{name} is there already and was not made here: it is never changed. Move it away first, or choose another name')
                elif old_row.get('sha256') != found:
                    taken.append(f'{name} was made here and changed since: it is left as it is. Move it away first, or choose another name')
                elif not (replace or f.get('anew')):
                    taken.append(f'{name} was made here ({story(old_row)}): --replace makes it anew')
                elif len(there) > 1 or old.name != target.name:
                    keep = '' if row.get('loop') and old.suffix.lower() == '.mp3' else 'keep its format, or '                  # in which nothing goes round
                    taken.append(f"{', '.join(p.name for p in there)}: {shown} would stand beside it: {keep}choose another name")
                elif f.get('anew') and f.get('seen', found) != found:
                    taken.append(f'{name} was changed by another command while this one made it anew: run this again')
                else:
                    done['replaced'].append(shown)
                    row['before'] = [{k: v for k, v in old_row.items() if k != 'before'}, *old_row.get('before', [])][:EARLIER]
            rows[key] = row
            work.append((target, f['data'], found if there else None))
        if taken:
            raise Taken('; '.join(taken))
        made, staged, drafts, moved, written, left = [], [], [], [], [], {}
        try:
            for target, data, _ in work:
                made += self._made(target.parent)
                staged.append(target.parent / f'.{secrets.token_hex(6)}.tmp')
                with open(staged[-1], 'xb') as f:
                    f.write(data)
                if staged[-1].read_bytes() != data:
                    raise OSError(f'{target.name} could not be written whole')
            for record, rows in records.items():           # all that needs room on the disk comes first, and then only names change
                new, old, data = record.parent / f'.{secrets.token_hex(6)}.tmp', record.parent / f'.{secrets.token_hex(6)}.tmp', self._text(rows).encode('utf-8')
                drafts.append((new, old, record, data))
                new.write_bytes(data)
                if record.exists():                        # as it is now, to go back where another of them cannot be written
                    old.write_bytes(_once_free(record.read_bytes))
            for tmp, (target, data, over) in zip(list(staged), work):
                aside = target.parent / f'.{secrets.token_hex(6)}.tmp' if over else None
                moved.append((target, aside, data))        # noted down before it is done
                if over:                                   # out of the way first: it can be put back
                    _once_free(os.rename, target, aside)
                    if hashlib.sha256(aside.read_bytes()).hexdigest() != over:
                        raise Taken(f'{target.relative_to(self.path).as_posix()} was changed while this was written: it is left as it is')
                _settle(tmp, target)
            for draft in drafts:
                written.append(draft)
                _once_free(os.replace, draft[0], draft[2])
        except BaseException as error:
            for new, old, record, data in reversed(written):                             # each tells of the sounds that are taken back
                try:
                    if not new.exists() and _once_free(record.read_bytes) == data:
                        _once_free(os.replace, old, record) if old.exists() else _once_free(_own_away, record)
                except OSError:
                    left[old] = f'{record} tells of sounds that were taken back, and another program holds it: {old.name} beside it is how it was, so put that in its place'
            for target, aside, data in reversed(moved):
                try:
                    _taken_back(target, aside, data)
                except OSError:                            # one that cannot be put back keeps no other from it
                    name = target.relative_to(self.path).as_posix()
                    left[aside or target] = (f'{name} could not be put back' if not target.exists() else f'{name} is the new one already and could not be taken back' if aside else
                                             f'{name} is there already and could not be taken away again') + (f': {aside.name} beside it is how it was, so put that in its place' if aside else '')
            if left:
                raise Left('; '.join([str(error) or type(error).__name__, *left.values()])) from error
            raise
        else:
            staged += [aside for _, aside, _ in moved if aside]
            made = []
        finally:
            for own in [*staged, *(tmp for draft in drafts for tmp in draft[:2] if tmp not in left), *reversed(made)]:
                _own_away(own)
        return done

    def _made(self, folder):
        """The folders made so that `folder` is there, the outermost first."""
        missing = []
        while not folder.is_dir():
            missing.append(folder)
            folder = folder.parent
        for at in reversed(missing):
            at.mkdir()
        return missing[::-1]


def _db(x):
    return 10 * math.log10(max(float(np.mean(np.square(x))), 1e-20))


def _goes_round(x):
    """Whether a clip of a second or more neither starts nor ends near silence, and ends as it starts."""
    w = int(LOOP_ENDS_S * RATE)
    first, last, whole = _db(x[:w]), _db(x[-w:]), _db(x)
    return abs(first - whole) <= LOOP_ENDS_DB and abs(last - whole) <= LOOP_ENDS_DB and abs(first - last) <= LOOP_ALIKE_DB


def finished(x, form, want, loop=False, target=None, ffmpeg=None, frames=None):
    """(a file's bytes, what they measure): `x` (n x channels at 48 kHz) at the loudness `want`, in the form of a folder's sounds. A loop is carried from rate to
    rate as the circle it is (`frames`: how long it is to be at the folder's rate), and written as `target` plays one round."""
    rate, fmt = form['rate'], form['ext'].lstrip('.')
    if form['channels'] == 1:
        x = clips.one_side(x)[0]
    short = frames or max(1, int(round(len(x) * rate / RATE)))
    if rate != RATE:                                       # what the rate cannot hold goes first, so that the level is that of what is left
        x = clips.carried_round(clips.carried_round(x, short), len(x)) if loop else clips.rated(clips.rated(x, RATE, rate), rate, RATE)
    y, got, off = render.to_level(x, want, loop)
    z = y if rate == RATE else clips.carried_round(y, short) if loop else clips.rated(y, RATE, rate)
    for _ in range(3):
        top = float(np.max(np.abs(z)))
        z = z / top * 0.999 if top > 0.999 else z          # carried to another rate, a wave can reach a little higher between its samples
        if fmt == 'wav' and loop and target == 'godot':
            data = export.godot_loop_wav(z, seed=0, rate=rate, bits=form['bits'])
        else:
            data = wav.encode(z, rate=rate, bits=form['bits'] if fmt == 'wav' else 24, seed=0, loop=(0, len(z)) if loop and fmt == 'wav' else None)
        if fmt == 'wav':
            back = wav.decode(data)[0].astype(np.float64)
            break
        data, back = _coded(ffmpeg, fmt, data, z.shape[1], rate)
        over = (loudness.loop_true_peak_db if loop else loudness.true_peak_db)(back) + PEAK_OVER_DB
        if over <= 0:
            break
        z = z * 10 ** (-(over + 0.1) / 20)
    if loop and fmt == 'wav' and target == 'godot':
        back = back[:-1]
    heard = (clips.carried_round(back, int(round(len(back) * RATE / rate))) if loop else clips.rated(back, rate, RATE)) if fmt == 'wav' else back
    loud = loudness.loop_integrated(heard) if loop else loudness.brief(heard)
    return data, {'seconds': len(z) / rate, 'lufs': -math.inf if loud is None else float(loud), 'peak': float((loudness.loop_true_peak_db if loop else loudness.true_peak_db)(heard)),
                  'short_db': want - got, 'limited_db': off, 'channels': z.shape[1], 'offset': measure.dc_offset(heard),
                  'onset_ms': None if loop else measure.onset_ms(heard), 'joins': _joins(heard, x) if loop else None,
                  'shape': measure.shape(heard), 'pitches': None if loop else measure.pitches(heard)}


def _joins(x, before):
    """Whether a written loop plays round: no step and no dip where its end meets its start, and no gap that was not in it `before` it was written, but for the
    dither that lies in its silence now."""
    seam = check.loop_seam(x)
    dip = seam['join_level_db'] is not None and seam['join_level_db'] < min(seam['quietest_inner_level_db'] - check.SEAM_DIP_MARGIN_DB, check.SEAM_DIP_DB)
    return seam['step'] <= check.SEAM_FLAG_RATIO * seam['largest_inner_step'] and not dip and (not clips.gap(x, DITHER) or clips.gap(before, DITHER))


def _coded(ffmpeg, fmt, data, channels, rate):
    """(the bytes of `data`, a WAV file, as `fmt`; what they decode to at 48 kHz)."""
    with tempfile.TemporaryDirectory(prefix='sfx_', ignore_cleanup_errors=True) as tmp:
        path = Path(tmp) / f'sound.{fmt}'
        export.encode(ffmpeg, fmt, data, path, exact=True)
        return path.read_bytes(), export.decode(ffmpeg, path, channels)
