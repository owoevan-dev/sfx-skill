"""A recipe's sound made as long as it is asked to be. A person says how long a sound is heard; a recipe has a length, or notes and a ring, and a tail that dies away
under them. So the recipe's own times move first, all by one factor and each within its range: it stays what the recipe says. Where they end, the whole of it is played
slower or faster; and what is still over is faded out."""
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


def played(sound, seed, variant=0, slower=1.0, dry=False):
    """(one variant's frames, the recipe's values in it): the whole of it `slower` times as slow, without its echoes and its room when `dry`."""
    spec, _, values = variants.spec_for(sound, seed, variant)
    if slower != 1.0:
        spec = variants.slower(spec, slower)
    if dry:
        spec = dict(spec, chain={k: v for k, v in spec['chain'].items() if k not in AFTER})
    return render._synthesize(sound, spec, dsp.seed_for(seed, sound['id'], variant), None)[0], values


def ended(x, seconds):
    """x, no longer than `seconds` and than it is heard: a murmur after its end goes with a short fade, and one that rings on is faded sooner."""
    last = heard(x)
    n = min(int(round(seconds * RATE)), int(last / (1 - FADE) * (1 + NEAR)))
    if len(x) <= n:
        return x
    y = x[:n].copy()
    fade = max(1, int(n * (FADE if last <= n * (1 - 0.4 * FADE) else CUT_FADE)))
    y[n - fade:] *= np.cos(np.linspace(0, math.pi / 2, fade))[:, None] ** 2
    return y


def lasting(sound, seed, seconds, variant=0):
    """(the frames of that variant of the sound, the sound with its times moved, {'slower', 'dry'}: how the whole of it is played) for a file of that length. A sound
    whose echoes alone are longer than that has none."""
    for dry in (False, True):
        k, seen = 1.0, []
        while True:
            moved, slower, ends = _by(sound, k)
            x, _ = played(moved, seed, variant, slower, dry)
            long = min(len(x), heard(x) / (1 - FADE)) / RATE
            seen.append((k, long, x, moved, slower))
            least, most = ends[0] * SLOWER[0], ends[1] * SLOWER[1]
            near = max(NEAR * seconds, NEAR_S)
            if -near <= long - seconds <= 2 * near or len(seen) == TRIES or k <= least and long > seconds or k >= most and long < seconds:
                break
            under, over = [s for s in seen if s[1] < seconds], [s for s in seen if s[1] >= seconds]
            if under and over:
                a, b = max(under, key=lambda s: s[1]), min(over, key=lambda s: s[1])
                share = math.log(seconds / a[1]) / math.log(b[1] / a[1])
                k = a[0] * (b[0] / a[0]) ** min(max(share, 0.1), 0.9)
            else:
                k *= (seconds / long) ** 1.1
            k = min(max(k, least), most)
        _, long, x, moved, slower = min(seen, key=lambda s: abs(s[1] - seconds))
        if long <= seconds * (1 + FADE) or not AFTER & set(variants.spec_for(moved, seed, variant)[0]['chain']):
            break
    return ended(x, seconds), moved, {'slower': slower, 'dry': dry}
