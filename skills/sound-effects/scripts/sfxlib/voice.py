"""A voice: pulses of glottal flow through a model of the vocal tract, syllable by syllable, at the skill's rate.

The tract is a cascade of digital resonators, each y(n) = A x(n) + B y(n-1) + C y(n-2) with C = -exp(-2 pi BW T), B = 2 exp(-pi BW T) cos(2 pi F T)
and A = 1 - B - C (Klatt 1980, eqs. 1-2), its frequency F and bandwidth BW drawn by straight lines between targets a millisecond apart and held
for an eighth of a millisecond, so that a long tract's narrow resonances do not ring at every step; a nasal adds a pole and a zero (eqs. 4-5);
fricatives and the bursts of stops excite a parallel branch of resonators and a bypass, the formants of the cavity in front of the constriction
(Klatt's section II.F and Table III); what leaves the lips is the first difference of the tract's output (the radiation, eq. 7), and the noise
sources are integrated before it, so that they come out flat (Klatt's section I.D). Five resonators serve a tract of about 17 cm (formants about
1000 Hz apart); a longer tract gets more of them below the same top frequency ("any change to NFC implies a change in the effective length").

The source is a pulse of glottal flow that opens as half a cosine and closes as a quarter of one, a trigonometric pulse of the kind Rosenberg
(1971) proposed (two times and an amplitude: Kreiman et al. 2015 describe it so); its open and closing fractions are this skill's choice. Each
period draws a small jitter of its length and shimmer of its height; aspiration noise rides on the open phase (Klatt modulates his noise by the
voicing in the same way), and a rough voice above 0.5 alternates its periods (a subharmonic: period doubling, a growl).

Vowel targets are the means of the 45 men Hillenbrand et al. (1995) measured, for /i e a o u/ (F1 to F4), with Klatt's bandwidths (Table II) and a
fifth formant at a uniform tube's 4500 Hz; consonant loci, bandwidths and the spectra of bursts and fricatives are Klatt's (Table III). A voice's
`size` (its tract against an adult man's) divides every frequency and bandwidth: the spectral envelope scaled along a linear axis, as Smith and
Patterson (2005) made their voices of other sizes. Durations, pitch movement and the levels of the kinds are this skill's choices."""
import functools
import hashlib
import math

import numpy as np

from . import dsp

RATE = 48000
CONTROL = 48                       # samples between the targets that are laid out and smoothed (1 ms)
FILTER_STEP = CONTROL // 8         # samples a filter's coefficients are held, drawn by straight lines between the targets (_resonate)
ENGINE = 3                         # the engine's version, in the key of a take of a voice's effects: 3 from 0.5.1 (finer filters, held noise;
                                   # 2 was an earlier build of it, whose consonants moved with the voice's range)
KINDS = ('human', 'critter', 'robot', 'whisper')
# The skill's choices, for stylized game characters rather than people: quicker than reading aloud, a lively pitch line, a light default
# person; a critter smaller and quicker, a robot level, a whisper all breath (references/voices.md says why)
DEFAULTS = {
    'human': {'size': 0.8, 'range': 7.0, 'rate': 9.0, 'breath': 0.05, 'rough': 0.0},
    'critter': {'size': 0.5, 'range': 8.0, 'rate': 10.0, 'breath': 0.1, 'rough': 0.0},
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
# Klatt 1980, Table III: F1-F3, B1-B3 (Hz) and the parallel amplitudes A2, A3, A4, A5, A6 and AB (dB; 0 is off)
STOPS = {
    'p': ((400.0, 1100.0, 2150.0), (300.0, 150.0, 220.0), (0, 0, 0, 0, 0, 63), False),
    'b': ((200.0, 1100.0, 2150.0), (60.0, 110.0, 130.0), (0, 0, 0, 0, 0, 63), True),
    't': ((400.0, 1600.0, 2600.0), (300.0, 120.0, 250.0), (0, 30, 45, 57, 63, 0), False),
    'd': ((200.0, 1600.0, 2600.0), (60.0, 100.0, 170.0), (0, 47, 60, 62, 60, 0), True),
    'k': ((300.0, 1990.0, 2850.0), (250.0, 160.0, 330.0), (0, 53, 43, 45, 45, 0), False),
    'g': ((200.0, 1990.0, 2850.0), (60.0, 150.0, 280.0), (0, 53, 43, 45, 45, 0), True),
}
FRICATIVES = {
    'f': ((340.0, 1100.0, 2080.0), (200.0, 120.0, 150.0), (0, 0, 0, 0, 0, 57), False),
    'v': ((220.0, 1100.0, 2080.0), (60.0, 90.0, 120.0), (0, 0, 0, 0, 0, 57), True),
    's': ((320.0, 1390.0, 2530.0), (200.0, 80.0, 200.0), (0, 0, 0, 0, 52, 0), False),
    'z': ((240.0, 1390.0, 2530.0), (70.0, 60.0, 180.0), (0, 0, 0, 0, 52, 0), True),
    'sh': ((300.0, 1840.0, 2750.0), (200.0, 100.0, 300.0), (0, 57, 48, 48, 46, 0), False),
}
NASALS = {'m': ((480.0, 1270.0, 2130.0), (40.0, 200.0, 200.0)), 'n': ((480.0, 1340.0, 2470.0), (40.0, 300.0, 300.0))}
SONORANTS = {'w': ((290.0, 610.0, 2150.0), (50.0, 80.0, 60.0)), 'y': ((260.0, 2070.0, 3020.0), (40.0, 250.0, 500.0)),
             'r': ((310.0, 1060.0, 1380.0), (70.0, 100.0, 120.0)), 'l': ((310.0, 1050.0, 2880.0), (50.0, 100.0, 280.0))}
CONSONANTS = tuple(sorted({*STOPS, *FRICATIVES, *NASALS, *SONORANTS, 'h'}, key=lambda c: (-len(c), c)))
SOFT = ('m', 'n', 'l', 'r', 'w', 'y')
HARD = ('p', 't', 'k', 'b', 'd', 'g', 'f', 's', 'sh', 'v', 'z', 'h')

# levels against a vowel's voicing (Klatt: a vowel AV about 60 dB, a prevocalic sonorant 10 dB under it, a voiced fricative AV 47 and AF 50,
# a voiceless one AF 60); aspiration of a voiceless stop and of [h] is this skill's choice
AV_SONORANT, AV_VOICED_FRICATIVE, AV_VOICE_BAR = 10 ** (-10 / 20), 10 ** (-13 / 20), 10 ** (-20 / 20)
AF_VOICED, AH_STOP, AH_H = 10 ** (-10 / 20), 10 ** (-6 / 20), 10 ** (-4 / 20)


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
    """The line laid out in seconds: [{'syllable', 'consonant', 'vowel', 'start', 'onset', 'end', 'note'}] and pauses {'pause', 'start', 'end'},
    and the line's length. Each syllable lasts 1/rate, a little longer or shorter by a draw from its own text and place (so a line always sounds
    the same), longer before a phrase's end; its consonant takes a share by its class (this skill's choice). `notes` are semitones from the
    voice's pitch, one for each syllable (pauses take none); without them the line falls slowly, moves within the voice's range and falls at
    each phrase's end (this skill's choice; babble writes its own)."""
    spoken = [s for s in syllables if s not in PAUSES]
    if notes is not None and len(notes) != len(spoken):
        raise VoiceError(f'{len(notes)} notes for {len(spoken)} syllables: give one a syllable')
    if notes is None:
        notes = _melody(syllables, voice)
    items, k = [], 0
    for i, s in enumerate(syllables):
        if s in PAUSES:
            items.append({'pause': s, 'length': PAUSES[s]})
            continue
        length = 1.0 + 0.16 * (_unit('length', i, s, *syllables) - 0.5)
        if i + 1 == len(syllables) or syllables[i + 1] in PAUSES:
            length *= FINAL_LENGTHENING
        items.append({'syllable': s, 'length': length, 'note': float(notes[k])})
        k += 1
    return lay_out(items, voice, time)


def lay_out(items, voice, time=1.0):
    """Items laid out in seconds: a syllable {'syllable', 'length' (in syllables of the voice's rate), 'note', and maybe 'level', 0 to 1, the
    height of its voicing and its consonant's, 1 unless given} or a pause {'pause', 'length'}; each syllable's consonant takes a share of it by
    its class (this skill's choice). Returns the events and the line's length."""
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
            if 'level' in item:
                events[-1]['level'] = float(item['level'])
        t += length
    return events, t


def _melody(syllables, voice):
    """Semitones for each syllable: a slow fall over the line, a step within the range drawn from the syllable's text and place, and a fall on
    the last syllable before a phrase's end (this skill's choice)."""
    spread = float(voice['range'])
    spoken = [i for i, s in enumerate(syllables) if s not in PAUSES]
    out = []
    for j, i in enumerate(spoken):
        fall = spread * 0.25 * (1 - 2 * j / max(len(spoken) - 1, 1))
        step = spread * 0.5 * (_unit('note', i, syllables[i], *syllables) - 0.5)
        final = -spread * 0.35 if i + 1 == len(syllables) or syllables[i + 1] in PAUSES else 0.0
        out.append(fall + step + final)
    return out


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


def _tracks(events, voice, n_control, held=True, cents=0.0, time=1.0):
    """Targets a millisecond apart: formants and bandwidths (scaled by size), voicing, aspiration, frication and its spectrum, the nasal zero."""
    size = float(voice['size'])
    kind = voice['kind']
    count = cascade_count(size)
    F = np.zeros((count, n_control))
    B = np.zeros((count, n_control))
    av = np.zeros(n_control)
    ah = np.zeros(n_control)
    af = np.zeros(n_control)
    par = np.zeros((6, n_control))           # A2..A6 and AB, linear
    fnz = np.full(n_control, FNP)
    burst = np.zeros(n_control, dtype=bool)  # where frication starts at once
    for k in range(5, count):                # the formants above the fifth stand where a uniform tube has them
        F[k] = (2 * (k + 1) - 1) * 500.0
        B[k] = 300.0
    F[4], B[3], B[4] = F5, B4, B5
    last_vowel = None
    scales = None if held else {}            # noise_scales, asked only by a line with a noisy consonant (its own line of vowels has none)
    notes = [e['note'] for e in events if 'note' in e]       # the line's pitch, a variant's cents with it, rounded to a semitone (noise_scales)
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
            if scales is None and (c in NOISY or c in ASPIRATED):
                k = int(round((float(np.median(notes)) if notes else 0.0) + cents / 100))
                scales = noise_scales(voice, k, time)
            _consonant(c, vowel, a, o, F, B, av, ah, af, par, fnz, burst, (scales or {}).get(('f', c, vowel), 1.0),
                       (scales or {}).get(('a', c, vowel), 1.0))
            if level != 1.0:
                for track in (av, ah, af):
                    track[a:o] *= level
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
    breath = float(voice['breath'])
    if kind == 'whisper':                    # breath only: what would be voiced is aspiration through a tract with an open glottis's wide F1
        ah = np.maximum(ah, av)
        av = np.zeros_like(av)
        B[0] = np.maximum(B[0], 300.0)
    else:
        ah = np.maximum(ah, av * breath * 0.5)
    av = _smooth(av, 10)
    ah = _smooth(ah, 6)
    af_sharp, par_sharp = af.copy(), par.copy()
    af = _smooth(af, 6)
    par = np.array([_smooth(p, 6) for p in par])
    for r in np.flatnonzero(burst & ~np.concatenate([[False], burst[:-1]])):     # a burst starts at once (Klatt: a rise of over 50 dB is not
        lo = max(int(r) - 6, 0)                                                   # interpolated): no noise smoothed into the closure before it,
        af[lo:r] = af_sharp[lo:r]                                                 # and its level and spectrum there from its first millisecond
        par[:, lo:r] = par_sharp[:, lo:r]
    af[burst] = af_sharp[burst]
    par[:, burst] = par_sharp[:, burst]
    fnz = _smooth(fnz, 24)
    return F / size, B / size, av, ah, af, par, fnz / size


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


def _consonant(c, vowel, a, o, F, B, av, ah, af, par, fnz, burst, s_fric=1.0, s_asp=1.0):
    """The consonant's span [a, o) in control steps: its loci and bandwidths, and the sources of its class, its frication's amplitudes and its
    aspiration turned down by s_fric and s_asp (noise_scales)."""
    span = o - a
    if span <= 0:
        return
    if c == 'h':                             # the following vowel's formants, a wide F1, aspiration instead of voicing (Klatt V.B)
        _hold_vowel(F, B, vowel, a, o)
        B[0, a:o] = 300.0
        ah[a:o] = AH_H * s_asp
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
    table = STOPS if c in STOPS else FRICATIVES
    f, bw, amps, voiced = table[c]
    _set_loci(F, B, f, bw, a, o, vowel)
    lin = np.array([10 ** ((x - 60) / 20) if x else 0.0 for x in amps])
    if c in FRICATIVES:
        par[:, a:o] = lin[:, None] * s_fric
        af[a:o] = AF_VOICED if voiced else 1.0
        if voiced:
            av[a:o] = AV_VOICED_FRICATIVE
        return
    closure = max(int(round(span * 0.55)), 1)                         # a stop: closure, a burst of about 8 ms, then aspiration if voiceless
    rel = min(a + closure, o)
    burst_end = min(rel + 8, o)
    if voiced:
        av[a:rel] = AV_VOICE_BAR
    par[:, rel:burst_end] = lin[:, None] * s_fric
    af[rel:burst_end] = 1.0
    burst[rel:min(rel + 2, o)] = True
    if not voiced:
        ah[burst_end:o] = AH_STOP * s_asp
        B[0, burst_end:o] = np.maximum(B[0, burst_end:o], 300.0)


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


ASPIRATION_GAIN = 0.05             # the noise sources against the voicing (set so that a voiceless fricative sits about 10 dB under its vowel)
FRICATION_GAIN = 0.02


def render(source, voice, seed, n=None):
    """A voice layer's samples (mono, peak 1), `source` holding 'syllables' and maybe 'notes', or the 'items' lay_out takes, and maybe 'cents'
    (from a variant) and 'time'."""
    time = float(source.get('time', 1.0))
    if 'items' in source:
        events, end = lay_out(source['items'], voice, time)
    else:
        events, end = schedule(source['syllables'], voice, source.get('notes'), time)
    out = _synthesize(events, end, voice, seed, float(source.get('cents', 0.0)), time)       # the whole line, cut or padded to n at the end,
    if not len(out):                                                                         # never levelled again
        return np.zeros(0 if n is None else int(n))
    peak = float(np.max(np.abs(out)))
    out = out / peak if peak > 0 else out
    if n is not None:
        n = int(n)
        out = out[:n] if n <= len(out) else np.concatenate([out, np.zeros(n - len(out))])
    return out


def _synthesize(events, end, voice, seed, cents=0.0, time=1.0):
    """A laid-out line through the source and the tract, before it is normalised."""
    total = int(round((end + RELEASE_S * time) * RATE))
    if total <= 0:
        return np.zeros(0)
    blocks = -(-total // CONTROL)
    padded = blocks * CONTROL
    F, B, av, ah, af, par, fnz = _tracks(events, voice, blocks + 2, cents=float(cents), time=float(time))
    rng = np.random.default_rng(seed)
    pitch = float(voice['pitch']) * 2 ** (float(cents) / 1200)
    f0 = _per_sample(pitch * 2 ** (_notes(events, end, blocks + 2, voice) / 12), padded)
    flow, open_phase = _pulses(f0, voice, rng)
    voiced = _per_sample(av, padded)
    noise = rng.standard_normal(padded)
    shaped = np.where(voiced > 0.05, 0.4 + 0.6 * open_phase, 1.0)        # aspiration rides on the open phase while voiced
    x = flow * voiced + _integrate(noise * _per_sample(ah, padded) * shaped) * ASPIRATION_GAIN
    size = float(voice['size'])
    fnz = fnz[:blocks]
    if np.any(np.abs(fnz - FNP / size) > 1.0):                          # a nasal: the pole and the zero (Klatt II.E); with none they cancel
        x = _resonate(x, np.full(blocks, FNP / size), np.full(blocks, BNP / size))
        a, b, c = _coefficients(_drawn(fnz, CONTROL), np.full(padded, BNZ / size))       # the zero drawn at every sample (it has no recursion)
        x = _antiresonate(x, a, b, c)
    for k in range(F.shape[0]):
        x = _resonate(x, F[k, :blocks], B[k, :blocks])
    if af.max() > 0:
        gain = _per_sample(af, padded)
        for r in np.flatnonzero((af[1:blocks] >= 0.5) & (af[:blocks - 1] == 0)) + 1:     # a burst after silence: no ramp through the closure's
            gain[(r - 1) * CONTROL:r * CONTROL] = 0.0                                      # last millisecond, its noise starts at its own
        x = x + _frication(gain, par, F, blocks, size, rng)
    out = np.diff(x, prepend=0.0)[:total]                               # the radiation (Klatt eq. 7)
    fade = min(int(0.004 * RATE), total // 2)
    if fade:
        out[-fade:] *= np.linspace(1.0, 0.0, fade)
    return out


def _notes(events, end, n_control, voice):
    """Semitones a millisecond apart: each syllable's note, a pause holding the note before it, the line starting on its first; glided, except a
    robot's, which steps."""
    notes = np.zeros(n_control)
    spoken = [e for e in events if 'note' in e]
    if not spoken:
        return notes
    cur = spoken[0]['note']
    notes[:int(round(spoken[0]['start'] * 1000))] = cur
    for e in events:
        a, b = int(round(e['start'] * 1000)), int(round(e['end'] * 1000))
        cur = e.get('note', cur)
        notes[a:b] = cur
    notes[int(round(end * 1000)):] = cur
    return notes if voice['kind'] == 'robot' else _smooth(notes, 40)


LEAK = 0.995
INTEGRAL = LEAK ** np.arange(2048)            # its impulse response, to 2e-5 of its start


def _integrate(x):
    """A leaky integral y(n) = x(n) + 0.995 y(n-1) (the noise sources' -6 dB an octave, which the radiation's first difference takes back), as a
    convolution with its impulse response."""
    x = np.asarray(x, dtype=np.float64)
    if not len(x):
        return x
    return dsp.fft_convolve(x, INTEGRAL)[:len(x)]


def _frication(gain, par, F, blocks, size, rng):
    """The parallel branch where frication sounds: noise, integrated, through resonators at F2, F3, F4, F5 and the [s] peak, each at its
    amplitude, and a bypass (Klatt II.F), only over the blocks where it sounds (and 10 ms around them)."""
    out = np.zeros(blocks * CONTROL)
    live = np.flatnonzero(gain.reshape(blocks, CONTROL).max(axis=1) > 1e-4)
    if not len(live):
        return out
    pad = 10
    for span in np.split(live, np.flatnonzero(np.diff(live) > 1) + 1):
        k0, k1 = max(int(span[0]) - pad, 0), min(int(span[-1]) + pad + 1, blocks)
        lo, hi = k0 * CONTROL, k1 * CONTROL
        source = _integrate(rng.standard_normal(hi - lo) * gain[lo:hi]) * FRICATION_GAIN
        pre = np.diff(source, prepend=0.0)                   # the higher formants fed the first difference, as Klatt's parallel branch is
        piece = source * _per_sample(par[5], hi, lo)                         # the bypass: integrated noise, flat after the radiation
        tops = ((F[1, k0:k1], None), (F[2, k0:k1], None), (F[3, k0:k1], None), (np.full(k1 - k0, F5 / size), B5 / size),
                (np.full(k1 - k0, F6 / size), B6 / size))
        for k, (freq, width) in enumerate(tops):
            amp = _per_sample(par[k], hi, lo)
            if amp.max() <= 0:
                continue
            bw = np.full(k1 - k0, width) if width is not None else np.maximum(freq * 0.08, 80.0 / size)
            piece = piece + _resonate(pre, freq, bw) * amp
        out[lo:hi] += piece
    return out


NOISY = (*STOPS, *FRICATIVES)          # the consonants whose noise sounds in the parallel branch
ASPIRATED = ('p', 't', 'k', 'h')       # and those with aspiration through the tract
BAND = (2000.0, 10000.0)               # where a consonant's noise is held to its vowel (the ear is most sensitive from 2 to 5 kHz: ISO 226)
CALIBRATION_RATE = 9.0                 # the lines of vowels noise_scales measures, at the default person's rate whatever the voice's
CALIBRATION_POINTS = (-1.0, -0.5, 0.0, 0.5, 1.0)        # where around a line's pitch they are held, in semitones (this skill's choice)
_GRID = np.linspace(BAND[0], BAND[1], 801)
_Z1 = np.exp(-2j * np.pi * _GRID / RATE)


def noise_scales(voice, k=0, time=1.0):
    """{('f' or 'a', consonant, vowel): s}: how far a consonant's frication ('f') and aspiration ('a') are turned down before a vowel so that,
    between 2 and 10 kHz, they stand over that vowel as they do in the default voice: s = sqrt((the vowel's tick level against the default
    voice's) / (the noise's energy against the default voice's at the same rate)), never above 1 (this skill's rule: a long or low voice's
    vowels are weak there, its noise much less so). For a line whose notes lie k semitones from the voice's pitch (their median and a variant's
    cents, rounded together), laid out at the voice's rate over `time` (a variant's pace, taken to the nearest twelfth of an octave, so that
    variants of drawn paces share a few calibrations). Empty for a robot and a whisper. Computed once for each set of settings (the range aside:
    the vowels are measured held level), k and pace."""
    if voice['kind'] in ('robot', 'whisper'):
        return {}
    pace = float(voice['rate']) / float(time)
    return _scales_for(_key_of(voice), int(k), round(2 ** (round(12 * math.log2(pace)) / 12), 4))


def _key_of(voice):
    """The settings a voice's scales depend on: not its range, which moves only the melody it draws."""
    return tuple(sorted((k, float(voice[k]) if k != 'kind' else voice[k]) for k in ('kind', 'size', 'pitch', 'breath', 'rough')))


@functools.lru_cache(maxsize=128)
def _scales_for(key, k, rate):
    voice = dict(key)
    ref = settings({})
    own, base = _vowel_ticks(key, k), _vowel_ticks(_key_of(ref), 0)
    mine, theirs = _noise_energies(float(voice['size']), rate), _noise_energies(float(ref['size']), rate)
    out = {}
    for (kind, c, vowel), e in mine.items():
        ratio = own[vowel] / base[vowel] if base[vowel] > 0 else 1.0
        noise = e / theirs[(kind, c, vowel)] if theirs[(kind, c, vowel)] > 0 else 1.0
        out[(kind, c, vowel)] = min(1.0, math.sqrt(ratio / noise)) if noise > 0 else 1.0
    return out


@functools.lru_cache(maxsize=128)
def _vowel_ticks(key, k):
    """{vowel: level}: each vowel's glottal ticks between 2 and 10 kHz in a voice whose line lies k semitones from its pitch: the mean of their
    powers held at CALIBRATION_POINTS around that pitch (at one pitch alone they rise and fall as its harmonics pass the vowel's resonances,
    and a line's scales would jump from one semitone to the next)."""
    levels = [_ticks_at(key, k + d) for d in CALIBRATION_POINTS]
    return {vw: float(np.mean([level[vw] for level in levels])) for vw in VOWELS}


@functools.lru_cache(maxsize=512)
def _ticks_at(key, semitones):
    """{vowel: level} at one pitch, `semitones` from the voice's: a line of the five vowels twice each held there (notes of zero, so no melody
    whatever the voice's range), at CALIBRATION_RATE (seed 0), before it is normalised; the median, over the vowel's middles (15 ms after its
    onset to 10 ms before its end), of the loudest millisecond of each 15 ms."""
    v = dict(key, rate=CALIBRATION_RATE, range=0.0)
    v['pitch'] = _transposed(v['pitch'], semitones)
    line = list(VOWELS) * 2
    events, end = schedule(line, v, [0.0] * len(line))
    e = _band_levels(_synthesize(events, end, v, 0))
    found = {}
    for ev in events:
        a, b = int(ev['onset'] * 1000) + 15, int(ev['end'] * 1000) - 10
        found.setdefault(ev['vowel'], []).extend(float(e[i:i + 15].max()) for i in range(a, b - 14, 15))       # each 15 ms that fits
    return {vw: float(np.median(m)) for vw, m in found.items()}


def _transposed(pitch, semitones):
    """`pitch` moved by `semitones`, its whole octaves by a power of two (exact), so that a voice taken an octave down is measured as one at
    half its pitch."""
    octaves = math.floor(semitones / 12)
    return float(pitch) * 2.0 ** octaves * 2 ** ((semitones - 12 * octaves) / 12)


@functools.lru_cache(maxsize=64)
def _noise_energies(size, rate):
    """{('f' or 'a', consonant, vowel): energy}: between 2 and 10 kHz, a consonant's frication and aspiration before a vowel, from the frequency
    responses of the filters as a syllable of them laid out at this size and rate moves them (the parallel branch for the frication, the tract
    for the aspiration), the loudest millisecond of the noise's span (every millisecond of it, or 24 spread over a longer one). A syllable
    of the voice's own length first; where it is too short to hold that noise (a quick line's stop has no aspiration left after its burst),
    longer ones (a phrase's end, 1.3 times drawn 8 % longer; a long vowel's twice and four times), so that a syllable a line makes longer
    finds it."""
    v = settings({'kind': 'human', 'size': size, 'rate': rate, 'breath': 0.0})
    out = {}
    for c in (*NOISY, 'h'):
        for vowel in VOWELS:
            wanted = (['f'] if c in NOISY else []) + (['a'] if c in ASPIRATED else [])
            for length in (1.0, FINAL_LENGTHENING * 1.08, 2.0, 4.0):
                found = _noise_of(c, vowel, v, size, length)
                for kind in [k for k in wanted if k in found]:
                    out[(kind, c, vowel)] = found[kind]
                    wanted.remove(kind)
                if not wanted:
                    break
    return out


def _noise_of(c, vowel, v, size, length):
    """{'f': energy, 'a': energy} of a syllable of c and vowel `length` syllables long, for the noise it holds."""
    events, end = lay_out([{'syllable': c + vowel, 'length': length, 'note': 0.0}], v)
    n = int(end * 1000) + 2
    F, B, av, ah, af, par, fnz = _tracks(events, v, n, held=False)
    a, o = int(round(events[0]['start'] * 1000)), min(max(int(round(events[0]['onset'] * 1000)), 0), n)
    found = {}
    if c in NOISY:
        live = [t for t in range(a, o) if af[t] > 1e-6]
        if live:
            found['f'] = max(_frication_energy_at(F, par, af, t, size) for t in _frames(live))
    if c in ASPIRATED:
        live = [t for t in range(a, o) if ah[t] > 1e-6]                 # its own frames, a burst's gate overlapping or not
        if live:
            found['a'] = max(_aspiration_energy_at(F, B, ah, t) * (_SHAPED if av[t] > 0.05 else 1.0) for t in _frames(live))
    return found


def _shaped_power():
    """The mean power of the open phase's hold on aspiration while voiced, (0.4 + 0.6 x open phase) squared over a period (render)."""
    frac = (np.arange(4800) + 0.5) / 4800
    phase = np.where(frac < OPEN, 0.5 * (1 - np.cos(math.pi * frac / OPEN)),
                     np.where(frac < OPEN + CLOSE, np.cos(math.pi * (frac - OPEN) / (2 * CLOSE)), 0.0))
    return float(np.mean((0.4 + 0.6 * phase) ** 2))


_SHAPED = _shaped_power()


def _frames(span, most=24):
    """The milliseconds of a noise's span to look at: all of them, or `most` spread evenly over a longer span."""
    if len(span) <= most:
        return span
    return [span[int(i)] for i in np.linspace(0, len(span) - 1, most).round()]


def _band_levels(x):
    """Energy between 2 and 10 kHz, a millisecond at a time."""
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1.0 / RATE)
    y = np.fft.irfft(np.where((f > BAND[0]) & (f < BAND[1]), X, 0.0), len(x))
    n = len(y) // CONTROL
    return np.mean(y[:n * CONTROL].reshape(n, CONTROL) ** 2, axis=1)


def _response(F, BW):
    a, b, c = _coefficients(np.array([float(F)]), np.array([float(BW)]))
    return a[0] / (1.0 - b[0] * _Z1 - c[0] * _Z1 ** 2)


def _frication_energy_at(F, par, af, t, size):
    """Between 2 and 10 kHz, the frication's energy at millisecond t of a line's tracks (F already divided by size): the parallel branch at F2,
    F3 and F4 there, F5 and F6 by size, the bypass flat, each at its amplitude, all by the frication's gate."""
    tops = ((F[1, t], None), (F[2, t], None), (F[3, t], None), (F5 / size, B5 / size), (F6 / size, B6 / size))
    p = np.full(len(_GRID), par[5, t], dtype=complex)
    for k, (freq, width) in enumerate(tops):
        if par[k, t] > 0:
            p = p + par[k, t] * _response(freq, width if width is not None else max(freq * 0.08, 80.0 / size)) * (1.0 - _Z1)
    return float(np.sum(np.abs(p) ** 2)) * float(af[t]) ** 2


def _aspiration_energy_at(F, B, ah, t):
    """Between 2 and 10 kHz, the aspiration's energy at millisecond t of a line's tracks: flat noise through the tract there, by its level."""
    h = np.ones(len(_GRID), dtype=complex)
    for f, b in zip(F[:, t], B[:, t]):
        h = h * _response(f, b)
    return float(np.sum(np.abs(h) ** 2)) * float(ah[t]) ** 2
