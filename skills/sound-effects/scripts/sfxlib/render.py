"""A render: every variant of every sound synthesized, levelled as a set, written as 48 kHz 24-bit masters, measured.

The folder holds master/<sound>_<nn>.wav (nn from 01), resolved.json (every value each file was made from: the
parameters drawn, the layers and chain, the seed and the gain), check.json (check.py), audition.html (audition.py),
files.json (each file with its size and SHA-256) and report.json (a summary). A render never writes into a folder that already holds files."""
import hashlib
import json
import math
import time
from pathlib import Path

import numpy as np

from . import (VERSION, RATE, audition, babble, blips, catalogue, check, dsp, dynamics, fetch, instruments, level, licences, loudness, measure,
               rounds, surge, surgefx, synth, variants, voice, wav)
from . import ffmpeg as finder
from .samples import Library as SampleLibrary, SampleError


MISSING_SHOWN = 6                # of the recordings a render lacks, by name


class RenderError(Exception):
    """The render cannot start or finish."""


class RecordingsMissing(RenderError):
    """The project plays recordings of this project's release that are not on this computer, or not in the libraries at `folders` where the caller named
    some: `rows`, the list's entries of them (fetch.py brings them)."""

    def __init__(self, rows, others=(), folders=()):
        self.rows, self.others, self.folders = rows, others, folders
        super().__init__(self.told())

    def told(self, held=(), near=None):
        """What is missing, with the size of what is to be fetched: not of those the library at `near` holds (`held`, their (pack, file)), which a fetch copies."""
        rows, one = self.rows, len(self.rows) == 1
        names, away = [fetch.name_of(r) for r in rows], [r for r in rows if (r['library'], r['file']) not in held]
        where = f"in the sample library at {', '.join(map(str, self.folders))}" if self.folders else 'on this computer'
        size = f'{catalogue.size_text(fetch.total(away))} to fetch from its release' if away else 'nothing to fetch'
        if held and near:
            size += f"; {len(held)} of them {'is' if len(held) == 1 else 'are'} in the library at {near} and {'is' if len(held) == 1 else 'are'} copied from there"
        return (f"{len(rows)} recording{'' if one else 's'} this project plays {'is' if one else 'are'} not {where} ({size}): {', '.join(names[:MISSING_SHOWN])}"
                + (f' and {len(names) - MISSING_SHOWN} more' if len(names) > MISSING_SHOWN else '')
                + (f'. {fetch.not_the_releases(self.others)}' if self.others else ''))


def file_key(sound_id, variant):
    return f'{sound_id}_{variant + 1:02d}'


def _write_json(path, data):
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + '\n', encoding='utf-8', newline='\n')


def files_record(folder):
    """[{'path', 'bytes', 'sha256'}] for every file under folder except files.json, sorted."""
    out = []
    for p in sorted(Path(folder).rglob('*')):
        if p.is_file() and p.name != 'files.json':
            data = p.read_bytes()
            out.append({'path': p.relative_to(folder).as_posix(), 'bytes': len(data),
                        'sha256': hashlib.sha256(data).hexdigest()})
    return out


def refresh_listing(folder, names):
    """files.json with the entries of the files `names` brought up to date and nothing else: a file someone added to the
    folder or changed by hand stays as it was listed, so that `clean` leaves it alone."""
    path = Path(folder) / 'files.json'
    if not path.is_file():
        return
    rows = {r['path']: r for r in json.loads(path.read_text(encoding='utf-8-sig'))}
    for name in names:
        data = (Path(folder) / name).read_bytes()
        rows[name] = {'path': name, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
    _write_json(path, [rows[k] for k in sorted(rows)])


def as_listed(folder, name):
    """True when the file `name` is what files.json lists under that name (its size and SHA-256)."""
    try:
        rows = {r['path']: r for r in json.loads((Path(folder) / 'files.json').read_text(encoding='utf-8-sig'))}
        data = (Path(folder) / name).read_bytes()
    except (OSError, ValueError, KeyError, TypeError):
        return False
    row = rows.get(name)
    return row is not None and row.get('bytes') == len(data) and row.get('sha256') == hashlib.sha256(data).hexdigest()


LIMIT_HOLD_MS = 25.0      # a period of 40 Hz: the gain stays down across a low wave (dynamics.limit)
OFFSET_MARGIN = 0.8       # a limited file's offset is kept under this share of the check's DC flag


def _at(it, ceiling, around=None):
    """A file at any gain (dB): a function that gives (its frames, limited under the ceiling if they pass it; dB of peak reduction).
    The true-peak limiter holds its gain for LIMIT_HOLD_MS; a loop is limited as it plays on (its period three times, the middle one kept; or once,
    with `around` frames of it before and after, where that is less), so its join stays seamless. The peaks the limiter goes by are read once, at the
    first gain that needs them, and scaled from then on: read again at every gain a search tries, they were most of a loop's render."""
    audio, n = it['audio'], len(it['audio'])
    first, end = (n, 3 * n) if it['sound'].get('loop') else (0, n)
    if around and first > around:
        first, end = around, n + 2 * around
    read, last = [], [None, None]

    def at(gain_db):
        gain = 10 ** (gain_db / 20)
        if it['true_peak'] + gain_db <= ceiling:
            return audio * gain, 0.0
        if last[0] == gain_db:                           # how far a file may be limited is asked first, and then how loud it is so
            return last[1]
        plays = np.take(audio, np.arange(-first, end - first), axis=0, mode='wrap')
        if not read:
            read.append(dynamics.peaks(plays))
        y, reduction = dynamics.limit(plays * gain, ceiling, hold_ms=LIMIT_HOLD_MS, span=(first, first + n), read=read[0] * gain)
        last[:] = gain_db, (y[first:first + n], reduction)
        return last[1]
    return at


def _offset_free_limit(it, at, ceiling):
    """The most a file may be limited without leaving an offset the check would flag: a limiter still takes a little
    more off the taller polarity of a lopsided wave, so its own limit is halved until limiting it in full leaves an
    offset under OFFSET_MARGIN of check.DC_FLAG (none below a quarter of a dB)."""
    allowed = it['limit_db']
    while allowed >= 0.25:
        y, _ = at(ceiling + allowed - it['true_peak'])
        if abs(measure.dc_offset(y)) <= OFFSET_MARGIN * check.DC_FLAG:
            return allowed
        allowed /= 2
    return 0.0


MATCH_TOLERANCE_DB = 0.02
HOLDS_FROM_DB = 0.1       # a sound that holds the set down by less than this is not worth naming


def _loudness(y, is_loop):
    value = loudness.loop_integrated(y) if is_loop else loudness.brief(y)
    return -math.inf if value is None else value


def _capped_target(items, target, limited_by, ceiling):
    """(the set's level, the file that sets it) once each file that passes the ceiling is held to the loudness it keeps
    when its peaks give up all of its limit."""
    for it in items:
        trim = float(it['sound']['trim_db'])
        if it['true_peak'] + target + trim - it['loudness'] <= ceiling:
            continue
        at = _at(it, ceiling)
        it['limit_db'] = _offset_free_limit(it, at, ceiling)
        g_max = ceiling + it['limit_db'] - it['true_peak']
        cap = _loudness(at(g_max)[0], bool(it['sound'].get('loop'))) - trim
        if cap < target:
            target, limited_by = cap, it['key']
    return target, limited_by


def _what_holds(items, plan, ceiling, limit_db, asked=None):
    """What a lower trim_db on the sound that sets the set's level would free: {'sound', 'rise_db', 'then'}, how far the
    rest of the set could come up before the file `then` sets the level instead (None when nothing would change)."""
    if plan['limited_by'] is None:
        return None
    holder = next(it['sound']['id'] for it in items if it['key'] == plan['limited_by'])
    rest = [dict(it) for it in items if it['sound']['id'] != holder]      # copies: this only asks, it changes no limit
    if not rest:
        return None
    sub = level.plan([{'key': it['key'], 'loudness': it['loudness'], 'true_peak': it['true_peak'],
                       'trim_db': it['sound']['trim_db'], 'limit_db': it['limit_db']} for it in rest],
                     'match', ceiling, limit_db, asked)
    target, then = sub['target_lufs'], sub['limited_by']
    if limit_db > 0 and any(v > 0 for v in sub['over_db'].values()):
        target, then = _capped_target(rest, target, then, ceiling)
    rise = target - plan['target_lufs']
    return {'sound': holder, 'rise_db': round(rise, 2), 'then': then} if rise >= HOLDS_FROM_DB else None


def _refine(items, plan, ceiling):
    """The level step with the limiter: limiting a file lowers its loudness too (a spike that is nearly all peak loses
    loudness with every dB of peak), so the set's level is the lowest of the loudnesses each file reaches when its
    peaks give up all of its limit (its 'limit_db'), and each limited file's gain is then searched (bisection) for
    that loudness. Returns (target, gains, limited_by)."""
    target, limited_by = _capped_target(items, plan['target_lufs'], plan['limited_by'], ceiling)
    loop_of = {it['key']: bool(it['sound'].get('loop')) for it in items}
    gains = {}
    for it in items:
        trim = float(it['sound']['trim_db'])
        want = target + trim
        lo = want - it['loudness']                     # the gain without limiting: limiting only takes loudness away
        if it['true_peak'] + lo <= ceiling:
            gains[it['key']] = lo
            continue
        hi = ceiling + it['limit_db'] - it['true_peak']
        at = _at(it, ceiling)
        for _ in range(30):
            mid = (lo + hi) / 2
            if _loudness(at(mid)[0], loop_of[it['key']]) < want:
                lo = mid
            else:
                hi = mid
            if hi - lo < MATCH_TOLERANCE_DB / 2:
                break
        gains[it['key']] = hi
    return target, gains, limited_by


def to_level(audio, want, loop=False, ceiling=-1.0, limit_db=level.DEFAULT_LIMIT_DB):
    """(one file's frames at the loudness `want`, by itself; the loudness they have; dB taken off its peaks): as near as at most `limit_db` off its peaks
    lets it come under the ceiling, at the gain that `_refine` gives it: the least that makes it so loud, for more would only lift what is soft beside the peaks. But of the
    gains that one tries, a dozen with three periods of a loop each, those are left out that a straight line between two others speaks against, and of a loop only a second
    before and after it is limited with it: a crackling fire of 25 s took 15 s."""
    heard = _loudness(audio, loop)
    if heard == -math.inf and np.any(audio):                             # a loop under -70 LUFS is silence to the meter's gate
        audio = audio / np.max(np.abs(audio))
        heard = _loudness(audio, loop)
    if heard == -math.inf:
        return audio, heard, 0.0
    it = {'key': '', 'audio': audio, 'sound': {'loop': loop, 'trim_db': 0.0}, 'limit_db': limit_db, 'loudness': heard,
          'true_peak': (loudness.loop_true_peak_db if loop else loudness.true_peak_db)(audio)}
    at = _at(it, ceiling, RATE)                                          # (a second is sixteen times what the limiter's release goes by)
    if it['true_peak'] + want - heard > ceiling:
        high = ceiling + _offset_free_limit(it, at, ceiling) - it['true_peak']
        best = at(high)
        most = _loudness(best[0], loop)
        beyond, want = most - min(want, most), min(want, most)
    low = want - heard                                                   # limiting only takes loudness away: no gain under this one can do
    if it['true_peak'] + low <= ceiling:
        return at(low)[0], want, 0.0
    steps = 1
    while (high - low) / 2 ** steps >= MATCH_TOLERANCE_DB / 2:
        steps += 1

    def gain(k):
        """The k-th of the 2 ** steps gains from `low` to `high`, as halving comes to it."""
        a, b, first, last = low, high, 0, 2 ** steps
        while last - first > 1:
            half, middle = (a + b) / 2, (first + last) // 2
            a, b, first, last = (a, half, first, middle) if k <= middle else (half, b, middle, last)
        return b
    under, over, short, slow = 0, 2 ** steps, 0.0, 0                     # the first that makes it so loud is past the one and no further than the other
    k = 1 if beyond > 0 else over // 2
    while over - under > 1:
        now, wide = at(gain(k)), over - under
        by = _loudness(now[0], loop) - want
        if by < 0:
            under, short = k, by
        else:
            over, beyond, best = k, by, now
        slow = slow + 1 if over - under > wide / 2 else 0
        if beyond > 0 and slow < 2:
            k = min(max(math.ceil(under - short * (over - under) / (beyond - short)), under + 1), over - 1)
        else:                                                            # as loud as it can be, it may be so at many gains: there every half is asked, as `_refine` does
            k, slow = (under + over) // 2, 0
    return best[0], want, best[1]


def _is_real(sound, spec, library):
    """Whether a sound with recordings is of something the world makes, going by its category; a voice only where one of them is a cry."""
    return library is not None and (sound['category'] in ('impact', 'foley', 'ambience') or sound['category'] == 'voice' and any(
        library.voiced(layer['source']['library'], layer['source']['file']) for layer in spec['layers'] if layer['source']['type'] == 'sample'))


def _synthesize(sound, spec, seed, provider, library=None, report=None, balance=None):
    """(frames, loudness the level step goes by, true peak): a loop read as it plays on, a one-shot as it is. `report`
    receives what each layer contributes, `balance` how far the recordings of a sound of something real lie over its other layers."""
    voices = library is not None and sound['category'] == 'voice'
    balance = balance if _is_real(sound, spec, library) else None
    if sound.get('loop'):
        audio = synth.render_loop(spec, seed=seed, channels=sound['channels'], seconds=sound['loop']['seconds'],
                                  instruments=provider, samples=library, report=report, voices=voices, balance=balance)
        level_lufs = loudness.loop_integrated(audio)
        return audio, (-np.inf if level_lufs is None else level_lufs), loudness.loop_true_peak_db(audio)
    audio = synth.render_sound(spec, seed=seed, channels=sound['channels'], instruments=provider, samples=library,
                               report=report, voices=voices, balance=balance)
    return audio, loudness.brief(audio), loudness.true_peak_db(audio)


def _why_silent(items):
    """What a render says after the file that came out silent: the takes of it that play nothing."""
    silent = next((it for it in items if not (math.isfinite(it['true_peak']) and math.isfinite(it['loudness']))), {'layers': ()})
    return ''.join(f"; layer {number} ({row['source']}): {check.quiet_take(row)}" for number, row in enumerate(silent['layers'], 1) if 'plays_nothing' in row)


def _recordings(items, library):
    """Each recording the render's sample layers played, once, with its pack, licence, source page and SHA-256."""
    used = sorted({(layer['source']['library'], layer['source']['file']) for it in items
                   for layer in it['spec']['layers'] if layer.get('source', {}).get('type') == 'sample'})
    return [library.provenance(lib, name) for lib, name in used]


def _within(path, folder):
    """Whether `path` is `folder` or inside it as the system finds them, through `..` and links: no spelling of the project's take
    folder lets a render write there, and a folder beside it spelt through it is not taken for it."""
    path, folder = Path(path).resolve(), Path(folder).resolve()
    return path == folder or folder in path.parents


def _effects(proj, folder, config, record, music_skill, players, library):
    """The project's effect takes (surgefx.Effects), every layer's checked before the render makes its folder (a take whose own dry take is
    still to be recorded is known later, and a layer that plays plain silence has none); None for a project whose layers have none."""
    layers = [(sound, v, i, layer) for sound in proj['sounds'] for v in range(sound['variants'])
              for i, layer in enumerate(variants.spec_for(sound, proj['seed'], v)[0]['layers']) if layer.get('surge_fx')]
    if not layers:
        return None
    fx = surgefx.Effects(folder, config, music_skill, record=record)
    for sound, v, i, layer in layers:
        try:
            if synth.plays_silence(layer, library):
                continue
            feeds = players.feeds(layer['source'], library)
            key = None if feeds is None else fx.key(layer, sound['channels'], dsp.seed_for(proj['seed'], sound['id'], v), i, feeds)
            fx.check(layer, key)
        except (ValueError, SampleError, instruments.InstrumentError) as error:
            raise RenderError(f"{sound['id']}: {error}") from None
    return fx


def _surge_takes(proj, folder, config, record, music_skill):
    """The project's Surge takes (surge.Provider), every layer's take checked before the render makes its folder; None for a project
    with no Surge layer."""
    if not any(layer.get('source', {}).get('type') == 'surge' for sound in proj['sounds'] for layer in sound.get('layers', [])):
        return None
    takes = surge.Provider(folder, config, music_skill, record=record)
    for sound in proj['sounds']:
        for v in range(sound['variants']):
            for layer in variants.spec_for(sound, proj['seed'], v)[0]['layers']:
                if layer.get('source', {}).get('type') == 'surge':
                    try:
                        takes.check(layer['source'])
                    except surge.SurgeError as error:
                        raise RenderError(f"{sound['id']}: {error}") from None
    return takes


def timing(spec, frames):
    """The timing table of a variant's babble or blips line (babble.table), in frames of its final file of `frames` frames, or None: the same
    plan and schedule its synthesis used, moved by the layer's start and stretched as its variant is."""
    for layer in spec['layers']:
        src = layer.get('source', {})
        if src.get('type') == 'blips':
            return blips.timing_table(src, src['settings'], start_s=float(layer.get('start', 0.0)), frames=frames)
        if src.get('type') == 'babble':
            items, pieces, moved = babble.planned(src)
            events, _ = voice.lay_out(items, moved, float(src.get('time', 1.0)))
            return babble.table(src['text'], pieces, items, events, start_s=float(layer.get('start', 0.0)), frames=frames)
    return None


def _ready(proj, players, library):
    """What would stop the render on a layer, found before it makes its folder, so that a render stopped by it can be tried again under the same
    name: a sample layer's library and pack and its recording, there as it was imported and read (with the FFmpeg one that is not WAV needs), an
    instrument layer's configuration, bank and FluidSynth, and recordings whose licences cannot share one file. (Nothing in this skill deletes a
    file, so a render that stops later keeps its folder.)"""
    for sound in proj['sounds']:
        for v in range(sound['variants']):
            layers = variants.spec_for(sound, proj['seed'], v)[0]['layers']
            try:
                for layer in layers:
                    source = layer.get('source', {})
                    if source.get('type') in ('sample', 'instrument'):
                        players.feeds(source, library)
                    if source.get('type') == 'sample':
                        heard = library.recording(source['library'], source['file'], source.get('denoise'))      # kept: the render reads it there
                        why = synth.past_the_end(source, len(heard))
                        if why:
                            raise ValueError(why)
                used = {library.provenance(layer['source']['library'], layer['source']['file']).get('licence')
                        for layer in layers if layer.get('source', {}).get('type') == 'sample'}
            except (ValueError, SampleError, instruments.InstrumentError) as error:
                raise RenderError(f"{sound['id']}: {error}") from None
            why = licences.clash(used)
            if why:
                raise RenderError(f"{sound['id']}: {why}. Layer them in separate sounds, or use other recordings")


def _sources(sound):
    """What a sound of a project plays: its layers' sources, or its bank, which names a voice as they do."""
    return [sound['bank']] if sound.get('bank') else [layer['source'] for layer in sound.get('layers', ())]


def render(proj, out_dir, config=None, samples=None, ffmpeg=None, page=True, takes=None, record_takes=False, music_skill=None,
           partial=False, previous=None, notes=None, since=()):
    """Render a validated project (project.validate) into out_dir; returns the report. `config` (music-production's
    configuration, a dict) is needed by instrument layers, which are rendered into out_dir/instruments, and by sample
    layers on files other than WAV (its FFmpeg decodes them); `samples` is the sample library's folder, or a list of
    them (samples.py); page=False leaves out the audition page while iterating (`sfx.py audition` writes it later).
    `takes` is the folder of the project's Surge takes, and only `record_takes` lets a missing take be played by Surge
    (surge.py; `music_skill` names the music-production folder if it is not where it is usually found). `partial` says that
    the project holds some of its sounds only (--sound); `previous` is an earlier render for the page (rounds.py) and `notes` its
    words on each sound. Recordings of this project's release that are not on this computer stop it first, all named together
    (RecordingsMissing). What would stop it on a layer is found before it makes its folder (_ready); one that stops later keeps the folder and says
    to render into a new one."""
    started = time.time()
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise RenderError(f'{out} already holds files; a render goes into a new folder')
    if previous is not None:
        rounds.load(previous, out, [s['id'] for s in proj['sounds']], partial)      # before anything is written
    if takes is not None and _within(out, takes):
        raise RenderError(f"{out} is in the project's {surge.FOLDER}, which holds only takes: render into another folder")
    provider = instruments.Provider(config, out / 'instruments') if config else None
    library = None
    if samples:
        if ffmpeg is None and config:
            ffmpeg = finder.find(None, config)       # only recordings that are not WAV need one, and they say so
        try:
            library = SampleLibrary(samples, ffmpeg)
        except SampleError as error:
            raise RenderError(str(error)) from None
    missing, others = fetch.lacking(proj, library)
    if missing:                                          # all of them at once, before anything is made
        raise RecordingsMissing(missing, others, library.folders if library else ())
    surge_takes = _surge_takes(proj, takes, config, record_takes, music_skill)
    _ready(proj, surge.Players(provider, surge_takes), library)
    fx = _effects(proj, takes, config, record_takes, music_skill, surge.Players(provider, surge_takes), library)
    try:
        (out / 'master').mkdir(parents=True, exist_ok=False)      # the render's claim on the folder: a second one at once stops here
    except FileExistsError:
        raise RenderError(f'{out} is being written by another render; a render goes into a new folder') from None
    try:
        (out / '.gdignore').write_bytes(b'')           # inside a Godot project the editor would import every file here
        if surge_takes is not None or fx is not None:
            provider = surge.Players(provider, surge_takes, fx)
            for takes_of in (surge_takes, fx):
                if takes_of is not None:
                    takes_of.work = out / surge.WORK        # a recording's job, patch copy and raw take, emptied once read
        items = []
        for sound in proj['sounds']:
            for v in range(sound['variants']):
                spec, drawn, params = variants.spec_for(sound, proj['seed'], v)
                spec = variants.with_style(spec, proj.get('style'), sound.get('style', True))
                seed = dsp.seed_for(proj['seed'], sound['id'], v)
                layers, balance = [], {}
                if fx is not None:
                    fx.context = (sound['id'], v)
                try:
                    audio, level_lufs, peak = _synthesize(sound, spec, seed, provider, library, layers, balance)
                except (ValueError, instruments.InstrumentError, SampleError) as error:
                    raise RenderError(f"{sound['id']}: {error}") from None
                items.append({'sound': sound, 'variant': v, 'key': file_key(sound['id'], v), 'spec': spec,
                              'drawn': drawn, 'params': params, 'seed': seed, 'audio': audio,
                              'loudness': level_lufs, 'true_peak': peak, 'layers': layers, 'balance': balance})
        ceiling = proj['level']['ceiling_dbtp']
        limit_db = proj['level'].get('limit_db', 0.0)
        for it in items:
            it['limit_db'] = limit_db
        try:
            plan = level.plan([{'key': it['key'], 'loudness': it['loudness'], 'true_peak': it['true_peak'],
                                'trim_db': it['sound']['trim_db'], 'limit_db': it['limit_db'],
                                'group': it['sound']['id'] if it['sound'].get('bank') else None} for it in items],
                              proj['level']['mode'], ceiling, limit_db, proj['level'].get('target_lufs'))
        except ValueError as error:
            raise RenderError(f'{error}{_why_silent(items)}') from None
        if proj['level']['mode'] == 'match' and limit_db > 0 and any(v > 0 for v in plan['over_db'].values()):
            plan['target_lufs'], plan['gains'], plan['limited_by'] = _refine(items, plan, ceiling)
        holds = _what_holds(items, plan, ceiling, limit_db, proj['level'].get('target_lufs'))
        by_sound = {}
        for it in items:
            gain = plan['gains'][it['key']]
            is_loop = bool(it['sound'].get('loop'))
            audio, limited = _at(it, ceiling)(gain)
            rel = f"master/{it['key']}.wav"
            loop = (0, len(audio)) if is_loop else None
            wav.write(out / rel, audio, rate=RATE, bits=24, dither=True, seed=dsp.seed_for(proj['seed'], it['key'], 'dither'),
                      loop=loop)
            entry = {'n': it['variant'] + 1, 'file': rel, 'seed': it['seed'], 'drawn': it['drawn'], 'gain_db': gain,
                     'loudness_before_lufs': it['loudness'] if math.isfinite(it['loudness']) else None,
                     'true_peak_before_dbtp': it['true_peak'],
                     'limited_db': limited, 'frames': int(len(audio)), 'layers': it['layers'], 'spec': it['spec']}
            entry.update(it['balance'])
            if it['params'] is not None:
                entry['params'] = it['params']
            timed = timing(it['spec'], len(audio))
            if timed is not None:
                entry['timing'] = timed
            heard = sorted({f"{layer['source']['library']}/{layer['source']['file']}" for layer in it['spec']['layers']
                            if layer.get('source', {}).get('type') == 'sample'})
            if heard:
                entry['recordings'] = heard                 # takes differ between variants, and so can what a file must credit
            by_sound.setdefault(it['sound']['id'], []).append(entry)
        sounds, talking = [], {source['voice'] for sound in proj['sounds'] for source in _sources(sound) if source.get('voice') and source.get('type') != 'call'}
        for sound in proj['sounds']:
            record = {k: sound[k] for k in ('id', 'category', 'use', 'channels', 'trim_db', 'notes', 'vary')}
            if sound.get('peak_at') is not None:
                record['peak_at'] = sound['peak_at']
            if sound.get('crackle'):
                record['crackle'] = True
            record['level_measure'] = 'integrated' if sound.get('loop') else 'brief'
            if sound.get('loop'):
                record['loop'] = dict(sound['loop'])
            if 'recipe' in sound:
                record['recipe'] = sound['recipe']
                record['params'] = sound['params']
            if sound.get('bank'):                       # what a game needs to play it one syllable a letter
                bank = sound['bank']
                record['bank'] = {'voice': bank['voice'], 'emotion': bank['emotion'], 'count': bank['count'], 'dialect': bank['dialect'],
                                  'syllables': bank['syllables'], 'rate': round(float(bank['settings']['rate']), 4),
                                  'pitch_hz': round(float(bank['settings']['pitch']), 2),
                                  'pauses_s': {'space': round(babble.GAP / float(bank['settings']['rate']), 4),
                                               'pause': round(babble.PAUSE * babble.EMOTIONS[bank['emotion']]['pause'] / float(bank['settings']['rate']), 4),
                                               'end': round(babble.END * babble.EMOTIONS[bank['emotion']]['pause'] / float(bank['settings']['rate']), 4)}}
            record['variants'] = by_sound[sound['id']]
            played = sorted({f"{layer['source']['library']}/{layer['source']['file']}" for it in items if it['sound'] is sound
                             for layer in it['spec']['layers'] if layer.get('source', {}).get('type') == 'sample'})
            if played:
                record['recordings'] = played
                heard = {row['source'] for v in record['variants'] for row in v['layers'] if not synth.inaudible(row, v['layers'])}
                cries = [name for name in played if name in heard and library.voiced(*name.split('/', 1))]
                if cries:
                    record['cries'] = cries             # those a person's or an animal's throat makes
            if not (partial or 'cries' in record) and any(source.get('type') == 'call' and source['voice'] not in talking for source in _sources(sound)):
                record['synthesized_cry'] = True        # a call in a voice nobody talks in
            sounds.append(record)
        resolved = {'schema': proj['schema'], 'made_by': f'sound-effects {VERSION}', 'title': proj['title'],
                    'seed': proj['seed'], 'rate': RATE,
                    'level': {'mode': proj['level']['mode'], 'ceiling_dbtp': proj['level']['ceiling_dbtp'],
                              'target_lufs': plan['target_lufs'], 'limited_by': plan['limited_by'],
                              'held': proj['level'].get('target_lufs') is not None},
                    'flows': proj['flows'], 'sounds': sounds}
        if holds:
            resolved['level']['next'] = holds
        if library is not None and _recordings(items, library):
            resolved['recordings'] = _recordings(items, library)
        if surge_takes is not None:
            resolved['surge_takes'] = surge_takes.listing()
        if fx is not None:
            resolved['surge_fx_takes'] = fx.listing()
        if partial:
            resolved['partial'] = True
        _write_json(out / 'resolved.json', resolved)
        report_check = check.run(out)
        if page:
            audition.build(out, ffmpeg=ffmpeg, previous=previous, notes=notes, since=since)
        report = {'status': 'RENDERED', 'title': proj['title'], 'files': len(items),
                  'target_lufs': plan['target_lufs'], 'limited_by': plan['limited_by'],
                  'flags': len(report_check['flags']), 'seconds': round(time.time() - started, 2)}
        if surge_takes is not None:
            report['surge_takes'] = {'recorded': surge_takes.recorded, 'played': len(surge_takes.used), 'folder_bytes': surge_takes.size()}
        if fx is not None:
            report['surge_fx'] = {'recorded': fx.recorded, 'played': len(fx.used), 'named': fx.named, 'folder_bytes': fx.size()}
        _write_json(out / 'report.json', report)
        _write_json(out / 'files.json', files_record(out))
        return report
    except (RenderError, OSError) as error:                 # an OSError: a disk that filled, a file another program holds
        raise RenderError(f'{error} ({out} keeps what this render made: render into a new folder)') from None
