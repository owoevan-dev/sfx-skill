"""The samples command: the sample library, its search, time maps, strikes and imports, and the release's recordings fetched one at a time."""
import argparse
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

from .. import RATE, catalogue, clips, denoise, fetch, fsd50k, licences, project, samples, spectrogram, wav
from .. import folder as places
from .common import FIND_SHOWN, EVENTS_SHOWN, EVENT_LEAD_S, _at_the_default, _ffmpeg, _library, _load_project, _only

SETS_SHOWN, SET_NAMED = 3, 6        # after a search for cries: authors with several among those found, and how many of each are named
HELD_SHOWN = 12                     # the sounds of a recording that holds no more than this are listed, each with its time
FIND_EACH = 10                      # recordings listed for each of several searches


def _heard(args, name, ff):
    """(frames, rate) of a recording of the library, PACK/FILE; SampleError for one that is not there, with the command that fetches it when the
    release has it."""
    lib, (pack, _, file) = _library(args, must_exist=False), name.partition('/')
    library = samples.Library(lib, ff, option='--library') if (lib / samples.INDEX).is_file() else None
    row = catalogue.listed().get((pack, file))
    if row and not fetch.is_here(library, (pack, file)):
        default, held = _at_the_default([lib], [(pack, file)])
        if held:
            raise samples.SampleError(f'{name} is not in the library at {lib}, but the library at {default} holds it: ask again without --library')
        raise samples.SampleError(f"{name} is not on this computer ({catalogue.size_text(row['at'][2])} to fetch; ask the person first): "
                                  + _command(args, f'--fetch {name}'))
    library = library or samples.Library(lib, ff, option='--library')              # which says that it holds no such pack
    return samples.decode(library.checked(pack, file)[0], ff)


def _samples_map(args):
    """The time map of one recording (denoise.time_map), with its quietest stretch and that stretch's octave bands."""
    ok, ff = _ffmpeg(args, 'samples')
    if not ok:
        return 1
    try:
        x, rate = _heard(args, args.map, ff)
    except (samples.SampleError, OSError) as error:
        print(f'samples: {error}')
        return 1
    rows = denoise.time_map(x, rate, args.hop, args.start or 0.0, args.end)
    events = denoise.events(x, rate)
    q0, q1, q_db = denoise.quietest(x, rate)
    out = {'recording': args.map, 'seconds': round(len(x) / rate, 3), 'rate': rate,
           'quietest': {'start': q0, 'end': q1, 'rms_db': q_db, 'bands': denoise.bands(x, rate, q0, q1)},
           'events': events, 'frames': rows}
    if args.json:
        print(json.dumps(out, indent=1))
        return 0
    print(f"{args.map}: {out['seconds']} s at {rate} Hz. Quietest 0.3 s: {q0}-{q1} s at {q_db} dBFS RMS; its octave "
          'bands (dBFS RMS): ' + ', '.join(f'{k} Hz {v}' for k, v in out['quietest']['bands'].items()))
    more = f', and {len(events) - EVENTS_SHOWN} more' if len(events) > EVENTS_SHOWN else ''
    print('Events: ' + (', '.join(f"{e['onset']:.2f} s ({e['db']:+.0f} dB)" for e in events[:EVENTS_SHOWN]) + more if events
                        else 'no clear strikes') + ' (level against the loudest moment; --events for their onsets and ends)')
    digits = 3 if args.hop < 0.01 else 2
    print('      t   rms dB  peak dB  centroid Hz  <150 Hz  pitch Hz (20-2000 Hz; - for none)')
    for r in rows:
        print(f"{r['t']:7.{digits}f} {r['rms_db']:8.1f} {r['peak_db']:8.1f} {r['centroid_hz']:12d} {r['low_share']:8.2f} "
              f"{(format(r['pitch_hz'], '.0f') if r['pitch_hz'] else '-'):>9}  {'#' * max(0, int((r['rms_db'] + 60) / 2))}")
    print('The noise stretch of a sample layer ("denoise": {"noise": [start, end]}) must hold only noise.')
    return 0


def _samples_spectrograms(args):
    """Draw recordings of the library (spectrogram.py) into --output, to look at before building on them."""
    ok, ff = _ffmpeg(args, 'samples')
    if not ok:
        return 1
    out = Path(args.output or '.')
    try:
        for name in args.spectrogram:
            pack, _, file = name.partition('/')
            x, rate = _heard(args, name, ff)
            out.mkdir(parents=True, exist_ok=True)
            png = out / f'{pack}_{file}.spectrogram.png'
            scale = spectrogram.write(x, png, rate)
            print(f"{png}: {scale['seconds']} s, {scale['column_ms']} ms a column, loudest at {scale['peak_s']} s")
    except (samples.SampleError, OSError) as error:
        print(f'samples: {error}')
        return 1
    print('Top: the level (the loudest millisecond marked white). Below: frequency on a log scale, 20 Hz at the bottom to '
          '20 kHz at the top, faint lines at 100 Hz, 1 kHz and 10 kHz; time to the right, a faint line every 0.1 s.')
    return 0


def _samples_events(args):
    """The strikes of one recording (denoise.events) and a take for each, ready to paste into a sample layer."""
    ok, ff = _ffmpeg(args, 'samples')
    if not ok:
        return 1
    try:
        pack, _, name = args.events.partition('/')
        x, rate = _heard(args, args.events, ff)
    except (samples.SampleError, OSError) as error:
        print(f'samples: {error}')
        return 1
    found = denoise.events(x, rate)
    if args.min_gap:
        found = denoise.spaced(found, args.min_gap)
    takes = [{'file': name, 'offset': round(max(0.0, e['onset'] - EVENT_LEAD_S), 3)} for e in found]
    if args.even:                       # each take brought to the level of the loudest strike
        loudest = max((e['db'] for e in found), default=0.0)
        for t, e in zip(takes, found):
            if round(loudest - e['db'], 1):
                t['gain_db'] = round(loudest - e['db'], 1)
    if args.json:
        print(json.dumps({'recording': args.events, 'seconds': round(len(x) / rate, 3), 'events': found,
                          'takes': takes[:project.MAX_TAKES]}, indent=1))
        return 0
    print(f"{args.events}: {len(x) / rate:.3f} s, {len(found)} event{'s' if len(found) != 1 else ''} "
          '(seconds; level against the loudest moment)')
    if not found:
        print('No clear strikes: a steady sound, or one that swells. --map shows its level over time.')
        return 0
    shown = (args.limit if args.limit is not None else EVENTS_SHOWN) or len(found)
    print('  onset    peak     end    level')
    for e in found[:shown]:
        print(f"{e['onset']:7.3f} {e['peak']:7.3f} {e['end']:7.3f} {e['db']:+6.1f} dB")
    if len(found) > shown:
        print(f'... the first {shown} of {len(found)} (--limit 0 lists all)')
    print(f'Takes starting just before each onset (a sample layer\'s "file", library {pack}):')
    paste = takes[:min(shown, project.MAX_TAKES)]
    print(json.dumps(paste))
    if len(paste) < len(takes):
        print(f'(the first {len(paste)} of {len(takes)}: a layer holds at most {project.MAX_TAKES} takes)')
    return 0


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
        print('See where the sound lies in one before building on it: ' + _command(args, '--events PACK/FILE') + ' (its strikes, as takes to paste) or '
              '--map PACK/FILE (its level over time)')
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


def _holds(f, lib, ff):
    """What `fit NAME=PACK/FILE,takes=N` can choose from in a recording that is on this computer, or ''."""
    try:
        if f['seconds'] > places.LONGEST_S:
            return ''
        x, rate = samples.decode(lib / f['path'], ff)
        x = clips.rated(clips.centred(x)[0], rate, RATE)
        held, apart, single = clips.counted(x)
    except (KeyError, OSError, ValueError, samples.SampleError):         # not here, or FFmpeg is not, which has to read it
        return ''
    if len(held) < 2:
        return ''
    parted, (where, each) = apart > 1, (f", at {' '.join(f'{a:.2f}-{b:.2f}' for a, b in some)} s" if len(some) <= HELD_SHOWN else '' for some in (held, single))
    if single and (parted or len(single) != len(held)):                    # steps, or a laugh, which is one sound: whoever asks says which
        what = f'holds {len(single)} strikes in {apart} runs with silence between them' if parted else f'{len(single)} strikes and no silence between them'
        return f"; {what} (strikes=N for single ones{'' if len(single) == len(held) else f'; take=N counts {len(held)}, those close together as one'}){each}"
    what = f'holds {len(held)} sounds' if parted else f'{len(held)} strikes and no silence between them'       # which a rain is as well as a quick walk
    if where:
        return f'; {what}{where}'
    low, high = (f'{pick(b - a for a, b in held):.2f}' for pick in (min, max))
    return f"; {what}{'' if not parted else f' of {low} s' if low == high else f' of {low} to {high} s'}"


def _print_rows(files, text, places=None, lib=None, ff=None, packs=None):
    """A line for each recording; one that is not on the computer ends with what fetching it takes (_to_have), one that is in `lib` with how many sounds it holds. One that is
    under another licence than its pack, of the library's `packs`, says which."""
    looked = files[:FIND_SHOWN] if lib and text else []
    with ThreadPoolExecutor(max_workers=4) as pool:
        holds = list(pool.map(lambda f: _holds(f, lib, ff), looked)) + [''] * (len(files) - len(looked))
    for f, more in zip(files, holds):
        line = f"  {f['library']}/{f['file']}  {f['seconds']:.2f} s {'mono' if f['channels'] == 1 else 'stereo'}"
        if f.get('title'):
            m = f.get('measures', {})
            by = f" by {fsd50k.author_of(f['library'], f['author'])}" if f.get('author') else ''
            by += f", {f['licence']}" if packs and f.get('licence', packs[f['library']]['licence']) != packs[f['library']]['licence'] else ''
            line += (f"  '{f['title'][:60]}'{by} [{', '.join(f.get('labels', [])[:4])}] peak {m.get('peak_db')} dB, "
                     f"range {m.get('range_db')} dB, {'; '.join(f['screen']) if f.get('screen') else 'passes'}")
            via = samples.matched_tags(f, text) if text else []
            if via:
                line += f" (by its tag{'s' if len(via) > 1 else ''} {', '.join(via[:3])})"
        if 'matched_words' in f:
            line += f" (holds only: {', '.join(f['matched_words'])})"
        takes = _to_have(f, places)
        print(licences.one_line(line + (f'; {takes}' if takes else more)))
        if f.get('author_note'):
            print(licences.one_line(f"      author's note (read and respect it before use): {f['author_note']}"))
    if looked and len(files) > len(looked):
        print(f'How many sounds each holds is told of the first {len(looked)}')


def _count(files, shown, text, more=''):
    """How many recordings a search found, those holding only some of its words apart."""
    some = sum(1 for f in files if 'matched_words' in f)
    every = len(files) - some
    return (f"{every}{more} recording{'s' if every != 1 else ''} match '{text}'" + (f', and {some} more hold some of its words (marked)' if some else '')
            + (f' (the best {shown} shown; --limit 0 lists all)' if shown < len(files) else ''))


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
    print('Cries of one animal or one person sound like one character: several out of one recording (--events PACK/FILE), or several by one author whose titles go '
          'together and name the cries you need; what they lack, from another recording of its kind at the same height' + (':' if sets else ' (none of these authors has two)'))
    for who, mine in sets:
        named = [f"{f['library']}/{f['file']} '{f.get('title', '')[:40]}'" + (f' ({takes})' if takes else '') for f in mine[:SET_NAMED] for takes in [_to_have(f, places)]]
        print(licences.one_line(f"  by {fsd50k.author_of(next((f['library'] for f in mine if f['library'] in fsd50k.PACKS), ''), who)}: " + ', '.join(named)
                                + (f' and {len(mine) - SET_NAMED} more' if len(mine) > SET_NAMED else '')
                                + ('' if any(samples.titled(f, text) for f in mine) else f"; found by their tags: none of these titles says '{text}'")))


def _to_fetch(f):
    """A recording that is not on the computer, as --json gives it."""
    return dict({k: v for k, v in f.items() if k != 'at'}, bytes_to_fetch=f['at'][2])


def _listings(args, lib):
    """One listing, or one for each `--find`, what to do with them said once."""
    texts = args.find or [None]
    if len(texts) > 1 and args.json:                                      # one answer for a program to read
        print(f"samples: with --json only the last search is answered: '{texts[-1]}'", file=sys.stderr)
        texts = texts[-1:]
    if not all(map(_readable, [*texts, *(args.exclude or ())] if args.find else [])):
        return 1
    for i, text in enumerate(texts):
        if len(texts) > 1:
            print(f"{chr(10) if i else ''}'{text}':")
        code = _listing(argparse.Namespace(**dict(vars(args), find=text)), lib, FIND_EACH if len(texts) > 1 else FIND_SHOWN, last=i == len(texts) - 1)
        if code:
            return code
    return 0


def _readable(text):
    if not samples.searchable(text):
        print(f"samples: '{text}' holds no letters A-Z or digits to search by. Names, titles, tags and labels are "
              'matched by those, so search in English, for example --find "wood door"')
        return False
    return True


def _listing(args, lib, most, last):
    """What `samples` lists: the library's recordings, those a search finds or the classes; and beside them the release's recordings that
    the library does not hold, which the list that comes with the skill tells of. `most` of them unless --limit says it; `last`: nothing comes after it."""
    held = (lib / samples.INDEX).is_file()
    try:
        index = samples.offered(samples.load_index(lib)) if held else samples.new_index()
    except samples.SampleError as error:
        print(f'samples: {error}')
        return 1
    release = _release()
    if not held and not args.labels and args.find is None:
        if args.json:                    # a caller reading JSON gets an empty library's; the person gets the ways in on stderr
            print(json.dumps({'packs': {}, 'files': [], 'matched': 0, 'some_words': []}, indent=1))
            print(f'samples: no library at {lib}; sfx.py samples without --json says how to fill one', file=sys.stderr)
        else:
            _ways_in(args, lib, release)
        return 0
    if not held and release is None:
        print(f'samples: no library at {lib}, and nothing else to search')
        return 1
    away = catalogue.absent(index) if release else []
    default, there = _at_the_default([lib], [(f['library'], f['file']) for f in away]) if args.library else (None, set())
    if args.labels:
        classes = samples.labels({'files': index['files'] + ([] if args.json else away)}, passing=args.passing)
        if args.json:                    # what reads it counts what is there to play
            print(json.dumps(classes, indent=1))
            if away:
                print(f'samples: {len(away):,} more recordings of the release are not in this library, and not counted: --labels without --json counts them', file=sys.stderr)
        else:
            print(f'{len(classes)} classes (how many recordings carry each' + (f'; {len(away) - len(there):,} of the recordings are not on this computer yet' if len(away) > len(there) else '')
                  + '); search them with --find:')
            print(textwrap.fill(licences.one_line(', '.join(f'{name} {count}' for name, count in classes.items())), 118))
        return 0
    how = dict(passing=args.passing, exclude=args.exclude or (), min_seconds=args.min_seconds, max_seconds=args.max_seconds, project=Path.cwd().name)
    files = [f for f in index['files'] if not (args.passing and f.get('screen'))] if args.find is None else samples.find(index, args.find, **how)
    more = catalogue.find(index, args.find, **how) if args.find is not None and away else []
    more = [dict(f, held_at=str(default)) if (f['library'], f['file']) in there and fetch.beside(f, default) is not None else f for f in more]
    summary = args.find is None and not args.json and args.limit is None
    limit = args.limit if args.limit is not None else (most if args.find and not args.json else 0)
    files = files if summary else _marked(files, lib)
    shown, more_shown = ([] if summary else rows[:limit] if limit else rows for rows in (files, more))
    if args.json:                        # files and matched hold every word, as before; those holding some of them come apart
        out = {'packs': index['packs'], 'files': [f for f in shown if 'matched_words' not in f], 'matched': sum('matched_words' not in f for f in files),
               'some_words': [f for f in shown if 'matched_words' in f]}
        if args.find is not None:
            out['to_fetch'] = [_to_fetch(f) for f in more_shown]
        print(json.dumps(out, indent=1))
        return 0
    named = {f['library'] for f in shown} if args.find else set(index['packs'])
    under = {pack_id: Counter() for pack_id in index['packs']}
    for f in index['files']:                                    # a sound may have a licence of its own
        under[f['library']][f.get('licence', index['packs'][f['library']]['licence'])] += 1
    for pack_id, pack in sorted(index['packs'].items()):        # a search names only the packs with something in them whose licence asks for something
        held = under[pack_id] or Counter([pack['licence']])
        if pack_id in named and (not args.find or any(map(licences.conditions, held))):
            asks = '; '.join(f"{licence}: {', '.join(licences.conditions(licence)) or 'no credit needed'}" + (f' ({n} of them)' if len(held) > 1 else '') for licence, n in held.most_common())
            print(licences.one_line(f"{pack_id}: {pack['title']}" + (f" by {pack['author']}" if pack.get('author') else '') + f" ({asks}), {pack['files']} files"))
    places = {(r['library'], r['file']): r['at'] for r in release['files']} if release else None
    ff = _ffmpeg(args, 'samples')[1] if args.find and any(_wants_ffmpeg(f, lib) for f in shown) else None
    _print_rows(shown, args.find, places, lib, ff, index['packs'])
    if summary:
        print(f"{len(files)} recording{'s' if len(files) != 1 else ''} in all. Search them with --find WORDS, see the classes they are "
              'labelled with by --labels, or list them with --limit N (0 for all)')
        if len(away) > len(there):
            print(f"{len(away) - len(there):,} more of this project's release are not on this computer: --find shows them too, and --fetch brings the ones you choose")
    if args.find and (held or not more):
        print(_count(files, len(shown), args.find) + _here(files))
    if more:
        known = sum('held_at' in f for f in more)
        print((f'Not in the library at {lib}' if known else 'Not on this computer yet') + ": recordings of this project's release (CC0: no credit needed), each fetched on its own")
        _print_rows(more_shown, args.find)
        print(_count(more, len(more_shown), args.find, ' more' if held else ''))
        if known:
            print(f'The library at {default} holds {known} of them already: ask again without --library')
        if not all('held_at' in f for f in more_shown):
            print(f'Fetch the ones you choose into {lib} (ask the person first, saying how many and how large): ' + _command(args, '--fetch PACK/FILE [PACK/FILE ...]'))
    if args.find:
        _print_sets(files + more, args.find, places)
    if not last:
        return 0
    print("Into a game's folder: sfx.py fit NAME=PACK/FILE --into FOLDER; after the file ,takes=4 (four of the sounds it holds, each printed with its shape), "
          ',take=2 (the second), ,from=0.4,to=1.9 (a part, in seconds) or ,loop. samples --map PACK/FILE draws one over time')
    print('In a design, a layer plays one: {"type": "sample", "library": PACK, "file": NAME} (or "file": [NAME, ...], a take per '
          'variant)')
    return 0


def _print_back(n):
    """What an import says of recordings the library knew whose files were gone."""
    if n:
        print(f"  {n} recording{'s whose files were gone are' if n > 1 else ' whose file was gone is'} back")


def cmd_samples(args):
    lib = _library(args, must_exist=False)
    if args.sound and not args.fetch_project:
        print('samples: --sound goes with --fetch-project')
        return 1
    if args.fetch or args.fetch_project:
        return _fetch(args, lib)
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
    if args.add:
        ok, ff = _ffmpeg(args, 'samples')
        if not ok:
            return 1
        status = 0
        for source in args.add:
            try:
                r = samples.add(source, lib, licence=args.licence, pack=args.pack, title=args.title,
                                author=args.author, page=args.page, ffmpeg=ff,
                                confirm_licence=args.confirm_licence)
            except (samples.SampleError, OSError) as error:
                print(f'{licences.one_line(Path(source).name)}: not imported: {error}')
                status = 1
                continue
            asks = ', '.join(r['conditions']) or 'nothing (no credit needed)'
            print(f"{r['pack']}: {r['added']} recordings added ({r['files']} in the pack, {r['passing']} pass every "
                  f"screen), licence {r['licence']} ({r['licence_status']}); it asks: {asks}"
                  + (f", but {len(r['kept'])} of them keep{'s' if len(r['kept']) == 1 else ''} what {samples.OWN_RECORD} says:" if r['kept'] else ''))
            for line in r['kept'][:samples.QUOTED_LINES]:
                print(f'    {line}')
            if len(r['kept']) > samples.QUOTED_LINES:
                print(f"    ... and {len(r['kept']) - samples.QUOTED_LINES} more, each as it says there")
            if r['unsaid']:
                print(f"  not on record: who made {samples.who_made(r['unsaid'], r['sounds'])}. By the person's word alone: {r['licence']}")
            if r['near']:
                print(f"  not read: {licences.one_line(', '.join(r['near']))}. If it is about these sounds and says other than {r['licence']}, read it to the person")
            _print_back(r['restored'])
            if r['duplicates']:
                print(f"  {r['duplicates']} duplicates of recordings already in the library were left out"
                      + (f", and stay as they are there, credited to {', '.join(r['stay'])}" if r['stay'] else ''))
            for rel, why in r['skipped']:
                print(licences.one_line(f'  left out {rel}: {why}'))
            if r['reasons']:
                print('  screens: ' + ', '.join(f'{k} {v}' for k, v in sorted(r['reasons'].items())))
        print(f'library: {lib}')
        return status
    if args.map:
        return _samples_map(args)
    if args.events:
        return _samples_events(args)
    if args.spectrogram:
        return _samples_spectrograms(args)
    return _listings(args, lib)
