"""`make` and `fit`, the usual job in one command: small sounds from recipes, and clips that exist already, straight into a game's sound folder, as loud and in
the form of what is there (folder.py). What they print is all there is to know of the files: they were measured as they were written. And `listen`, the page
a folder is heard on when its owner wants to (listen.py)."""
import difflib
import hashlib
import math
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from .. import RATE, VERSION, catalogue, check, clips, export, fetch, fsd50k, fx, licences, listen, loudness, measure, mpbridge, pace, project, recipes, samples, shelf
from .. import folder as places
from .common import ASK, NAMED, Fault, _ffmpeg, _library, _names, _tell_of_stars, _tokens

OWN = ('variants', 'gain_db', 'seconds', 'channels')                 # what `make` takes beside a recipe's values
CLIP = ('loop', 'takes', 'strikes', 'take', 'each', 'from', 'to', 'keep', 'semitones', 'seconds', 'gain_db', 'channels', 'at')         # what `fit` takes after a clip
SHOWN = 24                          # with more files than this, only those with something to say have a line
WORKERS = 4
MAX_TAKES = 64
LEAST_RATE = 2000                   # a header that says less is a broken one
GAINS = (-24.0, 12.0)
LASTS = (0.02, 20.0)                # how long a one-shot of `make` can be asked to last, in seconds
RECORDING = re.compile(r'[a-z0-9][a-z0-9-]{0,63}/[A-Za-z0-9_.-]{1,128}')
ONE_THAT_HAS_IT = 'One that has it is given with --ffmpeg (Homebrew\'s is ffmpeg-full: "$(brew --prefix ffmpeg-full)/bin/ffmpeg")'
OPTION = re.compile(rf",\s*(?:{'|'.join(CLIP)})\s*(?:=\s*x?[+-]?[0-9.]+(?:-[0-9.]+)?\s*)?$")
PARTS = {'from', 'to', 'takes', 'strikes', 'take'}                              # those that take a part of a clip,
CUTS = PARTS | {'keep'}                                                         # and that say how it is cut,
MOVED = PARTS | {'loop', 'semitones', 'seconds'}                                # and after which it is another sound, not the same one louder or in another form
LOOSE = re.compile(r'[a-z_]+=x?[+-]?[0-9.]+(-[0-9.]+)?|loop|takes|keep')
SHORT_DB = 0.5                      # this far under its level is said
ALIKE_DB = 1.0                      # with --even one that is within this of the folder's level stays as it is
SET_DOWN_DB = 6.0                   # the first sounds of a folder come at most this far under the usual level, so that all of them can be equally loud,
EVEN_DOWN_DB = 12.0                 # and with --even, which asks for just that, this far
ROOMS, MIXES, MIX = (0.1, 4.0), (0.02, 1.0), 0.4      # how long a room of --room dies away, in seconds; how much of it is heard, and how much unless that is said: some 13 dB under a sound
                                                      # whose power lies under 2 kHz. At 10 dB under it listeners tell 2 to 3 dB more or less of a room, at 20 dB hardly any (Larsen et al. 2008)
LATE_MS = 30.0                      # and a sound that comes this late
STRIKE = 'before its strike'        # said of what is softer than the strike that it leads to
LONG_AFTER = 0.2                    # and this much silence after one, in seconds
SHORTER = 0.05                      # ... and one this much shorter than it was to be
LOOPS = {                           # what is left to do for a loop: (its WAV says so by itself, words)
    'godot': (True, 'go round by themselves in Godot (their WAV says so)', 'switch Loop on in the Import dock'),
    'unity': (False, '', 'tick Loop on the AudioSource'),
    'unreal': (False, '', 'switch Looping on in the Sound Wave'),
    'roblox': (False, '', 'set Looped on the Sound'),
    'web': (False, '', 'play it with an AudioBufferSourceNode whose loop is true (an <audio> element leaves a gap)'),
    None: (False, '', 'play it round and round'),
}
TAKEN_IN = {'unreal': 'Unreal takes sounds in by import: drag the new files into the Content Browser',
            'roblox': 'Roblox plays what was uploaded to it: upload the new files as audio assets'}


def _number(name, value, lo, hi, whole=False, was=None):
    try:
        number = was * float(value[1:]) if was is not None and value[:1] == 'x' else int(value) if whole else float(value)
    except (TypeError, ValueError):
        raise Fault(f'{name}={value}: not a {"whole " if whole else ""}number') from None
    if not lo <= number <= hi:
        raise Fault(f'{name}: {value} is outside {lo:g} to {hi:g}')
    return number


def _span(name, value):
    """(from how long, to how long) of 0.2-0.5, or of 0.5, which is the most."""
    least, dash, most = value.strip().partition('-')
    if dash and not (least and most):
        raise Fault(f'{name}={value}: from how long to how long, in seconds: {name}=0.2-0.5, or {name}=0.5 for no longer than that')
    least, most = (_number(name, one, *LASTS) for one in ((least, most) if dash else (least, least)))
    if least > most:
        raise Fault(f'{name}={value}: the shorter one comes first')
    return least if dash else 0.0, most


def _room(text):
    """The room of --room SECONDS[,MIX] as (seconds, mix), (0, 0) for none, or None where nothing is said of one."""
    if text is None:
        return None
    try:
        seconds, *mix = (float(value) for value in text.split(','))
        mix, = mix or [MIX]
        if seconds == 0:
            return 0.0, 0.0
        if ROOMS[0] <= seconds <= ROOMS[1] and MIXES[0] <= mix <= MIXES[1]:
            return seconds, mix
    except ValueError:
        pass
    raise Fault(f'--room {text}: the time in which the room dies away, {ROOMS[0]:g} to {ROOMS[1]:g} s, and after a comma how much of it is heard, {MIXES[0]:g} to {MIXES[1]:g}, where that is '
                f'not to be {MIX:g}: --room 0.8 or --room 0.8,0.2; --room 0 is none')


def _as_room(room):
    """A room as --room has it."""
    return f'--room {room[0]:g}' + (f',{room[1]:g}' if room[0] and room[1] != MIX else '')


def _whole(tokens):
    """The tokens with every option that stands behind a space joined to the only sound there is; with several, whose it is has to be said."""
    loose = [token for token in tokens if LOOSE.fullmatch(token) and not _is_there(token.partition('=')[2] or token)]
    sounds = [token for token in tokens if token not in loose]
    if loose and len(sounds) != 1:
        raise Fault(f"{loose[0]} stands alone: an option follows its sound after a comma, {sounds[0] if sounds else 'NAME=CLIP'},{loose[0]}")
    return [','.join([*sounds, *loose])] if loose else tokens


def _called(name):
    """(the name without its ending, the ending) of a name that may have one."""
    ending = Path(name).suffix.lower()
    if ending in samples.AUDIO:
        if ending not in places.WRITTEN:
            raise Fault(f'{name}: files are written as {", ".join(places.WRITTEN)}')
        name = name[:-len(ending)]
    else:
        ending = None
    why = places.wrong_name(name)
    if why:
        raise Fault(f"'{name}' cannot be a file's name: {why}")
    return name, ending


def _inside(name, into):
    """(the name in the folder, what was taken off it): 'ui/click' into game/ui is that folder's click, not one of a second ui in it, unless there is one."""
    parts, said = Path(into).parts, name.split('/')
    for k in range(min(len(parts), len(said) - 1), 0, -1):
        if [places._same(p) for p in said[:k]] == [places._same(p) for p in parts[-k:]] and not Path(into, *said[:k]).is_dir():
            return '/'.join(said[k:]), '/'.join(said[:k])
    return name, ''


def _said_inside(items, into):
    """The line for names that had the folder in them."""
    return [f"{lead}/ at the start of a name is {into} itself, not a second {lead} in it" for lead in dict.fromkeys(item['lead'] for item in items) if lead]


def _id(name):
    """The id a sound's noise is drawn from: its name, or what can be read of it and a mark of its own."""
    if project.ID_RE.fullmatch(name):
        return name
    mark = hashlib.sha256(places._same(name).encode('utf-8')).hexdigest()[:6]
    return f"{re.sub('[^a-z0-9]+', '_', places._same(name)).strip('_')[:20] or 's'}_{mark}".lstrip('0123456789_') or f's_{mark}'


# ---- the folder and the files --------------------------------------------------------------------------------------------------------------------------


def _numbered(name, count, all_of_them=False, on=False):
    """The names of so many files of one sound: NAME_1 and on, or `on` from NAME itself, which was given, where it ends in 1 as step1 and chop_01 do, or in a letter A of its own as woof_a does."""
    if count == 1 and not all_of_them:
        return [name]
    if letter := on and re.fullmatch(r'(.*[-_. ])([aA])', name, re.S):
        return [letter[1] + (chr(ord(letter[2]) + i) if i < 26 else str(i + 1)) for i in range(count)]
    first = on and re.fullmatch(r'(.*?)(?<!\d)(0*1)', name, re.S)
    return [f'{first[1]}{i + 1:0{len(first[2])}d}' if first else f'{name}_{i + 1}' for i in range(count)]


def _the_folder(args, ff, names, items, apart=()):
    """Those named again keep the level they have (`_form`), so what is new follows them too; only where another folder is to be followed do they not count, and
    that one is followed with all it holds. In a new game there is nothing to follow yet: then it is as if no other folder had been named."""
    if args.like is not None and not _is_file(args.like) and not places.sounds_in(Path(args.like)):
        args.nothing_in = f"{args.like}: {'no sounds there' if Path(args.like).is_dir() else 'no such folder'} yet, so there is nothing to follow"
        args.like = None
    here = places.Folder(args.into, like=args.like, ffmpeg=ff, but=names if args.like is not None else (), level=args.level, apart=apart if args.like is None else (),
                         loops=all(item['loop'] for item in items))
    if args.even and args.level is None and args.like is None:
        here.even = _as_they_are(here, items)
    return here


def _as_they_are(here, items):
    """{whether they go round: the level} of those named that were made before, where all of them have one and it is the folder's but for what has come into it since.
    With --even they stay at that and the new ones come to it; otherwise all come to the folder's."""
    held, folders = {}, {False: here.hits, True: here.loops}
    for p, loop in ((p, item['loop']) for item in items for name in item.get('names') or [item['name']] for p in here.standing(name)):
        row = here.row(p.relative_to(here.path).as_posix())
        if row and 'level' in row and loop == row.get('loop'):
            held.setdefault(loop, set()).add(row['level'])
    return {loop: min(levels) for loop, levels in held.items() if len(levels) == 1 and abs(min(levels) - folders[loop]['level']) <= ALIKE_DB}


def _lacking(args, ff, ending):
    """The encoder that files of this ending need and this FFmpeg was built without, or None."""
    coder = export.ENCODERS.get(ending[1:], (None,))[0]
    if ff is None or coder is None:
        return None
    if getattr(args, 'coders', None) is None:              # asked for the first file that is no WAV, not for each
        args.coders = mpbridge.encoders(ff)
    return coder if args.coders and coder not in args.coders else None


def _unwritable(args, items, ff):
    """The endings asked for that this computer cannot write."""
    asked = sorted({item['ending'] or (f'.{args.format}' if args.format else '.wav') for item in items} - {'.wav'})
    if asked and ff is None:
        return [f"{', '.join(asked)}: writing it needs FFmpeg (--ffmpeg PATH, or ffmpeg on the PATH)"]
    return [f'{ending}: this FFmpeg ({ff}) has no {coder} encoder, which it needs. {ONE_THAT_HAS_IT}' for ending in asked if (coder := _lacking(args, ff, ending))]


def _form(args, here, item, name, ff, notes):
    """The form one file is written in: the folder's, or what was asked for. One that these commands made before keeps its level and form, whatever has come
    into the folder since: made again it is the same, and made anew it keeps its place among the rest."""
    form = dict(here.loops if item['loop'] else here.hits)
    old = [(p, here.row(p.relative_to(here.path).as_posix())) for p in here.standing(name)]
    old = [(p, row) for p, row in old if row and row.get('loop') == item['loop']]
    if old and args.like is None:
        kept = old[0][1]
        form.update({k: kept[k] for k in ('level', 'rate', 'channels', 'bits') if k in kept and not (k == 'level' and (args.level is not None or args.even))})
    form['level'] = here.even.get(item['loop'], form['level'])
    form['ext'] = item['ending'] or (f'.{args.format}' if args.format else old[0][0].suffix.lower() if old else form['ext'])
    if form['ext'] != '.wav' and ff is None:
        notes.append(f'The sounds there are {form["ext"][1:].upper()}, which needs FFmpeg: written as WAV')
        form['ext'] = '.wav'
    if coder := _lacking(args, ff, form['ext']):
        notes.append(f'The sounds there are {form["ext"][1:].upper()}, and this FFmpeg has no {coder} encoder: written as WAV. {ONE_THAT_HAS_IT}')
        form['ext'] = '.wav'
    if item['loop'] and form['ext'] == '.mp3':
        notes.append('An MP3 cannot go round without a gap: loops are written as WAV')
        form['ext'] = '.wav'
    form['channels'] = item['channels'] or form['channels']
    return form


def _file(args, here, item, name, x, ff, notes, row, frames=None, room=None, most=None):
    """One file made ready: what `Folder.put` writes, with what it measures. `room`: the one it is laid in now, in the channels that the file has; it goes on until it has died away there, or
    for `most` frames."""
    form, target, said = _form(args, here, item, name, ff, notes), args.target or here.engine, ''
    if item.get('anew') and not (item.get('given', True) or room) and (there := here.as_it_stands(name, form, item['gain_db'], item['loop'], target, row)):
        row, data, m = there
        return {'name': name, 'ext': form['ext'], 'data': data, 'row': row, 'm': m, 'said': [], 'loop': item['loop']}
    if form['channels'] == 1:
        x, said = clips.one_side(x)
    elif form['channels'] == 2 and x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    if room:
        y = fx.one_room(*room)(x, item['loop'])
        x = y if item['loop'] else clips.rung_out(y, len(x), most)
    data, m = places.finished(x, form, form['level'] + item['gain_db'], item['loop'], target, ff, frames(form['rate']) if frames else None)
    row = dict(row, loop=item['loop'], seconds=round(m['seconds'], 4), level=form['level'], gain_db=item['gain_db'], rate=form['rate'], channels=m['channels'], bits=form['bits'])
    if item['loop'] and form['ext'] == '.wav':
        row['frames'] = int(round(m['seconds'] * form['rate']))
    return {'name': name, 'ext': form['ext'], 'data': data, 'row': row, 'm': m, 'said': [said] if said else [], 'loop': item['loop']}


def _as_one(args, ff, ways):
    """Does what one command asks for, some of it by `_make` and some by `_fit`, as one thing: all of it follows one folder as it is before anything is written, comes down together, and is written
    together or not at all. Each of the `ways` stops twice: it gives what it names, and gets the folder; it gives what makes its files, and gets these when they are written, to say the rest."""
    ended = []

    def on(way, got=None):
        try:
            return way.send(got)
        except StopIteration as end:
            ended.append(end.value)
            return None
    named = [(way, what) for way in ways if (what := on(way))]
    if any(ended) or not named:                                            # what was wrong has been told, or there is nothing to be done
        return max(ended)
    notes = [note for _, what in named for note in what['notes']]
    try:
        here = _the_folder(args, ff, *([one for _, what in named for one in what[k]] for k in ('names', 'items', 'apart')))
        makes = [on(way, (here, notes)) for way, _ in named]
        files = [made() for made in makes]
        if down := _down(args, here, [f for some in files for f in some]):
            here.lower(down)
            files = [made() for made in makes]
    except (places.FolderError, samples.SampleError, ValueError) as error:
        return _faults([str(error)])
    if every := [f for some in files for f in some]:
        print(_follows(args, here, every))
        if not _put(args, here, every, notes):
            return 1
    for (way, _), some in zip(named, files):
        on(way, some)
    return max(ended)


def _down(args, here, files):
    """{whether they go round: by how many dB those come down}, for what is to be equally loud and cannot all be. Like those of a render, the files lie where all of them can when there are none
    to follow: the first of a folder, and with --even all that it holds, or those at a level that was asked for, which not all of them may reach."""
    out = {}
    for loops in (False, True)[:1 + args.even]:
        its = [f for f in files if f['loop'] == loops]
        held = max((f['m']['short_db'] for f in its), default=0.0)
        if held >= SHORT_DB and len(its) > 1 and not (here.others([f['name'] for f in its] if args.even else (), loops) if args.level is None else not args.even):
            out[loops] = min(math.ceil(10 * held) / 10, EVEN_DOWN_DB if args.even else SET_DOWN_DB)
    return out


def _follows(args, here, files):
    """What the folder is like, in a line, and what the new files take from it."""
    if getattr(args, 'nothing_in', None):
        print(args.nothing_in)
    shown = args.like or (here.followed.name if here.followed != here.path else args.into)
    hits, loops = here.hits, here.loops
    kind = f"{hits['rate'] / 1000:g} kHz {'mono' if hits['channels'] == 1 else 'stereo'} {hits['ext'][1:].upper()}"
    theirs = f"; those there are {hits['theirs']}, which this skill does not write" if hits['theirs'] else ''
    as_loud = f", as loud as all of them can be{f' ({args.level:g} asked)' if args.level is not None else ''}" if here.lowered else ''
    if not hits['count'] and not loops['count']:
        what = f"{here.holds} sounds in {shown} and none could be measured" if here.holds else f"No {'other ' if here.raw else ''}sounds in {shown} yet"
        asked = as_loud or (' as asked' if args.level is not None else '')
        return f"{what}: one-shots come at {hits['level']:.4g} LUFS and loops at {loops['level']:.4g}{asked}, {kind}{theirs}"
    parts = []
    if hits['count']:
        span = f" ({hits['low']:.0f} to {hits['high']:.0f})" if hits['high'] - hits['low'] >= 1 else ''
        parts.append(f"{hits['count']} one-shot{'s' if hits['count'] != 1 else ''}, usually {hits['usual']:.1f} LUFS{span}")
    if loops['count']:
        parts.append(f"{loops['count']} loop{'s' if loops['count'] != 1 else ''}, usually {loops['usual']:.1f} LUFS")
    bed = f', a loop {places.BED_UNDER_DB:g} dB softer' if not loops['count'] and any(f['loop'] for f in files) else ''
    many = f'{here.holds} sounds, and of the {here.spread} measured ' if here.spread else ''
    alike = [f"{level:.4g} LUFS{' (loops)' if loop else ''}" for loop, level in here.even.items() if any(f['loop'] == loop for f in files) and abs(level - (loops if loop else hits)['usual']) >= 0.1]
    came = f", at {hits['level']:.4g} LUFS{as_loud}" if as_loud else ''
    bed += f", and with --even come to {' and '.join(alike)}{as_loud}" if alike else came
    return f"{shown} holds {many}{' and '.join(parts)}, {kind}: the new sounds follow them" + (bed if args.level is None else came or f', at {args.level:g} LUFS as asked') + theirs


def _the_rooms(args, here, files):
    """What is to be said of the rooms that sounds lie in: the line on the one that these were laid in, and that on another in which sounds of the folder lie."""
    asked, rooms = args.room, here.rooms([f['name'] + f['ext'] for f in files])
    dry, line = [f for f in files if not (f['row'].get('room') or [0])[0]], ''
    if rooms and asked != (0.0, 0.0):
        (room, many), = rooms.most_common(1)
        lie = f"{many} of the sounds there {'lie' if many != 1 else 'lies'} in"
        if asked and asked != room:
            line = f'{lie} another room ({_as_room(room)})'
        elif asked is None and dry:
            these = 'this one does not' if len(files) == 1 else 'these do not' if len(dry) == len(files) else f"{len(dry)} of these {'do' if len(dry) != 1 else 'does'} not"
            line = f'{lie} one room, and {these}: what belongs to that place goes there with {_as_room(room)}'
    return f'In one room, which dies away in {asked[0]:g} s (mix {asked[1]:g})' if asked and asked[0] else '', line


def _with_the_others(args, here, files):
    """What brings all of a folder down to one that cannot be as loud as they are: --even, with those of it that this command did not name, where these commands made every one of them."""
    others = here.others([f['name'] for f in files]) if args.even and args.level is None and here.followed == here.path else ()
    return ' (name the others there with it, and --even brings them down to it)' if others and all((here.row(name) or {}).get('made') for name in others) else ''


def _line(f, width, way_out=''):
    m = f['m']
    said = list(f['said'])
    if m['short_db'] >= SHORT_DB:
        said.append(f"{m['short_db']:.1f} dB under its level: its peaks reach the top{way_out if not f['loop'] else ''}")
    if m['onset_ms'] is not None and m['onset_ms'] >= LATE_MS and not any(STRIKE in words for words in said):
        said.append(f"comes up over {m['onset_ms']:.0f} ms")
    if f.get('softer'):
        by_design = [f"{f['softer']:g} dB softer than the rest, as {'it was made' if 'of' in f else 'its recipe has it'}"]
    else:
        by_design = []
    if m['joins'] is False:
        said.append('its end does not meet its start cleanly: listen to the join')
    if abs(np.max(np.abs(m['offset']))) >= 2 * check.DC_FLAG:
        said.append('it has an offset')
    name = f['name'] + f['ext']
    pitch = '' if m['pitches'] is None else f" {' '.join(map(str, m['pitches']))} Hz"
    parts = [f"{m['seconds']:7.3f} s {m['lufs']:6.1f} LUFS, peak {m['peak']:5.1f} dB [{m['shape']}]{pitch}", *by_design, *([f"from {f['of']}"] if 'of' in f else []), *said]
    return f"  {name:<{width}} {'; '.join(parts)}", bool(said)


def _told(args, here, files, done, notes):
    """The lines of files written, then what holds for all of them."""
    width = max(len(f['name'] + f['ext']) for f in files)
    way_out = _with_the_others(args, here, files)
    lines = [_line(f, width, way_out) for f in files]
    shown = lines if len(lines) <= SHOWN else [line for line in lines if line[1]]
    if shown:
        print('Each as written: how long, how loud, [its level along it, from @ the loudest to a space, 40 dB under that], the strongest pitch in each fifth of it (~ noise, - silence)')
    for text, _ in shown:
        print(text)
    if len(shown) < len(lines):
        hits = [f['m']['lufs'] for f in files if not f['loop']]
        print(f"  {'and ' if shown else ''}{len(lines) - len(shown)} with nothing to say of them" + (f' (one-shots at {min(hits):.1f} to {max(hits):.1f} LUFS)' if hits else ''))
        of = {}
        for f in files:
            of.setdefault(f.get('clip'), []).append(f['name'])
        for clip, names in [(clip, names) for clip, names in of.items() if clip and len(names) > 1][:NAMED]:
            print(f'Of {clip} {len(names)} files, {names[0]} to {names[-1]}')
    were = 'was' if len(done['same']) == 1 else 'were'
    parts = [f'{len(done[k])} {words}' for k, words in (('new', 'written'), ('replaced', 'made anew'), ('same', f'{were} there already, the same')) if done[k]]
    record = here._home(here.path / (files[0]['name'] + files[0]['ext']))[0]
    lies = '' if places._one_file(record.parent, here.path) else ', beside the folder' if places._one_file(record.parent, here.path.parent) else f' in {record.parent}'
    forms = dict.fromkeys(f"{f['row']['rate'] / 1000:g} kHz{' %d-bit' % f['row']['bits'] if f['ext'] == '.wav' else ''} {'mono' if f['row']['channels'] == 1 else 'stereo'} {f['ext'][1:].upper()}" for f in files)
    begin = {f['name']: math.ceil(f['m']['onset_ms']) for f in files if not f['loop']}
    late = {name: ms for name, ms in begin.items() if ms >= LATE_MS}
    starts = [f'they start within {max(ms for name, ms in begin.items() if name not in late)} ms, '] if len(begin) > len(late) else []
    if late:
        starts.append(f"{_names(list(late))} only after {' to '.join(str(ms) for ms in sorted({min(late.values()), max(late.values())}))} ms, ")
    print(f"{here.path}: {', '.join(parts)}, {' and '.join(forms)}. Measured as written: {''.join(starts)}none clips (peaks up to "
          f"{max(f['m']['peak'] for f in files):.1f} dB); nothing {'else ' if any(says for _, says in lines) else ''}is left to check. No other file there was touched. "
          f"What each was made from is in {record.name}{lies}")
    for note in dict.fromkeys(notes):
        print(note)
    loops = [f for f in files if f['loop']]
    engine = args.target or here.engine
    if loops:
        itself, words, step = LOOPS.get(engine, LOOPS[None])
        by_itself = [f['name'] for f in loops if itself and f['ext'] == '.wav']
        if by_itself:
            print(f'Loops: {_names(by_itself)} {words}')
        left = [f['name'] for f in loops if f['name'] not in by_itself]
        if left:
            print(f'Loops: {_names(left)}: {step}')
    if engine in TAKEN_IN and done['new']:
        print(TAKEN_IN[engine])


def _put(args, here, files, notes):
    """Written and told, or what stands in the way."""
    try:
        done = here.put(files, replace=args.replace)
    except places.FolderError as error:
        lines = str(error).split('; ') if isinstance(error, places.Taken) else [str(error)]
        for line in lines[:SHOWN]:
            print(line)
        if len(lines) > SHOWN:
            print(f'... and {len(lines) - SHOWN} more')
        if not isinstance(error, places.Left):
            print('Nothing was written')
        return False
    args.put = True
    _told(args, here, files, done, notes)
    for line in filter(None, _the_rooms(args, here, files)):
        print(line)
    return True


def _faults(faults):
    for line in faults:                                  # with names of files in them, which are somebody else's words
        print(licences.one_line(line))
    print(f"{len(faults)} fault{'s' if len(faults) != 1 else ''}. Nothing was written")
    return 1


def _command(*words):
    """A command as it is to be typed."""
    return ' '.join(['sfx.py', *(f'"{word}"' if ' ' in str(word) else str(word) for word in words)])


def _all(work, items):
    with ThreadPoolExecutor(max_workers=min(WORKERS, os.cpu_count() or 1)) as pool:
        return list(pool.map(work, items))


# ---- make ----------------------------------------------------------------------------------------------------------------------------------------------


def _exact(value):
    """A number as it is asked for again: to its last digit, for by that the grains of a sound may fall elsewhere."""
    return f'{value:g}' if float(f'{value:g}') == value else repr(float(value))


def _records(library):
    """What was read of the records of games so far, and what the person has put right since in the library at hand: a game keeps what it wrote down."""
    if 'since' not in library['records']:
        library['records']['since'] = samples.put_right_in(library['path'])
    return library['records']


def _kept_there(source, at_hand):
    """What is written down (`folder.answer`) of a sound that lies elsewhere: a file, or PACK/FILE of the library. None where there is none of that name."""
    try:
        if _is_file(source):
            return places.answer(Path(source), Path(source).read_bytes, _records(at_hand), at_hand['held']) or {}
        if not (at_hand['path'] and RECORDING.fullmatch(source)):
            return None
        held, key = samples.opened(at_hand['path'], at_hand['held'], at_hand['ffmpeg']), tuple(source.split('/'))
        return places.in_library(held, key) if key in held.files else None
    except (places.FolderError, samples.SampleError, OSError) as error:
        raise Fault(f'{source}: {error}') from None


def _made_before(name, source, into, at_hand):
    """The row by which a sound is made again (`shelf.by_values`): that of the folder's which `name` means, or that of a `source` elsewhere."""
    if source:
        said, rather = _kept_there(source, at_hand), f"{_command('fit', f'{name}={source}', '--into', into, *at_hand['option'])} takes it as it is"
        row, owed = said.get('row') or {}, said.get('owed')
        if said.get('changed') or not shelf.by_values(row):
            raise Fault(f"{source} {'was changed since make made it' if said.get('changed') and shelf.by_values(row) else 'is no recipe, and no sound that make made'}. {rather}")
    else:
        row = next((row for row in (places.told(p, {}) for p in _standing_there(name, into)) if row), None)
        if row is None:
            near = recipes.nearest(name)
            near = f"did you mean '{near}'?" if near else 'sfx.py recipes lists them'
            raise Fault(f"no recipe is called '{name}' ({near}), and no sound made in {into} either")
        owed, rather = list(places.owed(row)), f'fit {name},OPTION changes it as it is'
    first = shelf.by_values(row)
    if first is None:
        raise Fault(f'it was made of a clip, {places.story(row)}: fit that again')
    if owed:
        raise Fault(f"it is to be credited, {licences.credit(owed[0])}, and one made anew by its values would not be. {rather}")
    if first.get('since'):
        raise Fault(f"it was made by {first['recipe']} and is another sound since ({licences.one_line('; '.join(map(str, first['since'])))}), which its values do not make again. {rather}")
    if 'of' not in first:
        raise Fault(f"it was made by {first['recipe']}, and an earlier version did not write down for what name, by which its noise fell as it did. {name}={places.story(first)} makes one like it")
    return first


def _once_more(row, values, even):
    """The words that make a sound again as `row` has it, with `values` changed; what it was, for a value that is times that; and which one it was: what is left to
    chance in it, such as its noise or where the grains of a sparkle fall, was drawn for the name it had then, and for that one of several, and stays."""
    was = {k: float(v) for k, v in row['values'].items()}
    words = dict(word.partition('=')[::2] for word in row['asked'].split(',')[1:])
    given = {key.strip(): value for key, _, value in (word.partition('=') for word in values)}
    timed = any(p.unit == 's' and p.name in given for p in recipes.get(row['recipe']).params)
    again = {'id': None if 'variants' in given else row.get('of'), 'drawn': 'variant' in row and 'variants' not in given, 'nth': 0, 'how': None, 'seen': row.get('sha256'),
             'room': tuple(row.get('room') or ()) or None}
    if 'variant' in row:                                   # one of several: by the values it drew, and played as slowly as it was where its length is not touched
        words = {**{k: _exact(v) for k, v in was.items()}, **({'seconds': words['seconds']} if 'seconds' in words else {})}
        how = {k: row[k] for k in ('slower', 'dry') if k in row} if 'seconds' in words and 'seconds' not in given and not timed else None
        again.update({'nth': row['variant'] - 1, 'how': how} if again['drawn'] else {})
    words.pop('gain_db', None)
    if not even:                                           # which makes all alike, but for what is said now
        words['gain_db'] = _exact(row['gain_db'])
    if 'seconds' not in given and timed:
        words.pop('seconds', None)
    return row['recipe'], [f'{k}={v}' for k, v in {**words, **given}.items()], {**was, 'seconds': row['seconds']}, again


def _recipe_sound(token, into, even=False, at_hand=None):
    """One NAME=RECIPE[,value=...] of `make`, or NAME,value=... for a sound that it made, or NAME=PACK/FILE[,value=...] for one of those that was kept, as a sound of a project of its own."""
    what, *values = [part.strip() for part in token.split(',')]
    name, eq, recipe = (part.strip() for part in what.partition('='))
    was, again, source, there, named = {}, {'id': None, 'drawn': False, 'nth': 0, 'how': None, 'seen': None, 'room': None}, '', recipe if eq else what, bool(eq)
    if there in {r.name for r in recipes.all_recipes()}:
        if not eq and not any(places.told(p, {}) for p in _standing_there(what, into)):
            name, recipe = what.rpartition('.')[2], what
    elif at_hand and there and (eq or not _standing_there(what, into)) and _kept_there(there, at_hand) is not None:
        name, source = name if eq else Path(what).stem, there
    name, ending = _called(name)
    name, lead = _inside(name, into)
    try:
        if source or not recipe:                                        # NAME=PACK/FILE,value=... or NAME,value=... or NAME=,value=...
            recipe, values, was, again = _once_more(_made_before(name, source, into, at_hand), values, even)
        found = recipes.get(recipe)
    except KeyError as error:
        if Path(recipe).suffix.lower() in samples.AUDIO or Path(recipe).is_dir() or tuple(recipe.split('/')) in catalogue.listed():
            raise Fault(f"{recipe} is no recipe. A sound that exists goes in with fit: {_command('fit', what, '--into', into)}") from None
        raise Fault(f'{recipe}: no recipe, and no sound of the library' if '/' in recipe else error.args[0]) from None
    sound = {'id': _id(name), 'category': found.category, 'recipe': found.name, 'params': {}}
    known = {p.name: p for p in found.params}
    seconds = None
    for value in values:
        key, eq, text = (part.strip() for part in value.partition('='))
        if key not in known and key not in OWN:
            near = difflib.get_close_matches(key, [*known, *OWN], n=1, cutoff=0.6)
            ranges = ', '.join(f'{p.name} ({p.lo:g} to {p.hi:g})' for p in found.params)
            raise Fault(f"{found.name} has no '{key}'" + (f", did you mean '{near[0]}'?" if near else '.') + f' It has {ranges}; every sound has {", ".join(OWN)}')
        if not eq:
            raise Fault(f'{key}: give it a value ({key}=...)')
        if key in known:
            sound['params'][key] = _number(key, text, known[key].lo, known[key].hi, was=was.get(key))
        elif key != 'seconds':
            sound[key] = _number(key, text, *{'variants': (1, 16), 'channels': (1, 2), 'gain_db': GAINS}[key], whole=key != 'gain_db')
        elif found.use == 'loop':
            sound['loop'] = {'seconds': _number(key, text, 1, project.MAX_LOOP_S, was=was.get(key))}
        else:
            seconds = _number(key, text, *LASTS, was=was.get(key))
    trim = float(sound.pop('gain_db', 0.0 if even else found.trim_db))
    try:
        proj = project.validate({'schema': 'sound-effects/1', 'title': 'make', 'sounds': [dict(sound, variants=sound.get('variants', 1))]})
    except project.ProjectError as error:
        raise Fault('; '.join(re.sub(r'^sounds\[0\]\.(?:params\.)?', '', line) for line in error.errors)) from None
    made = proj['sounds'][0]
    made.update({'id': again['id'] or made['id'], **({'vary': {}} if again['drawn'] else {})})
    asked = [found.name] + [w if '=x' not in w else f"{w.partition('=')[0]}={_exact(_was_times(w, was))}" for w in values if not (was and w == f'gain_db={found.trim_db:g}')]
    return {'name': name, 'lead': lead, 'ending': ending, 'sound': made, 'seed': proj['seed'], 'recipe': found, 'loop': found.use == 'loop', 'gain_db': trim, 'seconds': seconds,
            'channels': sound.get('channels'), 'names': _numbered(name, made['variants'], on=named and not (was and not source)), 'plain': not sound['params'], 'asked': ','.join(asked),
            'softer': -trim if trim == found.trim_db < 0 else 0, 'anew': bool(was) and not source, 'kept': source, **{k: again[k] for k in ('drawn', 'nth', 'how', 'seen', 'room')}}


def _was_times(word, was):
    key, _, text = word.partition('=')
    return was[key.strip()] * float(text.strip()[1:])


def _twice(names):
    seen, twice = {}, []
    for name in names:
        if places._same(name) in seen and name not in twice:
            twice.append(name)
        seen[places._same(name)] = name
    return [f"two files would be called '{name}': give each a name of its own" for name in twice]


def _another_room(row, asked):
    """Whether a sound lies in another room than the one that is asked for: one it was laid in, or its recipe's own."""
    lies, first = row.get('room'), shelf.by_values(row)
    return asked is not None and (tuple(lies) != asked and bool(lies[0]) if lies else bool(first and not first.get('dry') and pace.has_room(first['recipe'], first['values'])))


def _maker(token, into, even, at_hand, room=None):
    """Which command changes the sound of the folder that a token names as it stands, `coin,seconds=x0.5`, or with --even or --room `coin`: `make` one that was made of values,
    by those it has, and `fit` every other, but for a value that no clip has where a recipe made what the clip was; NAME=PACK/FILE of one with such a value is for `make` too, and one that
    lies in another room than is asked for. None for any other token."""
    name, comma, values = token.partition(',')
    name, _, source = (part.strip() for part in name.partition('='))
    given = {value.partition('=')[0].strip() for value in values.split(',') if comma}
    if not (comma or even or room) or places.wrong_name(name) or source and given <= {*OWN, *CLIP} and not room:
        return None
    row = (_kept_there(source, at_hand) or {}).get('row') if source else next((row for row in (places.told(p, {}) for p in _standing_there(name, into)) if row), None)
    try:
        own = {p.name for p in recipes.get(((row and shelf.by_values(row)) or {'recipe': ''})['recipe']).params}
    except KeyError:                                                    # none, or a later version's
        own = set()
    if own and given <= {*OWN, *own} and _another_room(row, room):
        return 'make'
    if source or row is None or row.get('made') == 'clip':
        return 'make' if own and given - {*OWN, *CLIP} else None if source or row is None else 'fit'
    given -= {*OWN, *own}
    return 'fit' if not own or given and given <= set(CLIP) else 'make'


def _from_here(token, into):
    """Whether a token of `fit` names a file as it lies here, which is not the one of that name in the folder, or a folder and nothing else."""
    path = Path(_bare(token))
    return _is_there(token) and path.is_dir() or _is_file(path) and not any(os.path.samefile(path, p) for p in _standing_there(path.as_posix(), into))


def _standing_there(name, into):
    """The files of the folder that a name means, with its ending or without. What it links to is not part of it."""
    ending = Path(name).suffix.lower()
    name = _inside(name[:-len(ending)] if ending in samples.AUDIO else name, into)[0]
    return [p for p in places.standing(into, name) if (ending not in samples.AUDIO or p.suffix.lower() == ending) and not places.through_a_link(into, p)]


def _by_either(args, label, tokens):
    """What is asked for, each by the command that can do it: to change a sound of the folder one need not know how it was made."""
    ok, ff = _ffmpeg(args, label)
    if not ok:
        return 1
    asked = {}
    args.at_hand = {'path': _library(args), 'records': {}, 'held': {}, 'ffmpeg': ff, 'option': ['--library', args.library] if args.library else []}
    try:
        args.room = _room(args.room)
        places.readable(args.into)
        tokens = [_by_its_name(token, args.into, label) for token in _whole(_tokens(args, tokens))]
        for token in tokens:
            by = label if label == 'fit' and _from_here(token, args.into) else _maker(token, args.into, args.even, args.at_hand, args.room) or label
            asked.setdefault(by, []).append(token)
    except (Fault, places.FolderError) as error:
        return _faults([str(error)])
    failed = _as_one(args, ff, [{'make': _make, 'fit': _fit}[by](args, some, ff) for by, some in (asked or {label: []}).items()])
    if getattr(args, 'put', False):
        print(ASK)
    return failed


def _by_its_name(token, into, label):
    """A token that names a recipe's sound in the folder by its whole path has it by the name it has there: `make` is to find the values it was made of."""
    name, comma, rest = token.partition(',')
    if Path(name).is_absolute() and _is_file(name):
        real, top = (Path(os.path.realpath(p)) for p in (name, into))
        row = places.told(real, {}) or {} if top in real.parents else {}
        if row.get('made') == 'recipe' or label == 'make' and shelf.by_values(row):
            return real.relative_to(top).as_posix() + comma + rest
    return token


def cmd_make(args):
    return _by_either(args, 'make', args.sounds)


def _make(args, tokens, ff):
    """`make` in the steps that `_as_one` takes."""
    items, wrong = [], []
    for token in tokens:
        try:
            items.append(_recipe_sound(token, args.into, args.even, args.at_hand))
        except Fault as error:
            wrong.append(f'{token.partition(",")[0]}: {error}')
    faults = _twice([name for item in items for name in item['names']]) + _unwritable(args, items, ff)
    if not items and not wrong:
        faults.append('name at least one sound: NAME=RECIPE (sfx.py recipes lists them)')
    if faults or not items:
        return _faults(wrong + faults)
    notes = _said_inside(items, args.into)
    for item in items:
        item['room'] = item['room'] if args.room is None else args.room
        item['sound']['alone'] = item['room'] is not None                  # two rooms one in the other are none
    try:
        def lasting(item):
            try:
                item['first'], item['sound'], item['each'] = pace.each_lasting(item['sound'], item['seed'], item['seconds'], item['nth'], item['how'], len(item['names']))
            except pace.TooShort as error:
                return item, f"{item['name']}: {error}"
        short = list(filter(None, _all(lasting, [item for item in items if item['seconds']])))
        wrong += [why for _, why in short]
        items = [item for item in items if not any(item is other for other, _ in short)]
        if not items:
            return _faults(wrong)
    except (samples.SampleError, ValueError) as error:
        return _faults([str(error)])
    here, notes = yield {'names': [name for item in items for name in item['names']], 'items': items, 'apart': [], 'notes': notes}
    for room in {item['room'] for item in items if item['room'] and item['room'][0]}:
        fx.one_room(*room)                                                 # before several ask for it at once

    def one(work):
        item, v = work
        sound, how = item['sound'], item['each'][v] if item['seconds'] else item['how'] or {}
        if v == 0 and 'first' in item:
            audio, values = item['first'], sound['params']
        else:
            audio, values = pace.played(sound, item['seed'], item['nth'] + v, **how)
            audio = pace.ended(audio, item['seconds']) if item['seconds'] else audio
        row = {'made': 'recipe', 'recipe': item['recipe'].name, 'asked': item['asked'], 'values': {k: float(x) for k, x in (values or {}).items()},
               'by': f'synthesized by {places.MADE_BY} {VERSION}', 'of': sound['id'], **{k: v for k, v in how.items() if v is True or v not in (1.0, False)}}
        if len(item['names']) > 1 or item['drawn']:
            row['variant'] = item['nth'] + v + 1
        wet = item['room'] if item['room'] and item['room'][0] else None
        if wet or item['room'] and pace.has_room(item['recipe'].name, values):
            row['room'] = list(item['room'])
        f = _file(args, here, item, item['names'][v], audio, ff, notes, row, room=wet, most=item['seconds'] and int(round(item['seconds'] * RATE)))
        f.update(softer=item['softer'], anew=item['anew'] and f['name'] == item['name'], seen=item['seen'])
        if item['seconds'] and f['m']['seconds'] < item['seconds'] * (1 - SHORTER):
            f['said'].append(f"{f['m']['seconds']:.2f} s is as long as {item['recipe'].name} goes")
        return f
    yield lambda: _all(one, [(item, v) for item in items for v in range(len(item['names']))])
    plain = [item['name'] + (' (but for its length)' if item['seconds'] else '') for item in items if item['plain'] and not item['recipe'].stands_for]
    if plain:
        print(f"At their recipe's own values, as every game gets them that asks for no others: {_names(plain)}. A value or two makes a sound this game's")
    real = [f"{item['name']} (samples --find \"{item['recipe'].stands_for}\")" for item in items if item['recipe'].stands_for]
    if real:
        print(f'Synthesized, standing in for something real: {_names(real)}. The search lists recordings of it, and fit NAME=PACK/FILE puts one here')
    new = [(item['name'], item['recipe'].name) for item in items if not (item['kept'] or item['anew'])]
    if new and (index := shelf.with_stars(args.at_hand['path'], args.at_hand['held'])):
        _tell_of_stars([], [], shelf.starred_like(new, index, shelf.held_there(index, here.written_down().values())), 'fit NAME=PACK/FILE --replace')
    if wrong:
        print(f"Not made, {len(wrong)} of {len(wrong) + len(items)}; the others need not be named again:")
        for line in wrong:
            print(f'  {line}')
    return 1 if wrong else 0


# ---- fit -----------------------------------------------------------------------------------------------------------------------------------------------


def _options(token):
    """(the clip, its options): read from the right while they are ones `fit` knows, since a file's name may hold commas."""
    options = {}
    while ',' in token:
        rest, _, last = token.rpartition(',')
        key, eq, value = last.strip().partition('=')
        if key not in CLIP:
            break
        if key in options:
            raise Fault(f'{key} is there twice')
        options[key] = value if eq else True
        token = rest
    out = {'loop': False, 'takes': None, 'strikes': None, 'take': None, 'each': None, 'from': None, 'to': None, 'keep': False, 'semitones': 0.0, 'seconds': None, 'times': None, 'gain_db': 0.0, 'channels': None,
           'at': None, 'given': set(options)}
    for key, value in options.items():
        if key in ('loop', 'keep'):
            if value is not True:
                raise Fault(f'{key} takes no value')
            out[key] = True
        elif key == 'takes':
            out[key] = True if value is True else _number(key, value, 1, MAX_TAKES, whole=True)
        elif value is True:
            raise Fault(f'{key}: give it a value ({key}=...)')
        elif key == 'each':
            out[key] = _span(key, value)
        elif key == 'seconds' and value[:1] == 'x':
            out['times'] = _number(key, value, clips.SHORTEST, clips.LONGEST, was=1.0)
        else:
            out[key] = _number(key, value, *{'from': (0, samples.MAX_SECONDS), 'to': (0, samples.MAX_SECONDS), 'semitones': (-24, 24), 'gain_db': GAINS,
                                             'seconds': (clips.LEAST_LOOP_S, samples.MAX_SECONDS) if 'loop' in options else LASTS,
                                             'channels': (1, 2), 'strikes': (1, MAX_TAKES), 'take': (1, MAX_TAKES), 'at': (0, LASTS[1])}[key], whole=key in ('channels', 'strikes', 'take'))
    asked = [key for key in ('takes', 'strikes', 'take') if out[key]]
    if asked and (len(asked) > 1 or out['loop'] or out['keep']):
        raise Fault('takes writes a file for each sound of a clip, strikes=4 four of its single strikes, take=2 the second sound alone: with neither of them goes another, loop or keep')
    if out['each'] and (not asked or out['seconds'] or out['times']):
        raise Fault('each says how long each of takes=, strikes= or take= may last: ' + ('seconds= makes every one that long, so not both' if asked else f'takes=1,each={options["each"]} is one sound of it that long'))
    if out['from'] is not None and out['to'] is not None and out['from'] >= out['to']:
        raise Fault(f"from={out['from']:g},to={out['to']:g}: it ends before it starts")
    return token.strip(), out


def _asked(name, token):
    """The words of a clip's token that say how it was cut, for the record: its options after its name."""
    parts = []
    while ',' in token and token.rpartition(',')[2].strip().partition('=')[0] in CLIP:
        token, _, last = token.rpartition(',')
        parts.insert(0, last.strip())
    return ','.join([name, *parts])


def _is_there(path):
    try:
        return Path(path).exists()
    except (OSError, ValueError):                              # no name that the system can have
        return False


def _is_file(path):
    return _is_there(path) and Path(path).is_file()


def _meant(path, into):
    """The clip that a path names: from here, or else as it lies in the folder the sounds go into. What that one links to is not part of it."""
    there = Path(into, path)
    return there if path and not _is_there(path) and _is_file(there) and not places.through_a_link(into, there) else Path(path)


def _bare(text):
    """[NAME=]CLIP without the options after it."""
    while OPTION.search(text):
        text = OPTION.sub('', text)
    return text.strip()


def _names_a_clip(text, into):
    """Whether [NAME=]CLIP[,option ...] names something that is there, or may be in the library."""
    text = _bare(text)
    return any(_is_there(_meant(left.strip(), into)) or RECORDING.fullmatch(left.strip()) for left in (text, text.partition('=')[2]) if left.strip())


def _apart(token, into):
    """The clips of NAME=CLIP[,option ...]+CLIP[,option ...]. A file's name may hold a plus: the longest one that is there is meant."""
    bits, out, i = token.split('+'), [], 0
    if len(bits) == 1 or not any(_names_a_clip('+'.join(bits[a:b]), into) for a in range(len(bits)) for b in range(a + 1, len(bits) + 1)):
        return [token]
    while i < len(bits):
        j = next((j for j in range(len(bits), i, -1) if _names_a_clip('+'.join(bits[i:j]), into)), i + 1)
        out.append('+'.join(bits[i:j]))
        i = j
    return out


def _clips_of(token, library, ff, into):
    """What one [NAME=]CLIP[,option ...] of `fit` names: [{'path', 'clip', 'name', ...}]; one sound for several that are joined by a plus."""
    pieces = _apart(token, into)
    if len(pieces) > 1:
        return [_together(pieces, library, ff, into)]
    found = _one_clip(token, library, ff, into)
    if any(item['at'] is not None for item in found):
        raise Fault(f'{token}: at says when a clip comes in that is joined to others: NAME=CLIP+CLIP,at=0.4')
    return found


def _together(pieces, library, ff, into):
    """One sound of several clips, each cut as its own options say."""
    name, eq, _ = pieces[0].partition('=')
    if not eq or _is_there(_options(pieces[0])[0]):
        raise Fault(f"{'+'.join(pieces)}: a sound joined of several clips needs a name: NAME={pieces[0]}+...")
    parts, wrong = [], []
    for piece in pieces:
        try:
            found = _one_clip(piece, library, ff, into, part=True)
            if found[0].get('of_a_folder'):
                raise Fault(f'{piece}: that is a folder, and what is joined are single clips')
            if 'loop' in found[0]['given'] or any(found[0][several] not in (None, 1) or found[0][several] is True for several in ('takes', 'strikes')):
                raise Fault(f'{piece}: joined clips are one sound that plays once, and each gives one to it: take=1 is its first sound and take=2 its second, strikes=1 one of its strikes, from= and to= a part')
            parts.append(dict(found[0], loop=False, gain_db=found[0]['gain_db'] if 'gain_db' in found[0]['given'] else 0.0, round=bool(found[0].get('looped'))))
        except Fault as error:
            wrong.append(str(error))
    if why := _do_not_go_together(parts):
        wrong.append(f"{'+'.join(pieces)}: {why}. Join others, or put each in by itself")
    if wrong:
        raise Fault('; '.join(wrong))
    name, ending = _called(name.strip())
    return {**dict.fromkeys(('takes', 'strikes', 'take', 'each', 'seconds', 'times')), 'loop': False, 'gain_db': 0.0, 'given': set(), 'parts': parts, 'path': parts[0]['path'], 'name': name, 'ending': ending,
            'clip': ' + '.join(part['clip'] for part in parts), 'asked': '+'.join(part['asked'] for part in parts),
            'channels': next((part['channels'] for part in parts if part['channels']), None)}


def _do_not_go_together(parts, said=''):
    """Why these clips may not be joined, or '': by the licences on record, and by those that the person had named of one of them (`said`: what they say now, of those on no record)."""
    named = {}
    for part in parts:
        for clip, text in [*places.words(part['credit']), *([('', said)] if said and _nobodys(part) else [])]:
            for name, _ in licences.detect(text):
                named.setdefault(name, f'{clip or part["clip"]}: "{text}"')
    under = [rec['licence'] for part in parts for rec in part['owed']]
    why = licences.clash([*under, *named])
    theirs = [text for name, text in named.items() if name not in under]
    return why and licences.one_line(why + (f" (as the person said of {'; of '.join(theirs)})" if theirs and not licences.clash(under) else ''))


def _nobodys(item):
    """Whether nothing on record says whose a clip is, or was changed since: what the person says with --from is said of it."""
    return bool(item.get('changed') or not item['owed'] and places.unsaid({'clip': item['clip'], **item['credit']}))


def _one_clip(token, library, ff, into, part=False):
    try:
        left, options = _options(token)
    except Fault as error:
        raise Fault(f'{token}: {error}') from None
    name, path = None, _meant(left, into) if part else Path(left)          # one that is joined to others is only read, whoever made it
    if not _is_there(path) and '=' in left:
        name, _, left = (part.strip() for part in left.partition('='))
        name, left = (name, left) if left else (None, name)                    # NAME=,option=...
        path = _meant(left, into) if name else Path(left)
    options['named'] = bool(name)
    if path.is_dir():
        if name:
            raise Fault(f'{left} is a folder: its files keep their names. Name them one by one: {name}={left}/FILE')
        top, out = (Path(os.path.realpath(p)) for p in (path, into))
        found = [p for p in places.sounds_in(path) if top not in out.parents or out not in Path(os.path.realpath(p)).parents]          # what went into a folder in it is none of it
        if not found:
            raise Fault(f'{left} holds no sounds ({", ".join(samples.AUDIO)})')
        return [dict(_clip(p, None, options, _asked(p.name, token), library), of_a_folder=path) for p in found]
    if path.is_file():
        if path.suffix.lower() not in samples.AUDIO + samples.FILMED:
            raise Fault(f'{left}: not a sound this skill reads ({", ".join(samples.AUDIO)})')
        real, top = (Path(os.path.realpath(p)) for p in (path, into))
        ours = not name and top in real.parents and places.told(real, library['records'])                   # game/sounds/ui/open.wav into game/sounds is ui/open there
        return [_clip(path, name, options, _asked(path.name, token), library, of=real.relative_to(top).as_posix() if ours else None)]
    there = [] if name or places.wrong_name(left) else _standing_there(left, into)
    made = [p for p in there if places.told(p, library['records'])]
    if made:                                                               # ui/open may also be a recording's PACK/FILE: the folder's own comes first
        return [_clip(made[0], None, options, _asked(made[0].name, token), library, of=left)]
    if there and (options['takes'] or options['strikes']):                 # the game's own is read, and what is cut out of it has names of its own
        ending = there[0].suffix                                           # which is not theirs
        return [_clip(there[0], None, options, _asked(there[0].name, token), library, of=left[:-len(ending)] if left.lower().endswith(ending.lower()) else left)]
    if RECORDING.fullmatch(left):
        return [_from_library(left, name, options, _asked(left, token), library, ff)]
    if left.partition(',')[0] in {r.name for r in recipes.all_recipes()}:
        raise Fault(f"{left}: that is a recipe, and make takes it: {_command('make', token.strip(), '--into', into)}")
    if there:
        raise Fault(f"{there[0].name} in {into} was not made here, so it is never changed. A copy of it under another name can be: NAME={there[0].as_posix()}")
    if name and ',' in name:                                               # NAME,VALUE=... of a sound that no recipe made
        left = f"{name}={left}: {name.rpartition(',')[2].strip()} is nothing that a clip has"
    else:
        left = f"{left}: no such file{f', here or in {into}' if name else f', and no sound of that name in {into}'}"
    raise Fault(f"{left}. After a clip can come {', '.join(CLIP)}, each after a comma")


def _clip(path, name, options, asked, library, of=None, said=None):
    """A clip and what is to be done with it; `of`: the name in the folder by which it was called, to be changed where it stands; `said`: what its library says of it."""
    name, ending = _called(name or of) if name or of else (path.stem, None)
    if places.wrong_name(name):
        raise Fault(f"'{name}' cannot be a file's name here: {places.wrong_name(name)}. Give it another: NAME={path.name}")
    known = _origin(path, library, options, asked, said)
    if known.pop('clash', '') and not of:                                  # one that stands in the folder can be changed there
        raise Fault(f"{path.name}: {places.clashing(known['owed'])}")
    return {**options, 'path': path, 'name': name, 'ending': ending, 'clip': licences.one_line(path.name), 'asked': asked, 'credit': {}, 'owed': [], **known}


def _origin(path, library, options, asked, said=None):
    """What is known of a clip: what the record beside it says, when these commands made it, or a render's, an export's or a library's own, which `said` is where it was named by its name
    there. A candidate that goes into the game is the sound that was listened to: it is not cut again unless that is asked for, stays a loop or a soft sound, and brings along what it was
    made from and whom to credit, and so does one that was kept in a library; of one whose sound somebody has changed since, how it was made is not known any more. `sum`: its bytes as they
    were then, which are to be those that are used."""
    try:
        data = places._once_free(path.read_bytes)
    except OSError as error:                                               # another program holds it, say: told when it is to be cut, and the others go in
        return {'broken': f'it cannot be read ({error.strerror or error})'}
    given, known = options['given'], {'sum': hashlib.sha256(data).hexdigest()}
    try:
        said = said or places.answer(path, lambda: data, _records(library), library['held'], strict=True) or {}
    except (places.FolderError, samples.SampleError) as error:
        raise Fault(str(error)) from None
    lies, kept, set_down, same = said.get('lies'), said.get('row'), said.get('list') or {}, not said.get('changed')
    if lies and lies['sha256'] != known['sum']:                            # another program laid something else there since the library was asked
        return {'broken': 'it was changed while it was read: run this again'}
    known.update(clash=said.get('clash'), owed=said.get('owed', []), starred=said.get('starred'), **({'clip': f"{lies['library']}/{lies['file']}", 'of_library': True} if lies else {}))
    theirs = {k: lies[k] for k in (*places.CREDITED, 'from', 'was') if lies.get(k)} if lies else {}
    if not kept:
        round_it, by = set_down.get('loop', False) and not given & PARTS, {'by': set_down['by']} if set_down and same else {}
        also = [] if lies else [{k: rec[k] for k in ('clip', 'clip_sha256', *places.CREDITED, 'from', 'was') if rec.get(k)} for rec in (*known['owed'], *set_down.get('free', ()))]
        also += [] if lies else [{'clip': clip, 'from': text} for clip, text in said.get('words', ()) if clip not in [rec['clip'] for rec in also]]
        of = {'origin': {**by, 'also': set_down['also']}} if lies and set_down.get('also') else {}             # a design that was kept: the recordings in it, by their sums
        return {**known, 'credit': {**theirs, **by, **({'also': also} if also else {}), **of}, 'loop': options['loop'] or round_it, 'looped': round_it,
                'frames': set_down.get('frames') if same else None, 'changed': not same}
    gain, goes_round = kept.get('gain_db', 0.0), bool(kept.get('loop'))
    known.update(lies_in=tuple(kept.get('room') or ()) or None, kept=kept)
    known.update(loop=options['loop'] or goes_round and not given & {'takes', 'strikes', 'take'}, **({} if 'gain_db' in given else {'gain_db': gain, 'softer': max(-gain, 0)}))
    if not same:
        return {**known, 'changed': True, 'credit': {**{k: kept[k] for k in ('from',) if k in kept}, **({'also': places.whose(kept)} if known['owed'] or any(clip for clip, _ in said['words']) else {})}}
    first = made if (made := places.made_as(kept)) is not kept else {k: kept[k] for k in ('made', 'recipe', 'values', 'by', 'of', 'variant', 'slower', 'dry', 'clip', 'clip_sha256', 'asked', 'cut_s', 'parts', 'origin') if k in kept}
    if first.get('made') == 'recipe' and given & MOVED - ({'loop'} if goes_round else set()):
        first = dict(first, since=[*first.get('since', ()), asked])        # its values do not make what this is
    if lies and 'also' in kept:
        first = dict(first, also=kept['also'])
    return {**known, 'credit': dict(theirs or {k: kept[k] for k in ('from', *places.CREDITED, 'also', 'was') if k in kept}, origin=first), 'cut': not given & CUTS, 'looped': goes_round and not given & PARTS, 'frames': kept.get('frames')}


def _from_library(left, name, options, asked, library, ff):
    """A recording of the sample library, with what its licence asks; or how to get one of the release's that is not here."""
    pack, _, file = left.partition('/')
    held = samples.opened(library['path'], library['held'], ff) if library['path'] else samples.Library([])
    if (pack, file) in held.files and not fsd50k.withdrawn(pack, file):
        try:
            path, _ = held.checked(pack, file)
        except samples.SampleError as error:                               # said when it is to be cut: the others go in
            return {**options, 'path': held.path(pack, held.files[pack, file]), 'name': name or file, 'ending': None, 'clip': left, 'asked': asked, 'credit': {}, 'owed': [], 'broken': str(error)}
        return _clip(path, name or file, options, asked, library, said=places.in_library(held, (pack, file)))
    row = catalogue.listed().get((pack, file))
    if row is None or fsd50k.withdrawn(pack, file):
        raise Fault(f'{left}: no such file, and no recording of the library or of the release (sfx.py samples --find WORDS)')
    library.setdefault('missing', []).append(row)
    raise Fault(f'{left}: a recording of the release that is not on this computer ({fetch.total([row]) / 1e6:.1f} MB)')


def _nth(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _broken_off(long, there):
    return f'it breaks off: of its {long:.2f} s the first {there:.2f} are there. to={math.floor(100 * there) / 100:.2f} takes those'


def _cut(item, ff):
    """[(frames at 48 kHz, what was cut (seconds), how many frames at a rate, what to say)] of one clip: its takes, its loop, or the sound without its silence."""
    if item.get('parts'):
        return _joined(item, ff)
    if item.get('broken'):
        raise samples.SampleError(item['broken'])
    about, kind = {}, item['path'].suffix.lower()
    x, rate = samples.decode(item['path'], ff, about)
    if hashlib.sha256(item['path'].read_bytes()).hexdigest() != item['sum']:                 # what is known of it, whom to credit first of all, was said of another
        raise clips.ClipError('it was changed while it was read: run this again')
    if item.get('looped') and item.get('frames'):                          # Godot's file of a loop holds its first frame once more after its end
        x = x[:item['frames']]
    share, whole, there = samples.share(item['path']), len(x), len(x) / rate
    if not whole:
        raise clips.ClipError('it has a header and no sound after it')
    slack = 0.005 if share < 1 or kind == '.flac' else 0.01 * there + 0.1         # what a coder puts before a sound and after it
    said = 0 if kind == '.wav' else about.get('seconds') or 0
    long = said if said > there + slack else there / max(share, 1e-6)
    if long > there + slack and (item['to'] or math.inf) > there + 0.005:
        raise clips.ClipError(_broken_off(long, there))
    if rate < LEAST_RATE:
        raise clips.ClipError(f'at {rate} samples a second it is no sound')
    first = 0 if item['from'] is None else int(round(item['from'] * rate))
    last = whole if item['to'] is None else min(whole, int(round(item['to'] * rate)))
    if first >= last:
        raise clips.ClipError(f"from={item['from']:g} lies past its end ({whole / rate:.2f} s)")
    part = first > 0 or last < whole
    x, _ = clips.centred(x)
    noise = clips.ground(clips.rated(x, rate, RATE)) if part and not (item['loop'] or item['keep']) else None
    x, all_of_it = x[first:last], x
    if clips.silent(x):
        raise clips.ClipError('holds only silence')
    said = ['already distorted: its waves are cut off at full scale'] if measure.clipped(x) > 20 else []
    moved = item['semitones']
    if moved:
        said.append(f"played {abs(moved):g} semitone{'s' if abs(moved) != 1 else ''} {'higher' if moved > 0 else 'lower'}")

    def tuned(y):
        return clips.tuned(y, moved, item['loop']) if moved else y

    def made(y, words):
        """At its pitch, and as long as asked."""
        z, wanted = tuned(y), item['seconds'] or item['times'] and item['times'] * len(y) / RATE
        if not wanted:
            return clips.levelled(z), words
        z = clips.levelled(clips.lasting(z, max(1, int(round(wanted * RATE)))))
        return z, [*words, f"made {len(z) / RATE:.2f} s long{'' if moved else ' at its own pitch'}"]
    if item['loop']:
        y, faster = clips.carried_round(x, max(1, int(round(len(x) * RATE / rate)))), 2 ** (moved / 12)
        wanted = item['seconds'] or (item['times'] or 0) * len(y) / RATE
        long = int(round(wanted * faster * RATE))                          # of it as it lies there, before it is played at its pitch
        joined, off = item.get('looped') or clips.joins(y), RATE / 100 * faster             # a hundredth of a second, as it is heard
        meets, again = joined and not (long and abs(len(y) - long) > off), None
        if meets and not (item.get('looped') or item['keep']):
            again = clips.put_in_step(clips.rated(x, rate, RATE))
            if again and long and abs(len(again[0]) - long) > off:         # in step it is no longer as long as asked
                meets = again = None
        if meets and not again:
            frames = None if moved else lambda r, n=len(x): n if r == rate else max(1, int(round(n * r / rate)))
            beside = '' if item.get('looped') else clips.at_its_join(clips.rated(x, rate, RATE))
            return [(tuned(y), (first / rate, last / rate), frames, [*said, 'a loop that joined already' + (f'; {beside}' if beside else '')])]
        try:
            y, (start, end), words = again or clips.closed(clips.rated(x, rate, RATE), whole=item['keep'], long=long or None)
        except clips.TooShort as error:                                    # as it is, it may last longer than any loop that is cut out of it
            most = max(error.most, len(y)) if joined and len(y) < long and (item.get('looped') or item['keep'] or not clips.put_in_step(clips.rated(x, rate, RATE))) else error.most
            raise clips.ClipError(f'goes round for {math.floor(100 * most / RATE / faster) / 100:g} s at most, not {wanted:g}') from None
        words += '; its ends met as they were, out of step: loop,keep leaves it so' if again else ''
        asked = (last - first) / rate
        if not long and None not in (item['from'], item['to']) and 'faded into its start' in words and len(y) < (asked - 0.25) * RATE and clips.holds_one(all_of_it, rate, asked, item['keep']):
            words += f'; for a loop as long as that part: loop,seconds={asked / faster:.4g}, without from= and to='
        z = clips.carried_round(y, int(round(wanted * RATE))) if len(y) == long else tuned(y)                  # to the frame
        return [(clips.levelled(z, around=True), (first / rate + start / RATE, min(last / rate, first / rate + end / RATE)), None, [*said, words])]
    x = clips.rated(x, rate, RATE)
    noise, under, faster = noise or clips.ground(x), None, 2 ** (moved / 12)

    def cut_out(a, b):
        return clips.trimmed(x[a:b], inside=a > 0 or first > 0, of=noise, named=item['to'] is not None and b == len(x))

    def timed(a, b):
        """(how long what lies there lasts once it is cut out and at its pitch, when it is loudest)."""
        y = cut_out(a, b)[0]
        return len(y) / RATE / faster, clips.loudest(y) / RATE / faster
    if item['take']:
        one, many, softer = clips.nth(x, item['take'])
        parts, under = [one], [softer]
        said.append(f"the {_nth(item['take'])} of its {many} sounds")
    elif item['takes'] or item['strikes']:
        parts, words = clips.takes(x, item['strikes'] or (item['takes'] if item['takes'] is not True else None), single=bool(item['strikes']), start=first / rate, long=item['each'], timed=timed)
        said += [words] if words else []
    else:
        parts = [(0, len(x))]
        if item['from'] is None and item['to'] is None and not item['keep'] and not item.get('cut'):
            found = clips.takes(x)[0]
            if len(found) > 1:
                at = clips.where([(1000 * a / RATE, 1000 * b / RATE) for a, b in found])
                said.append(f'holds {len(found)} sounds with silence between them ({at}), kept as one: takes writes a file each, from= and to= cut one out')
            elif not item.get('round'):                                # a round of a loop is whole
                whole_of_it, after = cut_out(0, len(x))[1], found[0][0]
                starts = after + cut_out(after, len(x))[1]
                softer_by = clips.stands_over(x, whole_of_it, starts)
                if starts - whole_of_it > clips.FAINT_MS * RATE / 1000 and softer_by >= clips.FAINT_DB:          # it lies apart from the sound and is nothing beside it
                    parts = [(after, len(x))]
                    said.append(f'the {(starts - whole_of_it) / RATE:.2f} s before it, {softer_by:.0f} dB softer, left out: from={math.floor(100 * whole_of_it / RATE) / 100:.2f} has them')
    out = []
    under = under or (clips.softer(x, parts) if item['takes'] or item['strikes'] else [0] * len(parts))
    for (a, b), softer in zip(parts, under):
        y, start, end = (x, 0, len(x)) if item.get('cut') else cut_out(a, b)
        if not (part or item['keep'] or item['take'] or item['takes'] or item['strikes']) and max(a + start, b - a - end) > LATE_MS * RATE / 1000:
            rest = np.concatenate([x[:a + start], x[a + end:]])
            item['rest'] = 'silence' if clips.silent(rest) else f'under {math.ceil(20 * math.log10(float(np.max(np.abs(rest)))))} dB'
        words = []
        if item.get('round'):                                             # one round of a loop: it begins and ends in the middle of a wave
            y, fades = clips.eased(clips.whole(x, True, True)[0])
            words = [f'cut while it sounds: its last {fades:.2f} s fade out'] if fades else []
        elif item.get('cut'):                                             # once, when it came into the folder
            pass
        elif item['keep']:
            words = _kept(start / RATE, (len(x) - end) / RATE)
            fades = clips.eased(x)[1] if last < whole else 0
            words += [f'stops dead while it sounds: without keep its last {fades:.2f} s would fade out'] if fades else []
            y, start, end = clips.whole(x, first > 0, last < whole)
        elif a + end == len(x):
            soft, fades = clips.eased(y)
            if fades and last < whole:
                y, words = soft, [f'cut while it sounds: its last {fades:.2f} s fade out']
            elif fades and not clips.fades(x):                        # so in one recording of six, and in a chip's note, which ends so by design
                words = [f'still sounds where the clip ends: to={max(0.01, math.floor(100 * (last - 1) / rate) / 100):g} fades it out, loop makes it go round']
        if item['each']:
            most = int(item['each'][1] * faster * RATE)
            if len(y) > most:
                words.append(f"its end fades out: it goes on for {len(y) / RATE / faster:.2f} s in the clip")
                y, end = clips.ended(y, most), start + most
            elif len(y) < item['each'][0] * faster * RATE:                 # one that was asked for by its number
                words.append(f"lasts {len(y) / RATE / faster:.2f} s, not the {item['each'][0]:g} asked for")
        if softer >= clips.ASIDE_DB:
            words.append(f"{softer:.0f} dB softer in the clip than the loudest of these{': a bounce or an echo of it?' if item['take'] else ''}")
        waits, long_as_cut = 0 if item['keep'] or item.get('cut') or item.get('round') else clips.comes_late(y), len(y)
        y, words = made(y, words)
        if waits:
            goes_to = f',to={first / rate + (a + end) / RATE:.3f}' if last < whole or a + end < len(x) else ''
            without = f'from={first / rate + (a + start) / RATE + (waits - 3) / 1000:.3f}{goes_to}'
            heard = waits * len(y) / long_as_cut
            words.append(f'a softer start of {heard:.0f} ms {STRIKE}, part of the sound as a heel or a latch is ({without} leaves it out)' if waits <= clips.FAINT_MS
                         else f'a softer start of {heard / 1000:.2f} s {STRIKE}, as a creak or a breath is: {without} starts with the strike')
        out.append((y, (first / rate + (a + start) / RATE, first / rate + (a + end) / RATE), None, [*said, *words]))
    return out


def _source(item, cut):
    """What the record says of a clip: its name, its bytes and the part of it that was used."""
    return {'clip': item['clip'], 'asked': item['asked'], 'clip_sha256': item['sum'], 'cut_s': [round(t, 3) for t in cut], **item['credit']}


def _joined(item, ff):
    """[(one sound of several clips, what the record says of each, None, what to say)]. They come one after the other, or from their `at` on; each as loud as the
    others in the channels the sound will have, but those of one recording as loud against each other as they are in it."""
    cut, loud = [], {}
    for part in item['parts']:
        try:
            (x, used, frames, words), = _cut(part, ff)
        except (clips.ClipError, samples.SampleError) as error:
            raise clips.ClipError(f"{part['clip']}: {error}") from None
        one, words_too = clips.one_side(x)                                 # upside down on the other side it would be gone where both are one channel
        x = one if words_too or item['sides'] == 1 else x
        x = np.repeat(x, 2, axis=1) if x.shape[1] < item['sides'] else x
        cut.append((x, used, frames, [*words, words_too] if words_too else words))
        loud[part['path']] = max(loud.get(part['path'], -120.0), loudness.brief(x) or -120.0)
    laid, rows, said, end = [], [], [], 0
    for part, (x, used, _, words) in zip(item['parts'], cut):
        start = end if part['at'] is None else int(round(part['at'] * RATE))
        end = start + len(x)
        laid.append((start, x * 10 ** ((places.LEVEL - loud[part['path']] + part['gain_db']) / 20)))
        rows.append(dict(_source(part, used), at=round(start / RATE, 3), gain_db=part['gain_db']))
        said += [f"{part['clip']}: {word}" for word in words]
    y = np.zeros((max(start + len(x) for start, x in laid), item['sides']))
    for start, x in laid:
        y[start:start + len(x)] += x
    return [(y, rows, None, said)]


def _paths(item):
    return [part['path'] for part in item.get('parts') or [item]]


def _came_with(items, into, folders):
    """The texts named like a licence that came with clips from outside: a pack that was bought or found says there what it asks for. They are all that lie in one of
    `folders`, which were named; those from a clip's own folder up to the outermost of these; and where there are none but readmes, those of the next over them: `samples.OVER`
    at the most, or all below the folder one works in. Those over the folder the sounds go into are the game's own, and so are those in it."""
    found, held, here, out = {}, {}, Path.cwd(), Path(os.path.realpath(into))
    own = {at for path in (into, os.path.expanduser('~')) for at in places.up_to(path)}
    clips = [part['path'] for item in items for part in item.get('parts') or [item] if not part['credit'].keys() - {'from'}]
    holds, told = {at for path in clips for at in Path(os.path.realpath(path)).parents}, set()       # the folders with clips in them, and those of which a licence says what they ask
    for folder in folders:
        top = Path(os.path.realpath(folder))
        for at, _ in places.folders_in(os.path.abspath(folder)) if top in holds else ():
            real = top / at.relative_to(os.path.abspath(folder))
            if top in out.parents and out in (real, *real.parents):
                continue
            for p in samples.licence_texts(at):
                found[os.path.realpath(p)] = p.as_posix()
                if samples.names_a_licence(p.name):
                    told.add(next(over for over in (real, *real.parents) if over in holds))
    folders = {way for path in folders for way in places._ways(path)}
    for path in (way for clip in clips for way in reversed(places._ways(clip))):                      # as it is named, and where it truly lies
        up, asks = list(path.parents), any(at in told for at in Path(os.path.realpath(path)).parents)
        within = max((n + 1 for n, at in enumerate(up) if at in folders), default=0)
        for n, at in enumerate(up[:max(max(within, 1) + samples.OVER, up.index(here) if here in up else 0)]):
            if n >= within and (asks or at in own):
                break
            if at not in held:
                held[at] = samples.papers(at)
            for p in held[at]:
                found.setdefault(os.path.realpath(p), p.as_posix())
            asks = asks or any(samples.names_a_licence(p.name) for p in held[at])
    return sorted(found.values())


def _kept(before, after):
    """The silence that `keep` left round a sound, said when it is long enough to be waited for."""
    long = [f'{s:.2f} s {where} it' for s, where, least in ((before, 'before', LATE_MS / 1000), (after, 'after', LONG_AFTER)) if s >= least]
    return [f"{' and '.join(long)} of silence kept: without keep the silence goes, a slow start or end stays"] if long else []


def _no_room_for_it(item, asked, beside):
    """Why a clip cannot be laid in the room that is asked for, or ''. `beside`: the rooms that this one and those it is joined to lie in."""
    kept = item.get('kept')
    if not kept or not (another := _another_room(kept, asked)) and not (asked and asked[0] and item['lies_in'] == asked and beside != {asked}):
        return ''
    first, was = shelf.by_values(kept), places.made_as(kept)
    if not another:
        return f"it lies in that room already, and what it is joined to does not: name what it was made of instead ({licences.one_line(str(was.get('asked') or places.story(was)))})"
    lies = f'({_as_room(item["lies_in"])})' if item['lies_in'] else f"({first['recipe']} has one of its own)"
    instead = f"make NAME={item['clip'] if '/' in item['clip'] else item['path'].as_posix()} makes it anew in this one" if first else f"name what it was made of instead, with --replace ({licences.one_line(str(was.get('asked') or places.story(was)))})"
    return f'it lies in a room already {lies}, which cannot be taken out of it: {instead}'


def _in_its_place(item, into, read, even):
    """A clip that is the very file it would become: one these commands made is changed where it stands, and stays the kind of sound it is and as loud as it was. What
    is cut out of it takes its place only if it is asked for by its number: else it has names of its own, as each has where several are asked for, however many there are."""
    stands, many = not item.get('parts') and places._one_file(Path(into, item['name'] + item['path'].suffix), item['path']), item['strikes'] or item['takes']
    item['on'], item['numbered'] = item.get('named') and not stands, bool(many and (stands or many is not True and many > 1))
    if stands and not many and not item.get('of_a_folder') and (item['given'] or even) and (row := places.told(item['path'], read)):
        item.update(anew=True, seen=row.get('sha256'))


def cmd_fit(args):
    return _by_either(args, 'fit', args.clips)


def _fit(args, tokens, ff):
    """`fit` in the steps that `_as_one` takes."""
    items, faults, library = [], [], args.at_hand
    theirs = getattr(args, 'from_text', None)                              # `make` has none
    for token in tokens:
        try:
            items += _clips_of(token, library, ff, args.into)
        except (Fault, samples.SampleError) as error:
            faults.append(str(error))
    folders, faults = {item['of_a_folder'] for item in items if item.get('of_a_folder')}, list(dict.fromkeys(faults))
    alone = {path.resolve() for item in items if not item.get('of_a_folder') for path in _paths(item)}
    items = [item for item in items if not item.get('of_a_folder') or item['path'].resolve() not in alone]     # one named by itself is that, not the folder's
    if not items and not faults:
        faults.append('name at least one clip or folder of clips')
    for item in items:
        item['name'], item['lead'] = _inside(item['name'], args.into)
        _in_its_place(item, args.into, library['records'], args.even or args.room)
        parts, new = item.get('parts') or [item], args.room if args.room and args.room[0] else None
        lies = {part.get('lies_in') for part in parts}
        for part in parts:
            part['broken'] = part.get('broken') or _no_room_for_it(part, args.room, lies)
        item['laid'], item['room'] = None if new in lies else new, new or max(filter(None, lies), default=None)
        if args.even and 'gain_db' not in item['given']:
            item.update(gain_db=0.0, softer=0)
        if item.get('parts') and theirs and (why := _do_not_go_together(item['parts'], theirs)):
            faults.append(f"{item['asked']}: {why}. Join others, or put each in by itself")
    if not faults:
        faults = _twice([item['name'] for item in items]) + _unwritable(args, items, ff)
    if faults:
        if library.get('missing'):
            names = ' '.join(fetch.name_of(row) for row in library['missing'])
            where = f' --library "{args.library}"' if getattr(args, 'library', None) else ''
            faults.append(f'Ask the person first, saying how many and how large, then: sfx.py samples{where} --fetch {names}')
        return _faults(faults)
    notes, left = _said_inside(items, args.into), []
    more = args.even or args.level is not None or args.like is not None or args.format or args.target or theirs
    lie = [item for item in items if item.get('anew') and not item.get('broken') and args.room and (item['lies_in'] or (0.0, 0.0)) == args.room and not (item['given'] or more)]
    if lie:                                                                # nothing is to be done with these
        items = [item for item in items if not any(item is other for other in lie)]
        print(f"In {'that room already' if args.room[0] else 'no room'}, and left as {'it is' if len(lie) == 1 else 'they are'}: {_names([item['name'] for item in lie])}")
        if not items:
            return 0
    nobodys = [part for item in items for part in item.get('parts') or [item] if _nobodys(part)]
    for part in nobodys if theirs else ():                                 # it is of these; where there are none, of every one that is named
        part['credit'] = {**part['credit'], 'from': theirs}
    names = [n for item in items for n in ([item['name']] + _numbered(item['name'], MAX_TAKES, on=item['on']) if item['takes'] or item['strikes'] else [item['name']])]
    here, notes = yield {'names': names, 'items': items, 'apart': [path for item in items for path in _paths(item)], 'notes': notes}
    for room in {item['laid'] for item in items if item['laid']}:
        fx.one_room(*room)                                                 # before several ask for it at once

    def one(item):
        try:
            if item.get('parts'):
                item['sides'] = _form(args, here, item, item['name'], ff, [])['channels']
            parts = _cut(item, ff)
            names = _numbered(item['name'], len(parts), item['numbered'], item['on'])
            files = []
            for name, (x, cut, frames, said) in zip(names, parts):
                used = cut if item.get('parts') else [_source(item, cut)]
                row = {'made': 'clip', **(used[0] if not item.get('parts') else {'clip': item['clip'], 'asked': item['asked'], 'parts': used})}
                if theirs and not nobodys:
                    row['from'] = theirs
                if item['room']:
                    row['room'] = list(item['room'])
                most = int(round(item['each'][1] * RATE)) if item['each'] else len(x) if item['seconds'] or item['times'] else None
                f = _file(args, here, item, name, x, ff, notes, row, frames, item['laid'], most)
                f.update(said=[*said, *f['said']], anew=item.get('anew'), seen=item.get('seen'), softer=item.get('softer'), clip=item['clip'])
                f['of'] = ' + '.join(f"{one['clip']}, {one['cut_s'][0]:.2f}-{one['cut_s'][1]:.2f} s" + (f" at {one['at']:.2f}" if one.get('at') else '') for one in used) + (
                    f", the rest {item['rest']}" if item.get('rest') else '') + (f", made by {by['recipe']}" if (by := shelf.by_values(f['row'])) else '')
                files.append(f)
            return files
        except (clips.ClipError, samples.SampleError, ValueError, OSError) as error:
            why = str(error).removeprefix(f"{item['clip']}: ")
            left.append((item, why if item.get('parts') else why.removeprefix(f"{item['path'].name}: ")))
            return []
        except Exception as error:                                         # clips come from anywhere: a hundred good ones do not wait for an odd one
            left.append((item, f'something in it was not foreseen ({type(error).__name__}: {error})'))
            return []

    def made():
        left.clear()
        return [f for some in _all(one, items) for f in some]
    if files := (yield made):
        went = [item for item in items if not any(item is other for other, _ in left)]
        rows = [here.by_now(f['name'] + f['ext'], f['data']) or f['row'] for f in files]                   # with whom it was said to be by before, too
        owed = [(f['name'], rec) for f, row in zip(files, rows) for rec in places.owed(row)]
        if owed:
            print('To be credited: ' + '; '.join(dict.fromkeys(licences.credit(rec) for _, rec in owed)))
        if said := [one for row in rows for one in places.words(row) if one[1] != licences.one_line(theirs or '')]:
            print(f"What the person had said of them: {places.as_said(said)}")
        if changed := [one['clip'] for item in went for one in item.get('parts') or [item] if one.get('changed') and (one['owed'] or one['credit'].get('also') or one['credit'].get('from') and not theirs)]:
            print(f"Changed since they were written down, and taken to be by the same people still: {licences.one_line(', '.join(dict.fromkeys(changed)))}. "
                  'If one is another sound now, call it otherwise and run this again')
        its = [(item['name'], one['clip'], one.get('starred')) for item in went for one in item.get('parts') or [item] if one.get('of_library')]
        others = [(item['name'], item) for item in went if not (item.get('anew') or item.get('parts') or item.get('of_library'))]
        if (its or others) and (index := shelf.with_stars(library['path'], library['held']) or any(starred for _, _, starred in its) and samples.new_index()):              # one that is starred may be out of another
            themselves = shelf.starred_themselves([(name, item['sum']) for name, item in others], index)
            there = shelf.held_there(index, here.written_down().values())
            same, alike = shelf.starred_beside([(name, clip) for name, clip, starred in its if not starred], index, there)
            made = [(name, by['recipe']) for name, item in others if name not in dict(themselves) and (by := shelf.by_values(item.get('kept') or {}))]
            _tell_of_stars([*((name, clip) for name, clip, starred in its if starred), *themselves], same, alike + shelf.starred_like(made, index, there | {star for _, star in alike}), 'fit NAME=PACK/FILE --replace')
        asks = {}
        for name, rec in owed:
            for more in licences.conditions(rec['licence']):
                if more != 'attribution':                                      # which the credit is for
                    asks.setdefault(licences.one_line(f"{rec['licence']}: {licences.MEANING[more]}"), {})[name] = None
        for what, names in asks.items():
            print(f'{what} ({", ".join(names) if len(names) <= NAMED or len(names) < len(files) else f"all {len(names)}"})')
        if texts := _came_with(went, args.into, folders):
            print(f"Came with them: {licences.one_line(', '.join(texts))}. Tell the user what it asks of a game that uses these sounds (a credit, say)")
        nobody = list(dict.fromkeys(clip for row in rows for clip in places.unsaid(row)))                # each of them is told, or that it is every one
        if nobody:
            every = len(nobody) > NAMED and all(len(places.unsaid(row)) == len(row.get('parts') or [row]) for row in rows)
            print(f"Not on record: who made {f'any of these {len(nobody)} clips' if every else ', '.join(nobody)}. Ask the user; the same command again with --from TEXT writes it down")
    if left:
        print(f"Left out, {len(left)} of {len(items)} clips: " + '; '.join(sorted(f"{item['clip']}: {why}" for item, why in left)))
        return 1
    return 0


# ---- listen --------------------------------------------------------------------------------------------------------------------------------------------


def _to_hear(args):
    """What the page is to hold, for `listen.build`: folders and files, and sounds of the library under their names there, which the person's answer then has; and [(one whose file is gone, why it is
    left out)]."""
    if not (args.sounds or args.starred):
        raise Fault('listen: name what is to be heard: a folder, files or sounds of the library (PACK/FILE), or --starred')
    named = [name for name in args.sounds if not os.path.exists(name)]
    if not (named or args.starred):
        return args.sounds, []
    lib = _library(args, must_exist=False)
    index, out = samples.index_or_none(lib), []
    meant = shelf.meant(index)
    for name in args.sounds:
        try:
            out += meant(name)[0] if name in named else [name]
        except samples.SampleError as error:
            raise Fault(f'{name}: no such file or folder, and {error}') from None
    out += [f for f in index['files'] if args.starred and samples.is_starred(index, f)]
    if not out:
        raise Fault(f'Nothing is starred in the library at {lib}')
    out = [(lib / f['path'], f"{f['library']}/{f['file']}") if isinstance(f, dict) else f for f in out]
    gone = [f for f in out if isinstance(f, tuple) and not f[0].is_file()]
    return [f for f in out if f not in gone], [(name, 'its file is gone') for _, name in gone]


def cmd_listen(args):
    ok, ff = _ffmpeg(args, 'listen')
    if not ok:
        return 1
    try:
        sounds, gone = _to_hear(args)
        path, count, left = listen.build(sounds, args.output, ff, ask='' if args.starred else listen.ASK, since=samples.put_right_in(_library(args)))
        left += gone
    except (listen.ListenError, places.FolderError, samples.SampleError, Fault) as error:
        print(error)
        return 1
    print(f"{path}: a page with {count} sound{'s' if count != 1 else ''}. Open it for the person, or say where it is; what they mark on it they copy and paste to you")
    if sys.platform == 'linux' and not args.output:
        print('A browser installed as a snap, as Ubuntu has Firefox, cannot read files there: --output PAGE.html, in a folder of theirs, is for that')
    if left:
        print(licences.one_line(f"Left out, {len(left)}: " + '; '.join(f'{name}: {why}' for name, why in left)))
    return 0
