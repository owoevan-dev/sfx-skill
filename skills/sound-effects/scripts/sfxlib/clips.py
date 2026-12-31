"""A finished clip made ready for a game, whoever made it: its silence cut off, its takes apart, a loop closed. Nothing else is done to it: no filter, no
noise taken out, no judgement of how it sounds. Clips are frames (n x channels) at 48 kHz.

Where a sound begins and ends is read from its level over windows of 4 ms: it begins where it rises over QUIET_DB under the clip's loudest window, and
ends where it has fallen TAIL_DB under it, or OVER_HISS_DB over the clip's own hiss where that is higher. Those figures, and the ones below, are this
skill's choices. A loop is closed by fading its end into its start where the two correlate best, so that a hum meets itself in phase, at equal power for
what they have in common."""
import contextlib
import math

import numpy as np

from . import check, denoise, stretch
from .loudness import fast_length

RATE = 48000
WINDOW, HOP = 192, 48              # the level is read over 4 ms, every ms
QUIET_DB = 50.0                    # a sound this far under the clip's loudest has not begun
TAIL_DB = 60.0                     # and this far under it, it has ended
BLIP, BLIP_DB = 15, 45.0           # a click, or a ripple of the hiss, shorter than this (ms) and softer than this is no part of what ended before it
OVER_HISS_DB = 10.0                # it is heard from this much over the clip's own hiss
HISS_WINDOW = 50                   # hiss: the clip's quietest level, read over 50 ms, digital silence left aside, ...
HISS_UNDER_DB = 30.0               # ... at least this far under its loudest, ...
HISS_SPREAD_DB, HISS_SHARE = 2.0, 0.12     # ... where at least this share of the clip stays within this much of it (a tail dying away does not) ...
HISS_LASTS = 500                   # ... for this many ms at least, or where it is there before the sound too: else it is the sound's own soft end
SILENT_DB = -80.0                  # what lies under this (dBFS) is no sound at all, but digital silence and its dither
HISS_FROM_DB = (SILENT_DB, -110.0) # hiss is looked for above that, and in a very quiet recording above digital silence alone
LEAD = 96                          # a clip starts 2 ms before its sound, and only those are faded
AFTER = 240                        # and ends 5 ms after it
FADE_OUT = 960                     # the last 20 ms fade: next to silence as a rule, and no click where a sound was cut
CUT_DB = 30.0                      # a sound cut off while it is no softer than this under its loudest stops dead: a fifth of it fades, 0.15 s at most
CUT_PART, CUT_MOST = 0.2, 7200
OWN_FADE_DB = 15.0                 # one whose last 4 ms lie this far under what comes 20 ms before its end was faded there already, over some 15 ms or more
OFFSET = 2 * check.DC_FLAG          # an offset this large against a cut's highest peak is taken out
KEPT = 1920                        # made shorter or longer, a sound keeps its first 40 ms as they are (with 10, half of 40 recorded strikes lost 5 dB of their rise), ...
SHORTEST, LONGEST = 0.3, 4.0       # ... and can be made this many times as long
ENDING = 480                       # ... and its last 10 ms fade: a quick end is smeared over where the file ends, and would stop dead there
STILL_MS, STILL_FADE = 20, 96      # sounds this far apart in it are each made so by themselves, and end in a fade of 2 ms
TAKE_GAP_S = 0.25                  # takes are apart by at least this much silence
LEAST_GAP_S = 0.06                 # ... or by this much, when more takes are asked for than that finds
TAKE_UNDER_DB = 35.0               # what is softer than this against the loudest take is a noise between takes
RISES_DB = 6.0                     # the end of a take is over where the level rises again by this much
USUAL_DB = 6.0                     # of more takes than asked for, those this near to the usual level and within half and twice the usual length are chosen from
APART = 1.8                        # the silences between takes are this much longer than those inside them, ...
ALIKE, IN_ONE = 3.0, 8             # ... and such takes are no more than this many times as long as each other and hold no more sounds than this: else it is a walk with a rest in it
STEP_GAP_S = 0.3                   # strikes further apart than this are never one take; closer ones are (a heel and a toe) where the pauses are of two kinds, ...
TWO_KINDS, ONE_KIND = 3.6, 0.6     # ... their means this many times their spread apart (pauses of every length alike: 3.5); else (a run) under this share of the usual
CROSSFADE_S = 2.0                  # a loop's end fades into its start over this long, a third of the clip at most
LAG_S = 4.0                        # and lies up to this much earlier, a third of the clip at most: where the two meet in phase, and a tick on a tick
NO_WORSE, SAME = 0.2, 0.01         # of the places as alike as the best but for this share of what that one lacks, the one that leaves the longest loop: hiss is
                                   # alike nowhere, and where a siren is the same again it is a double one beside that place
BESIDE = RATE // 50                # and of those within this much of that one the most alike: a tick on a tick to the sample
LEAST_LOOP_S = 0.3
HEEL_S = 0.17                      # single strikes are further apart than this: a heel and its toe are not, two steps of a run or two knocks are
RUN_OF, RUN_S = 4, 2.0              # a part that holds four strikes or more in more than 2 s is a run of them
ONE_TICK = 50                      # a clock's tick may be two clicks that lie no further apart than this (ms)
STRIKES, BEAT, UNEVEN = 4, 4000, 0.08     # strikes come evenly when one to four of them make a beat of at most 4 s, and none is further off it than 8 % of it
STEP, OFF_BEAT, REST = 10, 0.025, 1.5     # out of step: by more than 10 ms, 2.5 % of the beat and twice what is uneven inside; one of a beat and a half may be a rest: _rests
ASIDE_DB = 12.0                    # strikes this far under the usual one may be no part of the beat, and a take this far under those cut with it a bounce or an echo
ALONE_DB = 20.0                    # strikes with nothing much between them: most of the clip lies this far under them
SWELLS, SWELL, AS_BEFORE = 2.2, 40, 0.85     # it swells evenly where its loudness (every 5 ms) comes again more than twice, 0.2 s or more apart, and this alike
LEAD_IN, FEW = 4, 4                # a loop of strikes starts this many ms before one of them: the first with ONE_TICK before it that leaves this many beats
STEADY_DB = 4.0                    # a bed is taken from where it stands within this much of its usual level
GAP_NEAR_S, GAP_DB = 0.25, 12.0    # a clip goes round with a gap when it falls, this near its join, this far under the quietest moment of its middle


class ClipError(ValueError):
    """A clip that cannot be made ready; the text says why, for the person who has it."""


def rated(x, from_rate, to_rate):
    """x (n x channels) at another rate, every frequency where it was. `instruments.resample`, which a render's files rest on, takes a clip's length as it is: here
    silence is added until both transforms are of a length that is quick, ten times as a rule, and the rates' ratio is exact."""
    if from_rate == to_rate:
        return x
    common = math.gcd(from_rate, to_rate)
    p, q = from_rate // common, to_rate // common
    k = fast_length(-(-(len(x) + 4096) // p))
    spectrum = np.fft.rfft(x, p * k, axis=0)
    out = np.zeros((q * k // 2 + 1, x.shape[1]), dtype=complex)
    keep = min(len(spectrum), len(out))
    out[:keep] = spectrum[:keep]
    return np.fft.irfft(out, q * k, axis=0)[:max(1, round(len(x) * q / p))] * (q / p)


def _levels(x):
    """The level (dB, all channels) of each window of 4 ms, one starting every millisecond."""
    power = np.concatenate([[0.0], np.cumsum(np.mean(np.square(x), axis=1))])
    starts = np.arange(0, max(1, len(x) - WINDOW + 1), HOP)
    ends = np.minimum(starts + WINDOW, len(x))
    return 10 * np.log10(np.maximum((power[ends] - power[starts]) / (ends - starts), 1e-20))


def _hiss(levels):
    """The level of the clip's own steady hiss (a room, a microphone), or None: it is quiet, and it stays."""
    n = len(levels) // HISS_WINDOW
    if n < 3:
        return None
    every = 10 * np.log10(np.mean(10 ** (levels[:n * HISS_WINDOW].reshape(n, HISS_WINDOW) / 10), axis=1))
    for floor in HISS_FROM_DB:
        slow = every[every > floor]
        if not len(slow):
            continue
        low = float(np.percentile(slow, 10))
        steady = np.abs(slow - low) <= HISS_SPREAD_DB
        if low > levels.max() - HISS_UNDER_DB or np.mean(steady) < HISS_SHARE:
            continue
        first = int(np.argmax(levels > low + OVER_HISS_DB))
        before = levels[max(0, first - HISS_WINDOW):first]
        if np.sum(steady) * HISS_WINDOW >= HISS_LASTS or len(before) and np.median(before) > low - OVER_HISS_DB:
            return low
    return None


def hiss(x):
    """What `trimmed` takes for the hiss of a part of x: that of the whole. A part has too little silence to tell its own soft end from hiss."""
    return _hiss(_levels(x)) if len(x) else None


def _over(levels, under_db, hiss):
    return levels > max(levels.max() - under_db, -np.inf if hiss is None else hiss + OVER_HISS_DB)


def _ended(levels, hiss):
    """The last window of a clip's sound."""
    parts = _pieces(_over(levels, TAIL_DB, hiss), 1)
    return [b for a, b in parts if b - a >= BLIP or levels[a:b].max() > levels.max() - BLIP_DB][-1] - 1


def centred(x):
    """(x without its offset, the offset): one that check would flag is taken out. It is what a clip lies at all along, its silence too: the mean of a lopsided
    thump is none, and taking that out would lift the silence after it."""
    n = min(len(x), RATE // 50)
    offset = np.median(np.mean(x[:len(x) // n * n].reshape(-1, n, x.shape[1]), axis=1), axis=0) if n else np.zeros(1)
    if np.max(np.abs(offset)) < check.DC_FLAG:
        return x, 0.0
    return x - offset, float(offset[np.argmax(np.abs(offset))])


def levelled(x, around=False):
    """A finished cut without the offset that is its own: what was cut out of a rumble has one that the whole has not. Its ends stay at nothing, but those of a
    loop (`around`) meet."""
    if not len(x):
        return x
    under = np.ones(len(x))
    if not around:
        a, b = min(LEAD, len(x) // 4), min(FADE_OUT, len(x) // 3)
        under[:a] = np.linspace(0, 1, a, endpoint=False)
        under[len(x) - b:] = np.cos(np.linspace(0, math.pi / 2, b)) ** 2
    offset = np.sum(x, axis=0) / np.sum(under)
    return x - offset * under[:, None] if np.max(np.abs(offset)) >= OFFSET * np.max(np.abs(x)) > 0 else x


def silent(x):
    """Whether a clip holds nothing."""
    return not len(x) or float(np.max(np.abs(x))) < 10 ** (SILENT_DB / 20)


def one_side(x):
    """(x as one channel, what to say of it): both sides together, or the stronger one where they would cancel."""
    if x.shape[1] == 1:
        return x, ''
    both = np.mean(x, axis=1, keepdims=True)
    power = np.mean(np.square(x), axis=0)
    if np.mean(np.square(both)) >= 0.25 * np.mean(power):                # at least half as strong: sides that share nothing give 3 dB less
        return both, ''
    side = int(np.argmax(power))
    return x[:, side:side + 1], f'its sides cancel each other, so the {("left", "right")[side]} one is taken'


def tuned(x, semitones, loop=False):
    """x played as a tape is, slower and so lower or faster and so higher."""
    speed = 2 ** (semitones / 12)
    return carried_round(x, max(1, round(len(x) / speed))) if loop else rated(x, RATE, round(RATE / speed))


def lasting(x, frames):
    """x made to last `frames` at its own pitch (stretch.py). Where silence parts it, or something far softer than its loudest, each of its sounds is made so by itself
    and comes as much sooner or later: stretched over a silence, a strike smears into it."""
    k = frames / len(x)
    if not SHORTEST <= k <= LONGEST:
        raise ClipError(f'its {len(x) / RATE:.2f} s can be made {SHORTEST * len(x) / RATE:.2f} to {LONGEST * len(x) / RATE:.2f} s long')
    levels = _levels(x)
    apart = [a * HOP - LEAD - WINDOW for a, _ in _pieces(_over(levels, TAKE_UNDER_DB, _hiss(levels)), STILL_MS)]
    starts = [0] + [a for a in apart if a >= STILL_MS * RATE // 1000]                    # the first of them too, where something soft comes before it
    y = np.zeros((frames, x.shape[1]))
    for a, b in zip(starts, starts[1:] + [len(x)]):
        first, room = round(a * k), round(b * k) - round(a * k)
        kept = max(0, min(KEPT, (b - a) // 3, int((room - (b - a) * stretch.MIN_FACTOR) / (1 - stretch.MIN_FACTOR))))
        made = stretch.stretch(x[a:b], (room - kept) / (b - a - kept), keep_attack_ms=1000 * kept / RATE)[:room]
        if b < len(x):
            out = min(STILL_FADE, len(made) // 4)
            made[len(made) - out:] *= np.linspace(1, 0, out)[:, None]
        y[first:first + len(made)] += made
    out = min(ENDING, frames // 4)
    y[frames - out:] *= np.cos(np.linspace(0, math.pi / 2, out))[:, None] ** 2
    return y


def eased(x):
    """(x, over how many seconds its end fades): one that was cut off while it sounds stops dead otherwise."""
    levels = _levels(x)
    n = min(CUT_MOST, int(CUT_PART * len(x)))
    if len(levels) < 40 or levels[-30:-20].max() < levels.max() - CUT_DB or n <= FADE_OUT:       # its last 20 ms have been faded already
        return x, 0.0
    y = x.copy()
    y[len(y) - n:] *= np.cos(np.linspace(0, math.pi / 2, n))[:, None] ** 2
    return y, n / RATE


def fades(x):
    """Whether a clip that sounds nearly to its end has a fade of its own there. So have 148 of 691 recordings that `eased` would fade, and most of what an agent's own script made."""
    levels = _levels(x)
    return len(levels) > 30 and levels[-1] < levels[-30:-20].max() - OWN_FADE_DB


def trimmed(x, inside=False, of=None, named=False):
    """(the sound without the silence round it, its first frame, the frame after its last). `inside`: x was cut out of something longer, so that it
    may begin in the middle of a wave; `of`: (the hiss of that,); `named`: where x ends was said, so a soft end that hiss may hide goes on to there."""
    if silent(x):
        raise ClipError('holds only silence')
    levels = _levels(x)
    noise = of[0] if of else _hiss(levels)
    heard = np.flatnonzero(_over(levels, QUIET_DB, noise))
    if not len(heard):
        raise ClipError("nothing there stands out of the recording's hiss: keep takes that part as it is")
    first = int(heard[0]) * HOP
    if first:                                                            # the window that rises holds the sound's start: find it there
        limit = 10 ** ((levels.max() - QUIET_DB) / 20)
        before = np.max(np.abs(x[max(0, first - 10 * WINDOW):first]))
        loud = np.flatnonzero(np.max(np.abs(x[first:first + WINDOW]), axis=1) > max(limit, 1.2 * before))
        first += int(loud[0]) if len(loud) else 0
    start = max(0, first - LEAD)
    end, soft = (min(len(x), _ended(levels, n) * HOP + WINDOW + AFTER) for n in (noise, None))
    if named and soft - end <= CUT_MOST:
        end = soft
    y = x[start:end].copy()
    lead = min(first - start, len(y)) if start or not inside else min(LEAD, len(y) // 4)
    if lead:
        y[:lead] *= np.linspace(0, 1, lead, endpoint=False)[:, None]
    out = min(FADE_OUT, len(y) // 3)
    if out:
        y[len(y) - out:] *= np.cos(np.linspace(0, math.pi / 2, out))[:, None] ** 2
    return y, start, end


def whole(x, cut_before, cut_after):
    """(the clip with its silence, 0, its length): only an end that was cut out of something longer is faded, over 2 ms."""
    y = x.copy()
    a = min(LEAD, len(y) // 4)
    if a and cut_before:
        y[:a] *= np.linspace(0, 1, a, endpoint=False)[:, None]
    if a and cut_after:
        y[len(y) - a:] *= np.linspace(1, 0, a)[:, None]
    return y, 0, len(y)


def _pieces(on, gap):
    """The stretches of `on` (one flag a millisecond) that at least `gap` ms without any part, as [first, last) in ms."""
    at = np.flatnonzero(on)
    if not len(at):
        return []
    cuts = np.flatnonzero(np.diff(at) > gap)
    return list(zip(at[np.r_[0, cuts + 1]].tolist(), (at[np.r_[cuts, len(at) - 1]] + 1).tolist()))


def _loud(levels, parts):
    """Those of `parts` that are no noise between takes."""
    return [(a, b) for a, b in parts if levels[a:max(b, a + 1)].max() > levels.max() - TAKE_UNDER_DB]


def _died_away(levels, parts, noise):
    """The parts, each going on until its own sound has ended: held against the loudest take, a soft one was cut off in its ring."""
    slow = 10 * np.log10(np.convolve(10 ** (levels / 10), np.ones(HISS_WINDOW // 2) / (HISS_WINDOW // 2), mode='same'))
    lead, out = (LEAD + WINDOW) // HOP, []
    for (a, b), after in zip(parts, [p[0] - lead for p in parts[1:]] + [len(levels)]):
        tail = slow[b:max(b, after)]
        floor = max(levels[a:max(b, a + 1)].max() - TAIL_DB, -np.inf if noise is None else noise + OVER_HISS_DB)
        over = (tail <= floor) | (tail > np.minimum.accumulate(tail) + RISES_DB) if len(tail) else np.array([True])
        out.append((a, b + (int(np.argmax(over)) if over.any() else len(tail))))
    return out


def _again(levels, a, b):
    """How far (dB) a take falls and rises again, before its loudest moment or after it: by much, there is a second strike in it."""
    part = 10 ** (levels[a:max(b, a + 1)] / 10)
    part = 10 * np.log10(np.convolve(part, np.ones(20) / 20, mode='same') if len(part) > 20 else part)
    top = int(np.argmax(part))
    return max(float(np.max(np.maximum.accumulate(part[:top + 1]) - part[:top + 1])), float(np.max(part[top:] - np.minimum.accumulate(part[top:]))))


def _chosen(levels, parts, count):
    """`count` of the parts: of those like most in level and length, the ones that hold one strike and no other."""
    tops = np.array([levels[a:max(b, a + 1)].max() for a, b in parts])
    lengths = np.log2([max(b - a, 1) for a, b in parts])
    off = np.maximum(np.abs(tops - np.median(tops)) / USUAL_DB, np.abs(lengths - np.median(lengths)))
    usual = [i for i in range(len(parts)) if off[i] <= 1]
    if len(usual) < count:
        usual = np.argsort(off, kind='stable')[:count].tolist()
    return [parts[i] for i in sorted(sorted(usual, key=lambda i: _again(levels, *parts[i]))[:count])]


def _between(found):
    """The pause (s) under which strikes are one take: a recording's own, where the short ones inside a take part best from those between takes."""
    pauses = np.sort(np.log2(np.maximum(np.diff([e['onset'] for e in found]), 0.01)))
    n = len(pauses)
    if n < 4:
        return STEP_GAP_S
    at = max(range(1, n), key=lambda i: i * (n - i) * (np.mean(pauses[i:]) - np.mean(pauses[:i])) ** 2)
    short, long = pauses[:at], pauses[at:]
    spread = math.sqrt((np.sum(np.square(short - np.mean(short))) + np.sum(np.square(long - np.mean(long)))) / n)
    if np.mean(long) - np.mean(short) < TWO_KINDS * max(spread, 0.1):
        return min(STEP_GAP_S, ONE_KIND * 2 ** float(np.median(pauses)))
    return min(STEP_GAP_S, 2 ** float((short[-1] + long[0]) / 2))


def _struck(levels, x):
    """(the strikes of a clip, those of one take as one; its single ones), in ms."""
    events, out = denoise.events(x, RATE), []
    apart = _between(events)
    for gap in (apart, min(apart, HEEL_S)):
        found = denoise.spaced(events, gap)
        strikes = [(int(1000 * e['onset']), int(1000 * max(e['end'], e['onset'] + 0.02))) for e in found if 1000 * e['onset'] < len(levels)]       # not one cut off at once
        out.append(_loud(levels, [(a, min(b, c)) for (a, b), c in zip(strikes, [s[0] - 2 for s in strikes[1:]] + [len(x) * 1000 // RATE])]))
    return out


def _parted(x):
    """(the levels of a clip, the noise under them, its parts with silence between them, its strikes, its single strikes), the last three in ms."""
    levels = _levels(x)
    noise = _hiss(levels)
    return levels, noise, _loud(levels, _pieces(_over(levels, TAKE_UNDER_DB + 10, noise), 1000 * TAKE_GAP_S)), *_struck(levels, x)


def _runs(parts, single):
    """How many strikes each of those parts holds that are runs of them. Whether one is wanted whole, as a laugh is, or step by step the sound does not say: over
    the 7,000 recordings of the library neither how deep it falls between the strikes nor how evenly or fast they come tells the two apart."""
    many = [sum(a - 20 <= at < b for at, _ in single) for a, b in parts]
    return [n for n, (a, b) in zip(many, parts) if n >= RUN_OF and b - a > 1000 * RUN_S]


def _sounds(x):
    """The sounds of a clip, in ms: those with silence between them, or its strikes where they are more."""
    levels, noise, apart, struck, _ = _parted(x)
    return _died_away(levels, max(apart, struck, key=len), noise)


def held(x):
    """Where (seconds) each of the sounds is of which `take=N` is the Nth."""
    return counted(x)[0]


def counted(x):
    """(where each sound is, as `held` has it; how many parts have silence between them; where each single strike is, if one of those is a run of them, or if there is
    no silence between any and some lie close together, else [])."""
    if silent(x):
        return [], 0, []
    levels, noise, apart, struck, single = _parted(x)
    sounds = max(apart, struck, key=len)
    each, strikes = ([(a / 1000, b / 1000) for a, b in _died_away(levels, parts, noise)]
                     for parts in (sounds, single if _runs(apart, single) or len(apart) == 1 and len(single) > len(sounds) else []))
    return each, len(apart), strikes


def struck(x):
    """How many strikes a clip holds: those of one take as one, and single ones."""
    return tuple(map(len, _struck(_levels(x), x)))


def nth(x, n):
    """((first frame, frame after the last) of the nth sound that `held` lists, how many there are, how far it lies under the loudest of them in dB)."""
    parts = _sounds(x)
    if n > len(parts):
        raise ClipError(f"take={n}: it holds {len(parts)} sound{'s' if len(parts) != 1 else ''}")
    parts = _around(x, parts)
    return parts[n - 1], len(parts), softer(x, parts)[n - 1]


def _around(x, parts):
    """`parts` (ms) in frames, each with some of the silence round it: `trimmed` finds the start in that."""
    lead = LEAD + WINDOW
    edges = [0] + [(a[1] + b[0]) * HOP // 2 for a, b in zip(parts, parts[1:])] + [len(x)]
    return [(max(lo, a * HOP - lead), min(hi, b * HOP + WINDOW + AFTER)) for (a, b), lo, hi in zip(parts, edges, edges[1:])]


def _tops(levels, parts):
    return [float(levels[a:max(b, a + 1)].max()) for a, b in parts]


def softer(x, parts):
    """How far each of the takes that `takes` found lies under the loudest of them in the clip, in dB."""
    tops = _tops(_levels(x), [(a // HOP, b // HOP) for a, b in parts])
    return [max(tops) - top for top in tops]


def takes(x, count=None, single=False):
    """([(first frame, frame after the last)], what to say): the takes of one clip, by the silence between them. `count`: as many as that, by their strikes
    where a noise fills the clip, as rain does too, which is why a number has to ask for them. With more in the clip, the silences that stand out decide, or
    the cleanest of the usual ones are kept. `single`: its strikes, whatever silence there is."""
    levels = _levels(x)
    noise = _hiss(levels)
    on = _over(levels, TAKE_UNDER_DB + 10, noise)
    silent = [_loud(levels, _pieces(on, 1000 * gap)) for gap in ((TAKE_GAP_S, LEAST_GAP_S) if count else (TAKE_GAP_S,))]
    struck, each = _struck(levels, x)
    parts = each if single else silent[0]
    if count and len(parts) < max(count, 2):                               # one that holds many strikes is not yet the one asked for
        found = [parts, each if single else struck, *silent[1:]]
        parts = next((f for f in found if len(f) >= max(count, 2)), max(found, key=len))
        if len(parts) < count:
            raise ClipError(f"{count} {'strikes' if single else 'takes'} asked for, and {len(parts)} found")
    gaps = [b[0] - a[1] for a, b in zip(parts, parts[1:])]
    parts, said = _died_away(levels, parts, noise), ''
    if count and len(parts) > count:
        order = sorted(gaps, reverse=True)
        cuts = sorted(sorted(range(len(gaps)), key=lambda i: -gaps[i])[:count - 1])
        groups = list(zip([0] + [i + 1 for i in cuts], cuts + [len(parts) - 1]))
        long = [parts[b][1] - parts[a][0] for a, b in groups]
        stands_out = count > 1 and order[count - 2] >= max(1000 * LEAST_GAP_S, APART * order[count - 1])        # a strike may ring until the next: no silence
        if not single and stands_out and max(long) <= ALIKE * min(long) and max(b - a for a, b in groups) < IN_ONE:
            said = f'cut at its {count - 1} longest silences'
            parts = [(parts[a][0], parts[b][1]) for a, b in groups]
        else:
            said = f"{count} of its {len(parts)} {'strikes' if single else 'sounds'}, of the usual length and level"
            tops, every = _tops(levels, parts), parts
            parts = _chosen(levels, parts, count)
            over = max(tops) - max(_tops(levels, parts))
            if over >= ASIDE_DB:                                           # of a strike and what bounces after it the usual ones are the bounces
                said += f'; its loudest, {over:.0f} dB over these at {every[int(np.argmax(tops))][0] * HOP / RATE:.2f} s, is not among them'
    if not single and (runs := _runs(parts, each)):
        many = f'{min(runs)} to {max(runs)}' if min(runs) < max(runs) else f'{runs[0]}'
        which = 'it holds' if len(parts) == 1 else 'each holds' if len(runs) == len(parts) else f"{len(runs)} of them hold{'s' if len(runs) == 1 else ''}"
        said = '; '.join(filter(None, [said, f"{which} {many} strikes: strikes={count or min(4, len(each))} cuts {'a single one' if count == 1 else 'single ones'} out"]))
    return _around(x, parts), said


def gap(x, least=1e-14):
    """Whether a clip going round falls away where its end meets its start, as it does nowhere in its middle: what was faded in and out, or starts and ends
    in silence. The middle is what it is held against, because the quietest moment of such a clip is the fade itself. `least`: the power that counts as none."""
    power = np.mean(np.square(x), axis=1)
    near, half, short = min(int(GAP_NEAR_S * RATE), len(x) // 5), RATE // 40, RATE // 1000
    c = np.concatenate([[0.0], np.cumsum(np.concatenate([power[-near - half:], power, power[:near + half]]))])

    def level(centres, w):                                 # over w frames each side of a frame of the clip, going round
        at = centres + near + half
        return 10 * np.log10(np.maximum((c[at + w] - c[at - w]) / (2 * w), least))
    middle = np.arange(len(x) // 5, len(x) - len(x) // 5, short)
    if float(np.min(level(np.arange(-near, near + 1, 5 * short), 5 * short))) < float(np.min(level(middle, 5 * short))) - GAP_DB:
        return True
    join = np.arange(-10 * short, 10 * short + 1, short // 2)               # a hole of a few milliseconds, on either side of it
    return float(np.min(level(join, short) - level(join, half))) < float(np.min(level(middle, short) - level(middle, half))) - 1


def joins(x):
    """Whether a clip plays round as it is: no step, no gap and no change of level or colour where its end meets its start."""
    if len(x) < LEAST_LOOP_S * RATE:
        return False
    seam = check.loop_seam(x)
    if seam['step'] > seam['largest_inner_step'] or seam['join_level_db'] is None or gap(x):
        return False
    w = RATE // 20
    levels = [10 * math.log10(max(float(np.mean(np.square(x[i:i + w]))), 1e-20)) for i in range(0, len(x) - w + 1, w)]
    moves = np.abs(np.diff(levels))
    round_it = abs(levels[0] - 10 * math.log10(max(float(np.mean(np.square(x[-w:]))), 1e-20)))
    usual = float(np.percentile(moves, 95)) if len(moves) else 0.0
    return round_it <= max(1.5, usual) and seam['spectral_db'] <= max(3.0, 1.5 * seam['inner_spectral_db_p95'])


def _ticks(x):
    """The strikes of a clip, [(ms, dB)], two clicks close together as one."""
    return [(int(round(1000 * s['onset'])), s['db']) for s in denoise.spaced(denoise.events(x, RATE), ONE_TICK / 1000)]


def _beat(strikes):
    """(how many of the strikes make a beat, how long it is and how far one is off it at most, in ms), or None where they do not come evenly."""
    at = np.array([ms for ms, _ in strikes])
    for many in range(1, min(len(at) // 2, STRIKES) + 1):                  # to a beat: a heel and a toe are two
        apart = at[many:] - at[:-many]
        beat = float(np.median(apart))
        uneven = float(np.max(np.abs(apart - beat)))
        if len(apart) > 1 and beat <= BEAT and uneven <= max(STEP, UNEVEN * beat):
            return many, beat, uneven
    return None


def _beaten(x):
    """(the levels of a clip, its strikes, their beat as `_beat` has it, whether little lies between them). A soft second click here and there may be no part of the
    beat; and two ticks have one, that is, two strikes each of which has gone down as far as that within a tenth of a second: two barks come when they come. A beep that
    sounds from the first moment on has no beginning to be found by, and is one of the strikes where the next comes a beat later."""
    levels, strikes = _levels(x), _ticks(x)
    alone, found = np.median(levels) <= np.max(levels) - ALONE_DB, _beat(strikes)
    if not found:
        usually = np.median([db for _, db in strikes] or [0])
        strikes = [s for s in strikes if s[1] >= usually - ASIDE_DB]
        found = _beat(strikes)
    if not found and len(strikes) == 2:
        (a, first), (b, second) = strikes

        def dies(at, until, db):                           # as far as that under its own level, not under that of the louder one
            return np.max(levels[at + 2 * ONE_TICK:until], initial=-math.inf) <= np.max(levels) + db - ASIDE_DB
        if b - a <= BEAT and dies(a, b - 2 * LEAD_IN, first) and dies(b, None, second):
            found = 1, float(b - a), 0.0
    if found:
        many, beat, _ = found
        first = float(np.max(levels[:STEP]) - np.max(levels))
        if first >= np.median([db for _, db in strikes]) - ASIDE_DB and abs(strikes[many - 1][0] - beat) <= max(STEP, UNEVEN * beat):
            strikes = [(0, first), *strikes]
    return levels, strikes, found, alone


def _over_its_end(levels, strikes, found):
    """(how long (ms) after its last strikes the first ones come again in a clip that goes round as it is, of the strikes that make a beat the one furthest off it; whether it is in
    time so; whether what passes there is a rest of its own). A clock that was cut out anywhere is silent for less than a beat at either end, so for less than two in all: it is a rest
    where a strike is missing at one end alone, or as good as two beats pass. Of two strikes it is not known that they come evenly: a beat and a half may be what lies between two pairs."""
    many, beat, uneven = found
    at = np.array([ms for ms, _ in strikes])
    before, after = at[:many], len(levels) - at[-many:]
    round_it, off = before + after, max(STEP, uneven)
    rests = (round_it >= REST * beat) & ((np.maximum(before, after) >= beat + off) | (round_it >= 2 * beat - off) | (len(at) < 3))
    furthest = float(round_it[np.argmax(np.abs(round_it - beat))])
    return furthest, abs(furthest - beat) <= max(STEP, OFF_BEAT * beat, 2 * uneven), bool(np.any(rests))


def in_step(x):
    """Whether the strikes of a clip, where they come evenly, come evenly round its end too, or with a rest of its own there. A clock that was cut out where it happened to be is
    silent at both its ends, and they join; but it would tick early or late each time round."""
    levels, strikes, found, _ = _beaten(x)
    return not found or any(_over_its_end(levels, strikes, found)[1:])


def _said_of_its_join(beat, over):
    return f'its beat is {beat / 1000:.2f} s, and {over / 1000:.2f} s over its join'


def at_its_join(x):
    """What to say of a clip that goes round as it is where its strikes come evenly, but not over its join, or with a rest there; else ''."""
    levels, strikes, found, _ = _beaten(x)
    over, in_time, _ = _over_its_end(levels, strikes, found) if found else (0, True, False)
    return '' if in_time else _said_of_its_join(found[1], over)


def _as_far(levels, a, b):
    """How many ms lie from one strike to another: b - a, but for the few by which their beginnings were not read alike: where the one rises as the other does."""
    loud = np.concatenate([np.zeros(2 * ONE_TICK), 10 ** (levels / 20), np.zeros(3 * ONE_TICK)])
    rises = np.maximum(loud[4:] - loud[:-4], 0)                            # in the 4 ms round every one
    alike = np.correlate(rises[b:][:5 * ONE_TICK], rises[ONE_TICK + a:][:3 * ONE_TICK], 'valid')
    at = int(min(np.flatnonzero(alike >= 0.9 * np.max(alike)), key=lambda k: abs(k - ONE_TICK)))           # one that pulses is alike more than once
    while (up := int(np.argmax(alike[max(0, at - 1):at + 2])) + max(0, at - 1)) != at:
        at = up
    return b - a + at - ONE_TICK


def _faded(tail, head, r=None):
    """A clip's end faded into what lies before its start, as loud on the way as either: `r`, how alike they are."""
    n = len(tail)
    if r is None:
        r = float(np.sum(tail * head) / np.sqrt(np.sum(np.square(tail)) * np.sum(np.square(head)) + 1e-30))
    t, r = np.arange(n)[:, None] / n, min(max(r, 0.0), 1.0)
    return (tail * (1 - t) + head * t) / np.sqrt((1 - t) ** 2 + t ** 2 + 2 * r * t * (1 - t))


def from_strike_to_strike(x, whole=False, beaten=None):
    """What `closed` gives for a clip that beats evenly, or ticks just twice, else None: it goes round from just before one strike to just before another some beats on,
    or whole where it rests at its end. So the beat is the recording's own and no strike is laid over another: the end fades into what lies before the first of them."""
    levels, strikes, found, alone = beaten or _beaten(x)
    if not found:
        return None
    many, beat, _ = found
    at, (over, _, rests) = [ms for ms, _ in strikes], _over_its_end(levels, strikes, found)
    if rests and not alone:                                                # a bed with some strikes in it
        return None
    if rests:
        lead, end = 0, len(x)
        first = fade = max(0, min(at[0] - LEAD_IN, (len(levels) - at[-1]) // 2, int(1000 * CROSSFADE_S))) * RATE // 1000
        said = f'goes round with the rest it has: {_said_of_its_join(beat, over - 1000 * first / RATE)}'
    else:
        usual = [float(np.median([db for _, db in strikes[k::many]])) for k in range(many)]
        full = [i for i, (_, db) in enumerate(strikes) if whole or db >= usual[i % many] - STEADY_DB]          # but for what was faded in and out
        i, last = full[0], full[-1] + 1
        if last == len(at):                                                # as far as the next would come, where the clip goes on until then
            at += [ms for ms in (int(round(at[k - many] + beat)) for k in range(last, last + many)) if ms <= len(levels) + STEP]
        last = min(last + many - 1, len(at) - 1) if last >= len(strikes) else last
        i = next((k for k in range(i, i + many + 1) if k + FEW * many <= last and at[k] >= ONE_TICK), i)       # one with room before it to fade in, where beats enough are left
        n = i + (last - i) // many * many
        if n == i:
            return None
        lead = max(0, at[i] - LEAD_IN)
        fade = min(lead, (at[i] - at[i - 1] if i else 2 * lead) // 2, (at[n] - at[n - 1]) // 2, int(1000 * CROSSFADE_S)) * RATE // 1000
        far = _as_far(levels, at[i], at[n]) if n < len(strikes) else _as_far(levels, at[i], at[n - many]) + int(round(beat))
        first, end = lead * RATE // 1000, (lead + far) * RATE // 1000
        beats = (n - i) // many
        said = f"goes round from strike to strike, {beats} beat{'s' if beats > 1 else ''} of {beat / 1000:.2f} s"
    if end - first < LEAST_LOOP_S * RATE:
        return None
    y = np.concatenate([x[first:end], np.zeros((max(0, end - len(x)), x.shape[1]))])
    before = x[first - fade:first]
    if fade < LEAD:                                                        # it starts on its first strike
        fade, before = LEAD, np.zeros((LEAD, x.shape[1]))
    y[-fade:] = _faded(y[-fade:], before)
    return y, (first, min(end, len(x))), said


def _bed(x):
    """(first, last) frame of the part of a clip where it stands at its usual level: what a generator fades in and out at its ends is no part of a loop."""
    w = RATE // 20
    levels = np.array([10 * math.log10(max(float(np.mean(np.square(x[i:i + w]))), 1e-20)) for i in range(0, len(x) - w + 1, w)])
    if len(levels) < 4:
        return 0, len(x)
    steady = np.flatnonzero(np.abs(levels - np.median(levels)) <= STEADY_DB)
    if 2 * len(steady) < len(levels):                                      # it ticks, or comes and goes: it has no usual level
        return 0, len(x)
    return int(steady[0]) * w, len(x) if steady[-1] == len(levels) - 1 else (int(steady[-1]) + 1) * w


def closed(x, whole=False):
    """(one period of a loop made of the clip, the frames of it that were used, what to say): its end faded into its start. `whole`: its softer ends too."""
    beaten = _beaten(x)
    if beats := from_strike_to_strike(x, whole, beaten):
        return beats
    long, (first, last) = len(x), (0, len(x)) if whole else _bed(x)
    x = x[first:last]
    if len(x) < LEAST_LOOP_S * RATE:
        raise ClipError(f'too short to go round as a loop: {len(x) / RATE:.2f} s of it stand at one level')
    fade = min(len(x) // 3, int(CROSSFADE_S * RATE))
    lags = min(int(LAG_S * RATE), len(x) // 3)
    head, tail = x[:fade], x[len(x) - fade - lags:]
    size = fast_length(len(tail) + fade)
    both = sum(np.fft.irfft(np.fft.rfft(tail[:, c], size) * np.conj(np.fft.rfft(head[:, c], size)), size)[:lags + 1] for c in range(x.shape[1]))
    power = np.concatenate([[0.0], np.cumsum(np.sum(np.square(tail), axis=1))])
    own = float(np.sum(np.square(head)))
    alike = both / np.sqrt(np.maximum(power[fade:fade + lags + 1] - power[:lags + 1], 1e-6 * own) * own + 1e-30)    # nothing is alike to silence
    best = float(np.max(alike))
    at = int(np.flatnonzero(alike >= best - NO_WORSE * (1 - best) - SAME)[-1])
    at += int(np.argmax(alike[max(0, at - BESIDE):at + BESIDE + 1])) - min(at, BESIDE)
    y = x[:len(x) - fade - lags + at].copy()
    y[:fade] = _faded(tail[at:at + fade], head, float(alike[at]))
    beside = at_its_join(y) if beaten[2] else ''                           # strikes in a bed, or too close together to be cut from the one to the other
    return y, (first, last), f'{"its softer ends left out, " if (first, last) != (0, long) else ""}its end faded into its start over {fade / RATE:.1f} s{"; " + beside if beside else ""}'


def _loudness(x):
    """How loud a clip is every 5 ms, less what it is on the whole."""
    w = RATE // 200
    e = np.sqrt(np.mean(np.square(x[:len(x) // w * w]).reshape(len(x) // w, -1), axis=1))
    return e - np.mean(e), float(np.mean(e))


def _alike(a, b):
    return float(np.sum(a * b) / math.sqrt(np.sum(np.square(a)) * np.sum(np.square(b)) + 1e-30))


def _swells(x):
    """After how many times 5 ms the loudness of a clip comes again, and again after that, where it comes and goes evenly from its start to its end: rings, a siren, an
    engine that idles. None for every other clip, one that rests at an end among them."""
    n = len(x) // (RATE // 200)
    most = int(n / SWELLS)
    if most <= SWELL:
        return None
    e, usual = _loudness(x)
    if np.std(e) < 0.25 * usual:
        return None
    both = np.fft.irfft(np.abs(np.fft.rfft(e, 2 * n)) ** 2)[:most + 1]
    power = np.concatenate([[0.0], np.cumsum(np.square(e))])
    lags = np.arange(most + 1)
    alike = both / np.sqrt(power[n - lags] * (power[n] - power[lags]) + 1e-30)
    least = max(AS_BEFORE, float(np.max(alike[SWELL:])) - 0.05)
    k = next((k for k in range(SWELL, most) if alike[k] >= least and alike[k] >= max(alike[k - 1], alike[k + 1])), None)
    if k is None:
        return None
    tops = usual + np.max(e[:n // k * k].reshape(-1, k), axis=1)
    return k if usual + min(np.max(e[:k]), np.max(e[-k:])) >= 0.5 * np.median(tops) else None               # it swells in its first and its last round too


def put_in_step(x):
    """What is made of a clip that joins as it is, but comes round early or late beside its own strikes or swells: as `closed` gives it. None where it keeps time, or
    where `closed` does no better. A phone that was cut off in the pause between two rings is silent at both its ends, and one of its pauses would be the shorter."""
    if not in_step(x):
        return from_strike_to_strike(x)
    k = _swells(x)

    def goes_on(y):                                        # how alike the first round is to the one before the end, after which it comes, and how far beside it, in rounds
        e = _loudness(y)[0]
        if len(e) < k:
            return -1.0, 1.0
        at = int(np.argmax(np.fft.irfft(np.fft.rfft(e[:k]) * np.conj(np.fft.rfft(e[-k:])), k)))
        return _alike(e[-k:], e[:k]), min(at, k - at) / k
    if k is None or (now := goes_on(x))[0] >= 0.8 or now[0] >= 0.5 and now[1] <= UNEVEN:
        return None
    with contextlib.suppress(ClipError):
        made = closed(x)
        return made if goes_on(made[0])[0] >= 0.8 else None
    return None


def carried_round(x, frames):
    """One period of a loop in `frames` samples: resampled as the circle it is, so that its join stays what it was."""
    if frames == len(x):
        return x
    spectrum = np.fft.rfft(x, axis=0)
    out = np.zeros((frames // 2 + 1, x.shape[1]), dtype=complex)
    keep = min(len(spectrum), len(out))
    out[:keep] = spectrum[:keep]
    return np.fft.irfft(out, frames, axis=0) * (frames / len(x))
