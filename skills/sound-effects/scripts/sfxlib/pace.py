"""A recipe's sound made as long as it is asked to be. A person says how long a sound is heard; a recipe has a length, or notes and a ring, and a tail that dies away
under them. So the recipe's own times move first, all by one factor and each within its range: it stays what the recipe says. Where they end, the whole of it is played
slower or faster; and what is still over is faded out: a ring, but no note of it. A length that cannot hold them all is refused."""
import math

import numpy as np

from . import RATE, dsp, recipes, render, variants

HEARD_DB = 40.0                    # a small sound has ended for the ear this far under its loudest 5 ms, ...
WINDOW = 240
FADE = 0.08                        # ... and the last of its length after that, this share of it, fades to nothing
CUT_FADE = 0.25                    # one that rings on past its length is faded over this share of it
NEAR, NEAR_S = 0.02, 0.002         # this much too short, or twice as much too long, it is as long as asked: what is over goes with the fade
SLOWER = (0.5, 8.0)                # the whole of a sound is played at most twice as fast and eight times as slowly
TRIES = 8
AFTER = {'delay', 'room'}          # what goes on in a sound's chain after the sound itself
QUIET_FADE = 0.4                   # the short fade is enough where this share of it, at its end, lies after all that is heard
NOTE_DB = 12.0                     # a layer is one of a sound's notes where it is this near the loudest layer, and what is heard from there on this near the loudest 5 ms


class TooShort(ValueError):
    """A sound cannot be as short as it is asked to be. The text says why, and how short it can be: `least`, in seconds. `at`: (the sound, {'slower', 'dry'}) as it was last tried."""
    def __init__(self, seconds, count, least, at):
        super().__init__(f'{seconds:g} s is too short: the last of its {count} notes would not be in it, and {math.ceil(100 * least) / 100:.2f} s holds them all')
        self.least, self.at = least, at


def heard(x):
    """The frame after the last that is heard of a sound."""
    power = np.mean(np.square(x), axis=1)
    level = np.add.reduceat(power, np.arange(0, len(power), WINDOW))
    return min(len(x), (int(np.flatnonzero(level >= level.max() * 10 ** (-HEARD_DB / 10))[-1]) + 1) * WINDOW)


def _by(sound, k):
    """(the sound with its recipe's times `k` times as long as far as their ranges let them, how much slower the whole is to be played for the rest)."""
    times = [p for p in recipes.get(sound['recipe']).params if p.unit == 's']
    given = sound['params']
    ends = [end / given[p.name] for p in times for end in (p.lo, p.hi)] or [1.0]
    inside = min(max(k, min(ends)), max(ends))
    return dict(sound, params=dict(given, **{p.name: min(max(given[p.name] * inside, p.lo), p.hi) for p in times})), k / inside, (min(ends), max(ends))


def has_room(recipe, values):
    """Whether a recipe lays what it makes in a room of its own."""
    return 'room' in recipes.get(recipe).build(dict(values, seconds=1.0)).get('chain', {})


def _written(sound, seed, variant=0, slower=1.0, dry=False):
    """(one variant of the sound as it is to be played, the recipe's values in it): without its own room where it is `alone`, to be laid in another."""
    spec, _, values = variants.spec_for(sound, seed, variant)
    if slower != 1.0:
        spec = variants.slower(spec, slower)
    if dry or sound.get('alone'):
        spec = dict(spec, chain={k: v for k, v in spec['chain'].items() if k not in (AFTER if dry else {'room'})})
    return spec, values


def played(sound, seed, variant=0, slower=1.0, dry=False):
    """(one variant's frames, the recipe's values in it): the whole of it `slower` times as slow, without its echoes and its room when `dry`."""
    spec, values = _written(sound, seed, variant, slower, dry)
    return render._synthesize(sound, spec, dsp.seed_for(seed, sound['id'], variant), None)[0], values


def _end(x, seconds):
    """(how many frames of x a file of that length holds, over how many of them it fades out): none where all of x is in it."""
    last = heard(x)
    n = min(int(round(seconds * RATE)), int(last / (1 - FADE) * (1 + NEAR)))
    return (len(x), 0) if len(x) <= n else (n, max(1, int(n * (FADE if last <= n * (1 - QUIET_FADE * FADE) else CUT_FADE))))


def ended(x, seconds):
    """x, no longer than `seconds` and than it is heard: a murmur after its end goes with a short fade, and one that rings on is faded sooner."""
    n, fade = _end(x, seconds)
    if not fade:
        return x
    y = x[:n].copy()
    y[n - fade:] *= np.cos(np.linspace(0, math.pi / 2, fade))[:, None] ** 2
    return y


def _notes(spec, x):
    """The frames at which the notes of a sound begin: of its layers but the faint ones, a crackle or a glint, and of those that a chip voice holds one after the
    other. Its noise falls by steps, and they are none."""
    loudness = [layer.get('gain_db') or 0.0 for layer in spec['layers']]
    begins = set()
    for layer, gain in zip(spec['layers'], loudness):
        if gain >= max(loudness) - NOTE_DB:
            held = [p[0] for p in layer['pitch'] if p[2:] == ['hold']] if isinstance(layer.get('pitch'), list) and layer['source'].get('wave') != 'noise' else []
            begins.update(int(round((layer['start'] + at) * RATE)) for at in (0.0, *held))
    power = np.mean(np.square(x), axis=1)
    level = np.add.reduceat(power, np.arange(0, len(power), WINDOW))
    return sorted(at for at in begins if at < len(x) and np.max(level[at // WINDOW:][:10]) >= level.max() * 10 ** (-NOTE_DB / 10))


def _left_out(spec, x, seconds):
    """(how many notes a sound has, how long a file must be to hold them all) where the last of them begins in what `ended` fades out or after it; else None."""
    n, fade = _end(x, seconds)
    notes = _notes(spec, x) if fade else []
    if not notes or notes[-1] <= n - fade:
        return None
    return len(notes), min(heard(x) / (1 - QUIET_FADE * FADE), notes[-1] / (1 - CUT_FADE)) / RATE


def _heard_whole(x):
    """How long (s) a file of these frames is with its fade, whatever length is asked for."""
    return min(len(x), heard(x) / (1 - FADE)) / RATE


def _holding(sound, seed, seconds, variant, slower=1.0, dry=False, x=None):
    """(the frames of that variant for a file of that length, {'slower', 'dry'}): played so, or faster by as much as its last note needs to be in it. `x`: the frames,
    where they are there already. TooShort where the fastest does not hold them all."""
    while True:
        x = played(sound, seed, variant, slower, dry)[0] if x is None else x
        left_out = _left_out(_written(sound, seed, variant, slower, dry)[0], x, seconds)
        if not left_out:
            return ended(x, seconds), {'slower': slower, 'dry': dry}
        if slower <= SLOWER[0]:
            raise TooShort(seconds, *left_out, (sound, {'slower': slower, 'dry': dry}))
        slower, x = max(slower * min(seconds / _heard_whole(x), 1 - NEAR), SLOWER[0]), None


def lasting(sound, seed, seconds, variant=0, how=None):
    """(the frames of that variant of the sound, the sound with its times moved, {'slower', 'dry'}: how the whole of it is played) for a file of that length. A sound
    whose echoes alone are longer than that has none. It is played as it was (`how`) while that holds its notes. TooShort where none does."""
    if how is not None:
        x, _ = played(sound, seed, variant, **how)
        if not _left_out(_written(sound, seed, variant, **how)[0], x, seconds):
            return ended(x, seconds), sound, how
    for dry in (False, True):
        k, seen = 1.0, []
        while True:
            moved, slower, ends = _by(sound, k)
            x, _ = played(moved, seed, variant, slower, dry)
            long = _heard_whole(x)
            seen.append((k, long, x, moved, slower))
            least, most = ends[0] * SLOWER[0], ends[1] * SLOWER[1]
            near = max(NEAR * seconds, NEAR_S)
            if -near <= long - seconds <= 2 * near or len(seen) == TRIES or k <= least and long > seconds or k >= most and long < seconds:
                break
            under, over = [s for s in seen if s[1] < seconds], [s for s in seen if s[1] >= seconds]
            if under and over:
                a, b = max(under, key=lambda s: (s[1], s[0])), min(over, key=lambda s: (s[1], -s[0]))
                share = math.log(seconds / a[1]) / math.log(b[1] / a[1]) if seen[-1][1] != seen[-2][1] else 0.5      # a chip's times go by steps
                k = a[0] * (b[0] / a[0]) ** min(max(share, 0.1), 0.9)
            else:
                k *= (seconds / long) ** 1.1
            k = min(max(k, least), most)
        _, long, x, moved, slower = min(seen, key=lambda s: (s[1] < seconds - near, abs(s[1] - seconds)))            # what is over can be faded
        if long <= seconds * (1 + FADE) or not AFTER & set(_written(moved, seed, variant)[0]['chain']):
            break
    x, how = _holding(moved, seed, seconds, variant, slower, dry, x)
    return x, moved, how


def each_lasting(sound, seed, seconds, variant=0, how=None, count=1):
    """`lasting` for `count` variants from that one on: (the frames of the first, the sound with its times moved, how each of them is played). They are played as the first is; but
    each has times of its own, so one whose last note would not be in the file is played a little faster. TooShort, with a length that holds them all, where one cannot be."""
    each, short = [], []
    try:
        first, sound, how = lasting(sound, seed, seconds, variant, how)
        each.append(how)
    except TooShort as error:
        short, (sound, how) = [error], error.at
    for other in range(variant + 1, variant + count):
        try:
            each.append(_holding(sound, seed, seconds, other, **how)[1])
        except TooShort as error:
            short.append(error)
    if short:
        raise max(short, key=lambda error: error.least)
    return first, sound, each
