"""The samples command: the sample library, its search, time maps, strikes and imports, and the release's recordings fetched one at a time."""
import argparse
import contextlib
import functools
import json
import os
import re
import shlex
import sys
import textwrap
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import catalogue, denoise, fetch, fsd50k, licences, project, samples, shapes, shelf, spectrogram, wav
from .. import folder as places
from .common import EVENT_LEAD_S, EVENTS_SHOWN, FIND_SHOWN, Fault, _at_the_default, _ffmpeg, _library, _load_project, _only, _tokens

SETS_SHOWN, SET_NAMED = 3, 6        # after a search for cries: authors with several among those found, and how many of each are named
FIND_EACH = 10                      # recordings listed for each of several searches
HELD_AT_MOST = 200                  # whose files are read for what they hold where a program asks (--json): about a second for short ones, and five where they last a quarter of a minute
LIKED_SHOWN = 5                     # starred ones that hold only some of a search's words are named, no more of them than this


def _heard(args, name, ff, held):
    """(frames, rate) of a recording of the library, PACK/FILE; SampleError for one that is not there, with the command that fetches it when the
    release has it. `held` keeps the library for the next one."""
    lib, (pack, _, file) = _library(args, must_exist=False), name.partition('/')
    if 'library' not in held:
        held['library'] = samples.Library(lib, ff, option='--library') if (lib / samples.INDEX).is_file() else None
    library = held['library']
    row = catalogue.listed().get((pack, file))
    if row and not fetch.is_here(library, (pack, file)):
        default, there = _at_the_default([lib], [(pack, file)])
        if there:
            raise samples.SampleError(f'{name} is not in the library at {lib}, but the library at {default} holds it: ask again without --library')
        raise samples.SampleError(f"{name} is not on this computer ({catalogue.size_text(row['at'][2])} to fetch; ask the person first): "
                                  + _command(args, f'--fetch {name}'))
    library = library or samples.Library(lib, ff, option='--library')              # which says that it holds no such pack
    return samples.decode(library.checked(pack, file)[0], ff)


def _map(args, name, x, rate):
    """The time map of one recording (denoise.time_map), with its quietest stretch and that stretch's octave bands."""
    q0, q1, q_db = denoise.quietest(x, rate)
    return {'recording': name, 'seconds': round(len(x) / rate, 3), 'rate': rate,
            'quietest': {'start': q0, 'end': q1, 'rms_db': q_db, 'bands': denoise.bands(x, rate, q0, q1)},
            'events': denoise.events(x, rate), 'frames': denoise.time_map(x, rate, args.hop, args.start or 0.0, args.end)}


def _print_map(args, out):
    quietest, events = out['quietest'], out['events']
    print(f"{out['recording']}: {out['seconds']} s at {out['rate']} Hz. Quietest 0.3 s: {quietest['start']}-{quietest['end']} s at {quietest['rms_db']} dBFS RMS; its octave "
          'bands (dBFS RMS): ' + ', '.join(f'{k} Hz {v}' for k, v in quietest['bands'].items()))
    more = f', and {len(events) - EVENTS_SHOWN} more' if len(events) > EVENTS_SHOWN else ''
    print('Events: ' + (', '.join(f"{e['onset']:.2f} s ({e['db']:+.0f} dB)" for e in events[:EVENTS_SHOWN]) + more if events
                        else 'no clear strikes') + ' (level against the loudest moment; --events for their onsets and ends)')
    digits = 3 if args.hop < 0.01 else 2
    print('      t   rms dB  peak dB  centroid Hz  <150 Hz  pitch Hz (20-2000 Hz; - for none)')
    for r in out['frames']:
        print(f"{r['t']:7.{digits}f} {r['rms_db']:8.1f} {r['peak_db']:8.1f} {r['centroid_hz']:12d} {r['low_share']:8.2f} "
              f"{(format(r['pitch_hz'], '.0f') if r['pitch_hz'] else '-'):>9}  {'#' * max(0, int((r['rms_db'] + 60) / 2))}")
    print('The noise stretch of a sample layer ("denoise": {"noise": [start, end]}) must hold only noise.')


def _strikes(args, name, x, rate):
    """The strikes of one recording (denoise.events) and a take for each, ready to paste into a sample layer."""
    found = denoise.events(x, rate)
    if args.min_gap:
        found = denoise.spaced(found, args.min_gap)
    takes = [{'file': name.partition('/')[2], 'offset': round(max(0.0, e['onset'] - EVENT_LEAD_S), 3)} for e in found]
    if args.even:                       # each take brought to the level of the loudest strike
        loudest = max((e['db'] for e in found), default=0.0)
        for t, e in zip(takes, found):
            if round(loudest - e['db'], 1):
                t['gain_db'] = round(loudest - e['db'], 1)
    return {'recording': name, 'seconds': round(len(x) / rate, 3), 'events': found, 'takes': takes[:project.MAX_TAKES]}


def _print_strikes(args, out):
    found = out['events']
    print(f"{out['recording']}: {out['seconds']:.3f} s, {len(found)} event{'s' if len(found) != 1 else ''} "
          '(seconds; level against the loudest moment)')
    if not found:
        print('No clear strikes: a steady sound, or one that swells. --map shows its level over time.')
        return
    shown = (args.limit if args.limit is not None else EVENTS_SHOWN) or len(found)
    print('  onset    peak     end    level')
    for e in found[:shown]:
        print(f"{e['onset']:7.3f} {e['peak']:7.3f} {e['end']:7.3f} {e['db']:+6.1f} dB")
    if len(found) > shown:
        print(f'... the first {shown} of {len(found)} (--limit 0 lists all)')
    print(f"Takes starting just before each onset (a sample layer's \"file\", library {out['recording'].partition('/')[0]}):")
    paste = out['takes'][:shown]
    print(json.dumps(paste))
    if len(paste) < min(shown, len(found)):
        print(f'(the first {len(paste)} of {len(found)}: a layer holds at most {project.MAX_TAKES} takes)')


def _picture(args, name, x, rate):
    """A recording drawn (spectrogram.py) into --output, to look at before building on it."""
    out = Path(args.output or '.')
    out.mkdir(parents=True, exist_ok=True)
    png = out / f"{name.replace('/', '_', 1)}.spectrogram.png"
    return dict({'recording': name, 'picture': str(png)}, **spectrogram.write(x, png, rate))


def _print_picture(args, out):
    print(f"{out['picture']}: {out['seconds']} s, {out['column_ms']} ms a column, loudest at {out['peak_s']} s")


LOOKS = {'map': (_map, _print_map), 'events': (_strikes, _print_strikes), 'spectrogram': (_picture, _print_picture)}


def _looks(args, answers):
    """What --map, --events and --spectrogram ask for, printed or, for --json, added to `answers`: one recording after the other, in the order they are named. One of these
    without a name goes by those that the others name, and a recording that is not there keeps none of the others back."""
    asked = {option: getattr(args, option) for option in LOOKS if getattr(args, option) is not None}
    every = list(dict.fromkeys(name for names in asked.values() for name in names))
    say = functools.partial(print, file=sys.stderr if args.json else sys.stdout)
    if not every:
        say(f"samples: --{next(iter(asked))}: of which recording? Name it as a list does: --{next(iter(asked))} PACK/FILE")
        return 1
    ok, ff = _ffmpeg(args, 'samples')
    held, code = {}, 0 if ok else 1
    for name in every if ok else ():
        try:
            x, rate = _heard(args, name, ff, held)
            for option, names in asked.items():
                if not names or name in names:
                    make, show = LOOKS[option]
                    out = make(args, name, x, rate)
                    if args.json:
                        answers.append(out)
                    else:
                        show(args, out)
        except (samples.SampleError, OSError) as error:
            say(f'samples: {error}')
            code = 1
    if ok and not args.json and args.spectrogram is not None:
        print('Top: the level (the loudest millisecond marked white). Below: frequency on a log scale, 20 Hz at the bottom to '
              '20 kHz at the top, faint lines at 100 Hz, 1 kHz and 10 kHz; time to the right, a faint line every 0.1 s.')
    return code


def _inside(path, folder):
    """Whether `path` lies inside `folder` (neither need exist yet)."""
    path, folder = Path(path).resolve(), Path(folder).resolve()
    return folder in path.parents


def _release():
    """The release's recordings (catalogue.load); None, said on stderr, when this copy of the skill holds no list of them that can be used."""
    try:
        return catalogue.load()
    except samples.SampleError as error:
        print(f'samples: {error}', file=sys.stderr)
        return None


def _command(args, rest):
    """The samples command that goes on with this one's library."""
    return 'sfx.py samples ' + (f'--library "{args.library}" ' if args.library else '') + rest


def _for_a_terminal(lib, names):
    """The command that fetches `names`, in full, for a terminal the person opens: PowerShell on Windows, a POSIX shell elsewhere."""
    words = [sys.executable, str(Path(__file__).resolve().parents[2] / 'sfx.py'), 'samples', '--library', str(Path(lib).resolve()), '--fetch', *names]
    if os.name != 'nt':
        return shlex.join(words)
    quoted = [w if re.fullmatch(r'[\w.:\\/-]+', w) else f'"{w}"' for w in words]
    return ('' if quoted[0] == words[0] else '& ') + ' '.join(quoted)


def _fetch(args, lib):
    """Bring recordings of the release into the library: those named, and those a project plays that are not on this computer."""
    say = functools.partial(print, file=sys.stderr if args.json else sys.stdout, flush=True)        # at once: a command stopped by a time limit has said what came
    names, others = list(args.fetch or ()), []
    try:
        if args.fetch_project:
            proj = _load_project(args.fetch_project)
            proj = proj and _only(proj, args.sound, 'samples')
            if proj is None:
                return 1
            rows, others = fetch.lacking(proj, samples.Library(lib, option='--library') if (lib / samples.INDEX).is_file() else None, read=True)
            names += map(fetch.name_of, rows)
        got = fetch.fetch(names, lib, log=say, near=samples.default_library())
    except (samples.SampleError, OSError) as error:
        print(f'samples: {error}')
        if isinstance(error, fetch.Unreachable):
            print('If this program is kept from the network, the person can fetch them in a terminal of their own:')
            print('  ' + _for_a_terminal(lib, names))
        return 1
    if args.json:
        print(json.dumps(dict(got, others=[f'{pack}/{file}' for pack, file in others]), indent=1))
        return 0
    n, here = len(got['fetched']), len(got['here'])
    if n:
        print(f"{n} recording{'s' if n != 1 else ''} fetched into {lib}" + (f', {here} more were there' if here else '') + ' (CC0: no credit needed)')
    if n or got['copied']:
        _print_use()
    elif not others:
        print(f'every recording asked for is in {lib}: nothing to fetch')
    if others:
        print(fetch.not_the_releases(others))
    return 0


def _ways_in(args, lib, release):
    """What can be done with no library: search the release's recordings and fetch a few, import them all, or import a person's own."""
    if release:
        average = catalogue.size_text(sum(r['at'][2] for r in release['files']) / max(len(release['files']), 1))
        print(f"{len(release['files']):,} field recordings (FSD50K's, CC0: no credit needed) can be searched now, with nothing downloaded:")
        print('  ' + _command(args, '--find "wood door" --passing') + ': the best matches, each with its size (--labels: the classes they carry)')
        print('  ' + _command(args, '--fetch PACK/FILE [PACK/FILE ...]') + ': fetches the ones you choose, on average '
              f'{average} each (ask the person first, saying how many and how large)')
    print(f'The library is {lib} (--library FOLDER, or ${samples.DEFAULT_LIBRARY_ENV}, to use another); it holds nothing yet. '
          'Two more ways to fill it:')
    print(f'  FSD50K ({fsd50k.PAGE}): all {fsd50k.RELEASE_RECORDINGS:,} screened CC0 recordings in 190 labelled classes at once, from '
          "this project's release. Fetch and import (ask the person first: a 2.9 GB download, 4.3 GB once imported, about 7.2 GB until the "
          'archives are removed): ' + _command(args, '--download-fsd50k DATA_FOLDER') + '. With --source zenodo, a whole set of the dataset instead: '
          f'--set eval ({fsd50k.CC0_COUNTS["eval"]:,} CC0 recordings, 6.3 GB) or --set dev ({fsd50k.CC0_COUNTS["dev"]:,}, 18.4 GB).')
    print("  Sounds the person has (their own recordings, a library they downloaded or bought, the game's sounds): "
          + _command(args, '--add FOLDER_OR_ZIP') + ' [--licence own|CC0-1.0|...] [--author NAME] [--page URL]. Nothing '
          'is imported until the person names the licence: without --licence it prints the licence text that came '
          'with them, to show the person.')


def _marked(files, lib):
    """The library's recordings with `gone` on each whose file is not there any more."""
    return [dict(f, gone=True) if f.get('path') and not (lib / f['path']).is_file() else f for f in files]


def _to_have(f, places):
    """What it takes to have a recording on this computer, or '' for one that is. `places`: where the release holds those of the library."""
    if f.get('gone'):
        again = (places or {}).get((f['library'], f['file']))
        return 'its file is gone' + (f'; {catalogue.size_text(again[2])} to fetch it again' if again else '')
    if f.get('held_at'):
        return 'on this computer already'
    return f"{catalogue.size_text(f['at'][2])} to fetch" if 'at' in f else ''


def _wants_ffmpeg(f, lib):
    """Whether a recording that is on this computer is one that only FFmpeg reads: any but a WAV, and a WAV that is compressed."""
    try:
        return bool(f.get('path')) and not (f['path'].endswith('.wav') and wav.info(lib / f['path']))
    except ValueError:
        return True
    except OSError:
        return False


def _shape(f, lib, ff):
    """What a recording of the library holds, from its file; None where that cannot be read (it is gone, or needs an FFmpeg that is not there), and of a long one, which is music or speech."""
    try:
        return None if f['seconds'] > places.LONGEST_S else shapes.read(*samples.decode(lib / f['path'], ff))
    except (KeyError, OSError, ValueError, samples.SampleError):
        return None


def _held(args, files, lib, most=None):
    """What each of these recordings holds, in words (shapes.said): as the list that comes with the skill has it, or as the files say of the first `most` (FIND_SHOWN) that it does not tell of;
    '' for the others, and how many those are."""
    told = [catalogue.shape(f) for f in files]
    left = [i for i, f in enumerate(files) if told[i] is None and f.get('path') and 'at' not in f]
    read = left[:most or FIND_SHOWN]
    with contextlib.redirect_stdout(sys.stderr if args.json else sys.stdout):
        ff = _ffmpeg(args, 'samples')[1] if any(_wants_ffmpeg(files[i], lib) for i in read) else None
    with ThreadPoolExecutor(max_workers=4) as pool:
        for i, shape in zip(read, list(pool.map(lambda i: _shape(files[i], lib, ff), read))):
            told[i] = shape
    return [shapes.said(shape) for shape in told], len(left) - len(read)


def _print_rows(args, files, text, lib, places=None, packs=None):
    """A line for each recording, with what it holds (_held); one that is not on the computer ends with what fetching it takes (_to_have). One of the library `lib`, whose `packs` these are,
    says whether the person starred it or put it there, and its licence where its pack has another."""
    held, left = _held(args, files, lib)
    for f, holds in zip(files, held):
        line = f"  {f['library']}/{f['file']}  {f['seconds']:.2f} s {'mono' if f['channels'] == 1 else 'stereo'}"
        if packs:
            line += ', starred' if samples.is_starred({'packs': packs}, f) else ', kept by the person' if samples.is_own(f) else ''
            line += f", made by {row['recipe']}" if (row := shelf.by_values(f.get('record') or {})) else ''
        if f.get('title'):
            m = f.get('measures', {})
            by = f" by {fsd50k.author_of(f['library'], f['author'])}" if f.get('author') else ''
            by += f", {f['licence']}" if packs and f.get('licence', packs[f['library']]['licence']) != packs[f['library']]['licence'] else ''
            line += (f"  '{f['title'][:60]}'{by} [{', '.join([*f.get('own_tags', []), *f.get('labels', [])][:4])}] peak {m.get('peak_db')} dB, "
                     f"range {m.get('range_db')} dB, {'; '.join(f['screen']) if f.get('screen') else 'passes'}")
            via = samples.matched_tags(f, text) if text else []
            if via:
                line += f" (by its tag{'s' if len(via) > 1 else ''} {', '.join(via[:3])})"
        if 'matched_words' in f:
            line += f" (holds only: {', '.join(f['matched_words'])})"
        print(licences.one_line('; '.join(filter(None, (line, holds, _to_have(f, places))))))
        if f.get('author_note'):
            print(licences.one_line(f"      author's note (read and respect it before use): {f['author_note']}"))
    if left:
        print(f'What it holds is told of the first {FIND_SHOWN} whose files have to be read for that, not of {left} more')


def _liked(index, files):
    """A line that names the starred ones among `files` that hold some of a search's words and are not in its list, or none."""
    left = [f for f in files if 'matched_words' in f and samples.is_starred(index, f)]
    if left:
        print(licences.one_line('Starred, with some of these words: ' + ', '.join(f"{f['library']}/{f['file']} ({' '.join(f['matched_words'])})" for f in left[:LIKED_SHOWN])
                                + (f' and {len(left) - LIKED_SHOWN} more' if len(left) > LIKED_SHOWN else '')))


def _named(text):
    """The names that a search went by, as a line gives them: 'boot step' or 'footstep wood'."""
    return ' or '.join(f"'{name}'" for name in samples.names_in(text)) or f"'{text}'"


def _count(files, shown, text, more=''):
    """How many recordings a search found, those holding only some of its words apart."""
    some = sum(1 for f in files if 'matched_words' in f)
    every = len(files) - some
    return (f"{every}{more} recording{'s match' if every != 1 else ' matches'} {_named(text)}" + (f', and {some} more hold some of its words (marked)' if some else '')
            + (f' (the best {shown} shown; --limit 0 lists all)' if shown < len(files) else ''))


def _none_has(index, away, text, found):
    """A line that names the words of a search which no recording has, here or in the release: a list of what is near does not say so, and they were searched for again."""
    whole = {f.get('sought', text.strip()) for f in found if 'matched_words' not in f}
    left = [name for name in samples.names_in(text) if name not in whole]
    if found and left and (none := samples.held_by_none(index, index['files'] + away, left)):
        print(f"No title, tag or class here has the word {', '.join(none[:-1])}{' or ' if none[1:] else ''}{none[-1]}: a search for {'them' if none[1:] else 'it'} again finds nothing")


def _here(files):
    """What follows the count of the recordings a search found in the library: that a layer can play them as they are."""
    gone, (they, them) = sum('gone' in f for f in files), ('It is', 'it as it is') if len(files) == 1 else ('They are', 'them as they are')
    return (f'. {they} on this computer already: a layer plays {them}, nothing to fetch' if files else '') + (f" but {gone} whose file{'s are' if gone > 1 else ' is'} gone" if gone else '')


def _print_sets(files, text, places=None):
    """After a search for cries, which of a character come from one animal or one person: the authors with several among those found, first those whose titles say
    most of what was searched for, each recording with what fetching it takes, since it need not be among those shown."""
    whole = [f for f in files if 'matched_words' not in f]
    cries = [f for f in whole if samples.is_cry(f)]
    if 2 * len(cries) <= len(whole):                     # a search for something else
        return
    by = {}
    for f in cries:
        by.setdefault(f.get('author'), []).append(f)
    sets = sorted(([who, mine] for who, mine in by.items() if who and len(mine) > 1), key=lambda pair: (-sum(samples.titled(f, text) for f in pair[1]), -len(pair[1])))[:SETS_SHOWN]
    print('Cries of one animal or one person sound like one character: several out of one recording (its line says how many it holds), or several by one author whose titles go '
          'together and name the cries you need; what they lack, from another recording of its kind at the same height' + (':' if sets else ' (none of these authors has two)'))
    for who, mine in sets:
        named = [f"{f['library']}/{f['file']} '{f.get('title', '')[:40]}'" + (f' ({takes})' if takes else '') for f in mine[:SET_NAMED] for takes in [_to_have(f, places)]]
        print(licences.one_line(f"  by {fsd50k.author_of(next((f['library'] for f in mine if f['library'] in fsd50k.PACKS), ''), who)}: " + ', '.join(named)
                                + (f' and {len(mine) - SET_NAMED} more' if len(mine) > SET_NAMED else '')
                                + ('' if any(samples.titled(f, text) for f in mine) else f"; found by their tags: none of these titles says {_named(text)}")))


def _to_fetch(f):
    """A recording that is not on the computer, as --json gives it."""
    return dict({k: v for k, v in f.items() if k != 'at'}, bytes_to_fetch=f['at'][2])


def _listings(args, lib, answers):
    """One listing, or one for each `--find`, what to do with them said once; for --json they are added to `answers`. A search that cannot be read keeps none of the others back."""
    say = functools.partial(print, file=sys.stderr if args.json else sys.stdout)
    if args.starred:
        args.find = [args.starred, *(args.find or [])]
    texts = [text for text in args.find or [None] if text is None or _readable(text, say)]
    if not texts or args.find and not all([_readable(text, say) for text in args.exclude or ()]):
        return 1
    through = _to_search(args, lib, answers, say)
    if isinstance(through, int):
        return through
    for i, text in enumerate(texts):
        if len(texts) > 1 and not args.json:
            print(f"{chr(10) if i else ''}'{text}':")
        answer = _listing(args, lib, text, through, FIND_EACH if len(texts) > 1 else FIND_SHOWN)
        if args.json:
            answers.append({'find': text, **answer} if len(args.find or ()) > 1 else answer)
    if not args.json:
        _print_use()
    return 1 if len(texts) < len(args.find or ()) else 0


def _print_use():
    """What to do with recordings that a search has listed, or a fetch has brought."""
    print("Into a game's folder: sfx.py fit NAME=PACK/FILE --into FOLDER. After the file: ,strikes=3 where its line counts strikes, ,takes=3 where it counts sounds (the first three it "
          'names, a file each: step1=PACK/FILE,strikes=3 writes step1, step2 and step3), ,each=0.2-0.5 (how long each lasts), ,from=0.4,to=1.9 (a part, in seconds), ,loop (goes round) or ,loop,seconds=12 (one that long). The lines are read '
          'off the sounds: choose by them, no look into one is needed first')
    print('In a design, a layer plays one: {"type": "sample", "library": PACK, "file": NAME} (or "file": [NAME, ...], a take per variant); samples --events PACK/FILE gives its strikes as '
          'takes to paste, --map PACK/FILE draws it over time')


def _readable(text, say):
    """Whether a search can go by `text`; of a name in it that has nothing to go by it says so."""
    names = samples.names_in(text)
    for name in [name for name in map(str.strip, text.split(',')) if name and not samples.searchable(name)] or ([] if names else [text]):
        say(f"samples: '{name}' holds no letters A-Z or digits to search by{', so it is left out' if names else ''}. Names, titles, tags and labels are "
            'matched by those, so search in English, for example --find "wood door"')
    return bool(names)


def _to_search(args, lib, answers, say):
    """What a listing goes through: (the library's index, the release's list or None, those of its recordings that the library does not hold, the library in its usual place where this is another,
    which of them that one holds, all that is in the library, starred or not). Or, where that is all there is to say (nothing held, nothing starred, the classes), the command's exit code."""
    held = (lib / samples.INDEX).is_file()
    try:
        index = samples.offered(samples.load_index(lib)) if held else samples.new_index()
    except samples.SampleError as error:
        say(f'samples: {error}')
        return 1
    every, only = index['files'], args.starred is not None   # what the person has starred, and nothing else
    if only and not args.json and not any(samples.is_starred(index, f) for f in index['files']):
        print(f'Nothing is starred in the library at {lib}: --star PACK/FILE puts a star on a sound that the person likes, and a search names it first')
        return 0
    if only:
        index = dict(index, files=[f for f in index['files'] if samples.is_starred(index, f)])
    release = None if only else _release()
    if not held and not args.labels and args.find is None:
        if args.json:                    # a caller reading JSON gets an empty library's; the person gets the ways in on stderr
            answers.append({'packs': {}, 'files': [], 'matched': 0, 'some_words': []})
            say(f'samples: no library at {lib}; sfx.py samples without --json says how to fill one')
        else:
            _ways_in(args, lib, release)
        return 0
    if not held and release is None:
        say(f'samples: no library at {lib}, and nothing else to search')
        return 1
    away = catalogue.absent(index) if release else []
    default, there = _at_the_default([lib], [(f['library'], f['file']) for f in away]) if args.library else (None, set())
    if args.labels:
        classes = samples.labels({'files': index['files'] + ([] if args.json else away)}, passing=args.passing)
        if args.json:                    # what reads it counts what is there to play
            answers.append(classes)
            if away:
                say(f'samples: {len(away):,} more recordings of the release are not in this library, and not counted: --labels without --json counts them')
        else:
            print(f'{len(classes)} classes (how many recordings carry each' + (f'; {len(away) - len(there):,} of the recordings are not on this computer yet' if len(away) > len(there) else '')
                  + '); search them with --find:')
            print(textwrap.fill(licences.one_line(', '.join(f'{name} {count}' for name, count in classes.items())), 118))
        return 0
    return index, release, away, default, there, every


def _listing(args, lib, text, through, most):
    """What `samples` lists: the library's recordings, or those that hold the words of `text`; and beside them the release's recordings that
    the library does not hold, which the list that comes with the skill tells of. `most` of them unless --limit says it. For --json it gives the answer instead."""
    (index, release, away, default, there, every), only = through, args.starred is not None
    how = dict(passing=args.passing, exclude=args.exclude or (), min_seconds=args.min_seconds, max_seconds=args.max_seconds, project=Path.cwd().name)
    files = [f for f in index['files'] if not (args.passing and samples.screened(index, f))] if text is None else samples.find(index, text, **how)
    more = catalogue.find(index, text, **how) if text is not None and away else []
    more = [dict(f, held_at=str(default)) if (f['library'], f['file']) in there and fetch.beside(f, default) is not None else f for f in more]
    summary = text is None and not args.json and args.limit is None and not only
    if only and text is None and not args.json:          # a starred pack is told of in one line
        files = [f for f in files if f.get('starred')]
    limit = args.limit if args.limit is not None else (most if (text or only) and not args.json else 0)
    files = files if summary else _marked(files, lib)
    shown, more_shown = ([] if summary else rows[:limit] if limit else rows for rows in (files, more))
    if args.json:                        # files and matched hold every word, as before; those holding some of them come apart
        held = [_held(args, rows, lib, HELD_AT_MOST) for rows in (shown, more_shown)]
        shown, more_shown = ([dict(f, holds=holds or None) for f, holds in zip(rows, its)] for rows, (its, _) in zip((shown, more_shown), held))
        if left := sum(n for _, n in held):
            print(f'holds is null for {left} more: the files of the first {HELD_AT_MOST} are read for that; --limit N lists fewer', file=sys.stderr)
        out = {'packs': index['packs'], 'files': [f for f in shown if 'matched_words' not in f], 'matched': sum('matched_words' not in f for f in files),
               'some_words': [f for f in shown if 'matched_words' in f]}
        return dict(out, to_fetch=[_to_fetch(f) for f in more_shown]) if text is not None else out
    named = {f['library'] for f in shown}
    under, makers = {pack_id: Counter() for pack_id in index['packs']}, {pack_id: set() for pack_id in index['packs']}
    for f in every:                                             # a sound may have a licence of its own, and be by somebody else, whichever of them are listed here
        under[f['library']][f.get('licence', index['packs'][f['library']]['licence'])] += 1
        makers[f['library']].add(f.get('author', index['packs'][f['library']].get('author')) or '')
    for pack_id, pack in sorted(index['packs'].items()):        # beside single sounds only the packs with something among them whose licence asks for something
        held = under[pack_id] or Counter([pack['licence']])
        if not text and (pack.get('starred') or not only) or pack_id in named and any(map(licences.conditions, held)):
            asks = '; '.join(f"{licence}: {', '.join(licences.conditions(licence)) or 'no credit needed'}" + (f' ({n} of them)' if len(held) > 1 else '') for licence, n in held.most_common())
            theirs = pack.get('author') if pack_id in fsd50k.PACKS or not makers[pack_id] else next(iter(makers[pack_id])) if len(makers[pack_id]) == 1 else ''          # whose all of it is
            print(licences.one_line(f"{pack_id}: {pack['title']}" + (f" by {theirs}" if theirs else '') + f" ({asks}), {pack['files']} files" + ', starred' * bool(pack.get('starred'))))
    places = {(r['library'], r['file']): r['at'] for r in release['files']} if release else None
    _print_rows(args, shown, text, lib, places, index['packs'])
    if only and len(shown) < len(files):
        print(f'{len(files)} of them, the first {len(shown)} shown; --limit 0 lists all')
    if summary:
        liked = sum(samples.is_starred(index, f) for f in files)
        print(f"{len(files)} recording{'s' if len(files) != 1 else ''} in all" + (f', {liked} of them starred (--starred)' if liked else '') + ". Search them with --find WORDS, see the classes they are "
              'labelled with by --labels, or list them with --limit N (0 for all)')
        if len(away) > len(there):
            print(f"{len(away) - len(there):,} more of this project's release are not on this computer: --find shows them too, and --fetch brings the ones you choose")
    here = (lib / samples.INDEX).is_file()
    if text and (here or not more):
        print(_count(files, len(shown), text) + _here(files))
        _liked(index, files[len(shown):])
    if more:
        known = sum('held_at' in f for f in more)
        print((f'Not in the library at {lib}' if known else 'Not on this computer yet') + ": recordings of this project's release (CC0: no credit needed), each fetched on its own")
        _print_rows(args, more_shown, text, lib)
        print(_count(more, len(more_shown), text, ' more' if here else ''))
        if known:
            print(f'The library at {default} holds {known} of them already: ask again without --library')
        if not all('held_at' in f for f in more_shown):
            print(f'Fetch the ones you choose into {lib} (ask the person first, saying how many and how large): ' + _command(args, '--fetch PACK/FILE [PACK/FILE ...]'))
    if text:
        if not only:
            _none_has(index, away, text, files + more)
        _print_sets(files + more, text, places)


def _print_back(n):
    """What an import says of recordings the library knew whose files were gone."""
    if n:
        print(f"  {n} recording{'s whose files were gone are' if n > 1 else ' whose file was gone is'} back")


def _add(args, lib, sources, star=False):
    """Puts sounds that the person has into the library and says what became of them: (1 where one was refused, the names that they have there)."""
    ok, ff = _ffmpeg(args, 'samples')
    if not ok:
        return 1, []
    status, names = 0, []
    for source in sources:
        try:
            r = samples.add(source, lib, licence=args.licence, pack=args.pack, title=args.title,
                            author=args.author, page=args.page, ffmpeg=ff,
                            confirm_licence=args.confirm_licence, tags=shelf.words(args.tags or ''), star=star)
        except (samples.SampleError, OSError) as error:
            print(f'{licences.one_line(Path(source).name)}: not imported: {error}')
            status = 1
            continue
        names += r['names']
        if star and r['duplicates'] and not (r['added'] or any(r[k] for k in ('against', 'unsaid', 'near', 'restored', 'since', 'skipped'))):
            continue                                                       # it is there already: that it is starred is said at the end
        asks, under = ', '.join(r['conditions']) or 'nothing (no credit needed)', f"licence {r['licence']} ({r['licence_status']})"
        kept = f"{len(r['kept'])} of them keep{'s' if len(r['kept']) == 1 else ''} what {samples.OWN_RECORD} says:"
        print(f"{r['pack']}: {r['added']} recordings added ({r['files']} in the pack, {r['passing']} pass every screen)"
              + (f", {under}; it asks: {asks}" * bool(r['added']) if not r['kept'] else f"; {r['named']} of them under {under}, which asks: {asks}, but {kept}" if r['named'] else f"; {kept}"))
        for line in r['kept'][:samples.QUOTED_LINES]:
            print(f'    {line}')
        if len(r['kept']) > samples.QUOTED_LINES:
            print(f"    ... and {len(r['kept']) - samples.QUOTED_LINES} more, each as it says there")
        if r['kept']:
            print('  in all ' + ', '.join(f"{n} under {licence} ({', '.join(licences.conditions(licence)) or 'no credit needed'})" for licence, n in r['under'].most_common()))
        for words, rels in list(r['words'].items())[:samples.QUOTED_LINES]:
            print(licences.one_line(f'  said of {samples._some(rels)} before, in the person\'s own words: "{words}"'))
        if r['against']:
            *lines, ask = samples.against_said(r['against'])
            print('\n'.join([*(f'  left out {line}' for line in lines), f'    {ask}']))
        if r['unsaid']:
            print(f"  not on record: who made {samples.who_made(r['unsaid'], r['sounds'])}. By the person's word alone: {r['licence']}")
        if r['near']:
            print(f"  not read: {licences.one_line(', '.join(r['near']))}. If it is about these sounds and says other than {r['licence']}, read it to the person")
        _print_back(r['restored'])
        if r['duplicates']:
            print(f"  {r['duplicates']} duplicates of recordings already in the library were left out"
                  + (f", and stay as they are there, credited to {', '.join(r['stay'])}" if r['stay'] else ''))
        for name, words in list(r['since'].items())[:samples.QUOTED_LINES]:
            print(licences.one_line(f'  {name} was there already; what the person has said of it since is written down there too: "{words}"'))
        for rel, why in r['skipped']:
            print(licences.one_line(f'  left out {rel}: {why}'))
        _put_right(r['along'], r['others'])
        if r['reasons']:
            print('  screens: ' + ', '.join(f'{k} {v}' for k, v in sorted(r['reasons'].items())))
        if few := r['nameless']:
            print(licences.one_line(f"  {len(few)} of them no search finds by what {'it is' if len(few) == 1 else 'they are'}: {samples._some(few, 6)}. Give {'it' if len(few) == 1 else 'them'} words in English, from what "
                                    'the name says in its own language or from what the person says: ' + _command(args, f'--tag "{few[0]}=wooden door, slow creak"') + ' (many: one a line in a file, --list FILE)'))
    print(f'library: {lib}')
    return status, names


def _said(names, why, what):
    """What came of a command for the sounds that it names; the exit code."""
    for name, reason in why.items():
        print(licences.one_line(f'{name}: {reason}'))
    if names:
        print(licences.one_line(f'{what}: ' + ', '.join(names[:samples.QUOTED_LINES]) + (f' and {len(names) - samples.QUOTED_LINES} more' if len(names) > samples.QUOTED_LINES else '')))
    return 1 if why else 0


def _star(args, lib):
    """--star and --unstar: the person's mark on what they like, by its name in the library, or by its file, which goes in first."""
    status, names = 0, list(args.star or ())
    if names:
        index = samples.index_or_none(lib)
        known = {*index['packs'], *(f"{f['library']}/{f['file']}" for f in index['files'])}
        folders, files = ([name for name in names if name not in known and there(name)] for there in (os.path.isdir, os.path.isfile))
        for name in folders:
            print(f'{licences.one_line(name)}: a folder: --add "{name}" --star puts in what is in it and stars all of that')
        code, done = _add(args, lib, files, star=True) if files else (0, [])
        rest = [name for name in names if name not in folders + files]
        more, why = shelf.star(lib, rest) if rest else ([], {})
        status = max(code, bool(folders or len(done) < len(files)), _said(list(dict.fromkeys([*done, *more])), why, 'starred'))
    if args.unstar:
        status = max(status, _said(*shelf.star(lib, args.unstar, on=False), 'not starred any more'))
    return int(status)


def _tag(args, lib):
    """--tag: SOUND=WORDS for each, a word that stands behind a space with those before it; SOUND= takes them away."""
    asked, given, wrong = [], [], {}
    for token in _tokens(args, args.tag or ()):
        name, mark, words = token.rpartition('=')
        if mark:
            asked.append([name, words])
        elif asked:
            asked[-1][1] += f' {token}'
        else:
            raise Fault(f'{licences.one_line(token)}: SOUND=WORDS is asked for here, "first-game/door=wooden, slow creak" for one')
    if not asked:
        raise Fault('--tag takes SOUND=WORDS, "first-game/door=wooden, slow creak" for one, or --list FILE with one a line')
    for name, words in asked:
        try:
            given.append((name, shelf.words(words)))
        except samples.SampleError as error:
            wrong[name] = str(error)
    done, why = shelf.tag(lib, given)
    for row in done[:samples.QUOTED_LINES]:
        words = [word for k in ('own_tags', 'tags', 'labels') for word in row.get(k, ())]
        print(licences.one_line(f"{row['library']}/{row['file']} '{row.get('title', '')}': found by its name and " + (', '.join(words) or 'nothing else')))
    if len(done) > samples.QUOTED_LINES:
        print(f'and {len(done) - samples.QUOTED_LINES} more')
    return _said([], {**wrong, **why}, '')


def _put_right(done, others):
    """Says what was put right in the library, and what it lies in beside others."""
    for name, changes in done:
        print(licences.one_line(f'{name}: ' + ('; '.join(f"{what} {was or 'nobody' if what == 'author' else was or 'none'} -> {now or 'none'}" for what, (was, now) in changes.items()) or 'it says so already')))
    if others:
        print(licences.one_line(f"In it too, and as before: {samples._some(others, samples.QUOTED_LINES)}. Put {'this one' if len(others) == 1 else 'each'} right by --change as well"))
    if any(changes for _, changes in done):
        print('A game or a render that has one of them keeps what it wrote down, until the same command is run there again')


def _change(args, lib):
    """--change: whose a sound of the person's is, put right."""
    done, why, others = shelf.change(lib, args.change, confirmed=args.confirm_licence, title=args.title, author=args.author, licence=args.licence, page=args.page)
    _put_right(done, others)
    return _said([], why, '')


def _drop(args, lib):
    """--drop: out of the library, into its trash."""
    done, why = shelf.drop(lib, args.drop)
    code = _said([name for name, _ in done], why, 'taken out')
    for name, at in [one for one in done if one[1]][:1]:
        back = f'--fetch {name}' if tuple(name.split('/')) in catalogue.listed() else f'--add "{at}"'
        print(f'Nothing is deleted: the files lie in {lib / samples.TRASH}. This puts one back, as it was and under its name: {_command(args, back)}')
    return code


def cmd_samples(args):
    lib = _library(args, must_exist=False)
    args.find = [' '.join(words) for words in args.find] if args.find else None                     # which may stand without quotes
    args.starred, args.tags = (words if words is None else ' '.join(words) for words in (args.starred, args.tags))
    if args.sound and not args.fetch_project:
        print('samples: --sound goes with --fetch-project')
        return 1
    if args.fetch or args.fetch_project:
        code = _fetch(args, lib)
        args.star = args.star or (args.fetch if args.star == [] else None)
        return code or args.star and _star(args, lib) or 0
    if args.download_fsd50k:
        if not args.download_only or _inside(args.download_fsd50k, lib):
            samples.made(lib)              # before the download, which would make it as its own folder's parent and leave out the .gdignore
        from_release = args.source == 'release' or (args.source is None and bool(fsd50k.RELEASE_URL))
        try:
            if from_release:
                got = fsd50k.download_packs(args.download_fsd50k)
                print(f"FSD50K packs: {len(got['parts'])} parts in {args.download_fsd50k}, checked against their "
                      'SHA-256 sums')
            else:
                fsd50k.download(args.download_fsd50k, args.set)
                print(f'FSD50K {args.set} set: all files in {args.download_fsd50k}, checked against their MD5 sums')
        except (fsd50k.FSD50KError, samples.SampleError, OSError) as error:
            print(f'samples: {error}')
            return 1
        if args.download_only:
            return 0
        args.add_fsd50k = args.download_fsd50k
    if args.add_fsd50k and args.source != 'zenodo' and (Path(args.add_fsd50k) / fsd50k.PACK_INDEX).is_file():
        try:
            r = fsd50k.add_packs(args.add_fsd50k, lib)
        except (fsd50k.FSD50KError, samples.SampleError, OSError) as error:
            print(f'samples: {error}')
            return 1
        print(f"FSD50K packs ({', '.join(r['packs'])}): {r['files']} recordings, {r['added']} of them new, in "
              f"{r['folder']}")
        _print_back(r['restored'])
        return 0
    if args.add_fsd50k:
        try:
            r = fsd50k.add(args.add_fsd50k, lib, args.set, check_md5=not args.no_md5_check)
        except (fsd50k.FSD50KError, samples.SampleError, OSError) as error:
            print(f'samples: {error}')
            return 1
        print(f"{r['pack']}: {r['status']}, {r['files']} CC0 recordings ({r['passing']} pass every screen) in "
              f"{r['folder']}")
        _print_back(r.get('restored', 0))
        if r.get('gone'):
            print(f"  {r['gone']} recording{'s whose files are gone stay' if r['gone'] > 1 else ' whose file is gone stays'} so: no audio archive of the set in "
                  f"{args.add_fsd50k} holds {'them' if r['gone'] > 1 else 'it'}")
        return 0
    if args.star == [] and not args.add:
        print('samples: name what to star: PACK/FILE, a pack or a sound file; with --add, all that goes in is starred')
        return 1
    if args.change and (args.add or not any(value is not None for value in (args.title, args.author, args.licence, args.page))):
        print('samples: --change says what is to be so now: --title, --author, --licence or --page, which with --add are of what goes in, so give that by itself')
        return 1
    status = 0
    try:
        if args.add:
            status, names = _add(args, lib, args.add, star=args.star == [])
            if args.star == [] and names:
                print(f'starred: all {len(names)}' if len(names) > 1 else f'starred: {names[0]}')
        for asked, do in ((args.star or args.unstar, _star), (tagged := args.tag is not None or args.list, _tag), (args.change, _change), (args.drop, _drop)):
            if asked:
                status = max(status, do(args, lib))
    except (samples.SampleError, Fault) as error:
        print(f'samples: {error}')
        return 1
    if args.add or args.star or args.unstar or tagged or args.change or args.drop:
        return status
    looks, answers = any(getattr(args, option) is not None for option in LOOKS), []
    if args.find or args.starred is not None or args.labels or not looks:
        status = _listings(args, lib, answers)
    if looks:
        status = max(status, _looks(args, answers))
    if answers:                         # --json: one is given as it is, several as a list
        print(json.dumps(answers[0] if len(answers) == 1 else answers, indent=1))
    return status
