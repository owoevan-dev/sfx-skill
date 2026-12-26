"""A voice: pulses of glottal flow through a model of the vocal tract, syllable by syllable, at the skill's rate.

The tract is a cascade of digital resonators, each y(n) = A x(n) + B y(n-1) + C y(n-2) with C = -exp(-2 pi BW T), B = 2 exp(-pi BW T) cos(2 pi F T)
and A = 1 - B - C (Klatt 1980, eqs. 1-2), its frequency F and bandwidth BW drawn by straight lines between targets a millisecond apart and held
for an eighth of a millisecond, so that a long tract's narrow resonances do not ring at every step; a nasal adds a pole and a zero (eqs. 4-5);
what leaves the lips is the first difference of the tract's output (the radiation, eq. 7), and the breath's noise is integrated before it, so
that it comes out flat (Klatt's section I.D). A consonant sounds by its loci, its closure and its voicing and has no noise of its own: in a
large voice, whose cascade holds nothing above about 5 kHz, Klatt's bursts and frication (his parallel branch, section II.F) reached 24 kHz
and stood alone over the voice, a crackle where one sound meets the next (0.5.2). Five resonators serve a tract of about 17 cm (formants about
1000 Hz apart); a longer tract gets more of them below the same top frequency ("any change to NFC implies a change in the effective length").

The source is a pulse of glottal flow that opens as half a cosine and closes as a quarter of one, a trigonometric pulse of the kind Rosenberg
(1971) proposed (two times and an amplitude: Kreiman et al. 2015 describe it so); its open and closing fractions are this skill's choice. Each
period draws a small jitter of its length and shimmer of its height, and a rough voice above 0.5 alternates its periods (a subharmonic: period
doubling, a growl). Breath noise follows the voicing, held steady: riding the open phase, as Klatt modulates his, it beat at the fundamental,
in the ear's roughness band for a low voice (0.5.2); it keeps the power it had on average while it rode.

Vowel targets are the means of the 45 men Hillenbrand et al. (1995) measured, for /i e a o u/ (F1 to F4), with Klatt's bandwidths (Table II) and a
fifth formant at a uniform tube's 4500 Hz; consonant loci and bandwidths are Klatt's (Table III). A voice's
`size` (its tract against an adult man's) divides every frequency and bandwidth: the spectral envelope scaled along a linear axis, as Smith and
Patterson (2005) made their voices of other sizes. Durations, pitch movement and the levels of the kinds are this skill's choices."""
import hashlib
import math
from itertools import accumulate

import numpy as np

from . import dsp, intonation

RATE = 48000
CONTROL = 48                       # samples between the targets that are laid out and smoothed (1 ms)
FILTER_STEP = CONTROL // 8         # samples a filter's coefficients are held, drawn by straight lines between the targets (_resonate)
ENGINE = 4                         # the engine's version, in the key of a take of a voice's effects: 4 from 0.5.2 (no consonant noise, the
                                   # breath steady), 3 0.5.1's (finer filters, its consonants' noise held to the vowels;
                                   # 2 was an earlier build of it, whose consonants moved with the voice's range)
KINDS = ('human', 'critter', 'robot', 'whisper')
# The skill's choices, for stylized game characters rather than people: quicker than reading aloud, a lively pitch line, a light default
# person; a critter smaller and quicker, a robot level, a whisper all breath (references/voices.md says why)
DEFAULTS = {
    'human': {'size': 0.8, 'range': 12.0, 'rate': 9.0, 'breath': 0.05, 'rough': 0.0},
    'critter': {'size': 0.5, 'range': 14.0, 'rate': 10.0, 'breath': 0.1, 'rough': 0.0},
    'robot': {'size': 1.0, 'range': 0.0, 'rate': 8.0, 'breath': 0.0, 'rough': 0.0},
    'whisper': {'size': 1.0, 'range': 3.0, 'rate': 7.0, 'breath': 1.0, 'rough': 0.0},
}
LIMITS = {'size': (0.25, 2.5), 'pitch': (40.0, 1500.0), 'range': (0.0, 24.0), 'rate': (1.0, 15.0), 'breath': (0.0, 1.0), 'rough': (0.0, 1.0)}
ADULT_F0 = 130.0                   # Hz, about the men's mean F0 (Hillenbrand et al. 1995: 125 to 144 across vowels)
ROBOT_F0 = 120.0
OPEN, CLOSE = 0.40, 0.16           # the pulse opens over 40 % of a period and closes over 16 % (this skill's choice)
JITTER, SHIMMER = 0.006, 0.04      # a period's length and height vary by about this (fractions, standard deviation; this skill's choice)
TOP_HZ = 4500.0                    # the cascade's formants reach about this at size 1 (a uniform tube's fifth)
F5, B4, B5 = 4500.0, 250.0, 200.0
FNP, BNP, FNZ_NASAL, BNZ = 270.0, 100.0, 450.0, 100.0
F6, B6 = 6000.0, 1000.0            # the parallel branch's top resonator: the peak of [s] near 6 kHz (Klatt II.F; he had to put it at 4.9 kHz)
PAUSES = {',': 1.5, '.': 3.0}      # a pause, in syllables of the voice's rate (this skill's choice)
FINAL_LENGTHENING = 1.3            # the syllable before a phrase's end, longer by this

VOWELS = {                         # F1-F4 (Hillenbrand et al. 1995, men), B1-B3 (Klatt 1980, Table II)
    'i': ((343.0, 2323.0, 3001.0, 3658.0), (45.0, 200.0, 400.0)),
    'e': ((476.0, 2090.0, 2692.0, 3649.0), (70.0, 100.0, 200.0)),
    'a': ((756.0, 1309.0, 2535.0, 3684.0), (130.0, 70.0, 160.0)),
    'o': ((498.0, 910.0, 2459.0, 3384.0), (80.0, 70.0, 70.0)),
    'u': ((380.0, 992.0, 2355.0, 3378.0), (65.0, 110.0, 140.0)),
}
# Klatt 1980, Table III: F1-F3 and B1-B3 (Hz), and whether voiced
STOPS = {
    'p': ((400.0, 1100.0, 2150.0), (300.0, 150.0, 220.0), False),
    'b': ((200.0, 1100.0, 2150.0), (60.0, 110.0, 130.0), True),
    't': ((400.0, 1600.0, 2600.0), (300.0, 120.0, 250.0), False),
    'd': ((200.0, 1600.0, 2600.0), (60.0, 100.0, 170.0), True),
    'k': ((300.0, 1990.0, 2850.0), (250.0, 160.0, 330.0), False),
    'g': ((200.0, 1990.0, 2850.0), (60.0, 150.0, 280.0), True),
}
FRICATIVES = {
    'f': ((340.0, 1100.0, 2080.0), (200.0, 120.0, 150.0), False),
    'v': ((220.0, 1100.0, 2080.0), (60.0, 90.0, 120.0), True),
    's': ((320.0, 1390.0, 2530.0), (200.0, 80.0, 200.0), False),
    'z': ((240.0, 1390.0, 2530.0), (70.0, 60.0, 180.0), True),
    'sh': ((300.0, 1840.0, 2750.0), (200.0, 100.0, 300.0), False),
}
NASALS = {'m': ((480.0, 1270.0, 2130.0), (40.0, 200.0, 200.0)), 'n': ((480.0, 1340.0, 2470.0), (40.0, 300.0, 300.0))}
SONORANTS = {'w': ((290.0, 610.0, 2150.0), (50.0, 80.0, 60.0)), 'y': ((260.0, 2070.0, 3020.0), (40.0, 250.0, 500.0)),
             'r': ((310.0, 1060.0, 1380.0), (70.0, 100.0, 120.0)), 'l': ((310.0, 1050.0, 2880.0), (50.0, 100.0, 280.0))}
CONSONANTS = tuple(sorted({*STOPS, *FRICATIVES, *NASALS, *SONORANTS, 'h'}, key=lambda c: (-len(c), c)))
SOFT = ('m', 'n', 'l', 'r', 'w', 'y')
HARD = ('p', 't', 'k', 'b', 'd', 'g', 'f', 's', 'sh', 'v', 'z', 'h')
VOICELESS = frozenset(c for c, (_, _, voiced) in {**STOPS, **FRICATIVES}.items() if not voiced) | {'h'}     # no sound of their own

# voicing against a vowel's (Klatt: a vowel AV about 60 dB, a prevocalic sonorant 10 dB under it, a voiced fricative AV 47); a voice bar's
# level is this skill's choice
AV_SONORANT, AV_VOICED_FRICATIVE, AV_VOICE_BAR = 10 ** (-10 / 20), 10 ** (-13 / 20), 10 ** (-20 / 20)


class VoiceError(ValueError):
    """A syllable the engine has no sounds for, or a voice outside its limits."""


def default_pitch(kind, size):
    """The middle F0 of a voice that names none: a robot's level 120 Hz; otherwise an adult man's 130 Hz divided by size squared (size 0.75, about
    a child's tract, gives 231 Hz against the 240 Hz of Hillenbrand's children), kept within 50 to 1200 Hz (this skill's choice)."""
    if kind == 'robot':
        return ROBOT_F0
    return min(max(ADULT_F0 / float(size) ** 2, 50.0), 1200.0)


def settings(voice):
    """A voice's settings with every default filled in: what the sound depends on (the take of its effects is keyed by this, not by its name)."""
    kind = voice.get('kind', 'human')
    out = {'kind': kind, **DEFAULTS[kind]}
    out.update({k: float(v) for k, v in voice.items() if k in LIMITS})
    out.setdefault('pitch', default_pitch(kind, out['size']))
    return out


def parse(syllable):
    """(consonant or '', vowel) of a syllable written as a consonant of the engine's and one of a e i o u ('ma', 'sho', 'a')."""
    text = str(syllable)
    for c in CONSONANTS:
        if text.startswith(c) and len(text) == len(c) + 1 and text[-1] in VOWELS:
            return c, text[-1]
    if len(text) == 1 and text in VOWELS:
        return '', text
    raise VoiceError(f"{syllable!r} is not a syllable the voice can say: a consonant ({', '.join(sorted(CONSONANTS))}) or none, then one of a, e, i, o, u")


def _unit(*parts):
    """A number in [0, 1) from SHA-256 of the parts: the same on every system and Python."""
    digest = hashlib.sha256('\x1f'.join(str(p) for p in parts).encode('utf-8')).digest()
    return int.from_bytes(digest[:8], 'big') / 2 ** 64


def schedule(syllables, voice, notes=None, time=1.0):
    """A line of syllables and pauses laid out in seconds: [{'syllable', 'consonant', 'vowel', 'start', 'onset', 'end', 'note'}] and pauses
    {'pause', 'start', 'end'}, and the line's length (spoken's items through lay_out)."""
    return lay_out(spoken(syllables, voice, notes), voice, time)


def spoken(syllables, voice, notes=None):
    """A line of syllables and pauses as items for lay_out. Each syllable lasts 1/rate, a little longer or shorter by a draw from its own text
    and place (so a line always sounds the same), longer before a phrase's end; its consonant takes a share by its class (this skill's choice).
    `notes` are semitones from the voice's pitch, one for each syllable (pauses take none), each held over its syllable; without them the line
    rises and falls by the rule babble's lines have (intonation.phrase), a comma holding it up and a full stop or the line's end letting it down."""
    said = sum(s not in PAUSES for s in syllables)
    if notes is not None and len(notes) != said:
        raise VoiceError(f'{len(notes)} notes for {said} syllables: give one a syllable')
    items, phrases = [], [[]]                        # each phrase the indices of its syllables
    for i, s in enumerate(syllables):
        if s in PAUSES:
            items.append({'pause': s, 'length': PAUSES[s]})
            phrases.append([])
            continue
        length = 1.0 + 0.16 * (_unit('length', i, s, *syllables) - 0.5)
        if i + 1 == len(syllables) or syllables[i + 1] in PAUSES:
            length *= FINAL_LENGTHENING
        items.append({'syllable': s, 'length': length})
        phrases[-1].append(i)
    if notes is not None:
        for i, note in zip(sum(phrases, []), notes):
            items[i]['note'] = float(note)
        return items
    times = [0.0, *accumulate(item['length'] / float(voice['rate']) for item in items)]
    for at, end in zip(phrases, [s for s in syllables if s in PAUSES] + ['.']):
        if at:
            weights = [1] + [0] * (len(at) - 1)
            draw = lambda what, j: _unit(what, at[j], syllables[at[j]])
            for i, moves in zip(at, intonation.phrase(weights, [times[i] for i in at], 'held' if end == ',' else 'fall', float(voice['range']), draw)):
                items[i].update(moves)
    return items


def lay_out(items, voice, time=1.0):
    """Items laid out in seconds: a syllable {'syllable', 'length' (in syllables of the voice's rate), 'note', and maybe 'to' and 'peak', in a line
    that glides as speech does (_glides), and 'level', 0 to 1, the height of its voicing and its consonant's, 1 unless given} or a pause
    {'pause', 'length'}; each syllable's consonant takes a share of it by its class (this skill's choice). Returns the events and the line's
    length."""
    rate = float(voice['rate'])
    events, t = [], 0.0
    for item in items:
        length = float(item['length']) / rate * time
        if 'pause' in item:
            events.append({'pause': item['pause'], 'start': t, 'end': t + length})
        else:
            consonant, vowel = parse(item['syllable'])
            share = 0.0 if not consonant else 0.42 if consonant in FRICATIVES else 0.38 if consonant in STOPS else 0.3
            events.append({'syllable': item['syllable'], 'consonant': consonant, 'vowel': vowel, 'start': t, 'onset': t + share * length,
                           'end': t + length, 'note': float(item['note'])})
            for key in ('to', 'peak', 'level'):
                if key in item:
                    events[-1][key] = float(item[key])
        t += length
    return events, t


def sounds_from(event):
    """When a syllable laid out starts to sound: with its vowel after a voiceless consonant, which has no sound of its own, else at its start."""
    return event['onset'] if event.get('consonant') in VOICELESS else event['start']


RELEASE_S = 0.08                   # the voice rings out after the last syllable


def duration(syllables, voice, notes=None, time=1.0):
    """The seconds a voice layer of these syllables lasts: its schedule and a short release."""
    return schedule(syllables, voice, notes, time)[1] + RELEASE_S * time


def _smooth(x, width):
    """x smoothed by a Hann window of `width` control steps (edges held), so that targets join without steps."""
    width = int(width)
    if width < 2 or len(x) < 2:
        return x
    w = np.hanning(width + 2)[1:-1]
    w = w / w.sum()
    pad = width // 2 + 1
    padded = np.concatenate([np.full(pad, x[0]), x, np.full(pad, x[-1])])
    return np.convolve(padded, w, mode='same')[pad:pad + len(x)]


def _tracks(events, voice, n_control):
    """Targets a millisecond apart: formants and bandwidths (scaled by size), voicing, breath and the nasal zero. A consonant has no noise of its
    own: its loci, its closure and its voicing (0.5.2)."""
    size = float(voice['size'])
    kind = voice['kind']
    count = cascade_count(size)
    F = np.zeros((count, n_control))
    B = np.zeros((count, n_control))
    av = np.zeros(n_control)
    fnz = np.full(n_control, FNP)
    for k in range(5, count):                # the formants above the fifth stand where a uniform tube has them
        F[k] = (2 * (k + 1) - 1) * 500.0
        B[k] = 300.0
    F[4], B[3], B[4] = F5, B4, B5
    last_vowel = None
    for e in events:
        a, b = int(round(e['start'] * 1000)), int(round(e['end'] * 1000))
        b = min(b, n_control)
        if 'pause' in e or a >= b:
            if last_vowel is not None:
                _hold_vowel(F, B, last_vowel, a, b)
            continue
        vowel = e['vowel']
        o = min(max(int(round(e['onset'] * 1000)), a), b)
        _hold_vowel(F, B, vowel, o, b)
        level = float(e.get('level', 1.0))
        av[o:b] = level
        c = e['consonant']
        if c:
            _consonant(c, vowel, a, o, F, B, av, fnz)
            if level != 1.0:
                av[a:o] *= level
        last_vowel = vowel
    if last_vowel is not None:                # the release after the line, and after a pause that ends it
        _hold_vowel(F, B, last_vowel, int(round(events[-1]['end'] * 1000)), n_control)
    fill = F[:, 0] == 0
    if fill.any():
        first = next((e['vowel'] for e in events if 'vowel' in e), 'a')
        start = np.argmax(F[0] > 0) if (F[0] > 0).any() else n_control
        _hold_vowel(F, B, first, 0, start)
    if kind == 'robot':                      # resonances held: each change becomes a short step
        F = np.array([_smooth(f, 6) for f in F])
        B = np.array([_smooth(bw, 6) for bw in B])
    else:
        F = np.array([_smooth(f, 36) for f in F])
        B = np.array([_smooth(bw, 24) for bw in B])
    if kind == 'whisper':                    # breath only: what would be voiced is breath through a tract with an open glottis's wide F1
        ah = av.copy()
        av = np.zeros_like(av)
        B[0] = np.maximum(B[0], 300.0)
    else:                                    # the breath that voicing makes, steady at the power it had on average while it rode (0.5.1)
        ah = av * float(voice['breath']) * 0.5 * BREATH_STEADY[kind]
    av = _smooth(av, 10)
    ah = _smooth(ah, 6)
    fnz = _smooth(fnz, 24)
    return F / size, B / size, av, ah, fnz / size


def tract_targets(vowel, size):
    """(frequencies, bandwidths) in Hz of the cascade holding a vowel steady, for a tract of `size`: F1-F4 and B1-B3 of the vowel, B4, F5 and B5,
    and the formants a longer tract has above them where a uniform tube has them, everything divided by size (what _tracks lays out)."""
    count = cascade_count(size)
    formants, widths = VOWELS[vowel]
    freqs = list(formants) + [F5] + [(2 * (k + 1) - 1) * 500.0 for k in range(5, count)]
    bws = list(widths) + [B4, B5] + [300.0] * (count - 5)
    return [f / float(size) for f in freqs], [b / float(size) for b in bws]


def through_tract(x, freqs, widths):
    """x (whole blocks of CONTROL samples) through the cascade held at these frequencies and bandwidths."""
    blocks = len(x) // CONTROL
    x = np.asarray(x, dtype=np.float64)[:blocks * CONTROL]
    for f, b in zip(freqs, widths):
        x = _resonate(x, np.full(blocks, float(f)), np.full(blocks, float(b)))
    return x


def cascade_count(size):
    """Resonators in the cascade: five for a tract up to an adult man's; a longer one gets as many as its formants, (2n - 1) x 500 Hz / size, below
    the same top frequency (TOP_HZ)."""
    return max(5, int((TOP_HZ / 500.0 * float(size) + 1) // 2))


def _hold_vowel(F, B, vowel, a, b):
    formants, widths = VOWELS[vowel]
    for k in range(4):
        F[k, a:b] = formants[k]
    for k in range(3):
        B[k, a:b] = widths[k]


def _consonant(c, vowel, a, o, F, B, av, fnz):
    """The consonant's span [a, o) in control steps: its loci and bandwidths, its closure and its voicing, and no noise of its own (0.5.2: in
    a large voice that noise stood alone over a tract with nothing above about 5 kHz, and crackled)."""
    span = o - a
    if span <= 0:
        return
    if c == 'h':                             # the following vowel's formants and a wide F1 (Klatt V.B): no voicing, no aspiration
        _hold_vowel(F, B, vowel, a, o)
        B[0, a:o] = 300.0
        return
    if c in SONORANTS:
        (f, bw) = SONORANTS[c]
        _set_loci(F, B, f, bw, a, o, vowel)
        av[a:o] = AV_SONORANT
        return
    if c in NASALS:
        (f, bw) = NASALS[c]
        _set_loci(F, B, f, bw, a, o, vowel)
        av[a:o] = AV_SONORANT
        fnz[a:o] = FNZ_NASAL
        nasalized = min(o + max(span // 2, 10), F.shape[1])          # the vowel after it nasalized for a while (Klatt V.B)
        fnz[o:nasalized] = (VOWELS[vowel][0][0] + 100.0 + FNP) / 2
        return
    f, bw, voiced = (STOPS if c in STOPS else FRICATIVES)[c]
    _set_loci(F, B, f, bw, a, o, vowel)
    if c in FRICATIVES:
        if voiced:
            av[a:o] = AV_VOICED_FRICATIVE
        return
    rel = min(a + max(int(round(span * 0.55)), 1), o)                 # a stop: its closure, then the formants' move into the vowel
    if voiced:
        av[a:rel] = AV_VOICE_BAR
    else:                                                             # an open glottis's wide F1 after the release, as 0.5.1 had it
        after = min(rel + 8, o)
        B[0, after:o] = np.maximum(B[0, after:o], 300.0)


def _set_loci(F, B, f, bw, a, o, vowel):
    for k in range(3):
        F[k, a:o] = f[k]
        B[k, a:o] = bw[k]
    F[3, a:o] = VOWELS[vowel][0][3]


def _coefficients(F, BW):
    """Klatt's A, B and C per sample for frequencies and bandwidths per sample (Hz)."""
    T = 1.0 / RATE
    F = np.minimum(F, 0.45 * RATE)
    r = np.exp(-math.pi * BW * T)
    b = 2 * r * np.cos(2 * math.pi * F * T)
    c = -r * r
    return 1.0 - b - c, b, c


def _drawn(track, steps):
    """A control track (one value a millisecond, each at its millisecond's middle) drawn by straight lines at the middles of `steps` equal parts
    of every millisecond (held flat before the first middle and after the last)."""
    track = np.asarray(track, dtype=np.float64)
    if not len(track):
        return track
    t = (np.arange(len(track) * steps) + 0.5) / steps - 0.5
    return np.interp(t, np.arange(len(track)), track)


def _resonate(x, F, BW):
    """One resonator over a signal of whole blocks of CONTROL samples, its frequency and bandwidth (Hz, one value a millisecond) drawn by
    straight lines and held for FILTER_STEP samples (Klatt held his for 5 ms; held for a whole millisecond and stepped, a long tract's low,
    narrow resonances ring with a transient at every step, which a join's moving targets make a crackle). Within a step the response to its
    input is a convolution with the resonator's impulse response, summed directly for all steps at once (a step is short); what the steps
    before leave in it (its last two outputs) is carried by a short scan from step to step. The same numbers as the recursion sample by
    sample with the same held coefficients, to rounding."""
    steps = CONTROL // FILTER_STEP
    a, b, c = _coefficients(_drawn(F, steps), _drawn(BW, steps))
    n, m = len(a), FILTER_STEP
    h = np.zeros((n, m + 1))
    h[:, 0] = 1.0
    h[:, 1] = b
    for i in range(2, m + 1):
        h[:, i] = b * h[:, i - 1] + c * h[:, i - 2]
    xs = np.asarray(x, dtype=np.float64).reshape(n, m)
    forced = np.empty((n, m))
    for i in range(m):
        acc = h[:, 0] * xs[:, i]
        for j in range(i):
            acc += h[:, i - j] * xs[:, j]
        forced[:, i] = acc
    forced *= a[:, None]
    f_last, f_prev = forced[:, m - 1].tolist(), forced[:, m - 2].tolist()
    h_m, h_m1, h_m2, cs = h[:, m].tolist(), h[:, m - 1].tolist(), h[:, m - 2].tolist(), c.tolist()
    s1, s2 = [0.0] * n, [0.0] * n
    y1 = y2 = 0.0
    for k in range(n):
        s1[k], s2[k] = y1, y2
        y1, y2 = f_last[k] + h_m[k] * y1 + cs[k] * h_m1[k] * y2, f_prev[k] + h_m1[k] * y1 + cs[k] * h_m2[k] * y2
    s1, s2 = np.asarray(s1), np.asarray(s2)
    return (forced + h[:, 1:m + 1] * s1[:, None] + c[:, None] * h[:, :m] * s2[:, None]).reshape(-1)


def _antiresonate(x, a, b, c):
    """An antiresonator (Klatt eq. 4-5): A' = 1/A, B' = -B/A, C' = -C/A applied to x and its two samples before (coefficients per sample)."""
    x = np.asarray(x)
    x1 = np.concatenate([[0.0], x[:-1]])
    x2 = np.concatenate([[0.0, 0.0], x[:-2]])
    return (x - b * x1 - c * x2) / a


def _per_sample(track, n, lo=0):
    """A control track (one value a millisecond) drawn by straight lines at every sample from `lo` to `n`."""
    return np.interp(np.arange(lo, n) / CONTROL, np.arange(len(track)), track)


def _pulses(f0, voice, rng):
    """(glottal flow per sample, its open phase from 0 to 1): a trigonometric pulse each period, the period jittered, its height shimmered, and
    for a rough voice above 0.5 every other period lower and a little longer (a subharmonic). A robot's buzz is a sawtooth of flow."""
    n = len(f0)
    rough = float(voice['rough'])
    jitter = JITTER * (1 + 4 * rough)
    shimmer = SHIMMER * (1 + 2 * rough)
    base = np.cumsum(f0) / RATE                       # the periods an even voice would make; period k of this one takes stretch[k] of them
    periods = int(base[-1] * 1.25) + 8 if n else 0
    j = rng.normal(0.0, jitter, periods)
    alternate = max(0.0, (rough - 0.5) / 0.5)
    stretch = np.maximum(1.0 + j + np.where(np.arange(periods) % 2 == 1, 0.03, -0.03) * alternate, 0.5)    # a pair lasts two, so its F0 is half
    bounds = np.concatenate([[0.0], np.cumsum(stretch)])
    k = np.minimum(np.searchsorted(bounds, base, side='right') - 1, periods - 1)                            # each period at one speed throughout
    frac = np.clip((base - bounds[k]) / stretch[k], 0.0, 1.0 - 1e-12)
    height = 1.0 + rng.normal(0.0, shimmer, periods)
    height = np.where(np.arange(periods) % 2 == 1, height * (1.0 - 0.6 * alternate), height)
    if voice['kind'] == 'robot':
        flow = frac.copy()
    else:
        flow = np.where(frac < OPEN, 0.5 * (1 - np.cos(math.pi * frac / OPEN)),
                        np.where(frac < OPEN + CLOSE, np.cos(math.pi * (frac - OPEN) / (2 * CLOSE)), 0.0))
    open_phase = np.where(frac < OPEN + CLOSE, flow, 0.0)
    return flow * height[k], open_phase


class _Even:
    """A stand-in for a generator that draws no jitter or shimmer: every period whole and of one height."""

    @staticmethod
    def normal(loc, scale, size):
        return np.zeros(size)


def _ride_power(kind):
    """The root of the mean power, over whole periods, of 0.5.1's ride of the breath on the open phase (0.4 + 0.6 times it), for the open
    phase _pulses gives this kind: what the steady breath is scaled by so that a breathy voice stays as breathy (0.5.2)."""
    _, open_phase = _pulses(np.full(480 * 50, 100.0), {'kind': kind, 'rough': 0.0}, _Even())
    return float(np.sqrt(np.mean((0.4 + 0.6 * open_phase) ** 2)))


BREATH_STEADY = {kind: _ride_power(kind) for kind in KINDS if kind != 'whisper'}     # a whisper's breath never rode


ASPIRATION_GAIN = 0.05             # the breath's noise against the voicing (this skill's choice)


def render(source, voice, seed, n=None):
    """A voice layer's samples (mono, peak 1), `source` holding 'syllables' and maybe 'notes', or the 'items' lay_out takes and maybe the
    'contour' their pitch follows in place of their notes, and maybe 'cents' (from a variant) and 'time'."""
    time = float(source.get('time', 1.0))
    if 'items' in source:
        events, end = lay_out(source['items'], voice, time)
    else:
        events, end = schedule(source['syllables'], voice, source.get('notes'), time)
    out = _synthesize(events, end, voice, seed, float(source.get('cents', 0.0)), time, source.get('contour'))     # the whole line, cut or
    if not len(out):                                                                         # padded to n at the end, never levelled again
        return np.zeros(0 if n is None else int(n))
    peak = float(np.max(np.abs(out)))
    out = out / peak if peak > 0 else out
    if n is not None:
        n = int(n)
        out = out[:n] if n <= len(out) else np.concatenate([out, np.zeros(n - len(out))])
    return out


def _excitation(events, end, voice, seed, cents=0.0, time=1.0, contour=None):
    """(what goes into the tract, the tracks F, B and fnz, blocks, total samples) of a laid-out line, or None for an empty one: the glottal
    pulses and the breath, steady (0.5.2). The tract is causal and starts at rest, so the line is exactly silent before this first sounds."""
    total = int(round((end + RELEASE_S * time) * RATE))
    if total <= 0:
        return None
    blocks = -(-total // CONTROL)
    padded = blocks * CONTROL
    F, B, av, ah, fnz = _tracks(events, voice, blocks + 2)
    rng = np.random.default_rng(seed)
    pitch = float(voice['pitch']) * 2 ** (float(cents) / 1200)
    f0 = _per_sample(pitch * 2 ** (_notes(events, end, blocks + 2, voice, contour) / 12), padded)
    flow, _ = _pulses(f0, voice, rng)
    noise = rng.standard_normal(padded)
    x = flow * _per_sample(av, padded) + _integrate(noise * _per_sample(ah, padded)) * ASPIRATION_GAIN
    return x, F, B, fnz, blocks, total


def _synthesize(events, end, voice, seed, cents=0.0, time=1.0, contour=None):
    """A laid-out line through the source and the tract, before it is normalised."""
    made = _excitation(events, end, voice, seed, cents, time, contour)
    if made is None:
        return np.zeros(0)
    x, F, B, fnz, blocks, total = made
    padded = blocks * CONTROL
    size = float(voice['size'])
    fnz = fnz[:blocks]
    if np.any(np.abs(fnz - FNP / size) > 1.0):                          # a nasal: the pole and the zero (Klatt II.E); with none they cancel
        x = _resonate(x, np.full(blocks, FNP / size), np.full(blocks, BNP / size))
        a, b, c = _coefficients(_drawn(fnz, CONTROL), np.full(padded, BNZ / size))       # the zero drawn at every sample (it has no recursion)
        x = _antiresonate(x, a, b, c)
    for k in range(F.shape[0]):
        x = _resonate(x, F[k, :blocks], B[k, :blocks])
    out = np.diff(x, prepend=0.0)[:total]                               # the radiation (Klatt eq. 7)
    fade = min(int(0.004 * RATE), total // 2)
    if fade:
        out[-fade:] *= np.linspace(1.0, 0.0, fade)
    return out


def _notes(events, end, n_control, voice, contour=None):
    """Semitones a millisecond apart. Notes written for a line (a voice layer's, a call's, a bank's syllable): each held over its syllable, a pause
    holding the one before it, the line starting on its first; glided over 40 ms. A line whose syllables say where they move `to` glides as a
    voice does (_glides). A `contour` is the line's whole pitch instead: its numbers spread evenly from the first syllable's start to the last
    one's end, by straight lines, their corners rounded by the same 40 ms. A robot steps, each syllable on the note it moves to, a stressed one
    (`peak` 2) on its highest, or on the contour's where the syllable is half-way."""
    said = [e for e in events if 'note' in e]
    if not said:
        return np.zeros(n_control)
    robot = voice['kind'] == 'robot'
    at = lambda e: max(e['note'], e['to']) if e.get('peak') == 2 else e.get('to', e['note'])
    if contour is not None:
        written = lambda t: np.interp(t, np.linspace(said[0]['start'], said[-1]['end'], len(contour)), contour)
        if not robot:
            return _smooth(written(np.arange(n_control) / 1000.0), 40)
        at = lambda e: float(written((e['start'] + e['end']) / 2))
    elif 'to' in said[0] and not robot:
        return _glides(events, n_control)
    notes = np.full(n_control, at(said[0]))
    for e in said:                                # held until the next one starts
        notes[int(round(e['start'] * 1000)):] = at(e)
    return notes if robot else _smooth(notes, 40)


def _turning(events):
    """A line's events, the syllables from a stressed word to the end of its question no lower than the voice can come down to and go up from in
    the time between them (intonation.valley): in a quick voice it turns round sooner, or goes straight up from the word. `rise_s`: how long
    the last syllable's rise takes. From an accent it goes straight up where there is not even time for that. Before an end that stays level it
    comes down from an accent no further than it can by that syllable's vowel."""
    out = [dict(e) for e in events]
    since, raised = [], []                        # the phrase's last stressed syllable, and its last accented one, stressed or not, and what follows each
    for e, after in zip(out, [*out[1:], {'pause': '.'}]):
        if 'note' not in e:
            since, raised = (since, raised) if e['pause'] == ' ' else ([], [])
        elif since and e['to'] > since[0]['to']:  # a question's end, stressed or not: no other stands over the stressed word
            top, seconds = since[0]['to'], e['end'] - since[0]['onset']
            low = intonation.valley(top, e['to'], seconds)
            for s in [*since[1:], e]:
                s['note'] = max(s['note'], low)
                s['to'] = max(s['to'], low)
            least = intonation.least_time(e['to'] - e['note'])
            left = seconds - (intonation.least_time(e['note'] - top) if e['note'] < top else 0.0)
            e['rise_s'] = max(least, min(e['end'] - e['onset'], left))
        else:
            since = [e] if e.get('peak') == 2 else since and [*since, e]
            if raised and e['to'] > max(raised[0]['to'], e['note']):             # and from an accent no other: the rise is heard in the last vowel, not over before it
                low = intonation.valley(raised[0]['to'], e['to'], e['end'] - raised[0]['onset'])
                for s in [*raised[1:], e]:
                    s['note'], s['to'] = max(s['note'], low), max(s['to'], low)
            raised = [e] if e.get('peak') else raised and [*raised, e]
            if raised[1:] and e['to'] == e['note'] and after.get('pause', ' ') != ' ':
                low = intonation.lowest(raised[0]['to'], e['onset'] - raised[0]['onset'])
                for s in raised[1:]:
                    s['note'] = s['to'] = max(s['note'], low)
    return out


def _glides(events, n_control):
    """Semitones a millisecond apart of a line whose syllables each stand at a `note` and move `to` another by their end, every move a half cosine
    no quicker than a voice makes one of its size (intonation.least_time). From one syllable to the next it is half-way where the next vowel
    starts, and at a slow pace takes the way from the one's middle to the other's; across a pause it is over while the voice is silent; a
    syllable's own ends with it. An accented syllable (`peak`) is reached in its own vowel, where what follows stands no higher: its fall waits for
    that vowel, and the rise to it starts as early as it needs. A last syllable that stays level in a phrase with an accent is reached by its vowel. From a
    stressed one to a last syllable that rises, the fall is over when the rise starts, as far as its own vowel lets it, and before a question's
    end it goes no lower than there is time for (_turning). Moves that overlap add up, but go past none of their phrase's targets."""
    events = _turning(events)
    moves = []                                    # [semitones, its middle, its length], in seconds
    before = into = None                          # the syllable before, and the move into the one at hand
    since = []                                    # the phrase's moves from its last accent on, each with where the vowel it leaves starts and the move into that
    paused = False
    phrases = [[]]
    own = lambda e: e.get('rise_s') or max(intonation.least_time(e['to'] - e['note']), e['end'] - e['onset'])           # how long a syllable's own move takes

    def leaves(e, into, out):
        if e.get('peak') and out[0] <= 0:
            out[1] = max(out[1], e['onset'] + out[2] / 2)
            if into and into[0] > 0:
                into[1] = min(into[1], out[1] - (into[2] + out[2]) / 2)
        moves.append(out)
        return out

    for e in [*events, {'pause': '.'}]:
        if 'note' not in e:
            if e['pause'] != ' ':                                     # a space between two words is no pause
                paused = True
                if before and before['to'] == before['note'] and any(s.get('peak') for s in phrases[-1]):
                    for move, left, rise in since:
                        move[2] = max(intonation.least_time(move[0]), min(move[2], before['onset'] - left))
                        move[1] = min(move[1], before['onset'] - move[2] / 2)
                        if rise and rise[0] > 0 > move[0]:
                            rise[1] = min(rise[1], move[1] - (rise[2] + move[2]) / 2)
                since = []
                phrases.append([])
            continue
        if before is not None:
            step = e['note'] - before['to']
            if paused:
                moves.append([step, (before['end'] + e['start']) / 2, max(e['start'] - before['end'], 1e-3)])
                into = None
            else:
                length = max(intonation.least_time(step), (e['end'] - before['start']) / 2)
                dips = before.get('peak') == 2 and e['to'] > e['note']
                rise = into
                into = leaves(before, into, [step, min(e['onset'], e['end'] - own(e) - length / 2) if dips else e['onset'], length])
                since = [*([] if before.get('peak') else since), (into, before['onset'], rise if before.get('peak') else None)]
        if e['to'] != e['note']:
            leaves(e, into, [e['to'] - e['note'], e['end'] - own(e) / 2, own(e)])
        phrases[-1].append(e)
        before, paused = e, False
    t = np.arange(n_control) / 1000.0
    path = np.zeros(n_control)
    for step, middle, length in moves:
        path += step * (0.5 + 0.5 * np.sin(np.pi * np.clip((t - middle) / length, -0.5, 0.5)))
    path += next(e['note'] for e in events if 'note' in e)
    for said in filter(None, phrases):
        at, targets = slice(int(said[0]['start'] * 1000), int(np.ceil(said[-1]['end'] * 1000))), [e[key] for e in said for key in ('note', 'to')]
        path[at] = np.clip(path[at], min(targets), max(targets))
    return path


LEAK = 0.995
INTEGRAL = LEAK ** np.arange(2048)            # its impulse response, to 2e-5 of its start


def _integrate(x):
    """A leaky integral y(n) = x(n) + 0.995 y(n-1) (the noise's -6 dB an octave, which the radiation's first difference takes back), as a
    convolution with its impulse response; exactly zero before x's first nonzero sample, where a causal filter's output is (the FFT leaves
    round-off there, which a level step would raise to its ceiling were a line's own sound gated away)."""
    x = np.asarray(x, dtype=np.float64)
    live = np.flatnonzero(x)
    if not len(live):
        return np.zeros_like(x)
    y = dsp.fft_convolve(x, INTEGRAL)[:len(x)]
    y[:live[0]] = 0.0
    return y
