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
RISE = 20                          # a strike comes up within so many ms, and it is where a sound starts, however much (ms) of these lies before it:
NOISE_MS, NOISE_DB, EVEN_DB = 1000, 12.0, 6.0     # the recording's own noise, so far under the strike and, if it lasts longer than WAITED, FAINT_DB under the loudest: nothing in it stands out by more, and it is over the recording's quiet by OVER_HISS_DB at most
FAINT_MS, FAINT_DB = 150, 30.0     # and whatever is as soft as that beside the strike
LATE, WAITED = 5, 30               # less than the first (ms) is left as it is, and a strike that comes later than the second all the same is told of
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
LEAST_FADE_S = 0.25                   # where a loop of a length asked for leaves less, its end fades into its start over this long, or an eighth of a short one
HEEL_S = 0.17                      # single strikes are further apart than this: a heel and its toe are not, two steps of a run or two knocks are
RUN_OF, RUN_S = 4, 2.0              # a part that holds four strikes or more in more than 2 s is a run of them
ONE_TICK = 50                      # a clock's tick may be two clicks that lie no further apart than this (ms)
STRIKES, BEAT, UNEVEN = 4, 4000, 0.08     # strikes come evenly when one to four of them make a beat of at most 4 s, and none is further off it than 8 % of it
STEP, OFF_BEAT, REST = 10, 0.025, 1.5     # out of step: by more than 10 ms, 2.5 % of the beat and twice what is uneven inside; one of a beat and a half may be a rest: _rests
ASIDE_DB = 12.0                    # strikes this far under the usual one may be no part of the beat, and what lies this far under what is near it is no sound of its own
TOLD = 8                           # how many parts of a clip a line names
NAMED = 6                          # ... and how many of the best of a recording a search names
GROUPS = 16                        # up to this many takes a search tells that they are groups
CLICK_MS = 20                      # what is left out and shorter than this is not named: there is nothing in it to go back for
NEAR_MS = 1500                     # what lies ASIDE_DB under a sound that comes no longer than this before it or after it goes with that one
TICK_MS, UNLIKE_DB, NEXT_BUT_ONE = 60, 3.0, 0.7      # a clock's tick is not its tock where what sounds this long from a beat on and from the next lies so far apart, and what sounds from every other one less than this part of it
ALONE_DB = 20.0                    # strikes with nothing much between them: most of the clip lies this far under them
SWELLS, SWELL, AS_BEFORE = 2.2, 40, 0.85     # it swells evenly where its loudness (every 5 ms) comes again more than twice, 0.2 s or more apart, and this alike
LEAD_IN, FEW = 4, 4                # a loop of strikes starts this many ms before one of them: the first with ONE_TICK before it that leaves this many beats
STEADY_DB = 4.0                    # a bed is taken from where it stands within this much of its usual level
TOP = 0.05                         # at another rate the top twentieth of what there is fades out: cut off at one stroke, a sound rings before it begins
GAP_NEAR_S, GAP_DB = 0.25, 12.0    # a clip goes round with a gap when it falls, this near its join, this far under the quietest moment of its middle


class ClipError(ValueError):
    """A clip that cannot be made ready; the text says why, for the person who has it."""


class TooShort(ClipError):
    """A clip that holds no loop as long as the one asked for: `most`, how many frames one of it can last."""

    def __init__(self, most):
        super().__init__(f'goes round for {math.floor(100 * most / RATE) / 100:g} s at most')
        self.most = most


def rated(x, from_rate, to_rate):
    """x (n x channels) at another rate, every frequency where it was, those at the very top fading out (TOP). `instruments.resample`, which a render's files rest on, takes
    a clip's length as it is: here silence is added until both transforms are of a length that is quick, ten times as a rule, and the rates' ratio is exact."""
    if from_rate == to_rate:
        return x
    common = math.gcd(from_rate, to_rate)
    p, q = from_rate // common, to_rate // common
    k = fast_length(-(-(len(x) + 4096) // p))
    spectrum = np.fft.rfft(x, p * k, axis=0)
    out = np.zeros((q * k // 2 + 1, x.shape[1]), dtype=complex)
    keep = min(len(spectrum), len(out))
    out[:keep] = spectrum[:keep]
    top = max(1, round(TOP * keep))
    out[keep - top:keep] *= 0.5 + 0.5 * np.cos(np.linspace(0, math.pi, top))[:, None]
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


def ground(x):
    """What `trimmed` takes for (the hiss, the quiet) under a part of x: that of the whole. A part has too little silence to tell its own soft end from hiss."""
    return _ground(_levels(x)) if len(x) else (None, SILENT_DB)


def _ground(levels):
    every = np.array([np.mean(part) for part in np.array_split(levels, max(1, len(levels) // HISS_WINDOW))])
    heard = every[every > SILENT_DB]
    return _hiss(levels), float(np.percentile(heard, 10)) if len(heard) else SILENT_DB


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
    y = x - offset
    edges = np.flatnonzero(np.diff(np.max(np.abs(x), axis=1) <= 10 ** (SILENT_DB / 20), prepend=False, append=False)).reshape(-1, 2)
    for a, b in edges[edges[:, 1] - edges[:, 0] >= WINDOW]:              # digital silence lies at nothing: it would be heard for as long as it lasts
        y[a:b] = x[a:b]
    return y, float(offset[np.argmax(np.abs(offset))])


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
        least, most = math.ceil(100 * SHORTEST * len(x) / RATE) / 100, math.floor(100 * LONGEST * len(x) / RATE) / 100       # these two can be asked for as they stand
        raise ClipError(f'its {len(x) / RATE:.2f} s can be made {least:.2f} to {most:.2f} s long')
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
    return ended(x, len(x)), n / RATE


def ended(x, frames):
    """x until `frames`, its end faded out."""
    y = x[:frames].copy()
    n = min(CUT_MOST, int(CUT_PART * len(y)))
    y[len(y) - n:] *= np.cos(np.linspace(0, math.pi / 2, n))[:, None] ** 2
    return y


def rung_out(x, least, most=None):
    """x until it has died away, its end faded: `least` frames of it at any rate, and no more than `most`."""
    levels = _levels(x)
    end = min(len(x), max(int(np.flatnonzero(levels > levels.max() - TAIL_DB)[-1]) * HOP + WINDOW, least))
    if most and end > most:
        return ended(x, most)
    y, n = x[:end].copy(), min(FADE_OUT, end // 3)
    y[end - n:] *= np.cos(np.linspace(0, math.pi / 2, n))[:, None] ** 2
    return y


def loudest(x):
    """At which frame x is at its loudest."""
    return int(np.argmax(_levels(x))) * HOP


def fades(x):
    """Whether a clip that sounds nearly to its end has a fade of its own there. So have 148 of 691 recordings that `eased` would fade, and most of what an agent's own script made."""
    levels = _levels(x)
    return len(levels) > 30 and levels[-1] < levels[-30:-20].max() - OWN_FADE_DB


def trimmed(x, inside=False, of=None, named=False):
    """(the sound without the silence round it, its first frame, the frame after its last). `inside`: x was cut out of something longer, so that it
    may begin in the middle of a wave; `of`: what lies under that (`ground`); `named`: where x ends was said, so a soft end that hiss may hide goes on to there."""
    if silent(x):
        raise ClipError('holds only silence')
    levels = _levels(x)
    noise, quiet = of or _ground(levels)
    heard = np.flatnonzero(_over(levels, QUIET_DB, noise))
    if not len(heard):
        raise ClipError("nothing there stands out of the recording's hiss: keep takes that part as it is")
    late = _struck_later(levels, int(heard[0]), quiet)
    first = (int(heard[0]) + late) * HOP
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


def _struck_later(levels, first, quiet):
    """How many ms lie between `first`, where a sound is over silence, and the strike it begins with, where they hold only the recording's own noise or what is faint beside the strike: else 0."""
    late, near = 0, WINDOW // HOP                                        # windows as near as that to a strike hold some of it
    part = levels[first:first + NOISE_MS + RISE]
    over = np.flatnonzero(part > quiet + OVER_HISS_DB)
    if len(over) and near < over[0] <= NOISE_MS:
        noise, struck = part[:over[0] - near], part[over[0]:over[0] + RISE].max()
        under = NOISE_DB if over[0] <= WAITED else FAINT_DB              # long enough to be heard by itself, it may be how the sound begins: that strike, and no louder one after it, says how faint it is
        if noise.max() <= min(struck - under, np.median(noise) + EVEN_DB):
            late = int(over[0])
    late += _strike(levels[first + late:], FAINT_DB)
    return late if late >= LATE else 0


def _strike(levels, by, within=FAINT_MS):
    """The ms, within so many, at which the last strike begins that stands so far over all that comes before it, or 0."""
    part, near = levels[:within + RISE], WINDOW // HOP
    if len(part) <= near + RISE:
        return 0
    before = np.maximum.accumulate(part)[:len(part) - near - RISE + 1]
    struck = np.flatnonzero(np.lib.stride_tricks.sliding_window_view(part[near:], RISE).max(axis=1) >= before + by)
    return int(np.argmax(part > before[struck[-1]] + 3)) if len(struck) else 0


def comes_late(x):
    """At how many ms a finished cut's strike begins where something softer comes first, too loud to be left out unasked, or 0: whoever hears it waits for it, unless that belongs to it."""
    levels = _levels(x)
    at = _strike(levels, NOISE_DB, len(levels))
    if at < WAITED or levels[at:at + RISE].max() < levels.max() - NOISE_DB or at > FAINT_MS and len(takes(x)[0]) > 1:       # of several sounds the loudest is not the one to start with
        return 0
    return at


def stands_over(x, a, b):
    """By how many dB the loudest of a clip stands over all that lies between two of its frames."""
    levels = _levels(x)
    return float(levels.max() - levels[a // HOP:max(a // HOP + 1, b // HOP - WINDOW // HOP)].max())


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


def _ranked(levels, parts):
    """The parts, the best single sounds first: those like most in level and length, the ones that hold one strike and no other before the rest, then the nearest to them."""
    if not parts:
        return []
    tops = np.array(_tops(levels, parts))
    lengths = np.log2([max(b - a, 1) for a, b in parts])
    off = np.maximum(np.abs(tops - np.median(tops)) / USUAL_DB, np.abs(lengths - np.median(lengths)))
    return [parts[i] for i in sorted(range(len(parts)), key=lambda i: (max(1.0, off[i]), _again(levels, *parts[i]) if off[i] <= 1 else 0.0))]


def _asides(levels, parts, noise):
    """Those of the parts that are far softer than what is near them: a bounce comes after a strike, and so does an echo; before it a hand takes hold. By twice as
    much softer than the loudest of all, wherever it comes, a sound is not one of those that are wanted either, nor is one that hardly stands out of the noise."""
    top, floor = levels.max(), -np.inf if noise is None else noise + OVER_HISS_DB + 1
    return [(a, b) for (a, b), own in zip(parts, _tops(levels, parts))
            if max(levels[max(0, a - NEAR_MS):b + NEAR_MS].max(), top - ASIDE_DB) >= own + ASIDE_DB or own <= floor < top]


class _Way:
    """A clip parted in one way. `found`: its parts in ms; `parts`: the same, each until it has died away; `asides`: those of them that are none of its sounds, and `own` the
    others; `frames`: where each is cut out, with some of the silence round it."""

    def __init__(self, x, levels, noise, found):
        aside = _asides(levels, found, noise)
        self.found, self.parts = found, _died_away(levels, found, noise)
        self.asides = [part for part, was in zip(self.parts, found) if was in aside]
        self.own = [part for part in self.parts if part not in self.asides]
        self.frames = dict(zip(self.parts, _around(x, self.parts)))
        self.holds = max(_tops(levels, found), default=-np.inf) > levels.max() - ASIDE_DB               # its loudest moment: where that swells up, no strike is found

    def at_silences(self, count):
        """`count` takes, each of them one part or several, as (first part, last part), cut at the longest silences: where those stand out from the others, the takes
        are alike and none of them is asides alone; else none."""
        gaps = [b[0] - a[1] for a, b in zip(self.found, self.found[1:])]
        order = sorted(gaps, reverse=True)
        if not 1 < count <= len(gaps) or order[count - 2] < max(1000 * LEAST_GAP_S, APART * order[count - 1]):       # a strike may ring until the next: no silence
            return []
        cuts = sorted(sorted(range(len(gaps)), key=lambda i: -gaps[i])[:count - 1])
        groups = [self.parts[a:b + 1] for a, b in zip([0] + [i + 1 for i in cuts], cuts + [len(gaps)])]
        long = [group[-1][1] - group[0][0] for group in groups]
        alike = max(long) <= ALIKE * min(long) and max(map(len, groups)) <= IN_ONE
        return [(group[0], group[-1]) for group in groups] if alike and all(set(group) - set(self.asides) for group in groups) else []

    def of_length(self, long, timed):
        """(its own that last as long as asked, those that can: longer, and at their loudest well before they would end)."""
        fits, longer = [], []
        for part in self.own:
            lasts, loudest = timed(*self.frames[part])
            if long[0] <= lasts <= long[1]:
                fits.append(part)
            elif lasts > long[1] and loudest < (1 - CUT_PART) * long[1]:
                longer.append(part)
        return fits, longer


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


def _ways(x):
    """(the levels of a clip, and it parted in four ways: at its silences, at short ones too, by its strikes and by its single strikes)."""
    levels = _levels(x)
    noise = _hiss(levels)
    on = _over(levels, TAKE_UNDER_DB + 10, noise)
    silent = [_loud(levels, _pieces(on, 1000 * gap)) for gap in (TAKE_GAP_S, LEAST_GAP_S)]
    return levels, *(_Way(x, levels, noise, found) for found in (*silent, *_struck(levels, x)))


def _runs(parts, single):
    """How many strikes each of those parts holds that are runs of them. Whether one is wanted whole, as a laugh is, or step by step the sound does not say: over
    the 7,000 recordings of the library neither how deep it falls between the strikes nor how evenly or fast they come tells the two apart."""
    many = [sum(a - 20 <= at < b for at, _ in single) for a, b in parts]
    return [n for n, (a, b) in zip(many, parts) if n >= RUN_OF and b - a > 1000 * RUN_S]


def _sounds(x):
    """The sounds of a clip that `take=N` counts, in ms: those with silence between them, or its strikes where they are more."""
    _, apart, _, struck, _ = _ways(x)
    return max(apart.parts, struck.parts, key=len)


def shape(x):
    """What `takes` and `strikes` cut out of a clip, or None for silence: {'sounds': how many, 'groups': the numbers N for which takes=N gives groups of them,
    'strikes': how many single strikes, 'named': 'strikes' where the sounds are runs of those or all of it is one, else 'sounds', 'at': [(from, to), ...] of these in seconds,
    the best first, 'faint': how many more are too faint beside them, 'seconds': how long it is where it is one sound, 'loudest': whether its loudest moment is in one of these}."""
    if silent(x):
        return None
    levels, apart, _, _, each = _ways(x)
    noise, sounds, strikes = ground(x), apart.own, each.own
    single = len(strikes) > len(sounds) and bool(_runs(sounds, strikes) or len(sounds) == 1)

    def lies(way, part):
        a, b = way.frames[part]
        _, start, end = trimmed(x[a:b], inside=a > 0, of=noise)
        return math.floor((a + start) * 100 / RATE) / 100, min(math.ceil((a + end) * 100 / RATE) / 100, round(len(x) / RATE, 2))
    way = each if single else apart
    return {'sounds': len(sounds), 'groups': [n for n in range(2, min(len(sounds), GROUPS + 1)) if apart.at_silences(n)], 'strikes': len(strikes), 'named': 'strikes' if single else 'sounds',
            'at': [lies(way, part) for part in _ranked(levels, way.own)[:NAMED]], 'faint': sum(b - a >= CLICK_MS for a, b in way.asides),
            'seconds': round(float(np.subtract(*lies(apart, sounds[0])[::-1])), 2) if len(sounds) == 1 else None, 'loudest': way.holds}


def held(x):
    """Where (seconds) each of the sounds is of which `take=N` is the Nth."""
    return [] if silent(x) else [(a / 1000, b / 1000) for a, b in _sounds(x)]


def nth(x, n):
    """((first frame, frame after the last) of the nth sound that `held` lists, how many there are, how far it lies under the loudest of them in dB)."""
    parts = _sounds(x)
    if n > len(parts):
        raise ClipError(f"take={n}: it holds {len(parts)} sound{'s' if len(parts) != 1 else ''}")
    parts = _around(x, parts)
    return parts[n - 1], len(parts), softer(x, parts)[n - 1]


def _around(x, parts):
    """`parts` (ms) in frames, each with some of the silence round it: `trimmed` finds the start in that. None goes on into the next, whose strike would end it with a
    tick; what the one before it leaves in the few ms before a strike is no harm, and the strike is not faded in."""
    until = [(a[1] + b[0]) * HOP // 2 for a, b in zip(parts, parts[1:])] + [len(x)]
    return [(max(0, a * HOP - LEAD - WINDOW), min(end, b * HOP + WINDOW + AFTER)) for (a, b), end in zip(parts, until)]


def _tops(levels, parts):
    return [float(levels[a:max(b, a + 1)].max()) for a, b in parts]


def softer(x, parts):
    """How far each of the takes that `takes` found lies under the loudest of them in the clip, in dB."""
    tops = _tops(_levels(x), [(a // HOP, b // HOP) for a, b in parts])
    return [max(tops) - top for top in tops]


def where(parts, start=0.0):
    """Parts (ms) as they are told, in seconds of a clip that begins at `start` of its file: so from= and to= take one out."""
    return ', '.join(f'{start + a / 1000:.2f}-{start + b / 1000:.2f}' for a, b in parts[:TOLD]) + (' ...' if len(parts) > TOLD else '') + ' s'


def _lasting(long):
    return f'last {long[0]:g} to {long[1]:g} s' if long[0] else f'last {long[1]:g} s at most'


def takes(x, count=None, single=False, start=0.0, long=None, timed=None):
    """([(first frame, frame after the last)], what to say): the takes of one clip, by the silence between them, without the asides of one of them. `count`: as many as
    that, or as there are: by their strikes where a noise fills the clip, as rain does too, which is why a number has to ask for them. With more in the clip, the
    silences that stand out decide, or the cleanest of the usual ones are kept. `single`: its strikes, whatever silence there is. `start`: where in its file (s) the
    clip begins, for what is said. `long`: (at least, at most) how long each is to last, in seconds; `timed`: (how long what is cut out between two frames lasts, when it is loudest)."""
    levels, apart, closer, struck, each = _ways(x)
    least = bool(long and long[0])                                         # then a heel is not taken for a step
    ways = [each, *[struck] * least, closer] if single else [apart, *([struck, closer, *[each] * least] if count or long else [])]
    ways = [way for way in ways if way.own and (single or way.holds)]
    enough = max(count or 1, 1 if single else 2)                           # one sound that holds many strikes is not yet the one asked for
    way = next((way for way in ways if len(way.own) >= enough), max(ways, key=lambda way: len(way.own)))
    if single and len(way.parts) == 1 and not each.parts:
        raise ClipError(f"{count} strike{'s' if count != 1 else ''} asked for, and it holds none")
    groups = way.at_silences(count) if not single and count and count < len(way.own) else []
    if groups:
        parts = [(a[0], b[1]) for a, b in groups]
        frames = [(way.frames[a][0], way.frames[b][1]) for a, b in groups]
        if not long or all(long[0] <= timed(*cut)[0] <= long[1] for cut in frames):
            return frames, '; '.join(filter(None, [f'cut at its {count - 1} longest silences', '' if long else _run_in(parts, each.own, count)]))
    said, own = '', way.own
    if long:
        way, own, said = _of_that_length(ways, levels, count, long, timed)
    elif count and count < len(own):
        said = f"{count} of its {len(way.parts)} {'strikes' if single else 'sounds'}, of the usual length and level"
        own = sorted(_ranked(levels, own)[:count])
    more = '' if single or long else _run_in(own, each.own, count)
    faint = [part for part in way.asides if part[1] - part[0] >= CLICK_MS]
    left = faint and f'left out, too faint beside the rest, as a bounce is: {where(faint, start)}'
    if not long and count and len(own) < count:
        more = more or not single and len(each.own) >= count and f'strikes={count} cuts its single strikes out'
        said = f'{len(own)} of the {count} asked for' + ('' if left or more else ': it holds no more')
    if not count and not long and len(own) == 1:                           # two close together are one take
        what, strikes = ('strikes', len(each.own)) if len(each.own) > len(struck.own) or not struck.holds else ('takes', len(struck.own))
        return [way.frames[own[0]]], (f'one sound; {left}: without takes they stay with it' if left else 'one sound only' if strikes < 2 else
                                      f'one sound, for no silence parts it: {what}={min(4, strikes)} cuts {min(4, strikes)} of its {strikes} strikes out, loop makes it go round')
    over = levels.max() - max(_tops(levels, own))                          # where most are soft, the usual ones are; and what swells up is no strike
    loud = over >= ASIDE_DB and f'its loudest, {over:.0f} dB over these at {start + int(np.argmax(levels)) / 1000:.2f} s, is not among them'
    said = [said, loud, left if not count or len(own) < count else '', more]
    return [way.frames[part] for part in own], '; '.join(filter(None, said))


def _run_in(parts, each, count):
    """What to say of parts that hold a run of strikes."""
    runs = _runs(parts, each)
    if not runs:
        return ''
    many = f'{min(runs)} to {max(runs)}' if min(runs) < max(runs) else f'{runs[0]}'
    which = 'it holds' if len(parts) == 1 else 'each holds' if len(runs) == len(parts) else f"{len(runs)} of them hold{'s' if len(runs) == 1 else ''}"
    return f"{which} {many} strikes: strikes={count or min(4, len(each))} cuts {'a single one' if count == 1 else 'single ones'} out"


def _of_that_length(ways, levels, count, long, timed):
    """(the way to part a clip in which the most sounds last as long as asked, those of them that are given, what to say). Longer ones come after them, to be ended there."""
    best = None
    for way in ways:
        fits, longer = way.of_length(long, timed)
        rank = (len(fits) >= (count or max(1, len(way.own) / 2)), 0 if count is None else min(count, len(fits) + len(longer)), len(fits))
        if best is None or rank > best[0]:
            best = rank, way, fits, longer
        if rank[0]:
            break
    _, way, fits, longer = best
    there, can = len(way.parts), len(fits) + len(longer)
    if not can:
        least, most = (f'{pick(timed(*way.frames[part])[0] for part in way.own):.2f}' for pick in (min, max))
        raise ClipError(f"{f'none of its {there} sounds' if there > 1 else 'its one sound does not'} {_lasting(long)}: {'they last' if there > 1 else 'it lasts'} {least if least == most else f'{least} to {most}'} s")
    own = sorted((_ranked(levels, fits) + _ranked(levels, longer))[:count])
    if count and can < count:
        said = f'{can} of the {count} asked for: ' + (f'no other of its {there} sounds can {_lasting(long)}' if can < there else 'it holds no more')
    elif len(own) < can:
        said = f'{len(own)} of its {there} sounds, ' + (f'{can} of which can {_lasting(long)}' if can < there else 'of the usual length and level')
    else:
        said = f'the {can} of its {there} sounds that can {_lasting(long)}' if can < there else ''
    return way, own, said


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


def _by_turns(x, at, many):
    """Whether the beats of a clip, of so many strikes each, are of two kinds by turns, as a clock's tick is not its tock: each sounds like the next but one, and unlike the next."""
    long = TICK_MS * RATE // 1000
    parts = [part for ms in at if len(part := x[max(0, ms - LEAD_IN) * RATE // 1000:][:long]) == long]
    if len(parts) < 4 * many or np.min(np.diff(at)) < 2 * TICK_MS:
        return False
    next_, after = (float(np.median([check.spectral_distance_db(a, b) for a, b in zip(parts, parts[k * many:])])) for k in (1, 2))
    return next_ >= UNLIKE_DB and after <= NEXT_BUT_ONE * next_


def _beaten(x):
    """(the levels of a clip, its strikes, their beat as `_beat` has it, whether little lies between them, after how many beats it sounds the same again: 2 for a tick and a tock). A soft second click here and there may be no part of the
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
    return levels, strikes, found, alone, 2 if found and _by_turns(x, [ms for ms, _ in strikes], found[0]) else 1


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
    silent at both its ends, and they join; but it would tick early or late each time round, or tick twice where its tock should come."""
    return not at_its_join(x, rests=False)


def _said_of_its_join(beat, over):
    return f'its beat is {beat / 1000:.2f} s, and {over / 1000:.2f} s over its join'


def at_its_join(x, rests=True):
    """What to say of a clip that goes round as it is where its strikes come evenly, but not over its join, or with a rest there (unless `rests` is False); else ''."""
    levels, strikes, found, _, turns = _beaten(x)
    over, in_time, rest = _over_its_end(levels, strikes, found) if found else (0, True, False)
    if in_time or rest and not rests:
        return 'every other beat is alike, and two that are come one after the other over its join' if turns > 1 and not rest and len(strikes) % (found[0] * turns) else ''
    return _said_of_its_join(found[1], over)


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


def from_strike_to_strike(x, whole=False, beaten=None, long=None):
    """What `closed` gives for a clip that beats evenly, or ticks just twice, else None: it goes round from just before one strike to just before another some beats on,
    or whole where it rests at its end. So the beat is the recording's own and no strike is laid over another: the end fades into what lies before the first of them.
    `long`: as many beats as last no less than so many frames; of two strikes with a longer rest, as much of the rest."""
    levels, strikes, found, alone, turns = beaten or _beaten(x)
    if not found:
        return None
    many, beat, _ = found
    at, (over, _, rests) = [ms for ms, _ in strikes], _over_its_end(levels, strikes, found)
    if rests and not alone:                                                # a bed with some strikes in it
        return None
    first = fade = max(0, min(at[0] - LEAD_IN, (len(levels) - at[-1]) // 2, int(1000 * CROSSFADE_S))) * RATE // 1000
    if rests and (long or 0) > len(x) - first + STEP * RATE // 1000:
        raise TooShort(len(x) - first)
    less, final = bool(long) and long < len(x) - first - STEP * RATE // 1000, at[-1]
    if by_beats := less or not rests:
        kinds = many * turns
        usual = [float(np.median([db for _, db in strikes[k::kinds]])) for k in range(kinds)]
        full = [i for i, (_, db) in enumerate(strikes) if whole or db >= usual[i % kinds] - STEADY_DB]         # but for what was faded in and out
        i, last = full[0], full[-1] + 1
        if last == len(at):                                                # as far as the next would come, where the clip goes on until then
            at += [ms for ms in (int(round(at[k - many] + beat)) for k in range(last, last + many)) if ms <= len(levels) + STEP]
        last = min(last + many - 1, len(at) - 1) if last >= len(strikes) else last
        i = next((k for k in range(i, i + many + 1) if k + FEW * many <= last and at[k] >= ONE_TICK), i)       # one with room before it to fade in, where beats enough are left
        kinds = kinds if last - i >= kinds else many

        def far(i, n):                                                     # the ms between two strikes, of which the later may be the one that would come next
            return _as_far(levels, at[i], at[n]) if n < len(strikes) else _as_far(levels, at[i], at[n - kinds]) + int(round(beat * kinds / many))
        n = i + (last - i) // kinds * kinds                                # a tick follows a tock over the join too
        if long:                                                           # the next whole number of them that is no shorter, by the strikes themselves: a clock may hurry
            whole_ones = ((k, m) for k in dict.fromkeys((i, full[0])) for m in range(k + kinds, last + 1, kinds))
            by_beats = next(((k, m) for k, m in whole_ones if far(k, m) >= 1000 * long / RATE - STEP), None)
            if not by_beats and not rests:
                raise TooShort(max(far(k, k + (last - k) // kinds * kinds) for k in (i, full[0])) * RATE // 1000)
            i, n = by_beats or (i, n)
    if by_beats:
        if n == i:
            return None
        lead = max(0, at[i] - LEAD_IN)
        fade = min(lead, (at[i] - at[i - 1] if i else 2 * lead) // 2, (at[n] - at[n - 1]) // 2, int(1000 * CROSSFADE_S)) * RATE // 1000
        first, end = lead * RATE // 1000, (lead + far(i, n)) * RATE // 1000
        beats = (n - i) // many
        said = f"goes round from strike to strike, {beats} beat{'s' if beats > 1 else ''} of {beat / 1000:.2f} s" + (', an even number, as every other one is alike' if kinds > many else '')
    else:
        lead, end = 0, len(x)
        if less:                                                           # as much of its rest as the length asks for; the last strike is heard out
            first, heard = max(0, at[0] - LEAD_IN) * RATE // 1000, min(len(x), int((final + beat / many) * RATE / 1000))
            first = min(first, len(x) - max(long, heard - first))
            end = max(first + long, heard)
            fade = min(first, (end - final * RATE // 1000) // 2, int(CROSSFADE_S * RATE))
        said = f"goes round with {'a part of ' if less else ''}the rest it has: {_said_of_its_join(beat, over - 1000 * (first + len(x) - end) / RATE)}"
    if end - first < LEAST_LOOP_S * RATE and not long:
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


def longest(frames):
    """How many frames a loop can last that is made of so many: they hold the fade and what its length is searched over too."""
    return max(frames - BESIDE - int(LEAST_FADE_S * RATE), int(frames / (1 + 1 / 200 + 1 / 8)))


def holds_one(x, rate, seconds, whole=False):
    """Whether a loop of so many seconds can be made of a clip, which may have a rate of its own."""
    first, last = (0, len(x)) if whole else _bed(x)
    return longest(int((last - first) * RATE / rate)) >= seconds * RATE


def _most_even(x, first, last, long):
    """(first, last, how many frames its end fades over, how far apart the lengths lie among which the best one is searched) of the part of a clip that a loop of `long` frames is made of:
    where, between these two frames, its level keeps nearest to the usual one."""
    beside = min(BESIDE, long // 200)
    room = last - first - long - beside
    if room < min(int(LEAST_FADE_S * RATE), long // 8):
        raise TooShort(longest(last - first))
    fade, w = min(room, long // 2, int(CROSSFADE_S * RATE)), RATE // 20
    levels = np.array([10 * math.log10(max(float(np.mean(np.square(x[i:i + w]))), 1e-20)) for i in range(first, last - w + 1, w)])
    off, over = np.concatenate([[0.0], np.cumsum(np.square(levels - np.median(levels)))]), -(-(long + beside + fade) // w)
    first += int(np.argmin(off[over:] - off[:len(off) - over])) * w if over < len(off) else 0
    return first, first + long + beside + fade, fade, 2 * beside


def _rounds(x):
    """([after how many frames a clip that swells evenly is the same again once, twice and so on, as often as it does], how many frames a round lasts, (first, last) of the part of it that swells so): a
    rest at its start or its end that is longer than those between is no part of that. Of an alarm of two tones by turns, every other length. ([], 0, (0, all of it)) for every other clip."""
    w, e = RATE // 200, sum(_loudness(x))
    loud = e >= 0.3 * np.percentile(e, 98)
    first, last = int(np.argmax(loud)), len(e) - int(np.argmax(loud[::-1]))
    k = _swells(x) or _swells(x[first * w:last * w])
    if not k:
        return [], 0, (0, len(x))
    rest = k - int(np.mean(loud[first:last]) * k)
    first, last = max(0, first - rest), min(len(e), last + rest)
    e, at = e[first:last] - np.mean(e[first:last]), [k]
    while (n := len(at) + 1) * k <= len(e):                # the error of a round read to 5 ms would add up: each length is looked for beside what those before it come to, and where less than half a
        near = at[-1] * n // (n - 1)                       # round is left to go by, that is all there is to tell
        at.append(max(range(near - 3, min(near + 3, len(e) - k // 2) + 1), key=lambda i: _alike(e[i:], e[:len(e) - i]), default=near))
    loudest = first + int(np.argmax(e[:k]))
    return [n * w for n in at][1::2] if _by_turns(x, [(loudest + n) * 5 for n in (0, *at)], 1) else [n * w for n in at], at[-1] * w // len(at), (first * w, last * w)


def closed(x, whole=False, long=None):
    """(one period of a loop made of the clip, the frames of it that were used, what to say): its end faded into its start. `whole`: its softer ends too. `long`: one of so many frames, made of
    where the clip is most even; of a clip that beats or swells evenly, as many whole beats as last no less. TooShort where it holds none that long."""
    beaten = _beaten(x)
    if beats := from_strike_to_strike(x, whole, beaten, long):
        return beats
    there, (first, last) = len(x), (0, len(x)) if whole else _bed(x)
    if last - first < LEAST_LOOP_S * RATE:
        raise ClipError(f'too short to go round as a loop: {(last - first) / RATE:.2f} s of it stand at one level')
    fade, lags = min((last - first) // 3, int(CROSSFADE_S * RATE)), min(int(LAG_S * RATE), (last - first) // 3)
    went = ''
    if long:
        rounds, every, (a, b) = _rounds(x[first:last])
        rounds = [n for n in rounds if n <= longest(b - a)]
        if enough := [n for n in rounds if n >= long - STEP * RATE // 1000]:
            long, first, last = enough[0], first + a, first + b
            went = f"{(many := round(long / every))} round{'s' * (many > 1)} of {every / RATE:.2f} s, "
        elif rounds and last - first - (b - a) < every:    # nothing else of it is left
            raise TooShort(rounds[-1])
        begins = first
        first, last, fade, lags = _most_even(x, first, last, long)
        into = (first - begins) % every if went else 0     # from the start of a round, and not out of the middle of a ring
        first, last = first - into, last - into
    x = x[first:last]
    head, tail = x[:fade], x[len(x) - fade - lags:]
    size = fast_length(len(tail) + fade)
    both = sum(np.fft.irfft(np.fft.rfft(tail[:, c], size) * np.conj(np.fft.rfft(head[:, c], size)), size)[:lags + 1] for c in range(x.shape[1]))
    power = np.concatenate([[0.0], np.cumsum(np.sum(np.square(tail), axis=1))])
    own = float(np.sum(np.square(head)))
    alike = both / np.sqrt(np.maximum(power[fade:fade + lags + 1] - power[:lags + 1], 1e-6 * own) * own + 1e-30)    # nothing is alike to silence
    best = float(np.max(alike))
    at = int(np.argmax(alike)) if long else int(np.flatnonzero(alike >= best - NO_WORSE * (1 - best) - SAME)[-1])
    at += int(np.argmax(alike[max(0, at - BESIDE):at + BESIDE + 1])) - min(at, BESIDE)
    y = x[:len(x) - fade - lags + at].copy()
    y[:fade] = _faded(tail[at:at + fade], head, float(alike[at]))
    beside = at_its_join(y) if beaten[2] else ''                           # strikes in a bed, or too close together to be cut from the one to the other
    where_from = 'from where it is most even, ' if long else 'its softer ends left out, ' if (first, last) != (0, there) else ''
    return carried_round(y, long or len(y)), (first, last), f'{where_from}{went}its end faded into its start over {fade / RATE:.1f} s{"; " + beside if beside else ""}'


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
