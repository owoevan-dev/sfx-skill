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
import itertools
import json
import math
import os
import re
import secrets
import stat
import tempfile
import time
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from . import RATE, VERSION, check, clips, export, licences, loudness, measure, render, samples, wav
from .record import RecordError, as_it_was, is_link, sums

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
WHOSE = CREDITED[:3]               # what a recording's library says of whose it is, and not of what it is called
SAID_OF = (*CREDITED, 'from', 'also', 'was')       # all that a row says of whose a sound is; the rest is how it was made
NUMBER = (int, float)
KINDS = {**dict.fromkeys(('level', 'rate', 'channels', 'bits', 'seconds', 'gain_db', 'variant', 'slower'), NUMBER),            # what these commands reckon with
         **dict.fromkeys(('made', 'recipe', 'asked', 'clip', 'sha256', 'of'), str), 'values': dict, 'before': list, 'since': list, 'was': list, 'room': list, 'frames': int}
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
    """{a file: {'owed': the recordings in it that are to be credited, each with its PACK/FILE as `clip`, 'free': those of the person's own that ask for nothing, as far as they have said, 'words': what the person had said of those in it (as `words` has it), 'of': the names of all that are in it, 'design': what the project says it is,
    'by': what made it, 'loop': whether it goes round, 'frames': how many it does so in, where that is said, 'sha256': the checksum it was written with, '' where the file it was exported from had been changed before, or None}} of a folder that `render` or `export` made, {} of another."""
    for record in (folder / name for name in RENDERED):
        try:
            text = record.read_text(encoding='utf-8-sig', errors='replace')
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
            asks, listed = {n for n, r in lists.items() if licences.conditions(r['licence'])}, sums(folder)
            free, each = {n for n, r in lists.items() if samples.is_own(r)} - asks, {n: dict(r, clip=n, clip_sha256=r.get('sha256')) for n, r in lists.items()}
            return {name: {'owed': [each[n] for n in names if n in asks], 'free': [each[n] for n in names if n in free], 'words': [(n, licences.one_line(lists[n]['from'])) for n in names if lists[n].get('from')], 'of': list(names), 'design': {k: s[k] for k in ('category', 'recipe', 'notes') if k in s}, 'by': f"designed with {held['made_by']}", 'loop': bool(s.get('loop')) or s.get('use') == 'loop',
                           'frames': f['loop']['end'] if isinstance(f.get('loop'), dict) and isinstance(f['loop'].get('end'), int) else None, 'sha256': '' if f.get('changed') else listed.get(name)} for name, s, f, names in files}
        except RecordError as error:
            read.setdefault('unread', {})[record] = str(error)
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as error:
            read.setdefault('unread', {})[record] = f'{record} cannot be read ({error}): mend it, or move it away, and run this again'
    return {}


def rendered(path, read, strict=False):
    """What `render` or `export` wrote down of a file that lies where it put it, however one comes there: `_set_down`, or {}. `read` and `strict` as for `told`; its 'there' has the names of the
    files of an archive, of which only the lists lie in a folder."""
    def is_there(p):
        return p.as_posix() in read['there'] if 'there' in read else p.exists()
    for p in _ways(path):
        for at in p.parents[:3]:
            if at not in read:
                read[at] = _set_down(at, read)
            if strict and (why := next((read['unread'][at / name] for name in RENDERED if at / name in read.get('unread', ())), None)):
                raise FolderError(why)
            name = p.relative_to(at).as_posix()
            if name not in read[at]:                       # called otherwise since: where a disk tells capitals apart, a name that is another file's says nothing of this one
                name = next((n for n in read[at] if _same(n) == _same(name) and (_one_file(at / n, p) or not is_there(at / n))), None)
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
    export it lies in; of a sound that several tell of, what `_as_one` makes of them. read[folder, 'since'] has the recordings in all of these, earlier rows too, that the person put right in a
    library, and by these the others are put right (`put_right`), with read['since'], what the library at hand has of that."""
    if (folder, 'sounds') not in read:
        ways = [p.parent for p in _ways(folder / 'any')]
        found = [((row, {}), row.get('sha256')) for at in dict.fromkeys(at for way in ways for at in _above(way)) for row in _rows_in(at, read)]
        for at in dict.fromkeys(at for way in ways for at in (way, *way.parents[:2])):
            if at not in read:
                read[at] = _set_down(at, read)
            found += [((None, held), held['sha256']) for held in read[at].values()]
        since = read[folder, 'since'] = [*read.get('since', ()), *(one for (row, held), _ in found for one in (_telling(row) if row else (*held['owed'], *held['free'])) if licences.taken_back(one))]
        sounds = {}
        for said, digest in found:
            if isinstance(digest, str):
                sounds.setdefault(digest, []).append(_by_now(said, since))
        read[folder, 'sounds'] = {digest: _as_one(said) for digest, said in sounds.items()}
    return read[folder, 'sounds']


def _by_now(said, since):
    """What is known of a sound, as `known` has it, with every recording in it whose it is by now (`put_right`)."""
    row, held = said
    if row or not (since and held):
        return row and put_right(row, since), held
    those = [put_right(rec, since) for rec in (*held['owed'], *held['free'])]
    return None, dict(held, owed=[rec for rec in those if licences.conditions(rec['licence'])], free=[rec for rec in those if not licences.conditions(rec['licence'])])


def put_right(row, since):
    """A row of the record, with every recording in it whose it is by now: where the person put that right in a library after the row was written, one of `since` has in its `was` what the row says
    still of the very same recording, whatever that is called where it lies, and the last of these says whose it is: one that was taken back itself does not. Of two that took each other's word back `_weighs` tells which holds."""
    if not since:
        return row
    left = list(since) if row.get('licence') else []
    while left:
        said, before = licences.claim(row), licences.taken_back(row)
        later = [now for now in left if said in licences.taken_back(now) and (licences.claim(now) not in before or _weighs(now) > _weighs(row)) and _which(now) & _which(row)]
        if not later:
            break
        now = max(later, key=_weighs)
        left = [one for one in left if one is not now]
        row = {**{k: v for k, v in row.items() if k not in WHOSE}, **{k: now[k] for k in (*WHOSE, 'was') if k in now}}
    within = {k: [put_right(one, since) if isinstance(one, dict) else one for one in row[k]] for k in ('parts', 'also') if isinstance(row.get(k), list)}
    return {**row, **within, **({'origin': put_right(row['origin'], since)} if isinstance(row.get('origin'), dict) else {})}


def render_by_now(resolved, since):
    """A render's record with every recording in it whose it is by now (`put_right`); the same record where nothing of that was put right since."""
    rows = [(row, put_right(row, since)) for row in resolved.get('recordings', ())]
    if all(licences.claim(row) == licences.claim(now) for row, now in rows):
        return resolved
    return dict(resolved, recordings=[{'author': '', 'page': '', **now, 'conditions': licences.conditions(now['licence'])} for _, now in rows])


def _weighs(row):
    """Which of two words on one recording holds, where each took the other back: the one that had more taken back before it is the later, and where that says nothing the one that asks for more."""
    return len(licences.taken_back(row)), len(licences.conditions(row.get('licence')))


def _which(row):
    """Which recording a row tells of, by the sums of its bytes: as it is now, and as it was before (`_out_of`)."""
    return _out_of(row) | ({row['sha256']} if isinstance(row, dict) and isinstance(row.get('sha256'), str) else set())


def _out_of(row):
    """The sums of the recording that the sound of a row was taken from, as it was taken and as it was before it was cut, however far back, and of the one that all in a joined or a rendered sound
    is of. None where none was written down."""
    if not isinstance(row, dict):
        return set()
    of = next((row[k] for k in ('parts', *(() if row.get('licence') else ('also',))) if isinstance(row.get(k), list) and row[k]), ())          # beside a licence, `also` has others
    return ({row['clip_sha256']} if isinstance(row.get('clip_sha256'), str) else set()) | _which(row.get('origin')) | (set.intersection(*map(_which, of)) if of else set())


def in_it(row):
    """The sums of all recordings that a row of the record tells of, those which its sound was joined or rendered of among them."""
    return _which(row).union(*map(in_it, _within(row)))


def _as_one(said):
    """What is known of one sound of which several records and lists tell, each as `known` has it: the first that credits somebody, one that names a clip in it of which nobody has said whose it
    is before the others, and with it everybody whom those credit; where none does, the first that says whose it is or how it was made. Which was read first says nothing of who is right."""
    def says(one):
        owes, left = any(_asking(one[0])) if one[0] else one[1]['owed'], bool(one[0] and unsaid(one[0]))
        return not owes, not left if owes else left
    return _and_the_others(min(said, key=says), said) if len(said) > 1 else said[0]


def _and_the_others(one, said):
    """What `one` of several tells of a sound, as `known` has it, with everybody whom those that are `said` of the very same one credit, and what the person had said there."""
    (row, held), asks = one, [rec for other, listed in said for rec in (_asking(other) if other else listed['owed'])]
    theirs = [told for other, listed in said for told in (words(other) if other else listed['words'])]
    if row:
        return _with(row, asks, theirs), {}
    more = [dict(rec, file=rec.get('file') or Path(str(rec['clip'])).stem) for rec in _besides(held['owed'], asks)]
    return None, dict(held, owed=[*held['owed'], *more], words=list(dict.fromkeys([*held['words'], *theirs])))


def _besides(those, others):
    """Which of `others`, recordings that ask for something, are not among those, as another row's `also` has them: by what is to be said of them, or, of the very same one, by whose it is."""
    named, more = list(those), []
    for asks in others:
        if not any(_credit(asks) == _credit(one) or licences.claim(asks) == licences.claim(one) and _out_of(asks) & _out_of(one) for one in named):
            named.append(asks)
            more.append(_apart(asks))
    return more


def _by_what(row):
    """By what a recording is known again: the name and the sum that it had first, and what was said of whose it is before that was put right."""
    first, was = row['origin'] if isinstance(row.get('origin'), dict) and 'clip_sha256' in row['origin'] else row, licences.taken_back(row)
    return {'clip': licences.one_line(first.get('clip') or 'a clip'), **({'clip_sha256': first['clip_sha256']} if isinstance(first.get('clip_sha256'), str) else {}), **({'was': was} if was else {})}


def _apart(row):
    """A recording in a row as the `also` of another has it."""
    return {**_by_what(row), **{k: row[k] for k in CREDITED if k in row}}


def _with(row, others, said=()):
    """A row of the record with those of `others` in its `also` that it does not credit yet, and of what the person had `said` (as `words` has it) what it does not have."""
    has = {text for _, text in words(row)}
    more = _besides(_asking(row), others) + [{'clip': clip or 'a clip', 'from': text} for text, clip in {text: clip for clip, text in said if text not in has}.items()]
    return dict(row, also=[*(row['also'] if isinstance(row.get('also'), list) else ()), *more]) if more else row


def known(path, data, read, strict=False, named=True):
    """(what a record says of a file, what the list of a render or export says of it, whether it is still the sound they tell of), as `told` and `rendered` have it; None and {} where there is
    nothing. A sound is what it is, to the bit, whatever it is called by now: somebody may have moved it, copied it, or laid it in the place of another. Where its name has it so, that says how
    it was made, and whoever another record credits for the very same one is credited too. Only one that they do not know so is what its name says: it was changed since, but by a list without
    sums, which says that of none. `data()` gives its bytes; without `named` its name is not looked for. `read` and `strict` as for `told`."""
    row = told(path, read, strict) if named else None
    held = rendered(path, read, strict) if named and not row else {}
    by_name = bool((written := (row or held).get('sha256')) and as_it_was(data(), written))
    sounds = _sounds_over(Path(path).parent, read)
    row, held = _by_now((row, held), read[Path(path).parent, 'since'])
    if sounds:
        blob = data()
        if found := sounds.get(hashlib.sha256(blob).hexdigest()) or blob[:4] == b'RIFF' and sounds.get(hashlib.sha256(wav.bare(blob)).hexdigest()):
            return *(_and_the_others((row, held), [found]) if by_name else found), True
    return row, held, by_name or not (row or held) or bool(held) and held['sha256'] is None


def _credit(row):
    return {k: str(row[k]) for k in CREDITED if row.get(k)}                     # as text: somebody may have edited it


def _within(row):
    """The rows in a row of the record: those of the clips that it was joined of, that of its origin, and `also` those of what the same file was said to be before."""
    return [other for held in (row.get('parts'), [row.get('origin')], row.get('also')) if isinstance(held, list) for other in held if isinstance(other, dict)]


def made_as(row):
    """The row that says how a sound was made before it came into a folder as a file, or this one where it did not. What a design out of a library has for its origin says only which recordings are
    in it."""
    return first if isinstance(first := row.get('origin'), dict) and first.get('made') else row


def _telling(row):
    """Every row in a row of the record, itself among them, that says whose a recording is."""
    if row.get('licence'):
        yield row
    for other in _within(row):
        yield from _telling(other)


def _asking(row):
    """The recordings in a row of the record whose licence asks for something."""
    return (one for one in _telling(row) if licences.conditions(str(one['licence'])))


def words(row):
    """[(a clip in a row of the record, what the person had said of it)], '' for the clip where they said it of the sound."""
    own = [('', licences.one_line(row['from']))] if row.get('from') else []
    return own + [(clip or licences.one_line(other.get('clip') or 'a clip'), text) for other in _within(row) for clip, text in words(other)]


def owed(row):
    """What is to be said of each recording in a row of the record that asks for something, and what it is known by."""
    for asks in _asking(row):
        yield {**_by_what(asks), **_credit(asks), 'file': Path(str(asks.get('clip') or '')).stem}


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


def in_library(library, key, since=()):
    """`answer` for a recording of an opened library, by its (pack, file) there: whose it is, by its row, and how it was made, by what that row keeps of a sound that these commands made, unless
    somebody has edited that. `since`: recordings that the person put right in another library, where this one may still have what was cut of them as it was."""
    lies, entry = library.provenance(*key), library.files[key]
    how = entry['record'] if isinstance(entry.get('record'), dict) and not _odd(entry['record']) else {}
    rec = put_right({**lies, 'clip': '/'.join(key), 'clip_sha256': entry['sha256'], 'origin': how}, since)
    rec = {'author': '', 'page': '', **{k: v for k, v in rec.items() if k != 'origin'}, 'conditions': licences.conditions(rec['licence'])}
    lies = {k: v for k, v in rec.items() if k not in ('clip', 'clip_sha256')}
    return {'lies': lies, 'entry': entry, 'starred': samples.is_starred(library.index, entry), 'row': how if how.get('made') else None, 'list': {} if how.get('made') else how, 'changed': False, 'owed': [rec] if rec['conditions'] else [],
            'free': None if rec['conditions'] else rec, 'made': False, 'unsaid': [], 'words': words(lies), 'from': lies.get('from', ''), 'clash': ''}


def answer(path, data, read, held, strict=False, named=True):
    """Whose a sound is and how it was made, as far as anything written down tells: the one place that every command asks. None where nothing tells of it, else {'lies': what the library it lies in
    says of whose it is (`Library.provenance`, with its row there as 'entry'), 'row': its row in a record, 'list': what the list of a render or export says of it (`known` has both), 'changed':
    whether it is another sound by now than these tell of, 'owed': the recordings in it that are to be credited or ask for more, 'free': its own recording where that one asks for nothing, 'made': whether it was made with
    this skill of nothing else, 'unsaid': clips in it of which nobody has said whose they are, 'words': [(a clip, what the person had said of it)], 'from': the same as one text, 'clash': why
    nobody can use it as it is told of}.
    A library is asked first: the person said there whose the very sound at this place is, and what a record of a game says of the same one is no reason to say otherwise. `data()` gives
    its bytes: of a changed one only what is owed holds, and their words. `held` keeps the libraries (`samples.opened`), `read` and `strict` as for `told`, `named` as for `known`;
    SampleError where the library has another sound at this place."""
    if at := samples.lies_in(path, held, data):
        return in_library(*at, read.get('since', ()))
    row, listed, same = known(path, data, read, strict, named)
    if not (row or listed):
        return None
    asks = list(owed(row)) if row else listed['owed']
    free, said = {**_by_what(row), **_credit(row)} if row and same and not asks and row.get('licence') else None, words(row) if row else listed['words']
    return {'lies': None, 'row': row, 'list': listed, 'changed': not same, 'owed': asks, 'free': free, 'made': same and not asks and not free and (not row or _made_here(row)),
            'unsaid': unsaid(row) if row and (same or asks) else [], 'words': said, 'from': as_said(said), 'clash': clashing(asks)}


def as_said(said):
    """What the person had said of a sound and of the clips in it, as one text."""
    return '; '.join(dict.fromkeys(f'{clip}: {text}' if clip else text for clip, text in said))


def clashing(asks, then="take it from that one's own file"):
    """Why one sound cannot be under the licences of all the recordings it is said to be, and what to do, or ''. No command makes such a sound: two records of the same one say different things."""
    why = licences.clash(rec['licence'] for rec in asks)
    return why and f"it is on record as {' and as '.join(dict.fromkeys(map(licences.credit, asks)))}. {why}: ask the user which is right, and {then}"


def _made_here(row):
    """Whether what a row of the record tells of is this skill's own work, out of recordings that ask for nothing at the most."""
    if row.get('made') == 'recipe' or row.get('by'):
        return True
    within = [other for other in (row['parts'] if isinstance(row.get('parts'), list) else [row.get('origin')]) if isinstance(other, dict)]
    return bool(within) and all(_made_here(other) or other.get('licence') and not licences.conditions(str(other['licence'])) for other in within)


def whose(row):
    """What another row has in its `also` of a sound that is another by now than this one tells of, and by the same people still: the recordings that ask for something or did before they were put
    right, what the person had said of a clip in it, and the clips of which nobody has said whose they are."""
    return [*(_apart(one) for one in _telling(row) if licences.conditions(str(one['licence'])) or licences.taken_back(one)),
            *({'clip': clip, 'from': text} for clip, text in words(row) if clip), *({'clip': clip} for clip in unsaid(row))]


def unsaid(row):
    """The clips in a row of the record of which it does not say whose they are: nobody has said so, no licence of theirs is known, and it was not made with this skill."""
    if any(row.get(k) for k in ('by', 'from', *CREDITED)):
        return []
    also, parts = (row[k] if isinstance(row.get(k), list) else [] for k in ('also', 'parts'))
    first = [row['origin']] if isinstance(row.get('origin'), dict) and (not also or row['origin'].get('parts')) else []             # one clip, of which the others say whose it is
    within = [unsaid(other) for other in (*also, *(parts or first)) if isinstance(other, dict)]
    return [clip for some in within for clip in some] if within else [licences.one_line(row.get('clip', 'a clip'))]


def _said_again(old, new, anew):
    """What the record says of a file that stays the same to the bit: what is said of it now, but nobody who is to be credited is forgotten, nor what the person had said and does not say again.
    Only what they have put right since in the library that a recording is from is not said again."""
    if not old:
        return new
    old = put_right(old, [one for one in _telling(new) if licences.taken_back(one)])
    owes = _besides(_asking(new), _asking(old))
    said = {(part.get('clip'), part.get('clip_sha256')): part['from'] for part in old.get('parts') or () if isinstance(part, dict) and part.get('from')}
    if said and new.get('parts'):
        new = dict(new, parts=[{**({'from': said[clip]} if (clip := (part['clip'], part['clip_sha256'])) in said else {}), **part} for part in new['parts']])
    if old.get('made') != new.get('made') and not anew or owes and not any(_asking(new)):
        return _with(dict(old, **({'from': new['from']} if 'from' in new else {})), _asking(new))
    now, row = {clip for clip, _ in words(new)}, {**{k: old[k] for k in ('from', 'before') if k in old}, **new}
    row = {k: row[k] for k in dict.fromkeys((*old, *row)) if k in row}                 # as it is ordered there, so that what says the same again changes nothing in the file
    return _with(row, owes, [(clip, text) for clip, text in words(old) if clip and clip not in now])


def through_a_link(folder, path):
    """The link between a folder and a path in it, itself among them, or None: what a folder links to is not part of it."""
    folder, path = Path(os.path.abspath(folder)), Path(os.path.abspath(path))
    return next((at for at in (path, *path.parents) if folder in at.parents and is_link(at)), None)


def _one_file(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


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
    odd += [k for k, value in row.get('values', {}).items() if not right(value, NUMBER)] if not odd else []
    odd += ['room'] if not odd and 'room' in row and [right(value, NUMBER) for value in row['room']] != [True, True] else []
    return next(iter(odd), None) or ('licence' if _nameless(row) else None)


def _nameless(row):
    """Whether something in a row says who recorded it and not under what licence, which these commands never leave out."""
    return any(k in row for k in CREDITED) and not (isinstance(row.get('licence'), str) and row['licence']) or any(map(_nameless, _within(row)))


def readable(folder):
    """Raises FolderError when the record that the files of a folder belong to cannot be read."""
    for p in _ways(Path(folder) / 'any'):
        if found := _nearest(p):
            _rows(found[0])


def _rows(record):
    """The rows of a record, {} when there is none."""
    try:
        data = json.loads(_once_free(record.read_text, encoding='utf-8-sig'))        # Windows PowerShell begins what it saves with a byte order mark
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
        self.holds, self.spread, self.lowered, self.asked, self.even = len(files), 0, 0.0, level is not None, {}
        self._follow(files)
        if level is not None:
            self.hits['level'], self.loops['level'] = float(level), float(level) - (0 if loops else BED_UNDER_DB)

    def lower(self, by):
        """The level of the one-shots and that of the loops come down by so many dB, `by` {whether they go round: how many}: that of the loops as far as the other, unless they follow those that are there."""
        self.lowered = max(by.values())
        for goes_round, form in ((False, self.hits), (True, self.loops)):
            less = max(by.get(goes_round, 0.0), by.get(False, 0.0) if not self.loops['count'] or self.asked else 0.0)
            form['level'] = round(form['level'] - less, 2)
            if goes_round in self.even:
                self.even[goes_round] = round(self.even[goes_round] - less, 2)

    def others(self, names, loops=False):
        """The one-shots that it follows, or the loops, but for those of its own that are called so (without their endings). Where more are there than were measured, those too: what these commands
        made is known by its row, and of what they did not one is enough, so they are looked at until one is of these."""
        called = {_same(name) for name in names} if self.followed == self.path else ()

        def left(name):
            return _same(Path(name).with_suffix('').as_posix()) not in called
        more = [(path, rel, told(path, self._read_records)) for path, rel in self.unseen if left(rel)]
        ours = [rel for _, rel, row in more if row and 'level' in row and bool(row.get('loop')) == loops]
        theirs = (rel for path, rel, row in more if not (row and 'level' in row) and (found := self._seen(path, rel, None)) and found['loop'] == loops)
        return [*filter(left, (self.loops if loops else self.hits)['names']), *ours, *itertools.islice(theirs, 1)]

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

    def _seen(self, path, rel, row):
        """`_look`, with the name the file has; None for a broken one too, or one that needs FFmpeg, which is written down."""
        try:
            found = self._look(path, row)
            return found and dict(found, name=rel)
        except (samples.SampleError, ValueError, OSError):
            self.unread.append(rel)
            return None

    def _follow(self, files):
        named = [(p, p.relative_to(self.followed).as_posix()) for p in files]
        named = [(p, rel) for p, rel in named if not MUSIC.search(rel)]
        step = max(1, math.ceil(len(named) / MEASURED))
        chosen = [(p, rel, told(p, self._read_records)) for p, rel in named[::step]]
        self.spread = len(chosen) if step > 1 else 0            # how many were measured, where it was not all of them
        self.unseen = [one for n, one in enumerate(named) if n % step]
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows = [r for r in pool.map(lambda item: self._seen(*item), chosen) if r]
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
        return {'level': usual, 'names': [r['name'] for r in own], 'usual': usual, 'low': min(levels, default=level), 'high': max(levels, default=level), 'count': len(own),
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

    def written_down(self):
        """{a file: its row} of all that the record of this folder tells of, those of the folders around it too."""
        return _rows(self._home(self.path / 'any.wav')[0])

    def as_it_stands(self, name, form, gain_db, loop, target, now):
        """(its row, its bytes, what they measure) of a sound of this folder that has all it is to have: made again of itself, with nothing to change, it would be a copy of a copy. None of any other.
        `now`: the row it would have then, which has what is said of it now."""
        there = self.standing(name)
        row = self.row(there[0].relative_to(self.path).as_posix()) if len(there) == 1 and there[0].suffix.lower() == form['ext'] else None
        asked = {'loop': loop, 'gain_db': gain_db, **{k: form[k] for k in ('level', 'rate', 'channels', 'bits')}}
        if not row or any(row.get(k) != v for k, v in asked.items()) or hashlib.sha256(data := there[0].read_bytes()).hexdigest() != row.get('sha256'):
            return None
        if form['ext'] == '.wav':
            back = wav.decode(data)[0].astype(np.float64)
            if loop and len(back) != row.get('frames', 0) + (target == 'godot'):       # written for another engine than is there now
                return None
            heard = _at_ours(back[:row['frames']] if loop else back, form['rate'], loop)
        else:
            heard = export.decode(self.ffmpeg, there[0], form['channels'])
        row = put_right(row, [one for one in _telling(now) if licences.taken_back(one)])
        row = {**{k: v for k, v in row.items() if k not in SAID_OF}, **{k: v for k, v in now.items() if k in SAID_OF}}
        return row, data, _measured(heard, heard, loop, form['level'] + gain_db)

    def rooms(self, but):
        """{the room (seconds, mix): how many sounds of this folder lie in it}, by the record, those called as in `but` left out."""
        record, key = self._home(self.path / 'any.wav')
        rows, top, but = _rows(record), key[:-len('any.wav')], {_same(name) for name in but}
        return Counter(tuple(row['room']) for name, row in rows.items() if name.startswith(top) and row.get('room') and row['room'][0]
                       and _same(name[len(top):]) not in but and (self.path / name[len(top):]).is_file())

    def row(self, name):
        """What the record says of a file of this folder, or None."""
        return told(self.path / name, self._read_records)

    def by_now(self, name, data):
        """The row of a sound that was put there just now, as a page of the folder reads it: what was put right of a recording in it may have come into this folder before, with another sound."""
        return known(self.path / name, lambda: data, self._read_records)[0]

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
                    if why := clashing(list(owed(rows[key])), 'move the file away first where that is the new one'):         # that they are the same to the bit does not say whose
                        taken.append(f'{shown} is there and is this very sound, and with this {why}')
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
    return data, {**_measured(_at_ours(back, rate, loop) if fmt == 'wav' else back, x, loop, want), 'seconds': len(z) / rate, 'short_db': want - got, 'limited_db': off}


def _at_ours(x, rate, loop):
    """A file's frames at the rate that all is measured at."""
    return clips.carried_round(x, int(round(len(x) * RATE / rate))) if loop else clips.rated(x, rate, RATE)


def _measured(heard, before, loop, want):
    """What a file measures that is `heard` so, was so `before` it was written, and is to be as loud as `want`."""
    loud = loudness.loop_integrated(heard) if loop else loudness.brief(heard)
    return {'seconds': len(heard) / RATE, 'lufs': -math.inf if loud is None else float(loud), 'peak': float((loudness.loop_true_peak_db if loop else loudness.true_peak_db)(heard)),
            'short_db': 0.0 if loud is None else want - float(loud), 'limited_db': 0.0, 'channels': heard.shape[1], 'offset': measure.dc_offset(heard),
            'onset_ms': None if loop else measure.onset_ms(heard), 'joins': _joins(heard, before) if loop else None,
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
